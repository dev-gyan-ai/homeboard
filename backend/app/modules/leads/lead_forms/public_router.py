"""Public lead-form routes (S1-006).

Mounted by `app.main` under `/api/v1/public` WITHOUT the CSRF dependency, so a route declared as
`/lead-forms/{public_key}` is served at `/api/v1/public/lead-forms/{public_key}`. Public routes
take no cookies and no TenantContext, and each one is listed in the tenancy registry's
`GLOBAL_ROUTES` with a reason.

No CSRF: the form runs inside third-party iframes where `SameSite=Lax` cookies (including the CSRF
cookie) are never sent, and these routes read and set no cookies, so there is nothing to forge.
No CORS headers either: the hosted page `/f/{key}` is served from the app's own origin, so its
requests are same-origin even when the page is framed by another site.
"""

from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.routing import APIRoute
from starlette.types import Message

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.core.errors import ErrorResponse
from app.core.ratelimit import RateLimiter, get_rate_limiter
from app.core.security import client_ip
from app.modules.leads.lead_forms import public_service
from app.modules.leads.lead_forms.public_schemas import (
    MAX_BODY_BYTES,
    LeadFormSubmission,
    LeadFormSubmitResult,
    PayloadTooLargeError,
    PublicLeadFormOut,
)

_BODY_METHODS = frozenset({"POST", "PUT", "PATCH"})


class CappedBodyRoute(APIRoute):
    """Rejects a request body over `MAX_BODY_BYTES` (or with no valid `Content-Length`) with 413
    BEFORE FastAPI reads and parses it, and stops reading a stream that runs past the limit."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            if request.method not in _BODY_METHODS:
                return await original(request)
            declared = request.headers.get("content-length", "")
            if not declared.isascii() or not declared.isdigit() or int(declared) > MAX_BODY_BYTES:
                raise PayloadTooLargeError
            chunks: list[bytes] = []
            size = 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_BODY_BYTES:
                    raise PayloadTooLargeError
                chunks.append(chunk)
            body = b"".join(chunks)

            async def replay() -> Message:
                return {"type": "http.request", "body": body, "more_body": False}

            return await original(Request(request.scope, replay))

        return handler


router = APIRouter(tags=["public"], route_class=CappedBodyRoute)

Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
AppSettings = Annotated[Settings, Depends(get_settings)]


@router.get("/lead-forms/{public_key}")
async def get_public_lead_form(
    public_key: str, request: Request, db: DbSession, rl: Limiter, settings: AppSettings
) -> PublicLeadFormOut:
    """The hosted form's public settings: only the company name. Unknown, malformed and disabled
    forms are the same 404 ("This form isn't available.")."""
    return await public_service.get_public_form(
        db, rl, public_key=public_key, ip=client_ip(request, settings)
    )


@router.post(
    "/lead-forms/{public_key}/submissions",
    responses={413: {"model": ErrorResponse, "description": "Request body too large"}},
)
async def submit_public_lead_form(
    public_key: str,
    data: LeadFormSubmission,
    request: Request,
    db: DbSession,
    rl: Limiter,
    settings: AppSettings,
) -> LeadFormSubmitResult:
    """Send the form: creates (or reuses by email) a client contact and a New lead from the
    website form. The same thank-you result for a real, a repeated (same `submission_id`) and a
    honeypot submission; 429 "Please try again later." over the limits; 413 over 16 KB."""
    return await public_service.submit_public_form(
        db, rl, public_key=public_key, data=data, ip=client_ip(request, settings)
    )
