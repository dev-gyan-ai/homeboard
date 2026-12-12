"""Job name -> (payload model, handler). Names are namespaced by module."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from pydantic import BaseModel

from app.core.jobs import JobContext
from app.jobs import auth


@dataclass(frozen=True, slots=True)
class JobSpec:
    payload_model: type[BaseModel]
    handler: Callable[[BaseModel, JobContext], Awaitable[None]]


JOBS: dict[str, JobSpec] = {
    "auth.send_verification_email": JobSpec(auth.UserPayload, auth.send_verification_email),
    "auth.send_password_reset_email": JobSpec(auth.EmailPayload, auth.send_password_reset_email),
    "auth.send_sign_up_notice": JobSpec(auth.SignUpNoticePayload, auth.send_sign_up_notice),
    "auth.send_sign_in_link": JobSpec(auth.SignInLinkPayload, auth.send_sign_in_link),
}
