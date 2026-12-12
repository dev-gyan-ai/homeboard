"""QStash callback endpoint: POST /api/jobs/{name}. Signature first, then name lookup."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_db_session
from app.core.email import EmailSender, get_email_sender
from app.core.errors import AppError, NotFoundError
from app.core.jobs import JobContext, callback_url, verify_qstash_signature
from app.jobs.registry import JOBS

router = APIRouter(prefix="/jobs", include_in_schema=False)


@router.post("/{name}")
async def run_job(
    name: str,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    sender: Annotated[EmailSender, Depends(get_email_sender)],
    upstash_signature: Annotated[str | None, Header()] = None,
) -> dict[str, bool]:
    body = await request.body()
    verify_qstash_signature(settings, body, upstash_signature, callback_url(settings, name))
    spec = JOBS.get(name)
    if spec is None:
        raise NotFoundError("Unknown job.")
    try:
        payload = spec.payload_model.model_validate_json(body)
    except ValidationError:
        raise AppError("Invalid job payload.") from None
    await spec.handler(payload, JobContext(db=db, sender=sender, settings=settings))
    return {"ok": True}
