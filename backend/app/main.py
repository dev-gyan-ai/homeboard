"""Placeholder FastAPI app for the local stack (S0-003). S0-004 replaces it.

The two smoke receivers exist only when APP_ENV == "local". They write through the
Upstash REST proxy (redis-http), so the smoke check also exercises that service.
"""

import os
import time
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

app = FastAPI(title="Builders Management API")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def _redis(*command: str) -> Any:
    """Run one Redis command through the Upstash REST API."""
    response = httpx.post(
        os.environ["UPSTASH_REDIS_REST_URL"],
        json=list(command),
        headers={"Authorization": f"Bearer {os.environ['UPSTASH_REDIS_REST_TOKEN']}"},
        timeout=5,
    )
    response.raise_for_status()
    return response.json().get("result")


class SmokeJob(BaseModel):
    nonce: str


if os.environ.get("APP_ENV") == "local":

    @app.post("/api/jobs/_smoke", include_in_schema=False)
    def smoke_job(body: SmokeJob) -> dict[str, bool]:
        _redis("SET", f"smoke:qstash:{body.nonce}", "1", "EX", "300")
        return {"ok": True}

    @app.get("/api/cron/_smoke", include_in_schema=False)
    def smoke_cron(authorization: str | None = Header(default=None)) -> dict[str, bool]:
        secret = os.environ.get("CRON_SECRET")
        if not secret or authorization != f"Bearer {secret}":
            raise HTTPException(status_code=401, detail="Unauthorized")
        _redis("SET", "smoke:cron:last", str(int(time.time())), "EX", "300")
        return {"ok": True}
