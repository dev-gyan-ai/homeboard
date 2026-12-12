"""Social sign-in flow and sign-in methods (S0-008).

The two flow endpoints are browser navigations, not API calls, so they are left out of the
OpenAPI schema; the SPA builds their URL with one helper (`oidcStartHref`):

- `GET /api/v1/auth/oidc/{provider}/start?redirect=/path&intent=sign_in|link` -> 302 provider
- `GET /api/v1/auth/oidc/{provider}/callback` -> 303 back to the app; never JSON

Keep the callback path stable: it is registered with each provider.
"""

import hmac
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import UUID

import httpx
import sentry_sdk
import structlog
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.core.errors import (
    COMMON_ERROR_RESPONSES,
    ErrorResponse,
    NotFoundError,
    UnauthenticatedError,
)
from app.core.ratelimit import RateLimiter, get_rate_limiter
from app.core.security import client_ip, new_token, safe_redirect
from app.core.tenancy import CurrentPrincipal, Principal
from app.modules.auth import identity_service, oidc
from app.modules.auth import service as auth_service
from app.modules.auth.cookies import ACCESS_COOKIE, REFRESH_COOKIE, set_session_cookies
from app.modules.auth.identity_service import OIDC_CANCELLED, OIDC_FAILED
from app.modules.auth.schemas import SetPasswordRequest, SignInMethodsResponse

router = APIRouter(prefix="/auth", tags=["auth"])
_log = structlog.get_logger("app.auth.oidc")

SettingsDep = Annotated[Settings, Depends(get_settings)]
RateLimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]
OidcTransportFactory = Callable[[Settings, oidc.ProviderConfig], httpx.AsyncBaseTransport]

_MAX_PARAM = 4096
# Generous per-IP cap on the public callback (a whole office behind one NAT signing in at once
# stays well under it). Beyond it nothing is audited, so junk hits can't flood `audit_log`.
OIDC_CALLBACK_WINDOW_S = 900
OIDC_CALLBACK_MAX_PER_IP = 60
RATE_LIMITED = "rate_limited"
SESSION_EXPIRED = "session_expired"
_CANCEL_ERRORS = frozenset({"access_denied", "user_cancelled_authorize"})
_BUSINESS_RULE: dict[int | str, dict[str, object]] = {
    422: {
        "model": ErrorResponse,
        "description": "`last_sign_in_method`, `current_password_incorrect` or validation",
    }
}


def get_oidc_transport_factory() -> OidcTransportFactory:
    """Overridden in tests with an `httpx.MockTransport` provider."""
    return oidc.default_transport


TransportFactoryDep = Annotated[OidcTransportFactory, Depends(get_oidc_transport_factory)]


def _user_agent(request: Request) -> str | None:
    agent = request.headers.get("user-agent")
    return agent[:300] if agent else None


def _with_query(path: str, **params: str) -> str:
    parts = urlsplit(path)
    query = parse_qsl(parts.query, keep_blank_values=True) + list(params.items())
    return urlunsplit(("", "", parts.path, urlencode(query), parts.fragment))


def _app_url(settings: Settings, path: str) -> str:
    return f"{settings.app_base_url}{path}"


def _set_tx_cookie(response: Response, value: str, settings: Settings) -> None:
    response.set_cookie(
        oidc.TX_COOKIE,
        value,
        max_age=oidc.TX_TTL_S,
        path=oidc.TX_COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",  # sent on the provider's top-level GET redirect back to us
    )


def _clear_tx_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        oidc.TX_COOKIE,
        path=oidc.TX_COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )


def _failure_location(
    settings: Settings, code: str, provider: str | None, tx: oidc.OidcTransaction | None
) -> str:
    extra = {"provider": provider} if provider else {}
    if tx is not None and tx.intent == "link":  # a signed-in user goes back to the settings page
        return _app_url(settings, _with_query(tx.redirect, error=code, **extra))
    return _app_url(settings, _with_query("/sign-in", error=code, **extra))


def _link_transaction_or_none(
    settings: Settings, request: Request, provider: str | None
) -> oidc.OidcTransaction | None:
    """The transaction cookie, only if it is a valid `intent=link` one for this provider.

    Used on the rate-limited path to pick where to send the browser: a local signature and
    expiry check only, with no audit, no Redis and no network call. Its redirect was already
    made safe when the flow started (and is signed), so nothing here trusts the request."""
    raw = request.cookies.get(oidc.TX_COOKIE)
    if provider is None or not raw or len(raw) > _MAX_PARAM:
        return None
    try:
        tx = oidc.decode_transaction(settings, raw)
    except oidc.OidcError:
        return None
    if tx.provider != provider or tx.intent != "link":
        return None
    return tx


async def _optional_principal(
    request: Request, db: DbSession, settings: Settings
) -> Principal | None:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        return None
    try:
        return await auth_service.authenticate_access_token(db, settings, token)
    except UnauthenticatedError:
        return None


# --- Flow --------------------------------------------------------------------------------


@router.get("/oidc/{provider}/start", include_in_schema=False)
async def oidc_start(
    provider: str,
    request: Request,
    db: DbSession,
    settings: SettingsDep,
    transport_factory: TransportFactoryDep,
) -> Response:
    """Begin a provider sign-in (or, with `intent=link`, add the provider to this account)."""
    config = oidc.enabled_providers(settings).get(provider)
    if config is None:
        raise NotFoundError("Sign-in provider not available.")
    intent: oidc.Intent = "link" if request.query_params.get("intent") == "link" else "sign_in"
    redirect = safe_redirect(request.query_params.get("redirect"))

    principal: Principal | None = None
    if intent == "link":
        principal = await _optional_principal(request, db, settings)
        if principal is None:
            if request.cookies.get(REFRESH_COOKIE):
                # Access cookie expired (or revoked) but the browser may still hold a session:
                # go back to the page with a message; the SPA refreshes there and the user can
                # simply try again. (Not /sign-in: a signed-in visitor is bounced straight on,
                # which would drop the message.)
                target = _with_query(redirect, error=SESSION_EXPIRED, provider=provider)
            else:
                target = _with_query("/sign-in", redirect=redirect)
            return RedirectResponse(_app_url(settings, target), status_code=302)

    tx = oidc.OidcTransaction(
        provider=provider,
        state=new_token(),
        nonce=new_token(),
        code_verifier=new_token() if config.use_pkce else None,
        redirect=redirect,
        intent=intent,
        link_user_id=principal.user_id if principal else None,
        link_session_id=principal.session_id if principal else None,
    )
    try:
        async with oidc.OidcClient(config, transport_factory(settings, config)) as client:
            location = await client.authorization_url(
                state=tx.state,
                nonce=tx.nonce,
                code_verifier=tx.code_verifier,
                redirect_uri=oidc.redirect_uri_for(settings, provider),
            )
    except oidc.OidcError as exc:
        _log.warning("oidc_start_failed", provider=provider, reason=exc.reason)
        return RedirectResponse(
            _failure_location(settings, OIDC_FAILED, provider, tx), status_code=303
        )
    response = RedirectResponse(location, status_code=302)
    _set_tx_cookie(response, oidc.encode_transaction(settings, tx, datetime.now(UTC)), settings)
    return response


@router.get("/oidc/{provider}/callback", include_in_schema=False)
async def oidc_callback(
    provider: str,
    request: Request,
    db: DbSession,
    rl: RateLimiterDep,
    settings: SettingsDep,
    transport_factory: TransportFactoryDep,
) -> Response:
    """The provider sends the browser back here. Always clears `oidc_tx`; always 303."""
    ip = client_ip(request, settings)
    user_agent = _user_agent(request)
    config = oidc.enabled_providers(settings).get(provider)
    known = provider if config is not None else None
    tx: oidc.OidcTransaction | None = None

    async def fail(code: str, reason: str) -> Response:
        _log.info("oidc_sign_in_failed", provider=known, reason=reason)
        await identity_service.record_oidc_failure(
            db,
            provider=known or "unknown",
            reason=reason,
            user_id=tx.link_user_id if tx else None,
            ip=ip,
            user_agent=user_agent,
        )
        response = RedirectResponse(_failure_location(settings, code, known, tx), status_code=303)
        _clear_tx_cookie(response, settings)
        return response

    # 0. per-IP cap, before anything is audited (fails open if Redis is down)
    hits = await rl.hit("oidc_callback_ip", ip or "unknown", OIDC_CALLBACK_WINDOW_S)
    if hits > OIDC_CALLBACK_MAX_PER_IP:
        _log.warning("oidc_callback_rate_limited", provider=known)
        limited_tx = _link_transaction_or_none(settings, request, known)
        if limited_tx is not None:  # a signed-in user goes back to the page they linked from
            target = _failure_location(settings, RATE_LIMITED, known, limited_tx)
        else:
            target = _app_url(settings, _with_query("/sign-in", error=RATE_LIMITED))
        response = RedirectResponse(target, status_code=303)
        _clear_tx_cookie(response, settings)
        return response

    if config is None:
        return await fail(OIDC_FAILED, "provider_disabled")

    params = request.query_params
    state = params.get("state", "")
    code = params.get("code", "")
    error = params.get("error", "")
    if max(len(state), len(code), len(error)) > _MAX_PARAM:
        return await fail(OIDC_FAILED, "param_too_long")

    # 1. transaction cookie and state (constant-time)
    raw_tx = request.cookies.get(oidc.TX_COOKIE)
    if not raw_tx:
        return await fail(OIDC_FAILED, "no_transaction")
    try:
        tx = oidc.decode_transaction(settings, raw_tx)
    except oidc.OidcError as exc:
        return await fail(OIDC_FAILED, exc.reason)
    if tx.provider != provider:
        return await fail(OIDC_FAILED, "provider_mismatch")
    if not state or not hmac.compare_digest(state.encode(), tx.state.encode()):
        return await fail(OIDC_FAILED, "state_mismatch")

    # 2. replay guard: each state is accepted once (fails open if Redis is down; the
    # provider's single-use code is the second barrier)
    if not await rl.set_nx("oidc_state", tx.state, oidc.TX_TTL_S):
        return await fail(OIDC_FAILED, "state_replayed")

    # 3. provider-reported error (the user cancelled, or the provider refused)
    if error:
        if error in _CANCEL_ERRORS:
            return await fail(OIDC_CANCELLED, "cancelled")
        return await fail(OIDC_FAILED, "provider_error")
    if not code:
        return await fail(OIDC_FAILED, "no_code")

    # 4. code exchange and ID-token validation
    try:
        async with oidc.OidcClient(config, transport_factory(settings, config)) as client:
            id_token = await client.exchange_code(
                code=code,
                code_verifier=tx.code_verifier,
                redirect_uri=oidc.redirect_uri_for(settings, provider),
            )
            claims = await client.verify(id_token, nonce=tx.nonce, now=datetime.now(UTC))
    except oidc.OidcError as exc:
        return await fail(OIDC_FAILED, exc.reason)
    except Exception as exc:  # a bug, not the user's fault: report it, still no session
        _log.error("oidc_callback_error", provider=provider, error=type(exc).__name__)
        sentry_sdk.capture_exception(exc)  # no frame locals (app.core.sentry)
        return await fail(OIDC_FAILED, "unexpected_error")

    # 5. resolve the user (failures are audited by the service)
    outcome = await identity_service.complete_oidc_sign_in(
        db,
        settings,
        provider=provider,
        claims=claims,
        intent=tx.intent,
        link_user_id=tx.link_user_id,
        link_session_id=tx.link_session_id,
        ip=ip,
        user_agent=user_agent,
    )
    if outcome.error is not None:
        response = RedirectResponse(
            _failure_location(settings, outcome.error, provider, tx), status_code=303
        )
    elif outcome.linked:
        response = RedirectResponse(
            _app_url(settings, _with_query(tx.redirect, linked=provider)), status_code=303
        )
    else:
        response = RedirectResponse(_app_url(settings, tx.redirect), status_code=303)
        if outcome.issued is not None:
            set_session_cookies(response, outcome.issued, settings)  # CSRF token rotated
    _clear_tx_cookie(response, settings)
    return response


# --- Sign-in methods (account settings) --------------------------------------------------


@router.get("/sign-in-methods")
async def list_sign_in_methods(principal: CurrentPrincipal, db: DbSession) -> SignInMethodsResponse:
    """The caller's password flag and linked social identities. To link a provider, navigate
    the browser to `/api/v1/auth/oidc/{provider}/start?intent=link&redirect=/settings/account`;
    it comes back with `?linked=<provider>` or `?error=<code>&provider=<provider>`."""
    return await identity_service.list_sign_in_methods(db, principal)


@router.delete(
    "/identities/{identity_id}",
    status_code=204,
    response_class=Response,
    responses=_BUSINESS_RULE,
)
async def unlink_identity(
    identity_id: UUID,
    principal: CurrentPrincipal,
    request: Request,
    db: DbSession,
    settings: SettingsDep,
) -> None:
    """Remove a linked identity. 404 if it isn't the caller's; 422 `last_sign_in_method`."""
    await identity_service.unlink_identity(
        db,
        principal,
        identity_id=identity_id,
        ip=client_ip(request, settings),
        user_agent=_user_agent(request),
    )


@router.put(
    "/password",
    status_code=204,
    response_class=Response,
    responses={**_BUSINESS_RULE, 429: COMMON_ERROR_RESPONSES[429]},
)
async def set_password(
    body: SetPasswordRequest,
    principal: CurrentPrincipal,
    request: Request,
    db: DbSession,
    rl: RateLimiterDep,
    settings: SettingsDep,
) -> None:
    """Set a password (social-only account) or change it (`current_password` required; 422
    `current_password_incorrect`). A change signs out the caller's other sessions."""
    await identity_service.set_password(
        db,
        rl,
        settings,
        principal,
        current_password=body.current_password,
        new_password=body.new_password,
        ip=client_ip(request, settings),
        user_agent=_user_agent(request),
    )


@router.delete("/password", status_code=204, response_class=Response, responses=_BUSINESS_RULE)
async def remove_password(
    principal: CurrentPrincipal, request: Request, db: DbSession, settings: SettingsDep
) -> None:
    """Remove the password; 422 `last_sign_in_method` when no identity is linked, 404 when
    there is no password. Signs out the caller's other sessions."""
    await identity_service.remove_password(
        db, principal, ip=client_ip(request, settings), user_agent=_user_agent(request)
    )
