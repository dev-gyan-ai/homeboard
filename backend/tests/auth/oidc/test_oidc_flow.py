"""S0-008 AC1-AC4, AC9: the Google flow against a fake provider."""

from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.auth import oidc
from app.modules.auth import service as auth_service
from app.modules.auth.models import (
    AuthIdentity,
    AuthMethod,
    AuthSession,
    PasswordCredential,
    User,
)
from app.modules.auth.schemas import UserOut
from tests.auth.helpers import cookies_of
from tests.auth.oidc.fake_provider import (
    CALLBACK,
    CLIENT_ID,
    ISSUER,
    FakeProvider,
    callback,
    location_of,
    sign_in_flow,
    start,
)
from tests.factories import make_org, make_user
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient


async def _identities(db: AsyncSession, subject: str) -> list[AuthIdentity]:
    stmt = select(AuthIdentity).where(
        AuthIdentity.provider == "google", AuthIdentity.subject == subject
    )
    return list((await db.execute(stmt)).scalars())


async def _session_count(db: AsyncSession) -> int:
    return int((await db.execute(select(func.count()).select_from(AuthSession))).scalar_one())


# --- AC1: start --------------------------------------------------------------------------


async def test_start_redirects_with_state_nonce_pkce(
    client: ApiClient, provider: FakeProvider, settings: Settings
) -> None:
    response = await start(client, redirect="/projects?tab=1")
    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith(f"{ISSUER}/authorize?")
    query = {k: v[0] for k, v in parse_qs(urlsplit(location).query).items()}
    assert query["client_id"] == CLIENT_ID
    assert query["response_type"] == "code"
    assert query["redirect_uri"] == CALLBACK
    assert set(query["scope"].split()) == {"openid", "email", "profile"}
    assert query["code_challenge_method"] == "S256"
    assert len(query["code_challenge"]) == 43
    assert query["prompt"] == "select_account"
    assert len(query["state"]) >= 43
    assert len(query["nonce"]) >= 43
    assert query["state"] != query["nonce"]

    morsel = cookies_of(response)["oidc_tx"]["oidc_tx"]
    assert morsel["path"] == "/api/v1/auth/oidc"
    assert morsel["httponly"]
    assert morsel["samesite"].lower() == "lax"
    assert int(morsel["max-age"]) == 600
    assert not morsel["secure"]  # test environment
    tx = oidc.decode_transaction(settings, morsel.value)
    assert (tx.provider, tx.redirect, tx.intent) == ("google", "/projects?tab=1", "sign_in")
    assert tx.state == query["state"]
    assert tx.nonce == query["nonce"]
    assert tx.code_verifier
    assert tx.code_verifier not in location


@pytest.mark.parametrize(
    "unsafe",
    [
        "https://evil.example.com/",
        "//evil.example.com",
        "/\\evil.example.com",
        "javascript:alert(1)",
    ],
)
async def test_start_sanitizes_the_redirect(
    client: ApiClient, provider: FakeProvider, settings: Settings, unsafe: str
) -> None:
    response = await start(client, redirect=unsafe)
    tx = oidc.decode_transaction(settings, cookies_of(response)["oidc_tx"]["oidc_tx"].value)
    assert tx.redirect == "/"


async def test_start_unknown_or_disabled_provider_is_404(
    client: ApiClient, provider: FakeProvider
) -> None:
    response = await client.get("/api/v1/auth/oidc/apple/start")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert (await client.get("/api/v1/auth/oidc/%C3%A9vil/start")).status_code == 404


async def test_start_when_provider_is_down_returns_to_sign_in(
    client: ApiClient, provider: FakeProvider
) -> None:
    provider.down = True
    response = await start(client)
    assert response.status_code == 303
    assert location_of(response) == ("/sign-in", {"error": "oidc_failed", "provider": "google"})
    assert "oidc_tx" not in cookies_of(response)


async def test_link_intent_requires_a_signed_in_user(
    client: ApiClient, provider: FakeProvider
) -> None:
    response = await start(client, intent="link", redirect="/settings/account")
    assert response.status_code == 302
    assert location_of(response) == ("/sign-in", {"redirect": "/settings/account"})
    assert "oidc_tx" not in cookies_of(response)


async def test_link_with_an_expired_access_cookie_returns_with_session_expired(
    app: FastAPI, provider: FakeProvider, db_session: AsyncSession, settings: Settings
) -> None:
    """Review A3: settings page open past the access TTL. No silent bounce: back to the page
    with `session_expired`; after the SPA refreshes, the same click works."""
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as browser:
        browser.cookies.delete("access_token")  # expired: the browser dropped it
        response = await start(browser, intent="link", redirect="/settings/account")
        assert response.status_code == 302
        assert location_of(response) == (
            "/settings/account",
            {"error": "session_expired", "provider": "google"},
        )
        assert "oidc_tx" not in cookies_of(response)
        assert provider.requests == []  # never left for the provider

        assert (await browser.post("/api/v1/auth/refresh")).status_code == 204
        retried = await start(browser, intent="link", redirect="/settings/account")
        assert retried.status_code == 302
        assert retried.headers["location"].startswith(f"{ISSUER}/authorize?")


# --- AC2: new identity -------------------------------------------------------------------


async def test_new_identity_creates_user_identity_and_session(
    client: ApiClient, provider: FakeProvider, db_session: AsyncSession
) -> None:
    csrf_before = client.csrf_cookie()
    response = await sign_in_flow(
        client,
        provider,
        redirect="/dashboard",
        sub="new-sub-1",
        email="Jane@Example.com",
        name="Jane Builder",
    )
    assert response.status_code == 303
    assert location_of(response) == ("/dashboard", {})
    cookies = cookies_of(response)
    assert {"access_token", "refresh_token", "csrf_token"} <= set(cookies)
    assert cookies["oidc_tx"]["oidc_tx"]["max-age"] == "0"  # transaction cookie cleared
    assert client.csrf_cookie() not in (None, csrf_before)  # CSRF rotated

    user = (
        await db_session.execute(select(User).where(User.email == "jane@example.com"))
    ).scalar_one()
    assert user.name == "Jane Builder"
    assert user.email_verified_at is not None
    assert await db_session.get(PasswordCredential, user.id) is None
    [identity] = await _identities(db_session, "new-sub-1")
    assert identity.user_id == user.id
    assert identity.email == "jane@example.com"
    assert identity.email_verified
    assert identity.last_used_at is not None
    session = (
        await db_session.execute(select(AuthSession).where(AuthSession.user_id == user.id))
    ).scalar_one()
    assert session.auth_method == "google"

    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200
    body = me.json()
    assert body["user"]["email"] == "jane@example.com"
    assert body["user"]["has_password"] is False
    assert body["memberships"] == []  # the SPA guard sends them to "Create your company"


async def test_existing_member_lands_on_the_requested_page(
    client: ApiClient, provider: FakeProvider, db_session: AsyncSession, settings: Settings
) -> None:
    first = await sign_in_flow(client, provider, sub="org-sub", email="owner@example.com")
    user = (
        await db_session.execute(select(User).where(User.email == "owner@example.com"))
    ).scalar_one()
    await make_org(
        db_session,
        UserOut(id=user.id, email=user.email, name="", email_verified=True, has_password=False),
    )
    assert first.status_code == 303
    again = await sign_in_flow(
        client, provider, redirect="/", sub="org-sub", email="owner@example.com"
    )
    assert location_of(again) == ("/", {})
    me = (await client.get("/api/v1/auth/me")).json()
    assert len(me["memberships"]) == 1
    assert me["default_organization_id"]


# --- AC3: returning identity -------------------------------------------------------------


async def test_returning_identity_same_user_when_email_changed(
    client: ApiClient, provider: FakeProvider, db_session: AsyncSession
) -> None:
    await sign_in_flow(client, provider, sub="sub-stable", email="old@example.com", name="Old")
    user = (
        await db_session.execute(select(User).where(User.email == "old@example.com"))
    ).scalar_one()

    response = await sign_in_flow(
        client, provider, sub="sub-stable", email="new@example.com", name="New Name"
    )
    assert response.status_code == 303
    assert location_of(response)[1] == {}
    await db_session.refresh(user)
    assert user.email == "old@example.com"  # users.email never changes on a provider sign-in
    assert user.name == "Old"
    assert (
        await db_session.execute(
            select(func.count()).select_from(User).where(User.email == "new@example.com")
        )
    ).scalar_one() == 0
    [identity] = await _identities(db_session, "sub-stable")
    await db_session.refresh(identity)
    assert identity.user_id == user.id
    assert identity.email == "new@example.com"
    me = (await client.get("/api/v1/auth/me")).json()
    assert me["user"]["id"] == str(user.id)


# --- AC4: linking by email ---------------------------------------------------------------


async def test_verified_email_links_existing_account(
    client: ApiClient, provider: FakeProvider, db_session: AsyncSession, settings: Settings
) -> None:
    existing = await make_user(db_session, settings, email="pat@example.com", verified=True)
    response = await sign_in_flow(
        client, provider, sub="pat-sub", email="pat@example.com", email_verified=True
    )
    assert location_of(response) == ("/dashboard", {})
    [identity] = await _identities(db_session, "pat-sub")
    assert identity.user_id == existing.id
    assert await db_session.get(PasswordCredential, existing.id) is not None  # verified: kept
    me = (await client.get("/api/v1/auth/me")).json()
    assert me["user"]["id"] == str(existing.id)


@pytest.mark.parametrize("email_verified", [False, "false", None])
async def test_unverified_email_does_not_link(
    client: ApiClient,
    provider: FakeProvider,
    db_session: AsyncSession,
    settings: Settings,
    email_verified: object,
) -> None:
    await make_user(db_session, settings, email="sam@example.com")
    sessions_before = await _session_count(db_session)
    response = await sign_in_flow(
        client, provider, sub="sam-sub", email="sam@example.com", email_verified=email_verified
    )
    assert response.status_code == 303
    assert location_of(response) == (
        "/sign-in",
        {"error": "oidc_account_exists", "provider": "google"},
    )
    assert await _identities(db_session, "sam-sub") == []
    assert await _session_count(db_session) == sessions_before
    assert "access_token" not in cookies_of(response)


async def test_link_to_unverified_account_removes_password(
    client: ApiClient, provider: FakeProvider, db_session: AsyncSession, settings: Settings
) -> None:
    """Pre-hijack defense: someone registered the address without proving it."""
    squatter = await make_user(db_session, settings, email="owner2@example.com", verified=False)
    await auth_service.create_session(
        db_session,
        settings,
        user_id=squatter.id,
        method=AuthMethod.PASSWORD,
        ip=None,
        user_agent=None,
    )
    await db_session.commit()
    response = await sign_in_flow(
        client, provider, sub="real-owner", email="owner2@example.com", email_verified=True
    )
    assert location_of(response) == ("/dashboard", {})
    assert await db_session.get(PasswordCredential, squatter.id) is None
    user = await db_session.get(User, squatter.id)
    assert user is not None
    await db_session.refresh(user)
    assert user.email_verified_at is not None
    # the squatter's old session is revoked; only the new Google session is live
    live = (
        (
            await db_session.execute(
                select(AuthSession.auth_method).where(
                    AuthSession.user_id == squatter.id, AuthSession.revoked_at.is_(None)
                )
            )
        )
        .scalars()
        .all()
    )
    assert list(live) == ["google"]
    revoked = (
        (
            await db_session.execute(
                select(AuthSession.revoked_reason).where(
                    AuthSession.user_id == squatter.id, AuthSession.revoked_at.is_not(None)
                )
            )
        )
        .scalars()
        .all()
    )
    assert revoked == ["account_reclaimed"]


async def test_token_without_email_cannot_sign_up(
    client: ApiClient, provider: FakeProvider, db_session: AsyncSession
) -> None:
    response = await sign_in_flow(client, provider, sub="no-email", email=None)
    assert location_of(response) == ("/sign-in", {"error": "oidc_failed", "provider": "google"})
    assert await _identities(db_session, "no-email") == []


async def test_invalid_email_claim_is_treated_as_missing(
    client: ApiClient, provider: FakeProvider, db_session: AsyncSession
) -> None:
    response = await sign_in_flow(client, provider, sub="bad-email", email="x" * 400 + "@ex.com")
    assert location_of(response)[1]["error"] == "oidc_failed"


# --- AC9: cancelled / failed --------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "code"),
    [("access_denied", "oidc_cancelled"), ("server_error", "oidc_failed")],
)
async def test_cancelled_redirects_with_message_code(
    client: ApiClient, provider: FakeProvider, db_session: AsyncSession, error: str, code: str
) -> None:
    started = await start(client)
    state = provider.authorize(started.headers["location"])["state"]
    sessions_before = await _session_count(db_session)
    response = await callback(client, {"error": error, "state": state})
    assert response.status_code == 303
    assert location_of(response) == ("/sign-in", {"error": code, "provider": "google"})
    assert cookies_of(response)["oidc_tx"]["oidc_tx"]["max-age"] == "0"
    assert await _session_count(db_session) == sessions_before
    assert provider.token_requests == []  # no code exchange after an error


async def test_callback_never_echoes_codes_or_tokens(
    client: ApiClient, provider: FakeProvider
) -> None:
    started = await start(client)
    params = provider.authorize(started.headers["location"], email="leak@example.com")
    response = await callback(client, params)
    location = response.headers["location"]
    assert params["code"] not in location
    assert params["state"] not in location
    assert response.content == b""


async def test_overlong_callback_params_fail_cleanly(
    client: ApiClient, provider: FakeProvider
) -> None:
    await start(client)
    response = await callback(client, {"code": "c" * 5000, "state": "s"})
    assert response.status_code == 303
    assert location_of(response)[1]["error"] == "oidc_failed"


async def test_callback_for_disabled_provider_redirects_without_reflecting_it(
    client: ApiClient, provider: FakeProvider
) -> None:
    response = await client.get("/api/v1/auth/oidc/evil<script>/callback?code=x&state=y")
    assert response.status_code == 303
    assert location_of(response) == ("/sign-in", {"error": "oidc_failed"})
