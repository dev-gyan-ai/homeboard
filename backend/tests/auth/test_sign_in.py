import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import hash_password
from app.modules.auth import service
from tests.auth.helpers import cookies_of
from tests.factories import DEFAULT_PASSWORD, make_user
from tests.helpers.client import ApiClient, ip


async def test_sign_in_sets_httponly_cookies(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    response = await client.post(
        "/api/v1/auth/sign-in", json={"email": user.email, "password": DEFAULT_PASSWORD}
    )
    assert response.status_code == 200
    assert response.json()["user"]["email"] == user.email

    cookies = cookies_of(response)
    assert set(cookies) == {"access_token", "refresh_token", "csrf_token"}
    expected = {
        "access_token": ("/api", True, settings.access_token_ttl_seconds),
        "refresh_token": ("/api/v1/auth", True, settings.refresh_token_ttl_days * 86400),
        "csrf_token": ("/", False, settings.refresh_token_ttl_days * 86400),
    }
    for name, (path, httponly, max_age) in expected.items():
        morsel = cookies[name][name]
        assert morsel["path"] == path, name
        assert bool(morsel["httponly"]) is httponly, name
        assert morsel["samesite"].lower() == "lax", name
        assert not morsel["secure"], name  # no Secure in the test environment
        assert not morsel["domain"], name  # host-only
        assert int(morsel["max-age"]) == max_age, name

    # AC3: no token is returned in the body
    for name in ("access_token", "refresh_token", "csrf_token"):
        assert cookies[name][name].value not in response.text


async def test_sign_in_rotates_the_csrf_cookie(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    before = client.cookie("csrf_token")
    await client.post(
        "/api/v1/auth/sign-in", json={"email": user.email, "password": DEFAULT_PASSWORD}
    )
    assert client.cookie("csrf_token") not in (None, before)


async def test_sign_in_email_is_case_insensitive(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings, email="mixed@example.com")
    response = await client.post(
        "/api/v1/auth/sign-in", json={"email": " MIXED@Example.com ", "password": DEFAULT_PASSWORD}
    )
    assert response.status_code == 200
    assert response.json()["user"]["id"] == str(user.id)


async def test_wrong_email_and_wrong_password_identical(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    wrong_password = await client.post(
        "/api/v1/auth/sign-in", json={"email": user.email, "password": "wrong-password-1"}
    )
    wrong_email = await client.post(
        "/api/v1/auth/sign-in",
        json={"email": "nobody@example.com", "password": "wrong-password-1"},
    )
    assert wrong_password.status_code == wrong_email.status_code == 401
    a, b = wrong_password.json()["error"], wrong_email.json()["error"]
    assert a["code"] == b["code"] == "invalid_credentials"
    assert a["message"] == b["message"] == "Email or password is incorrect."
    assert a.get("details") == b.get("details")
    assert wrong_password.headers.get_list("set-cookie") == wrong_email.headers.get_list(
        "set-cookie"
    )


async def test_unknown_email_and_passwordless_user_still_run_a_password_check(
    client: ApiClient,
    db_session: AsyncSession,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    real = service.dummy_verify

    async def spy(s: Settings, password: str) -> None:
        calls.append(password)
        await real(s, password)

    monkeypatch.setattr(service, "dummy_verify", spy)
    social = await make_user(db_session, settings, password=None)
    await client.post("/api/v1/auth/sign-in", json={"email": "no@example.com", "password": "pw-1"})
    await client.post("/api/v1/auth/sign-in", json={"email": social.email, "password": "pw-2"})
    assert calls == ["pw-1", "pw-2"]


async def test_sign_in_with_wrong_password_sets_no_cookies(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    response = await client.post(
        "/api/v1/auth/sign-in", json={"email": user.email, "password": "wrong-password-1"}
    )
    assert response.headers.get_list("set-cookie") == []


async def test_sign_in_rehashes_outdated_password_hash(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    from sqlalchemy import update

    from app.modules.auth.models import PasswordCredential

    user = await make_user(db_session, settings)
    weak = settings.model_copy(update={"argon2_time_cost": 1, "argon2_memory_kib": 8})
    await db_session.execute(
        update(PasswordCredential)
        .where(PasswordCredential.user_id == user.id)
        .values(password_hash=await hash_password(weak, DEFAULT_PASSWORD))
    )
    await db_session.commit()
    response = await client.post(
        "/api/v1/auth/sign-in",
        json={"email": user.email, "password": DEFAULT_PASSWORD},
        headers=ip("10.0.0.4"),
    )
    assert response.status_code == 200
    credential = await db_session.get(PasswordCredential, user.id, populate_existing=True)
    assert credential is not None
    assert "m=8192,t=1" in credential.password_hash


async def test_sign_in_validation(client: ApiClient) -> None:
    assert (
        await client.post("/api/v1/auth/sign-in", json={"email": "bad", "password": "x"})
    ).status_code == 422
    assert (
        await client.post("/api/v1/auth/sign-in", json={"email": "a@example.com", "password": ""})
    ).status_code == 422
