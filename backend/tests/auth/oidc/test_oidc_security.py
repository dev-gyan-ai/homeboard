"""S0-008 AC6: every tampered flow ends in a 303 error, no session row and no session cookie."""

import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.audit.models import AuditLog
from app.modules.auth import oidc
from app.modules.auth.models import AuthIdentity, AuthSession
from tests.auth.helpers import cookies_of
from tests.auth.oidc.fake_provider import (
    CLIENT_ID,
    FakeProvider,
    b64json,
    callback,
    location_of,
    start,
)
from tests.helpers.client import ApiClient

Attack = Callable[[ApiClient, FakeProvider, Settings], Awaitable[dict[str, str]]]


async def _begin(client: ApiClient, provider: FakeProvider) -> dict[str, str]:
    started = await start(client)
    return provider.authorize(started.headers["location"], email="victim@example.com")


async def wrong_state(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    params = await _begin(client, provider)
    return {**params, "state": params["state"][:-2] + "xx"}


async def missing_state(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    params = await _begin(client, provider)
    return {"code": params["code"]}


async def missing_cookie(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    params = await _begin(client, provider)
    client.cookies.delete("oidc_tx")
    return params


async def tampered_cookie(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    params = await _begin(client, provider)
    value = client.cookie("oidc_tx")
    assert value
    head, _payload, sig = value.split(".")
    forged = b64json({"typ": "oidc_tx", "provider": "google", "state": params["state"]})
    client.cookies.delete("oidc_tx")
    client.put_cookie("oidc_tx", f"{head}.{forged}.{sig}", oidc.TX_COOKIE_PATH)
    return params


async def expired_cookie(client: ApiClient, provider: FakeProvider, s: Settings) -> dict[str, str]:
    params = await _begin(client, provider)
    value = client.cookie("oidc_tx")
    assert value
    tx = oidc.decode_transaction(s, value)

    stale = oidc.encode_transaction(s, tx, datetime.now(UTC) - timedelta(seconds=601))
    client.cookies.delete("oidc_tx")
    client.put_cookie("oidc_tx", stale, oidc.TX_COOKIE_PATH)
    return params


async def expired_token(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    now = int(time.time())
    provider.claim_overrides = {"iat": now - 7200, "exp": now - 3600}
    return await _begin(client, provider)


async def future_token(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    now = int(time.time())
    provider.claim_overrides = {"iat": now + 3600, "exp": now + 7200}
    return await _begin(client, provider)


async def future_nbf(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    provider.claim_overrides = {"nbf": int(time.time()) + 3600}
    return await _begin(client, provider)


async def wrong_audience(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    provider.claim_overrides = {"aud": "someone-else"}
    return await _begin(client, provider)


async def wrong_azp(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    provider.claim_overrides = {"aud": [CLIENT_ID, "other"], "azp": "other"}
    return await _begin(client, provider)


async def wrong_issuer(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    provider.claim_overrides = {"iss": "https://accounts.example.com/google/"}
    return await _begin(client, provider)


async def wrong_nonce(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    provider.claim_overrides = {"nonce": "not-the-nonce"}
    return await _begin(client, provider)


async def no_nonce(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    params = await _begin(client, provider)
    provider.codes[params["code"]].claims["nonce"] = None
    provider.claim_overrides = {"nonce": None}
    return params


def _signer(key: Any, alg: str, kid: str = "key-1") -> Callable[[dict[str, Any]], str]:
    return lambda claims: jwt.encode(claims, key, algorithm=alg, headers={"kid": kid})


async def bad_signature(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    provider.sign = _signer(other, "RS256")  # same kid, wrong key
    return await _begin(client, provider)


async def alg_none(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    def unsigned(claims: dict[str, Any]) -> str:
        return f"{b64json({'alg': 'none', 'typ': 'JWT', 'kid': 'key-1'})}.{b64json(claims)}."

    provider.sign = unsigned
    return await _begin(client, provider)


async def alg_hs256(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    provider.sign = _signer("client-secret-as-hmac-key-0123456789", "HS256")
    return await _begin(client, provider)


async def unknown_kid(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    provider.sign = _signer(provider.key, "RS256", kid="rotated-away")
    return await _begin(client, provider)


async def wrong_code(client: ApiClient, provider: FakeProvider, _: Settings) -> dict[str, str]:
    params = await _begin(client, provider)
    return {**params, "code": "not-a-code"}


async def pkce_mismatch(client: ApiClient, provider: FakeProvider, s: Settings) -> dict[str, str]:
    params = await _begin(client, provider)
    provider.codes[params["code"]].challenge = "A" * 43
    return params


# attack -> the reason recorded in the audit row (proves each fails at the intended check)
ATTACKS: dict[str, tuple[Attack, str]] = {
    "wrong_state": (wrong_state, "state_mismatch"),
    "missing_state": (missing_state, "state_mismatch"),
    "missing_cookie": (missing_cookie, "no_transaction"),
    "tampered_cookie": (tampered_cookie, "transaction_invalid"),
    "expired_cookie": (expired_cookie, "transaction_invalid"),
    "expired_token": (expired_token, "token_expired"),
    "future_iat": (future_token, "token_not_yet_valid"),
    "future_nbf": (future_nbf, "token_not_yet_valid"),
    "wrong_audience": (wrong_audience, "token_audience"),
    "wrong_azp": (wrong_azp, "token_audience"),
    "wrong_issuer": (wrong_issuer, "token_issuer"),
    "wrong_nonce": (wrong_nonce, "token_nonce"),
    "missing_nonce": (no_nonce, "token_nonce"),
    "bad_signature": (bad_signature, "token_signature"),
    "alg_none": (alg_none, "token_algorithm"),
    "alg_hs256": (alg_hs256, "token_algorithm"),
    "unknown_kid": (unknown_kid, "token_unknown_key"),
    "wrong_code": (wrong_code, "code_exchange_failed"),
    "pkce_mismatch": (pkce_mismatch, "code_exchange_failed"),
}


async def _count(db: AsyncSession, model: type[Any]) -> int:
    return int((await db.execute(select(func.count()).select_from(model))).scalar_one())


@pytest.mark.parametrize("name", list(ATTACKS))
async def test_tampered_flow_creates_no_session(
    client: ApiClient,
    provider: FakeProvider,
    settings: Settings,
    db_session: AsyncSession,
    name: str,
) -> None:
    attack, reason = ATTACKS[name]
    params = await attack(client, provider, settings)
    sessions, identities = (
        await _count(db_session, AuthSession),
        await _count(db_session, AuthIdentity),
    )

    response = await callback(client, params)

    assert response.status_code == 303
    assert location_of(response) == ("/sign-in", {"error": "oidc_failed", "provider": "google"})
    cookies = cookies_of(response)
    assert "access_token" not in cookies
    assert "refresh_token" not in cookies
    assert await _count(db_session, AuthSession) == sessions
    assert await _count(db_session, AuthIdentity) == identities
    failed = (
        (
            await db_session.execute(
                select(AuditLog.metadata_).where(AuditLog.action == "auth.sign_in.failed")
            )
        )
        .scalars()
        .all()
    )
    assert [(row["method"], row["reason"]) for row in failed] == [("google", reason)]
    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 401


async def test_replayed_state_is_refused(
    client: ApiClient, provider: FakeProvider, db_session: AsyncSession
) -> None:
    """Same cookie and state presented twice: the second callback fails even with a fresh,
    valid code (the provider's single-use code is not the only barrier)."""
    started = await start(client)
    location = started.headers["location"]
    tx_cookie = client.cookie("oidc_tx")
    assert tx_cookie
    first = await callback(client, provider.authorize(location, email="replay@example.com"))
    assert location_of(first) == ("/dashboard", {})
    sessions = await _count(db_session, AuthSession)

    client.cookies.clear()
    await client.get("/api/v1/auth/csrf")
    client.put_cookie("oidc_tx", tx_cookie, oidc.TX_COOKIE_PATH)  # the attacker replays
    second = await callback(client, provider.authorize(location, email="replay@example.com"))
    assert location_of(second) == ("/sign-in", {"error": "oidc_failed", "provider": "google"})
    assert "access_token" not in cookies_of(second)
    assert await _count(db_session, AuthSession) == sessions
    reasons = (
        (
            await db_session.execute(
                select(AuditLog.metadata_["reason"].astext).where(
                    AuditLog.action == "auth.sign_in.failed"
                )
            )
        )
        .scalars()
        .all()
    )
    assert "state_replayed" in reasons


async def test_cookie_for_another_provider_is_refused(
    client: ApiClient, provider: FakeProvider, settings: Settings
) -> None:
    params = await _begin(client, provider)
    value = client.cookie("oidc_tx")
    assert value
    tx = oidc.decode_transaction(settings, value)

    other = oidc.encode_transaction(settings, replace(tx, provider="apple"), datetime.now(UTC))
    client.cookies.delete("oidc_tx")
    client.put_cookie("oidc_tx", other, oidc.TX_COOKIE_PATH)
    response = await callback(client, params)
    assert location_of(response)[1]["error"] == "oidc_failed"


async def test_unexpected_error_still_redirects_without_session(
    client: ApiClient,
    provider: FakeProvider,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def boom(*_: object, **__: object) -> None:
        raise RuntimeError("bug")

    monkeypatch.setattr(oidc.OidcClient, "verify", boom)
    params = await _begin(client, provider)
    sessions = await _count(db_session, AuthSession)
    response = await callback(client, params)
    assert response.status_code == 303
    assert location_of(response) == ("/sign-in", {"error": "oidc_failed", "provider": "google"})
    assert await _count(db_session, AuthSession) == sessions
