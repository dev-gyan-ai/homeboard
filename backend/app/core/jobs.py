"""Background jobs: publish through QStash (deployed and local dev server) or run inline (tests).

Job payloads never carry tokens or secrets: the handler looks things up and issues its own.
"""

import base64
import hashlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

import httpx
import jwt
import structlog
from fastapi import Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_db_session
from app.core.email import EmailSender, get_email_sender
from app.core.errors import ServiceUnavailableError, UnauthenticatedError

_log = structlog.get_logger("app.jobs")
SIGNATURE_LEEWAY_SECONDS = 5


@dataclass(frozen=True, slots=True)
class JobContext:
    """Everything a job handler may use (the same objects the request would have)."""

    db: AsyncSession
    sender: EmailSender
    settings: Settings


@dataclass(frozen=True, slots=True)
class JobSpec:
    """One registered job: its payload model and handler. Lives in core so module `jobs.py`
    files can declare jobs without importing `app.jobs.registry` (which imports them)."""

    payload_model: type[BaseModel]
    handler: Callable[[BaseModel, JobContext], Awaitable[None]]


class JobQueue:
    """Request-scoped publisher. `inline` mode runs the handler in the caller's DB session."""

    def __init__(self, ctx: JobContext, http: httpx.AsyncClient | None = None) -> None:
        self._ctx = ctx
        self._http = http

    async def enqueue(self, name: str, payload: BaseModel) -> None:
        from app.jobs.registry import JOBS  # local import: registry -> services -> core.jobs

        settings = self._ctx.settings
        if name not in JOBS:
            raise ValueError(f"unknown job {name!r}")
        if settings.jobs_backend == "inline":
            spec = JOBS[name]
            await spec.handler(spec.payload_model.model_validate(payload.model_dump()), self._ctx)
            return
        if not settings.qstash_url or not settings.qstash_token:
            raise ServiceUnavailableError("The job queue is not configured.")
        callback = callback_url(settings, name)
        headers = {
            "Authorization": f"Bearer {settings.qstash_token}",
            "Content-Type": "application/json",
            "Upstash-Retries": "3",
        }
        if settings.jobs_protection_bypass_secret:
            headers["Upstash-Forward-x-vercel-protection-bypass"] = (
                settings.jobs_protection_bypass_secret
            )
        url = f"{settings.qstash_url.rstrip('/')}/v2/publish/{callback}"
        try:
            if self._http is not None:
                response = await self._http.post(
                    url, content=payload.model_dump_json(), headers=headers
                )
            else:
                async with httpx.AsyncClient(timeout=5) as client:
                    response = await client.post(
                        url, content=payload.model_dump_json(), headers=headers
                    )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            _log.error("job_publish_failed", job=name, error=type(exc).__name__)
            raise ServiceUnavailableError("The job could not be queued.") from exc


def get_job_queue(
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    sender: Annotated[EmailSender, Depends(get_email_sender)],
) -> JobQueue:
    return JobQueue(JobContext(db=db, sender=sender, settings=settings))


def callback_url(settings: Settings, name: str) -> str:
    return f"{settings.jobs_callback_base_url}/api/jobs/{name}"


def verify_qstash_signature(
    settings: Settings,
    body: bytes,
    signature: str | None,
    url: str,
    now: datetime | None = None,
) -> None:
    """Check the `Upstash-Signature` JWT against the current, then the next signing key.

    `url` is the callback URL this request must have been published for (the `sub` claim), so a
    signed message cannot be replayed to another job. Staging and production must use separate
    QStash signing keys (S0-011), or a message for one environment would verify on the other.
    """
    if not signature:
        raise UnauthenticatedError("Invalid signature.")
    keys = [k for k in (settings.qstash_current_signing_key, settings.qstash_next_signing_key) if k]
    expected_body = base64.urlsafe_b64encode(hashlib.sha256(body).digest()).decode().rstrip("=")
    current = (now or datetime.now(UTC)).timestamp()
    for key in keys:
        try:
            claims = jwt.decode(
                signature,
                key,
                algorithms=["HS256"],
                issuer="Upstash",
                options={
                    "require": ["iss", "exp", "nbf", "body", "sub"],
                    "verify_exp": False,
                    "verify_nbf": False,
                },
            )
        except jwt.PyJWTError:
            continue
        try:
            not_before, expires = float(claims["nbf"]), float(claims["exp"])
        except (TypeError, ValueError):
            continue
        if current < not_before - SIGNATURE_LEEWAY_SECONDS:
            continue
        if current > expires + SIGNATURE_LEEWAY_SECONDS:
            continue
        if str(claims["body"]).rstrip("=") != expected_body:
            continue
        if claims.get("sub") != url:
            continue
        return
    raise UnauthenticatedError("Invalid signature.")
