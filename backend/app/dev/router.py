"""Local-only smoke receivers and e2e helpers (mounted only when APP_ENV == "local", hidden from
OpenAPI)."""

import hmac
import time
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.errors import UnauthenticatedError
from app.dev.e2e_fixtures import router as e2e_router

router = APIRouter(tags=["dev"], include_in_schema=False)
router.include_router(e2e_router)  # S2-014 e2e fixture: POST /api/v1/dev/e2e/organization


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
