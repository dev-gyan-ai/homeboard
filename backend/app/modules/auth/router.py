from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.core.errors import (
    COMMON_ERROR_RESPONSES,
    UnauthenticatedError,
    error_response,
    request_id_of,
)
from app.core.jobs import JobQueue, get_job_queue
from app.core.ratelimit import RateLimiter, get_rate_limiter
from app.core.security import client_ip
from app.core.tenancy import CurrentPrincipal
from app.modules.auth import service
from app.modules.auth.cookies import (
    ACCESS_COOKIE,
    REFRESH_COOKIE,
    clear_session_cookies,
    ensure_csrf_cookie,
    set_session_cookies,
)
from app.modules.auth.oidc import enabled_providers
from app.modules.auth.schemas import (
    AcceptedResponse,
    AuthConfigResponse,
    ForgotPasswordRequest,
    MagicLinkConsumeRequest,
    MagicLinkRequest,
    MagicLinkSignInResponse,
    MeResponse,
    ResetPasswordRequest,
    SignInRequest,
    SignUpRequest,
    SignUpResponse,
    VerifyEmailRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"])

SettingsDep = Annotated[Settings, Depends(get_settings)]
RateLimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]
JobQueueDep = Annotated[JobQueue, Depends(get_job_queue)]

_TOKEN_ERRORS: dict[int | str, dict[str, object]] = {
    400: {"description": "Token invalid, expired or already used (token_invalid/expired/used)"}
}
_RATE_LIMITED: dict[int | str, dict[str, object]] = {429: COMMON_ERROR_RESPONSES[429]}


def _user_agent(request: Request) -> str | None:
    agent = request.headers.get("user-agent")
    return agent[:300] if agent else None


@router.get("/csrf", status_code=204, response_class=Response)
async def get_csrf(request: Request, response: Response, settings: SettingsDep) -> None:
    """Sets the CSRF cookie if the browser has none: `__Host-csrf_token` in Secure environments,
    `csrf_token` in local and test. Echo its value in the `X-CSRF-Token` header."""
    ensure_csrf_cookie(request, response, settings)


@router.post("/sign-up", responses=_RATE_LIMITED)
async def sign_up(
    body: SignUpRequest,
    request: Request,
    response: Response,
    db: DbSession,
    rl: RateLimiterDep,
    jobs: JobQueueDep,
    settings: SettingsDep,
) -> SignUpResponse:
    result = await service.sign_up(
        db,
        rl,
        jobs,
        settings,
        name=body.name,
        email=body.email,
        password=body.password,
        ip=client_ip(request, settings),
        user_agent=_user_agent(request),
    )
    if result.issued is None:
        return SignUpResponse(status="check_email")
    set_session_cookies(response, result.issued, settings)
    return SignUpResponse(status="signed_in")


@router.post("/sign-in", responses=_RATE_LIMITED)
async def sign_in(
    body: SignInRequest,
    request: Request,
    response: Response,
    db: DbSession,
    rl: RateLimiterDep,
    settings: SettingsDep,
) -> MeResponse:
    issued = await service.sign_in_with_password(
        db,
        rl,
        settings,
        email=body.email,
        password=body.password,
        ip=client_ip(request, settings),
        user_agent=_user_agent(request),
    )
    set_session_cookies(response, issued, settings)
    return await service.get_me(db, user_id=issued.user_id)


@router.post("/refresh", status_code=204, response_class=Response)
async def refresh(request: Request, db: DbSession, settings: SettingsDep) -> Response:
    """Rotate the refresh token. On failure the session cookies are cleared with the 401."""
    token = request.cookies.get(REFRESH_COOKIE)
    try:
        if not token:
            raise UnauthenticatedError
        issued = await service.refresh_session(
            db, settings, refresh_token=token, ip=client_ip(request, settings)
        )
    except UnauthenticatedError as exc:
        failure = error_response(
            401,
            exc.code,
            exc.message,
            request_id_of(request.scope.get("state")),
        )
        clear_session_cookies(failure, settings)
        return failure
    success = Response(status_code=204)
    set_session_cookies(success, issued, settings)
    return success


@router.post("/sign-out", status_code=204, response_class=Response)
async def sign_out(
    request: Request, response: Response, db: DbSession, settings: SettingsDep
) -> None:
    await service.sign_out(
        db,
        settings,
        refresh_token=request.cookies.get(REFRESH_COOKIE),
        access_token=request.cookies.get(ACCESS_COOKIE),
        ip=client_ip(request, settings),
    )
    clear_session_cookies(response, settings)


@router.get("/me")
async def me(principal: CurrentPrincipal, db: DbSession) -> MeResponse:
    return await service.get_me(db, user_id=principal.user_id)


@router.post("/password/forgot", status_code=202, responses=_RATE_LIMITED)
async def forgot_password(
    body: ForgotPasswordRequest,
    request: Request,
    db: DbSession,
    rl: RateLimiterDep,
    jobs: JobQueueDep,
    settings: SettingsDep,
) -> AcceptedResponse:
    await service.request_password_reset(
        db, rl, jobs, email=body.email, ip=client_ip(request, settings)
    )
    return AcceptedResponse()


@router.post("/password/reset", status_code=204, response_class=Response, responses=_TOKEN_ERRORS)
async def reset_password(
    body: ResetPasswordRequest, request: Request, db: DbSession, settings: SettingsDep
) -> None:
    await service.reset_password(
        db,
        settings,
        token=body.token,
        new_password=body.new_password,
        ip=client_ip(request, settings),
        user_agent=_user_agent(request),
    )


@router.post("/email/verify", status_code=204, response_class=Response, responses=_TOKEN_ERRORS)
async def verify_email(body: VerifyEmailRequest, db: DbSession, settings: SettingsDep) -> None:
    await service.verify_email(db, settings, token=body.token)


@router.post("/email/verify/resend", status_code=202, responses=_RATE_LIMITED)
async def resend_verification(
    principal: CurrentPrincipal, db: DbSession, rl: RateLimiterDep, jobs: JobQueueDep
) -> AcceptedResponse:
    await service.request_verification_email(db, rl, jobs, principal)
    return AcceptedResponse()


# --- Magic sign-in links (S0-009) ----------------------------------------------------------


@router.post("/magic-link", status_code=202, responses=_RATE_LIMITED)
async def request_magic_link(
    body: MagicLinkRequest,
    request: Request,
    db: DbSession,
    rl: RateLimiterDep,
    jobs: JobQueueDep,
    settings: SettingsDep,
) -> AcceptedResponse:
    """Email a sign-in link if the address belongs to an account. The response is the same
    either way; more than 5 requests per email (or 20 per IP) in 15 minutes give 429."""
    await service.request_sign_in_link(
        db,
        rl,
        jobs,
        email=body.email,
        redirect=body.redirect,
        ip=client_ip(request, settings),
    )
    return AcceptedResponse()


@router.post("/magic-link/consume", responses={**_TOKEN_ERRORS, **_RATE_LIMITED})
async def consume_magic_link(
    body: MagicLinkConsumeRequest,
    request: Request,
    response: Response,
    db: DbSession,
    rl: RateLimiterDep,
    settings: SettingsDep,
) -> MagicLinkSignInResponse:
    """Spend a sign-in link (only when the user presses Continue) and sign in. More than 30
    attempts per IP in 15 minutes give 429."""
    address = client_ip(request, settings)
    await service.limit_sign_in_link_consume(rl, ip=address)
    issued, redirect = await service.sign_in_with_link(
        db,
        settings,
        token=body.token,
        ip=address,
        user_agent=_user_agent(request),
    )
    set_session_cookies(response, issued, settings)
    return MagicLinkSignInResponse(
        me=await service.get_me(db, user_id=issued.user_id), redirect=redirect
    )


# --- Public sign-in configuration ----------------------------------------------------------


@router.get("/config")
async def get_config(settings: SettingsDep) -> AuthConfigResponse:
    """Public. What the sign-in screen may offer: one button per configured social provider
    (S0-008) and whether the local 'Log in as...' shortcut is on (S0-009)."""
    return AuthConfigResponse(
        providers=[config.name for config in enabled_providers(settings).values()],
        dev_login=settings.dev_login_enabled,
    )
