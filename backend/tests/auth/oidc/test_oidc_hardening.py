"""S0-008 review round 1 advisories on the public callback: no codes in Sentry events (A1), and a
per-IP cap that also caps audit rows (A2)."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
import sentry_sdk
from fastapi import FastAPI
from sentry_sdk.transport import Transport
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import sentry
from app.core.config import Settings
from app.modules.audit.models import AuditLog
from app.modules.auth import identity_router, oidc
from tests.auth.helpers import cookies_of
from tests.auth.oidc.fake_provider import FakeProvider, callback, location_of, start
from tests.factories import make_user
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient, ip

# --- A1: Sentry events from the callback never carry `code` or `state` ---------------------


class _Capture(Transport):
    def __init__(self) -> None:
        super().__init__()
        self.events: list[dict[str, Any]] = []

    def capture_envelope(self, envelope: Any) -> None:
        for item in envelope.items:
            if item.headers.get("type") in {"event", "transaction"}:
                self.events.append(item.payload.json)


@pytest.fixture
def captured(settings: Settings) -> Iterator[_Capture]:
    transport = _Capture()
    sentry.init_sentry(
        settings.model_copy(update={"sentry_dsn": "http://key@localhost:9/1"}), transport=transport
    )
    yield transport
    sentry_sdk.get_client().close()
    sentry_sdk.init()  # back to disabled


async def test_sentry_event_from_the_callback_has_no_code_or_state(
    captured: _Capture,
    app: FastAPI,
    provider: FakeProvider,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def boom(*_: object, **__: object) -> None:
        raise RuntimeError("bug")

    monkeypatch.setattr(oidc.OidcClient, "verify", boom)
    async with ApiClient(app) as client:
        await client.get("/api/v1/auth/csrf")
        started = await start(client)
        params = provider.authorize(started.headers["location"], email="crash@example.com")
        response = await callback(client, params)
    assert location_of(response)[1]["error"] == "oidc_failed"
    sentry_sdk.flush()

    [event] = [e for e in captured.events if e.get("exception")]
    dump = json.dumps(captured.events)
    assert params["code"] not in dump
    assert params["state"] not in dump
    request = event["request"]  # the FastAPI integration attached the request
    assert request["url"].endswith("/api/v1/auth/oidc/google/callback")
    assert "query_string" not in request
    assert "?" not in request.get("url", "")


def test_scrubber_drops_query_strings_from_request_and_breadcrumbs() -> None:
    event = {
        "request": {
            "url": "http://x/api/v1/auth/oidc/google/callback?code=c0de&state=st4te",
            "query_string": "code=c0de&state=st4te",
            "method": "GET",
        },
        "breadcrumbs": {
            "values": [
                {
                    "type": "http",
                    "data": {
                        "url": "https://idp/token?code=c0de#frag",
                        "http.query": "code=c0de",
                        "http.fragment": "frag",
                        "method": "POST",
                    },
                }
            ]
        },
    }
    scrubbed = sentry.scrub_event(event, None)
    assert scrubbed["request"] == {
        "url": "http://x/api/v1/auth/oidc/google/callback",
        "method": "GET",
    }
    assert scrubbed["breadcrumbs"]["values"][0]["data"] == {
        "url": "https://idp/token",
        "method": "POST",
    }
    assert "c0de" not in json.dumps(scrubbed)


# --- A2: per-IP cap on the callback ----------------------------------------------------------


async def _failed_rows(db: AsyncSession) -> int:
    stmt = (
        select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.sign_in.failed")
    )
    return int((await db.execute(stmt)).scalar_one())


async def test_callback_is_rate_limited_per_ip_and_stops_auditing(
    client: ApiClient,
    provider: FakeProvider,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(identity_router, "OIDC_CALLBACK_MAX_PER_IP", 3)
    client.headers.update(ip("198.51.100.7"))
    for _ in range(3):  # junk hits: no transaction cookie
        junk = await client.get("/api/v1/auth/oidc/google/callback?code=x&state=y")
        assert location_of(junk) == ("/sign-in", {"error": "oidc_failed", "provider": "google"})
    assert await _failed_rows(db_session) == 3

    for _ in range(5):  # beyond the cap: a clear error and no more audit rows
        limited = await client.get("/api/v1/auth/oidc/google/callback?code=x&state=y")
        assert limited.status_code == 303
        assert location_of(limited) == ("/sign-in", {"error": "rate_limited"})
        assert cookies_of(limited)["oidc_tx"]["oidc_tx"]["max-age"] == "0"
    assert await _failed_rows(db_session) == 3

    # a real flow from the same IP is refused too (no code exchange), from another IP it works
    started = await start(client)
    params = provider.authorize(started.headers["location"], email="cap@example.com")
    refused = await callback(client, params)
    assert location_of(refused) == ("/sign-in", {"error": "rate_limited"})
    assert provider.token_requests == []

    client.headers.update(ip("198.51.100.8"))
    started = await start(client)
    params = provider.authorize(started.headers["location"], email="cap@example.com")
    assert location_of(await callback(client, params)) == ("/dashboard", {})


async def test_rate_limited_link_callback_returns_to_the_link_page(
    app: FastAPI,
    client: ApiClient,
    provider: FakeProvider,
    db_session: AsyncSession,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review round 2 A1: a signed-in user is bounced off /sign-in, so a link flow that hits the
    cap goes back to the page it started from, with the message code and provider."""
    monkeypatch.setattr(identity_router, "OIDC_CALLBACK_MAX_PER_IP", 0)
    user = await make_user(db_session, settings, email="rl-link@example.com", verified=True)
    async with await signed_in_client(app, db_session, user.id) as browser:
        browser.headers.update(ip("198.51.100.20"))
        started = await start(browser, intent="link", redirect="/settings/account")
        params = provider.authorize(started.headers["location"], sub="rl-link-sub")
        limited = await callback(browser, params)
        assert limited.status_code == 303
        assert location_of(limited) == (
            "/settings/account",
            {"error": "rate_limited", "provider": "google"},
        )
        assert cookies_of(limited)["oidc_tx"]["oidc_tx"]["max-age"] == "0"
    assert provider.token_requests == []  # nothing exchanged, nothing linked

    # a sign-in flow, and a link cookie signed with another key, still go to /sign-in
    client.headers.update(ip("198.51.100.21"))
    started = await start(client)
    params = provider.authorize(started.headers["location"], email="rl-in@example.com")
    assert location_of(await callback(client, params)) == ("/sign-in", {"error": "rate_limited"})
    forged_tx = oidc.OidcTransaction(
        provider="google",
        state="s",
        nonce="n",
        code_verifier=None,
        redirect="/settings/account",
        intent="link",
        link_user_id=user.id,
        link_session_id=None,
    )
    wrong_key = settings.model_copy(update={"secret_key": "not-the-server-key-" + "x" * 32})
    raw = oidc.encode_transaction(wrong_key, forged_tx, datetime.now(UTC))
    client.put_cookie("oidc_tx", raw, path=oidc.TX_COOKIE_PATH)
    forged = await client.get("/api/v1/auth/oidc/google/callback?code=x&state=y")
    assert location_of(forged) == ("/sign-in", {"error": "rate_limited"})
