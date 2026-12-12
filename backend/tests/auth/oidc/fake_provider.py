"""A fake OpenID provider on `httpx.MockTransport` (no network): discovery, JWKS and a token
endpoint that checks the client secret, redirect URI and PKCE verifier and returns a signed ID
token. Tests drive the browser side: `start` -> `provider.authorize` -> `callback`."""

import base64
import hashlib
import json
import secrets
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import FastAPI

from app.core.config import Settings
from app.modules.auth import oidc
from app.modules.auth.identity_router import get_oidc_transport_factory
from tests.helpers.client import ApiClient

ISSUER = "https://accounts.example.com/google"
CLIENT_ID = "test-google-client"
CLIENT_SECRET = "test-google-secret"  # noqa: S105
APP_BASE = "http://localhost:5173"
CALLBACK = f"{APP_BASE}/api/v1/auth/oidc/google/callback"


@pytest.fixture(scope="session")
def rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="session")
def other_rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="session")
def ec_key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


def public_jwk(key: Any, kid: str, alg: str) -> dict[str, Any]:
    algorithm = jwt.algorithms.RSAAlgorithm if alg.startswith("RS") else jwt.algorithms.ECAlgorithm
    data: dict[str, Any] = algorithm.to_jwk(key.public_key(), as_dict=True)
    data.update({"kid": kid, "alg": alg, "use": "sig"})
    return data


@dataclass
class Pending:
    nonce: str
    challenge: str | None
    redirect_uri: str
    claims: dict[str, Any]


@dataclass
class FakeProvider:
    key: rsa.RSAPrivateKey
    issuer: str = ISSUER
    kid: str = "key-1"
    codes: dict[str, Pending] = field(default_factory=dict)
    token_requests: list[dict[str, str]] = field(default_factory=list)
    requests: list[httpx.Request] = field(default_factory=list)
    # Hooks for the security tests: change the ID token claims or how it is signed.
    claim_overrides: dict[str, Any] = field(default_factory=dict)
    sign: Callable[[dict[str, Any]], str] | None = None
    jwks_keys: list[dict[str, Any]] | None = None
    down: bool = False

    def metadata(self) -> dict[str, str]:
        return {
            "issuer": self.issuer,
            "authorization_endpoint": f"{ISSUER}/authorize",
            "token_endpoint": f"{ISSUER}/token",
            "jwks_uri": f"{ISSUER}/jwks",
        }

    def authorize(self, location: str, **claims: Any) -> dict[str, str]:
        """What the provider does when the user picks an identity: returns callback params."""
        query = {k: v[0] for k, v in parse_qs(urlsplit(location).query).items()}
        assert location.startswith(f"{ISSUER}/authorize?")
        code = secrets.token_urlsafe(16)
        base: dict[str, Any] = {"sub": "google-sub-1", "email_verified": True}
        self.codes[code] = Pending(
            nonce=query["nonce"],
            challenge=query.get("code_challenge"),
            redirect_uri=query["redirect_uri"],
            claims={**base, **claims},
        )
        return {"code": code, "state": query["state"]}

    def id_token(self, pending: Pending) -> str:
        now = int(time.time())
        claims = {
            "iss": self.issuer,
            "aud": CLIENT_ID,
            "iat": now,
            "exp": now + 3600,
            "nonce": pending.nonce,
            **pending.claims,
            **self.claim_overrides,
        }
        claims = {k: v for k, v in claims.items() if v is not None}
        if self.sign is not None:
            return self.sign(claims)
        return jwt.encode(claims, self.key, algorithm="RS256", headers={"kid": self.kid})

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("provider down", request=request)
        url = str(request.url).split("?")[0]
        if url == f"{ISSUER}/.well-known/openid-configuration":
            return httpx.Response(200, json=self.metadata())
        if url == f"{ISSUER}/jwks":
            keys = self.jwks_keys or [public_jwk(self.key, self.kid, "RS256")]
            return httpx.Response(200, json={"keys": keys})
        if url == f"{ISSUER}/token" and request.method == "POST":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            self.token_requests.append(form)
            pending = self.codes.pop(form.get("code", ""), None)
            if (
                pending is None
                or form.get("grant_type") != "authorization_code"
                or form.get("client_id") != CLIENT_ID
                or form.get("client_secret") != CLIENT_SECRET
                or form.get("redirect_uri") != pending.redirect_uri
            ):
                return httpx.Response(400, json={"error": "invalid_grant"})
            if pending.challenge is not None:
                verifier = form.get("code_verifier", "")
                digest = hashlib.sha256(verifier.encode()).digest()
                if base64.urlsafe_b64encode(digest).rstrip(b"=").decode() != pending.challenge:
                    return httpx.Response(400, json={"error": "invalid_grant"})
            body = {"access_token": "at", "token_type": "Bearer", "expires_in": 3600}
            body["id_token"] = self.id_token(pending)
            return httpx.Response(200, json=body)
        return httpx.Response(404, json={"error": "not_found"})


@pytest.fixture(autouse=True)
def _clear_oidc_cache() -> Iterator[None]:
    oidc.clear_cache()
    yield
    oidc.clear_cache()


@pytest.fixture
def settings(test_settings: Settings) -> Settings:
    """Google enabled against the fake provider; no back-channel rewrite."""
    return test_settings.model_copy(
        update={
            "rate_limit_prefix": f"test-{uuid.uuid4().hex}",
            "app_base_url": APP_BASE,
            "google_oidc_issuer": ISSUER,
            "google_oidc_client_id": CLIENT_ID,
            "google_oidc_client_secret": CLIENT_SECRET,
            "mock_oidc_internal_url": None,
        }
    )


@pytest.fixture
def provider(rsa_key: rsa.RSAPrivateKey, app: FastAPI) -> FakeProvider:
    fake = FakeProvider(key=rsa_key)
    app.dependency_overrides[get_oidc_transport_factory] = lambda: (
        lambda _settings, _config: httpx.MockTransport(fake.handler)
    )
    return fake


async def start(
    client: ApiClient, *, redirect: str | None = "/dashboard", intent: str | None = None
) -> httpx.Response:
    params = {}
    if redirect is not None:
        params["redirect"] = redirect
    if intent is not None:
        params["intent"] = intent
    query = f"?{urlencode(params)}" if params else ""
    return await client.get(f"/api/v1/auth/oidc/google/start{query}")


async def callback(client: ApiClient, params: dict[str, str]) -> httpx.Response:
    return await client.get(f"/api/v1/auth/oidc/google/callback?{urlencode(params)}")


async def sign_in_flow(
    client: ApiClient,
    provider: FakeProvider,
    *,
    redirect: str | None = "/dashboard",
    intent: str | None = None,
    **claims: Any,
) -> httpx.Response:
    started = await start(client, redirect=redirect, intent=intent)
    assert started.status_code == 302, started.text
    return await callback(client, provider.authorize(started.headers["location"], **claims))


def location_of(response: httpx.Response) -> tuple[str, dict[str, str]]:
    """(path, query) of an app redirect (asserts it stays on APP_BASE)."""
    location = response.headers["location"]
    assert location.startswith(APP_BASE + "/"), location
    parts = urlsplit(location)
    return parts.path, {k: v[0] for k, v in parse_qs(parts.query).items()}


def b64json(data: dict[str, Any]) -> str:
    raw = json.dumps(data, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
