"""Local-only smoke receivers and e2e helpers (mounted only when APP_ENV == "local", hidden from
OpenAPI)."""

import hmac
import time
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.core.errors import UnauthenticatedError
from app.core.permissions import Perm, require_permission
from app.core.tenancy import TenantContext
from app.modules.leads.lead_forms import core as lead_forms_core

router = APIRouter(tags=["dev"], include_in_schema=False)


def _redis(settings: Settings, *command: str) -> Any:
    """Run one Redis command through the Upstash REST API."""
    response = httpx.post(
        settings.upstash_redis_rest_url or "",
        json=list(command),
        headers={"Authorization": f"Bearer {settings.upstash_redis_rest_token}"},
        timeout=5,
    )
    response.raise_for_status()
    return response.json().get("result")


class SmokeJob(BaseModel):
    nonce: str


@router.post("/jobs/_smoke")
def smoke_job(
    body: SmokeJob, settings: Annotated[Settings, Depends(get_settings)]
) -> dict[str, bool]:
    _redis(settings, "SET", f"smoke:qstash:{body.nonce}", "1", "EX", "300")
    return {"ok": True}


@router.get("/cron/_smoke")
def smoke_cron(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, bool]:
    secret = settings.cron_secret
    expected = f"Bearer {secret}" if secret else None
    if (
        expected is None
        or authorization is None
        or not hmac.compare_digest(authorization.encode(), expected.encode())
    ):
        raise UnauthenticatedError("Unauthorized")
    _redis(settings, "SET", "smoke:cron:last", str(int(time.time())), "EX", "300")
    return {"ok": True}


class DevLeadFormKey(BaseModel):
    public_key: str


@router.get("/dev/lead-form")
async def dev_lead_form_key(
    ctx: Annotated[TenantContext, require_permission(Perm.LEADS_MANAGE)], db: DbSession
) -> DevLeadFormKey:
    """Local-only (S1-006 e2e): the active organization's public lead form key, so Playwright can
    open `/f/{key}`. The builder-facing way to get the link is S1-007's settings screen."""
    form = await lead_forms_core.ensure_lead_form(db, ctx)
    return DevLeadFormKey(public_key=form.public_key)
