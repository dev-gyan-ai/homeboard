"""S0-008 unit tests: ID-token validation details, the JWKS cache, the transaction cookie and
the back-channel rewrite transport (AC6, AC8)."""

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from app.core.config import Settings
from app.core.security import encode_access_token
from app.modules.auth import oidc
from tests.auth.oidc.fake_provider import CLIENT_ID, ISSUER, FakeProvider, public_jwk

NONCE = "the-nonce"


def _token(key: Any, alg: str = "RS256", kid: str = "key-1", **overrides: Any) -> str:
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "aud": CLIENT_ID,
        "sub": "sub-1",
        "iat": now,
        "exp": now + 600,
        "nonce": NONCE,
        "email": "Person@Example.com",
        "email_verified": True,
        "name": "  Pat Person  ",
        **overrides,
    }
    return jwt.encode(claims, key, algorithm=alg, headers={"kid": kid})


def _validate(token: str, keys: jwt.PyJWKSet, now: datetime | None = None) -> oidc.IdTokenClaims:
    return oidc.validate_id_token(
        token,
        jwks=keys,
        issuer=ISSUER,
        client_id=CLIENT_ID,
        nonce=NONCE,
        now=now or datetime.now(UTC),
    )


def _keys(*jwks: dict[str, Any]) -> jwt.PyJWKSet:
    return jwt.PyJWKSet.from_dict({"keys": list(jwks)})


def test_valid_token_is_normalized(rsa_key: rsa.RSAPrivateKey) -> None:
    claims = _validate(_token(rsa_key), _keys(public_jwk(rsa_key, "key-1", "RS256")))
    assert claims.subject == "sub-1"
    assert claims.email == "person@example.com"
    assert claims.email_verified is True
    assert claims.name == "Pat Person"
    assert "person@example.com" not in repr(claims)  # PII stays out of logs and tracebacks


def test_es256_is_accepted(ec_key: ec.EllipticCurvePrivateKey) -> None:
    token = _token(ec_key, alg="ES256", kid="ec-1")
    assert _validate(token, _keys(public_jwk(ec_key, "ec-1", "ES256"))).subject == "sub-1"


@pytest.mark.parametrize(
    ("value", "expected"),
    [(True, True), (False, False), ("true", True), ("TRUE", True), ("false", False), (1, False)],
)
def test_email_verified_as_bool_or_string(
    rsa_key: rsa.RSAPrivateKey, value: object, expected: bool
) -> None:
    keys = _keys(public_jwk(rsa_key, "key-1", "RS256"))
    assert _validate(_token(rsa_key, email_verified=value), keys).email_verified is expected


def test_leeway_is_60_seconds(rsa_key: rsa.RSAPrivateKey) -> None:
    keys = _keys(public_jwk(rsa_key, "key-1", "RS256"))
    now = int(time.time())
    token = _token(rsa_key, iat=now - 600, exp=now)
    assert _validate(token, keys, datetime.fromtimestamp(now + 59, UTC)).subject == "sub-1"
    with pytest.raises(oidc.OidcError) as info:
        _validate(token, keys, datetime.fromtimestamp(now + 61, UTC))
    assert info.value.reason == "token_expired"


def test_nbf_is_checked_with_the_same_leeway(rsa_key: rsa.RSAPrivateKey) -> None:
    """Review A4: `nbf` is optional, but honored when present."""
    keys = _keys(public_jwk(rsa_key, "key-1", "RS256"))
    now = int(time.time())
    token = _token(rsa_key, iat=now, exp=now + 600, nbf=now + 100)
    assert _validate(token, keys, datetime.fromtimestamp(now + 41, UTC)).subject == "sub-1"
    with pytest.raises(oidc.OidcError) as info:
        _validate(token, keys, datetime.fromtimestamp(now + 39, UTC))
    assert info.value.reason == "token_not_yet_valid"
    assert _validate(_token(rsa_key, nbf=now - 5), keys).subject == "sub-1"


@pytest.mark.parametrize("claim", ["exp", "iat", "nbf"])
@pytest.mark.parametrize("value", ["1999999999", True, None, [1], float("nan"), float("inf")])
def test_time_claims_must_be_finite_numbers(
    rsa_key: rsa.RSAPrivateKey, claim: str, value: object
) -> None:
    """NaN would pass every comparison (a token that never expires); strings and bools aren't
    NumericDates."""
    keys = _keys(public_jwk(rsa_key, "key-1", "RS256"))
    token = _token(rsa_key, **{claim: value})  # None is a JSON null
    with pytest.raises(oidc.OidcError) as info:
        _validate(token, keys)
    assert info.value.reason == "token_invalid"


def test_jwk_with_another_algorithm_cannot_verify(rsa_key: rsa.RSAPrivateKey) -> None:
    keys = _keys(public_jwk(rsa_key, "key-1", "RS512"))
    with pytest.raises(oidc.OidcError) as info:
        _validate(_token(rsa_key), keys)
    assert info.value.reason == "token_algorithm"


@pytest.mark.parametrize("subject", ["", "   ", "x" * 256])
def test_bad_subject_is_rejected(rsa_key: rsa.RSAPrivateKey, subject: str) -> None:
    keys = _keys(public_jwk(rsa_key, "key-1", "RS256"))
    with pytest.raises(oidc.OidcError):
        _validate(_token(rsa_key, sub=subject), keys)


def test_garbage_token_is_an_oidc_error(rsa_key: rsa.RSAPrivateKey) -> None:
    with pytest.raises(oidc.OidcError) as info:
        _validate("not.a.jwt", _keys(public_jwk(rsa_key, "key-1", "RS256")))
    assert info.value.reason == "token_malformed"
    assert "not.a.jwt" not in str(info.value)


# --- JWKS cache and key rotation -----------------------------------------------------------


def _settings(settings: Settings) -> oidc.ProviderConfig:
    return oidc.enabled_providers(settings)["google"]


async def test_unknown_kid_triggers_one_refetch(
    settings: Settings, rsa_key: rsa.RSAPrivateKey, other_rsa_key: rsa.RSAPrivateKey
) -> None:
    fake = FakeProvider(key=rsa_key)
    async with oidc.OidcClient(_settings(settings), httpx.MockTransport(fake.handler)) as client:
        await client.jwks()  # cached: only key-1
        fake.jwks_keys = [
            public_jwk(rsa_key, "key-1", "RS256"),
            public_jwk(other_rsa_key, "key-2", "RS256"),
        ]
        token = _token(other_rsa_key, kid="key-2")
        claims = await client.verify(token, nonce=NONCE, now=datetime.now(UTC))
        assert claims.subject == "sub-1"
        # cached again: a second verification fetches nothing new
        before = len(fake.requests)
        await client.verify(token, nonce=NONCE, now=datetime.now(UTC))
        assert len(fake.requests) == before
    jwks_fetches = [r for r in fake.requests if r.url.path.endswith("/jwks")]
    assert len(jwks_fetches) == 2


async def test_discovery_issuer_must_match_exactly(
    settings: Settings, rsa_key: rsa.RSAPrivateKey
) -> None:
    fake = FakeProvider(key=rsa_key, issuer=ISSUER + "/")
    async with oidc.OidcClient(_settings(settings), httpx.MockTransport(fake.handler)) as client:
        with pytest.raises(oidc.OidcError) as info:
            await client.metadata()
    assert info.value.reason == "issuer_mismatch"


# --- Transaction cookie ------------------------------------------------------------------


def test_transaction_round_trip_and_expiry(settings: Settings) -> None:
    tx = oidc.OidcTransaction(
        provider="google",
        state="s",
        nonce="n",
        code_verifier="v",
        redirect="/x",
        intent="sign_in",
    )
    now = datetime.now(UTC)
    value = oidc.encode_transaction(settings, tx, now)
    assert oidc.decode_transaction(settings, value, now + timedelta(seconds=599)) == tx
    with pytest.raises(oidc.OidcError):
        oidc.decode_transaction(settings, value, now + timedelta(seconds=601))
    other = settings.model_copy(update={"secret_key": "another-secret-key-0123456789abcdef"})
    with pytest.raises(oidc.OidcError):
        oidc.decode_transaction(other, value, now)
    assert "'s'" not in repr(tx)
    assert "'v'" not in repr(tx)


def test_access_token_cannot_pass_as_transaction(settings: Settings) -> None:
    token, _ = encode_access_token(settings, uuid.uuid4(), uuid.uuid4())
    with pytest.raises(oidc.OidcError):
        oidc.decode_transaction(settings, token)


# --- Back-channel rewrite (AC8) ------------------------------------------------------------


async def test_rewrites_issuer_origin_with_host_header() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    transport = oidc.BackchannelRewriteTransport(
        httpx.MockTransport(handler), "http://localhost:8290/google", "http://mock-oidc:8080"
    )
    async with httpx.AsyncClient(transport=transport) as client:
        await client.get("http://localhost:8290/google/.well-known/openid-configuration")
        await client.post("http://localhost:8290/google/token", data={"a": "b"})
        await client.get("https://www.googleapis.com/oauth2/v3/certs")
        await client.get("http://localhost:8291/google/x")  # another port: untouched

    rewritten, posted, other, other_port = seen
    assert str(rewritten.url) == "http://mock-oidc:8080/google/.well-known/openid-configuration"
    assert rewritten.headers["host"] == "localhost:8290"
    assert str(posted.url) == "http://mock-oidc:8080/google/token"
    assert posted.headers["host"] == "localhost:8290"
    assert str(other.url) == "https://www.googleapis.com/oauth2/v3/certs"
    assert other.headers["host"] == "www.googleapis.com"
    assert other_port.url.port == 8291


def test_default_transport_rewrites_only_with_mock_url(settings: Settings) -> None:
    config = _settings(settings)
    assert not isinstance(
        oidc.default_transport(settings, config), oidc.BackchannelRewriteTransport
    )
    local = settings.model_copy(update={"mock_oidc_internal_url": "http://mock-oidc:8080"})
    assert isinstance(oidc.default_transport(local, config), oidc.BackchannelRewriteTransport)
