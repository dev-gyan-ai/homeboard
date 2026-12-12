from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import token_hash
from app.modules.audit.models import AuditLog
from app.modules.auth import service
from app.modules.auth.models import AuthSession, RefreshToken, RevokedReason
from tests.auth.helpers import cookies_of
from tests.factories import make_user
from tests.helpers.auth import access_token_for, signed_in_client


async def _session_row(db: AsyncSession, session_id: object) -> AuthSession:
    return (
        await db.execute(
            select(AuthSession)
            .where(AuthSession.id == session_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


async def test_expired_access_then_refresh_rotates(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    client = await signed_in_client(app, db_session, user.id)
    async with client:
        old_refresh = client.cookie("refresh_token")
        assert old_refresh
        session_id = (
            await db_session.execute(select(AuthSession.id).where(AuthSession.user_id == user.id))
        ).scalar_one()

        past = datetime.now(UTC) - timedelta(hours=2)
        client.put_cookie(
            "access_token", access_token_for(settings, user.id, session_id, past), "/api"
        )
        assert (await client.get("/api/v1/auth/me")).status_code == 401

        refreshed = await client.post("/api/v1/auth/refresh")
        assert refreshed.status_code == 204
        assert refreshed.content == b""
        cookies = cookies_of(refreshed)
        assert set(cookies) == {"access_token", "refresh_token", "csrf_token"}
        assert cookies["refresh_token"]["refresh_token"].value != old_refresh
        assert cookies["refresh_token"]["refresh_token"]["httponly"]
        assert cookies["refresh_token"]["refresh_token"]["path"] == "/api/v1/auth"

        old_row = (
            await db_session.execute(
                select(RefreshToken)
                .where(RefreshToken.token_hash == token_hash(settings, old_refresh))
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        assert old_row.used_at is not None
        live = (
            (
                await db_session.execute(
                    select(RefreshToken).where(
                        RefreshToken.session_id == session_id, RefreshToken.used_at.is_(None)
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(live) == 1  # one live token in the family, in the same session
        assert (await _session_row(db_session, session_id)).last_refreshed_at is not None

        me = await client.get("/api/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["user"]["id"] == str(user.id)


async def test_refresh_is_sliding(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as client:
        await client.post("/api/v1/auth/refresh")
        newest = (
            (await db_session.execute(select(RefreshToken).where(RefreshToken.used_at.is_(None))))
            .scalars()
            .one()
        )
        remaining = newest.expires_at - datetime.now(UTC)
        assert timedelta(days=settings.refresh_token_ttl_days) - timedelta(minutes=1) < remaining


async def test_reuse_revokes_family(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as client:
        old_refresh = client.cookie("refresh_token")
        assert old_refresh
        assert (await client.post("/api/v1/auth/refresh")).status_code == 204
        new_refresh = client.cookie("refresh_token")
        new_access = client.cookie("access_token")
        assert new_refresh
        assert new_refresh != old_refresh
        assert (await client.get("/api/v1/auth/me")).status_code == 200

        # an attacker (or a stale tab) replays the spent token
        client.put_cookie("refresh_token", old_refresh, "/api/v1/auth")
        replay = await client.post("/api/v1/auth/refresh")
        assert replay.status_code == 401
        cleared = cookies_of(replay)
        assert {name for name in cleared} == {"access_token", "refresh_token", "csrf_token"}
        assert all(int(c[n]["max-age"]) == 0 for n, c in cleared.items())

        # the legitimate newer token is dead too, and so is the live access token
        await client.get("/api/v1/auth/csrf")  # the 401 cleared the CSRF cookie too
        client.put_cookie("refresh_token", new_refresh, "/api/v1/auth")
        assert (await client.post("/api/v1/auth/refresh")).status_code == 401
        assert new_access
        client.put_cookie("access_token", new_access, "/api")
        assert (await client.get("/api/v1/auth/me")).status_code == 401

    session = (await db_session.execute(select(AuthSession))).scalars().one()
    assert session.revoked_at is not None
    assert session.revoked_reason == RevokedReason.REUSE_DETECTED
    audit = (
        (
            await db_session.execute(
                select(AuditLog).where(AuditLog.action == "auth.refresh.reuse_detected")
            )
        )
        .scalars()
        .all()
    )
    assert len(audit) == 1
    assert audit[0].actor_user_id == user.id
    assert audit[0].entity_id == session.id


async def test_reuse_only_revokes_that_session(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with (
        await signed_in_client(app, db_session, user.id) as laptop,
        await signed_in_client(app, db_session, user.id) as phone,
    ):
        stale = laptop.cookie("refresh_token")
        assert stale
        await laptop.post("/api/v1/auth/refresh")
        laptop.put_cookie("refresh_token", stale, "/api/v1/auth")
        assert (await laptop.post("/api/v1/auth/refresh")).status_code == 401
        assert (await phone.get("/api/v1/auth/me")).status_code == 200


async def test_revoked_session_refresh_401(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as client:
        await service.revoke_all_sessions(
            db_session, user_id=user.id, reason=RevokedReason.PASSWORD_RESET
        )
        await db_session.commit()
        assert (await client.post("/api/v1/auth/refresh")).status_code == 401
        assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_expired_refresh_token_is_401_and_not_reuse(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as client:
        await db_session.execute(
            update(RefreshToken).values(expires_at=datetime.now(UTC) - timedelta(days=1))
        )
        await db_session.commit()
        assert (await client.post("/api/v1/auth/refresh")).status_code == 401
    session = (await db_session.execute(select(AuthSession))).scalars().one()
    assert session.revoked_at is None  # merely expired, not a theft signal


async def test_refresh_without_or_with_junk_cookie_is_401(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as client:
        client.put_cookie("refresh_token", "junk", "/api/v1/auth")
        response = await client.post("/api/v1/auth/refresh")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthenticated"
    from tests.helpers.client import ApiClient

    async with ApiClient(app) as anonymous:
        await anonymous.get("/api/v1/auth/csrf")
        assert (await anonymous.post("/api/v1/auth/refresh")).status_code == 401


async def test_refresh_token_is_not_accepted_as_access_token(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as client:
        refresh = client.cookie("refresh_token")
        assert refresh
        client.put_cookie("access_token", refresh, "/api")
        assert (await client.get("/api/v1/auth/me")).status_code == 401
