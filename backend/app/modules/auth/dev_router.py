"""Local-only "Log in as..." shortcut (S0-009).

Three guards: the app refuses to start with DEV_LOGIN=true outside APP_ENV=local (settings), this
router is mounted only when APP_ENV=local (app.main), and every handler re-checks the flag through
the service (404 when off). Unlike app/dev/router.py it is included in the OpenAPI schema, so the
generated client is the same whether DEV_LOGIN is on or off.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.core.security import client_ip
from app.modules.auth import service
from app.modules.auth.cookies import set_session_cookies
from app.modules.auth.schemas import DevLoginRequest, DevLoginUser, MeResponse

router = APIRouter(prefix="/auth/dev-login", tags=["auth"])

SettingsDep = Annotated[Settings, Depends(get_settings)]
_NOT_ENABLED: dict[int | str, dict[str, object]] = {
    404: {"description": "DEV_LOGIN is off, or the user does not exist"}
}


@router.get("/users", responses=_NOT_ENABLED)
async def list_dev_login_users(db: DbSession, settings: SettingsDep) -> list[DevLoginUser]:
    """Users to sign in as (up to 50, by email). Local development only."""
    return await service.list_dev_login_users(db, settings)


@router.post("", responses=_NOT_ENABLED)
async def dev_login(
    body: DevLoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: SettingsDep,
) -> MeResponse:
    """Sign in as a user with one click (audited as a dev login). Local development only."""
    agent = request.headers.get("user-agent")
    issued = await service.dev_login(
        db,
        settings,
        user_id=body.user_id,
        ip=client_ip(request, settings),
        user_agent=agent[:300] if agent else None,
    )
    set_session_cookies(response, issued, settings)
    return await service.get_me(db, user_id=issued.user_id)
