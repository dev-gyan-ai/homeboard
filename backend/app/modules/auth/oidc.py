"""OpenID Connect client for social sign-in (S0-008): provider registry, discovery and JWKS
(cached), authorization URL and code exchange (authlib), ID-token validation (PyJWT), the signed
transaction cookie and the local-only back-channel rewrite for the mock OIDC server.

Providers are generic: adding one means a settings block and a `ProviderConfig`, no schema
change. Apple is deferred (2026-12-11); only Google is wired to settings today.

Nothing here logs or raises with token values: `OidcError.reason` is a short fixed code.
"""

import hmac
import math
import time
import warnings
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, cast
from uuid import UUID

import httpx
import jwt
from pydantic import EmailStr, TypeAdapter, ValidationError

from app.core.config import Settings
from app.core.security import derive_key

# authlib 1.9 prefers the `httpx2` package and warns (always) when it falls back to httpx, which
# is what we use (DR-0003). Silence only that warning; the lock file pins the tested version.
with warnings.catch_warnings():
    import authlib.deprecate  # noqa: F401  (installs its own "always" filter; ours goes first)

    warnings.filterwarnings("ignore", message="The httpx module is deprecated")
    from authlib.integrations.httpx_client import AsyncOAuth2Client

ProviderName = Literal["google", "apple"]
Intent = Literal["sign_in", "link"]

ALLOWED_ID_TOKEN_ALGORITHMS = ("RS256", "ES256")
ID_TOKEN_LEEWAY_S = 60
CACHE_TTL_S = 600
HTTP_TIMEOUT_S = 10.0
TX_COOKIE = "oidc_tx"
TX_COOKIE_PATH = "/api/v1/auth/oidc"
TX_TTL_S = 600
_TX_TYPE = "oidc_tx"
_NAME_MAX = 200
_SUBJECT_MAX = 255
_EMAIL_MAX = 320


class OidcError(Exception):
    """Any failure in the provider round trip. `reason` is a fixed code, safe to audit."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


# --- Providers ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ProviderConfig:
    name: ProviderName
    issuer: str
    client_id: str
    client_secret: str | None = field(repr=False)
    scopes: str
    use_pkce: bool
    response_mode: Literal["query", "form_post"]
    extra_authorize_params: tuple[tuple[str, str], ...] = ()


def enabled_providers(settings: Settings) -> dict[str, ProviderConfig]:
    """Providers whose issuer and client ID are both configured (environment only, AC8)."""
    providers: dict[str, ProviderConfig] = {}
    if settings.google_oidc_issuer and settings.google_oidc_client_id:
        providers["google"] = ProviderConfig(
            name="google",
            issuer=settings.google_oidc_issuer,
            client_id=settings.google_oidc_client_id,
            client_secret=settings.google_oidc_client_secret,
            scopes="openid email profile",
            use_pkce=True,
            response_mode="query",
            extra_authorize_params=(("prompt", "select_account"),),
        )
    return providers


def redirect_uri_for(settings: Settings, provider: str) -> str:
    """The callback URL registered with the provider; the same value goes in the exchange."""
    return f"{settings.app_base_url}/api/v1/auth/oidc/{provider}/callback"


# --- Back-channel rewrite (local mock only) ----------------------------------------------


def _origin(url: str) -> tuple[str, str, int]:
    parts = httpx.URL(url)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    return parts.scheme, parts.host, port


class BackchannelRewriteTransport(httpx.AsyncBaseTransport):
    """Sends requests for the issuer's public origin to the mock's internal address, keeping
    `Host` as the public origin, so the mock builds the same issuer the browser sees.

    Only installed when `MOCK_OIDC_INTERNAL_URL` is set, which settings refuse outside local and
    test. Every other request passes through untouched.
    """

    def __init__(
        self, inner: httpx.AsyncBaseTransport, public_origin: str, internal_url: str
    ) -> None:
        self._inner = inner
        self._public = _origin(public_origin)
        public = httpx.URL(public_origin)
        self._public_host_header = public.netloc.decode("ascii")
        internal = httpx.URL(internal_url)
        self._internal_scheme = internal.scheme
        self._internal_host = internal.host
        self._internal_port = internal.port

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        if (url.scheme, url.host, url.port or (443 if url.scheme == "https" else 80)) == (
            self._public
        ):
            request.url = url.copy_with(
                scheme=self._internal_scheme, host=self._internal_host, port=self._internal_port
            )
            request.headers["Host"] = self._public_host_header
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


def default_transport(settings: Settings, config: ProviderConfig) -> httpx.AsyncBaseTransport:
    inner = httpx.AsyncHTTPTransport(retries=1)
    if settings.mock_oidc_internal_url:
        return BackchannelRewriteTransport(inner, config.issuer, settings.mock_oidc_internal_url)
    return inner


# --- Discovery and JWKS cache ------------------------------------------------------------
# A per-process cache only (rebuilt on any cold start); correctness never depends on it.

_cache: dict[tuple[str, str], tuple[float, Any]] = {}


def clear_cache() -> None:
    _cache.clear()


def _cached(kind: str, key: str) -> Any | None:
    hit = _cache.get((kind, key))
    if hit is not None and hit[0] > time.monotonic():
        return hit[1]
    return None


def _store(kind: str, key: str, value: Any) -> None:
    _cache[(kind, key)] = (time.monotonic() + CACHE_TTL_S, value)


@dataclass(frozen=True, slots=True)
class ProviderMetadata:
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str


@dataclass(frozen=True, slots=True)
class IdTokenClaims:
    subject: str
    email: str | None = field(repr=False)
    email_verified: bool
    name: str = field(repr=False)


class OidcClient:
    """One provider, built around an injected transport (tests use `httpx.MockTransport`)."""

    def __init__(self, config: ProviderConfig, transport: httpx.AsyncBaseTransport) -> None:
        self.config = config
        self._http = AsyncOAuth2Client(
            client_id=config.client_id,
            client_secret=config.client_secret,
            scope=config.scopes,
            token_endpoint_auth_method="client_secret_post",  # noqa: S106
            code_challenge_method="S256" if config.use_pkce else None,
            transport=transport,
            timeout=HTTP_TIMEOUT_S,
            follow_redirects=False,
        )

    async def __aenter__(self) -> "OidcClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _get_json(self, url: str) -> dict[str, Any]:
        try:
            response = await self._http.request("GET", url, withhold_token=True)
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise OidcError("provider_unreachable") from exc
        if not isinstance(data, dict):
            raise OidcError("provider_bad_response")
        return cast(dict[str, Any], data)

    async def metadata(self) -> ProviderMetadata:
        issuer = self.config.issuer
        cached = _cached("metadata", issuer)
        if isinstance(cached, ProviderMetadata):
            return cached
        data = await self._get_json(f"{issuer.rstrip('/')}/.well-known/openid-configuration")
        try:
            meta = ProviderMetadata(
                issuer=str(data["issuer"]),
                authorization_endpoint=str(data["authorization_endpoint"]),
                token_endpoint=str(data["token_endpoint"]),
                jwks_uri=str(data["jwks_uri"]),
            )
        except KeyError as exc:
            raise OidcError("provider_bad_response") from exc
        if meta.issuer != issuer:  # OIDC Discovery §4.3: must match exactly
            raise OidcError("issuer_mismatch")
        _store("metadata", issuer, meta)
        return meta

    async def authorization_url(
        self, *, state: str, nonce: str, code_verifier: str | None, redirect_uri: str
    ) -> str:
        meta = await self.metadata()
        params: dict[str, str] = dict(self.config.extra_authorize_params)
        params["nonce"] = nonce
        if self.config.response_mode != "query":
            params["response_mode"] = self.config.response_mode
        url, _ = self._http.create_authorization_url(
            meta.authorization_endpoint,
            state=state,
            code_verifier=code_verifier if self.config.use_pkce else None,
            redirect_uri=redirect_uri,
            **params,
        )
        return str(url)

    async def exchange_code(
        self, *, code: str, code_verifier: str | None, redirect_uri: str
    ) -> str:
        """Authorization code -> ID token (string). Any failure is `OidcError`."""
        meta = await self.metadata()
        extra: dict[str, str] = {}
        if self.config.use_pkce and code_verifier:
            extra["code_verifier"] = code_verifier
        try:
            token = await self._http.fetch_token(
                meta.token_endpoint,
                grant_type="authorization_code",
                code=code,
                redirect_uri=redirect_uri,
                **extra,
            )
        except Exception as exc:  # authlib OAuthError, httpx errors, bad JSON
            raise OidcError("code_exchange_failed") from exc
        id_token = token.get("id_token") if isinstance(token, dict) else None
        if not isinstance(id_token, str) or not id_token:
            raise OidcError("no_id_token")
        return id_token

    async def jwks(self, *, refresh: bool = False) -> jwt.PyJWKSet:
        meta = await self.metadata()
        if not refresh:
            cached = _cached("jwks", meta.jwks_uri)
            if isinstance(cached, jwt.PyJWKSet):
                return cached
        data = await self._get_json(meta.jwks_uri)
        try:
            keys = jwt.PyJWKSet.from_dict(data)
        except jwt.PyJWTError as exc:
            raise OidcError("bad_jwks") from exc
        _store("jwks", meta.jwks_uri, keys)
        return keys

    async def verify(self, id_token: str, *, nonce: str, now: datetime) -> IdTokenClaims:
        """Validate with the cached JWKS; an unknown `kid` triggers one forced refetch."""
        kid = _header_kid(id_token)
        keys = await self.jwks()
        if kid is not None and _find_key(keys, kid) is None:
            keys = await self.jwks(refresh=True)
        return validate_id_token(
            id_token,
            jwks=keys,
            issuer=self.config.issuer,
            client_id=self.config.client_id,
            nonce=nonce,
            now=now,
        )


# --- ID-token validation -----------------------------------------------------------------


def _header_kid(id_token: str) -> str | None:
    try:
        kid = jwt.get_unverified_header(id_token).get("kid")
    except jwt.PyJWTError as exc:
        raise OidcError("token_malformed") from exc
    return kid if isinstance(kid, str) else None


def _find_key(keys: jwt.PyJWKSet, kid: str | None) -> jwt.PyJWK | None:
    if kid is None:
        return keys.keys[0] if len(keys.keys) == 1 else None
    return next((key for key in keys.keys if key.key_id == kid), None)


def _as_bool(value: object) -> bool:
    """Providers send `email_verified` as a bool, or (Apple) as the string "true"/"false"."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() == "true"
    return False


_email_adapter: TypeAdapter[str] = TypeAdapter(EmailStr)


def _normalize_email(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip() or len(value) > _EMAIL_MAX:
        return None
    try:
        return _email_adapter.validate_python(value.strip()).lower()
    except ValidationError:
        return None


def _time_claim(value: object) -> float:
    """A NumericDate: a finite JSON number (not a bool or a string; NaN would pass every
    comparison)."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise OidcError("token_invalid")
    result = float(value)
    if not math.isfinite(result):
        raise OidcError("token_invalid")
    return result


def validate_id_token(
    id_token: str,
    *,
    jwks: jwt.PyJWKSet,
    issuer: str,
    client_id: str,
    nonce: str,
    now: datetime,
    leeway_s: int = ID_TOKEN_LEEWAY_S,
) -> IdTokenClaims:
    """Signature (RS256/ES256 only), exact `iss`, `aud` contains the client ID, `azp` when
    present, `exp`/`iat` (and `nbf` when present) with leeway against `now`, `nonce`,
    non-empty `sub`."""
    try:
        header = jwt.get_unverified_header(id_token)
    except jwt.PyJWTError as exc:
        raise OidcError("token_malformed") from exc
    alg = header.get("alg")
    if alg not in ALLOWED_ID_TOKEN_ALGORITHMS:
        raise OidcError("token_algorithm")
    key = _find_key(jwks, header.get("kid") if isinstance(header.get("kid"), str) else None)
    if key is None:
        raise OidcError("token_unknown_key")
    if key.algorithm_name != alg:  # the JWK's (declared or derived) algorithm must match
        raise OidcError("token_algorithm")
    try:
        claims: dict[str, Any] = jwt.decode(
            id_token,
            key=key.key,
            algorithms=[str(alg)],
            audience=client_id,
            issuer=issuer,
            options={
                "require": ["iss", "aud", "sub", "exp", "iat"],
                "verify_exp": False,  # checked below against the injected clock
                "verify_iat": False,
                "verify_nbf": False,
            },
        )
    except jwt.InvalidAudienceError as exc:
        raise OidcError("token_audience") from exc
    except jwt.InvalidIssuerError as exc:
        raise OidcError("token_issuer") from exc
    except jwt.InvalidSignatureError as exc:
        raise OidcError("token_signature") from exc
    except jwt.PyJWTError as exc:
        raise OidcError("token_invalid") from exc

    current = now.timestamp()
    exp = _time_claim(claims["exp"])
    iat = _time_claim(claims["iat"])
    if current > exp + leeway_s:
        raise OidcError("token_expired")
    if iat > current + leeway_s:
        raise OidcError("token_not_yet_valid")
    # `nbf` is optional in OIDC; when present it gets the same leeway
    if "nbf" in claims and _time_claim(claims["nbf"]) > current + leeway_s:
        raise OidcError("token_not_yet_valid")
    azp = claims.get("azp")
    if azp is not None and azp != client_id:
        raise OidcError("token_audience")
    token_nonce = claims.get("nonce")
    if not isinstance(token_nonce, str) or not hmac.compare_digest(
        token_nonce.encode(), nonce.encode()
    ):
        raise OidcError("token_nonce")
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject.strip() or len(subject) > _SUBJECT_MAX:
        raise OidcError("token_subject")

    raw_name = claims.get("name")
    name = raw_name.strip()[:_NAME_MAX] if isinstance(raw_name, str) else ""
    return IdTokenClaims(
        subject=subject,
        email=_normalize_email(claims.get("email")),
        email_verified=_as_bool(claims.get("email_verified")),
        name=name,
    )


# --- Transaction cookie ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OidcTransaction:
    """Per-flow state, in a signed (HS256, `derive_key("oidc-tx")`) 10-minute cookie."""

    provider: str
    state: str = field(repr=False)
    nonce: str = field(repr=False)
    code_verifier: str | None = field(repr=False)
    redirect: str
    intent: Intent
    link_user_id: UUID | None = None
    link_session_id: UUID | None = None


def encode_transaction(settings: Settings, tx: OidcTransaction, now: datetime) -> str:
    claims: dict[str, Any] = {
        "typ": _TX_TYPE,
        "provider": tx.provider,
        "state": tx.state,
        "nonce": tx.nonce,
        "cv": tx.code_verifier,
        "redirect": tx.redirect,
        "intent": tx.intent,
        "link_user_id": str(tx.link_user_id) if tx.link_user_id else None,
        "link_session_id": str(tx.link_session_id) if tx.link_session_id else None,
        "exp": int((now + timedelta(seconds=TX_TTL_S)).timestamp()),
    }
    return jwt.encode(claims, derive_key(settings, "oidc-tx"), algorithm="HS256")


def decode_transaction(
    settings: Settings, value: str, now: datetime | None = None
) -> OidcTransaction:
    """Verify signature, type and expiry. Any problem is `OidcError("transaction_invalid")`."""
    try:
        claims = jwt.decode(
            value,
            derive_key(settings, "oidc-tx"),
            algorithms=["HS256"],
            options={"require": ["exp", "typ"], "verify_exp": False},
        )
        current = (now or datetime.now(UTC)).timestamp()
        if claims.get("typ") != _TX_TYPE or current > float(claims["exp"]):
            raise OidcError("transaction_invalid")
        intent = claims.get("intent")
        if intent not in ("sign_in", "link"):
            raise OidcError("transaction_invalid")
        link_user = claims.get("link_user_id")
        link_session = claims.get("link_session_id")
        cv = claims.get("cv")
        return OidcTransaction(
            provider=str(claims["provider"]),
            state=str(claims["state"]),
            nonce=str(claims["nonce"]),
            code_verifier=str(cv) if cv else None,
            redirect=str(claims["redirect"]),
            intent=cast(Intent, intent),
            link_user_id=UUID(str(link_user)) if link_user else None,
            link_session_id=UUID(str(link_session)) if link_session else None,
        )
    except OidcError:
        raise
    except (jwt.PyJWTError, KeyError, ValueError, TypeError) as exc:
        raise OidcError("transaction_invalid") from exc
