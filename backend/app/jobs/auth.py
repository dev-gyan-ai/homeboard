"""Auth job handlers. Payloads never carry tokens; handlers issue their own."""

from uuid import UUID

from pydantic import BaseModel

from app.core.jobs import JobContext
from app.modules.auth import service


class UserPayload(BaseModel):
    user_id: UUID


class EmailPayload(BaseModel):
    email: str


class SignUpNoticePayload(BaseModel):
    email: str


async def send_verification_email(payload: BaseModel, ctx: JobContext) -> None:
    assert isinstance(payload, UserPayload)  # noqa: S101
    await service.send_verification_email(ctx.db, ctx.sender, ctx.settings, user_id=payload.user_id)


async def send_password_reset_email(payload: BaseModel, ctx: JobContext) -> None:
    assert isinstance(payload, EmailPayload)  # noqa: S101
    await service.send_password_reset_email(ctx.db, ctx.sender, ctx.settings, email=payload.email)


async def send_sign_up_notice(payload: BaseModel, ctx: JobContext) -> None:
    assert isinstance(payload, SignUpNoticePayload)  # noqa: S101
    await service.send_sign_up_notice(ctx.db, ctx.sender, ctx.settings, email=payload.email)


class SignInLinkPayload(BaseModel):
    """Email and a safe redirect path only: the token is issued inside the job."""

    email: str
    redirect: str = "/"


async def send_sign_in_link(payload: BaseModel, ctx: JobContext) -> None:
    assert isinstance(payload, SignInLinkPayload)  # noqa: S101
    await service.send_sign_in_link(
        ctx.db, ctx.sender, ctx.settings, email=payload.email, redirect=payload.redirect
    )
