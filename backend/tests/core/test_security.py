import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from starlette.requests import Request

from app.core.config import Settings
from app.core.errors import UnauthenticatedError
from app.core.security import (
    client_ip,
    decode_access_token,
    derive_key,
    encode_access_token,
    new_token,
    safe_redirect,
    token_hash,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("/dashboard", "/dashboard"),
        ("/projects/1?tab=files#x", "/projects/1?tab=files#x"),
        ("/", "/"),
        (None, "/"),
        ("", "/"),
        ("dashboard", "/"),
        ("//evil.com", "/"),
        ("/\\evil.com", "/"),
        ("/a\\b", "/"),
        ("https://evil.com", "/"),
        ("javascript:alert(1)", "/"),
        ("/\t/evil.com", "/"),
        ("/\n/evil.com", "/"),
        ("/%0d%0aSet-Cookie:x", "/%0d%0aSet-Cookie:x"),  # percent-encoded is inert
        ("/" + "a" * 2000, "/"),
        ("/" + "a" * 1999, "/" + "a" * 1999),
    ],
)
def test_safe_redirect(value: str | None, expected: str) -> None:
    assert safe_redirect(value) == expected


def test_derive_key_is_label_separated_and_deterministic(settings: Settings) -> None:
    assert derive_key(settings, "access-jwt") == derive_key(settings, "access-jwt")
    assert derive_key(settings, "access-jwt") != derive_key(settings, "token-hash")
    other = settings.model_copy(update={"secret_key": "y" * 40})
    assert derive_key(other, "access-jwt") != derive_key(settings, "access-jwt")


def test_token_hash_is_keyed_hmac(settings: Settings) -> None:
    token = new_token()
    expected = hmac.new(derive_key(settings, "token-hash"), token.encode(), hashlib.sha256).digest()
    assert token_hash(settings, token) == expected
    assert token_hash(settings, token) != hashlib.sha256(token.encode()).digest()
    assert len(new_token()) >= 43  # 256 bits, urlsafe base64
    assert new_token() != new_token()


def test_access_token_round_trip(settings: Settings) -> None:
    user_id, session_id = uuid4(), uuid4()
    token, expires = encode_access_token(settings, user_id, session_id)
    claims = decode_access_token(settings, token)
    assert (claims.user_id, claims.session_id) == (user_id, session_id)
    assert expires - claims.issued_at == timedelta(seconds=settings.access_token_ttl_seconds)


def test_access_token_expiry_with_leeway(settings: Settings) -> None:
    now = datetime.now(UTC)
    ttl = timedelta(seconds=settings.access_token_ttl_seconds)
    token, _ = encode_access_token(settings, uuid4(), uuid4(), now)
    decode_access_token(settings, token, now + ttl + timedelta(seconds=29))  # within leeway
    with pytest.raises(UnauthenticatedError):
        decode_access_token(settings, token, now + ttl + timedelta(seconds=31))


def test_access_token_tampering_rejected(settings: Settings) -> None:
    token, _ = encode_access_token(settings, uuid4(), uuid4())
    head, payload, signature = token.split(".")
    flipped = signature[:-2] + ("AA" if signature[-2:] != "AA" else "BB")
    for bad in (f"{head}.{payload}.{flipped}", f"{head}.{payload}x.{signature}", "garbage", ""):
        with pytest.raises(UnauthenticatedError):
            decode_access_token(settings, bad)


def _forge(settings: Settings, **overrides: object) -> str:
    now = int(datetime.now(UTC).timestamp())
    claims: dict[str, object] = {
        "iss": "builders",
        "typ": "access",
        "sub": str(uuid4()),
        "sid": str(uuid4()),
        "iat": now,
        "exp": now + 600,
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, derive_key(settings, "access-jwt"), algorithm="HS256")


def test_access_token_wrong_typ_issuer_and_missing_claims_rejected(settings: Settings) -> None:
    decode_access_token(settings, _forge(settings))  # the forge itself is valid
    for bad in (
        _forge(settings, typ="refresh"),
        _forge(settings, typ=None),
        _forge(settings, iss="someone-else"),
        _forge(settings, sid=None),
        _forge(settings, sub="not-a-uuid"),
    ):
        with pytest.raises(UnauthenticatedError):
            decode_access_token(settings, bad)


def test_access_token_signed_with_other_key_or_none_alg_rejected(settings: Settings) -> None:
    payload = {"iss": "builders", "typ": "access", "sub": str(uuid4()), "sid": str(uuid4())}
    wrong_key = jwt.encode(
        {**payload, "iat": 1, "exp": 4_000_000_000}, b"k" * 32, algorithm="HS256"
    )
    unsigned = jwt.encode({**payload, "iat": 1, "exp": 4_000_000_000}, None, algorithm="none")
    for bad in (wrong_key, unsigned):
        with pytest.raises(UnauthenticatedError):
            decode_access_token(settings, bad)


def _request(headers: dict[str, str], peer: str | None) -> Request:
    scope = {
        "type": "http",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": (peer, 1234) if peer else None,
    }
    return Request(scope)


def test_client_ip(settings: Settings) -> None:
    with_header = settings.model_copy(update={"client_ip_header": "x-real-ip"})
    no_header = settings.model_copy(update={"client_ip_header": None})
    assert client_ip(_request({"x-real-ip": "203.0.113.9"}, "10.0.0.1"), with_header) == (
        "203.0.113.9"
    )
    assert client_ip(_request({"x-real-ip": "203.0.113.9"}, "10.0.0.1"), no_header) == "10.0.0.1"
    # header configured but missing or garbage: fall back to the socket peer
    assert client_ip(_request({}, "10.0.0.1"), with_header) == "10.0.0.1"
    assert client_ip(_request({"x-real-ip": "not-an-ip"}, "10.0.0.1"), with_header) == "10.0.0.1"
    assert client_ip(_request({}, None), with_header) is None
    assert client_ip(_request({"x-real-ip": "2001:db8::1"}, None), with_header) == "2001:db8::1"
