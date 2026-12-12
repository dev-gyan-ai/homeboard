"""Passwords (Argon2id), opaque tokens, access JWTs, client IP and redirect safety."""

import asyncio
import hashlib
import hmac
import ipaddress
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Request

from app.core.config import Settings
from app.core.errors import UnauthenticatedError

JWT_ISSUER = "builders"
JWT_LEEWAY_SECONDS = 30
_MAX_REDIRECT_LENGTH = 2000


def derive_key(settings: Settings, label: str) -> bytes:
    """Per-purpose key: HMAC-SHA256(SECRET_KEY, label). Labels: access-jwt, token-hash, oidc-tx."""
    return hmac.new(settings.secret_key.encode(), label.encode(), hashlib.sha256).digest()


# --- Passwords ---------------------------------------------------------------------------


@lru_cache
def _hasher(time_cost: int, memory_kib: int, parallelism: int) -> PasswordHasher:
    return PasswordHasher(
        time_cost=time_cost,
        memory_cost=memory_kib,
        parallelism=parallelism,
        hash_len=32,
        salt_len=16,
    )


def _hasher_for(settings: Settings) -> PasswordHasher:
    return _hasher(
        settings.argon2_time_cost, settings.argon2_memory_kib, settings.argon2_parallelism
    )


async def hash_password(settings: Settings, password: str) -> str:
    return await asyncio.to_thread(_hasher_for(settings).hash, password)


async def verify_password(settings: Settings, password_hash: str, password: str) -> bool:
    hasher = _hasher_for(settings)

    def _verify() -> bool:
        try:
            return hasher.verify(password_hash, password)
        except (VerificationError, InvalidHashError):
            return False

    return await asyncio.to_thread(_verify)


def needs_rehash(settings: Settings, password_hash: str) -> bool:
    return _hasher_for(settings).check_needs_rehash(password_hash)


@lru_cache
def _dummy_hash(time_cost: int, memory_kib: int, parallelism: int) -> str:
    return _hasher(time_cost, memory_kib, parallelism).hash(secrets.token_urlsafe(16))


async def dummy_verify(settings: Settings, password: str) -> None:
    """Spend the same time as a real verify so unknown emails are not distinguishable by timing."""
    dummy = await asyncio.to_thread(
        _dummy_hash,
        settings.argon2_time_cost,
        settings.argon2_memory_kib,
        settings.argon2_parallelism,
    )
    await verify_password(settings, dummy, password)


# --- Opaque tokens -----------------------------------------------------------------------


def new_token() -> str:
    return secrets.token_urlsafe(32)  # 256 bits


def token_hash(settings: Settings, token: str) -> bytes:
    """Keyed hash of a high-entropy token; only this is ever stored."""
    return hmac.new(derive_key(settings, "token-hash"), token.encode(), hashlib.sha256).digest()


# --- Access JWT --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: UUID
    session_id: UUID
    issued_at: datetime
    expires_at: datetime


def encode_access_token(
    settings: Settings, user_id: UUID, session_id: UUID, now: datetime | None = None
) -> tuple[str, datetime]:
    issued = (now or datetime.now(UTC)).replace(microsecond=0)
    expires = issued + timedelta(seconds=settings.access_token_ttl_seconds)
    token = jwt.encode(
        {
            "iss": JWT_ISSUER,
            "typ": "access",
            "sub": str(user_id),
            "sid": str(session_id),
            "iat": int(issued.timestamp()),
            "exp": int(expires.timestamp()),
        },
        derive_key(settings, "access-jwt"),
        algorithm="HS256",
    )
    return token, expires


def decode_access_token(
    settings: Settings, token: str, now: datetime | None = None
) -> AccessClaims:
    """Verify signature, issuer, type and expiry (against `now`). Any failure is a 401."""
    key = derive_key(settings, "access-jwt")
    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=["HS256"],
            issuer=JWT_ISSUER,
            options={
                "require": ["exp", "iat", "sub", "sid", "iss", "typ"],
                "verify_exp": False,
                "verify_iat": False,
            },
        )
        if claims.get("typ") != "access":
            raise UnauthenticatedError
        current = (now or datetime.now(UTC)).timestamp()
        if current > float(claims["exp"]) + JWT_LEEWAY_SECONDS:
            raise UnauthenticatedError
        if float(claims["iat"]) > current + JWT_LEEWAY_SECONDS:
            raise UnauthenticatedError
        return AccessClaims(
            user_id=UUID(str(claims["sub"])),
            session_id=UUID(str(claims["sid"])),
            issued_at=datetime.fromtimestamp(float(claims["iat"]), UTC),
            expires_at=datetime.fromtimestamp(float(claims["exp"]), UTC),
        )
    except UnauthenticatedError:
        raise
    except (jwt.PyJWTError, ValueError, TypeError, KeyError):
        raise UnauthenticatedError from None


# --- Request helpers ---------------------------------------------------------------------


def client_ip(request: Request, settings: Settings) -> str | None:
    """Client address: `CLIENT_IP_HEADER` when configured and valid, else the socket peer."""
    candidates: list[str] = []
    if settings.client_ip_header:
        header = request.headers.get(settings.client_ip_header)
        if header:
            candidates.append(header.split(",")[-1].strip())
    if request.client:
        candidates.append(request.client.host)
    for candidate in candidates:
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            continue
    return None


def safe_redirect(value: str | None) -> str:
    """Only same-site relative paths survive; anything else becomes "/"."""
    if not value or len(value) > _MAX_REDIRECT_LENGTH:
        return "/"
    if not value.startswith("/") or value.startswith("//") or value.startswith("/\\"):
        return "/"
    if "\\" in value or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        return "/"
    return value
