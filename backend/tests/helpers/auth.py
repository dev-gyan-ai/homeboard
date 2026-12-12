from datetime import UTC, datetime
from uuid import UUID

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.csrf import csrf_cookie_name
from app.core.security import encode_access_token
from app.modules.auth import service
from app.modules.auth.cookies import ACCESS_PATH, REFRESH_PATH
from app.modules.auth.models import AuthMethod
from tests.helpers.client import ApiClient


def settings_of(app: FastAPI) -> Settings:
    override = app.dependency_overrides.get(get_settings)
    return override() if override else get_settings()


async def signed_in_client(
    app: FastAPI,
    db: AsyncSession,
    user_id: UUID,
    *,
    org_id: UUID | None = None,
) -> ApiClient:
    """A browser that is already signed in: session created through the service, the three
    cookies set, and the CSRF header echoed automatically. With `org_id`, every request carries
    `X-Organization-Id` (the active organization). The caller closes it."""
    settings = settings_of(app)
    issued = await service.create_session(
        db, settings, user_id=user_id, method=AuthMethod.PASSWORD, ip=None, user_agent="pytest"
    )
    await db.commit()
    client = await ApiClient(app).__aenter__()
    await client.get("/api/v1/auth/csrf")
    client.put_cookie(csrf_cookie_name(settings), issued.csrf_token, "/")
    client.put_cookie("access_token", issued.access_token, ACCESS_PATH)
    client.put_cookie("refresh_token", issued.refresh_token, REFRESH_PATH)
    if org_id is not None:
        client.headers["X-Organization-Id"] = str(org_id)
    return client


def access_token_for(
    settings: Settings, user_id: UUID, session_id: UUID, now: datetime | None = None
) -> str:
    """Mint an access token, e.g. an expired one: pass `now` in the past."""
    return encode_access_token(settings, user_id, session_id, now or datetime.now(UTC))[0]
