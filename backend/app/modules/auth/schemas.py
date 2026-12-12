from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, BeforeValidator, EmailStr, Field, StringConstraints
from pydantic_core import PydanticCustomError

from app.modules.orgs.schemas import MembershipSummary

PASSWORD_MIN = 10
PASSWORD_MAX = 128


def _normalize_email(value: object) -> object:
    return value.strip().lower() if isinstance(value, str) else value


Email = Annotated[EmailStr, BeforeValidator(_normalize_email)]


def _check_password(value: str) -> str:
    """Never stripped: leading and trailing spaces are part of the password."""
    if len(value) < PASSWORD_MIN:
        raise PydanticCustomError("password_too_short", "Password must be at least 10 characters.")
    if len(value) > PASSWORD_MAX:
        raise PydanticCustomError("password_too_long", "Password must be at most 128 characters.")
    if not value.strip():
        raise PydanticCustomError("password_blank", "Password can't be only spaces.")
    return value


NewPassword = Annotated[str, AfterValidator(_check_password)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class SignUpRequest(BaseModel):
    name: Name
    email: Email
    password: NewPassword = Field(repr=False)


class SignUpResponse(BaseModel):
    status: Literal["signed_in", "check_email"]


class SignInRequest(BaseModel):
    email: Email
    password: Annotated[str, Field(min_length=1, max_length=1024, repr=False)]


class ForgotPasswordRequest(BaseModel):
    email: Email


class ResetPasswordRequest(BaseModel):
    token: Annotated[str, Field(min_length=1, max_length=200, repr=False)]
    new_password: NewPassword = Field(repr=False)


class VerifyEmailRequest(BaseModel):
    token: Annotated[str, Field(min_length=1, max_length=200, repr=False)]


class AcceptedResponse(BaseModel):
    status: Literal["accepted"] = "accepted"


class UserOut(BaseModel):
    id: UUID
    email: str
    name: str
    email_verified: bool
    has_password: bool


class MeResponse(BaseModel):
    user: UserOut
    memberships: list[MembershipSummary] = Field(
        description="Organizations the user belongs to, ordered by name."
    )
    default_organization_id: UUID | None = Field(
        description=(
            "Organization to open without asking: the last one used, else the only membership,"
            " else null."
        ),
    )


# --- Magic sign-in links and the local dev-login shortcut (S0-009) ------------------------

Redirect = Annotated[str, Field(max_length=2000)]


class MagicLinkRequest(BaseModel):
    email: Email
    redirect: Redirect | None = Field(
        default=None,
        description="Same-site path to open after signing in; anything else becomes '/'.",
    )


class MagicLinkConsumeRequest(BaseModel):
    token: Annotated[str, Field(min_length=1, max_length=200, repr=False)]


class MagicLinkSignInResponse(BaseModel):
    me: MeResponse
    redirect: str = Field(description="Safe same-site path to navigate to.")


class DevLoginUser(BaseModel):
    user_id: UUID
    email: str
    name: str
    organizations: list[str] = Field(description="Names of the user's organizations.")


class DevLoginRequest(BaseModel):
    user_id: UUID


class AuthConfigResponse(BaseModel):
    providers: list[Literal["google", "apple"]] = Field(
        default_factory=list, description="Social sign-in providers configured here (S0-008)."
    )
    dev_login: bool = Field(
        default=False, description="The local 'Log in as...' shortcut is available."
    )
