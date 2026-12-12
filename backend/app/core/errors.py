"""Error envelope, exception hierarchy and handlers (services raise AppError, not HTTPException)."""

from collections.abc import Mapping
from typing import Any, ClassVar

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException


class ErrorDetail(BaseModel):
    field: str | None = None
    message: str
    code: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] | None = None
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorBody


COMMON_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {"model": ErrorResponse, "description": description}
    for status, description in {
        401: "Authentication required",
        403: "Permission denied",
        404: "Not found",
        422: "Validation failed",
        429: "Rate limited",
        500: "Unexpected error",
    }.items()
}


class AppError(Exception):
    status_code: ClassVar[int] = 400
    code: ClassVar[str] = "bad_request"
    default_message: ClassVar[str] = "The request could not be processed."

    def __init__(
        self,
        message: str | None = None,
        *,
        details: list[ErrorDetail] | None = None,
        headers: Mapping[str, str] | None = None,
    ):
        self.message = message or self.default_message
        self.details = details
        self.headers = headers
        super().__init__(self.message)


class UnauthenticatedError(AppError):
    status_code = 401
    code = "unauthenticated"
    default_message = "Authentication required."


class PermissionDeniedError(AppError):
    status_code = 403
    code = "permission_denied"
    default_message = "You do not have permission to do that."


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"
    default_message = "The requested resource was not found."


class ConflictError(AppError):
    status_code = 409
    code = "conflict"
    default_message = "The request conflicts with the current state."


class BusinessRuleError(AppError):
    status_code = 422
    code = "validation_error"
    default_message = "The request breaks a business rule."


class RateLimitedError(AppError):
    status_code = 429
    code = "rate_limited"
    default_message = "Too many attempts. Try again later."

    def __init__(self, message: str | None = None, *, retry_after: int = 60):
        self.retry_after = max(1, int(retry_after))
        super().__init__(message, headers={"Retry-After": str(self.retry_after)})


class InvalidCredentialsError(UnauthenticatedError):
    code = "invalid_credentials"
    default_message = "Email or password is incorrect."


class TokenInvalidError(AppError):
    status_code = 400
    code = "token_invalid"
    default_message = "This link isn't valid."


class TokenExpiredError(AppError):
    status_code = 400
    code = "token_expired"
    default_message = "This link has expired."


class TokenUsedError(AppError):
    status_code = 400
    code = "token_used"
    default_message = "This link was already used."


class CsrfError(PermissionDeniedError):
    code = "csrf_failed"
    default_message = "The CSRF token is missing or wrong."


class ServiceUnavailableError(AppError):
    status_code = 503
    code = "service_unavailable"
    default_message = "The service is temporarily unavailable."


def request_id_of(scope_state: object) -> str:
    """Request ID stored by RequestContextMiddleware (empty string if absent)."""
    if isinstance(scope_state, dict):
        return str(scope_state.get("request_id", ""))
    return ""


def error_response(
    status_code: int,
    code: str,
    message: str,
    request_id: str,
    details: list[ErrorDetail] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(code=code, message=message, details=details, request_id=request_id)
    )
    return JSONResponse(
        status_code=status_code, content=body.model_dump(mode="json"), headers=headers
    )


_HTTP_CODES = {
    401: ("unauthenticated", "Authentication required."),
    403: ("permission_denied", "You do not have permission to do that."),
    404: ("not_found", "The requested resource was not found."),
    405: ("method_not_allowed", "Method not allowed."),
}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        rid = request_id_of(request.scope.get("state"))
        return error_response(
            exc.status_code, exc.code, exc.message, rid, exc.details, headers=exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        rid = request_id_of(request.scope.get("state"))
        details = [  # input values are never echoed back
            ErrorDetail(
                field=".".join(str(part) for part in err["loc"]) or None,
                message=str(err["msg"]),
                code=str(err["type"]),
            )
            for err in exc.errors()
        ]
        return error_response(422, "validation_error", "Request validation failed.", rid, details)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        rid = request_id_of(request.scope.get("state"))
        code, message = _HTTP_CODES.get(exc.status_code, ("http_error", "Request failed."))
        return error_response(exc.status_code, code, message, rid, headers=exc.headers)
