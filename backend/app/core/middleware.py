"""Pure ASGI middleware: request ID, structured request log, 500 safety net."""

import re
import time
import uuid

import sentry_sdk
import structlog
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_response

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_log = structlog.get_logger("app.request")


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = ""
        for name, value in scope["headers"]:
            if name == b"x-request-id":
                incoming = value.decode("latin-1")
                break
        request_id = incoming if _REQUEST_ID_RE.fullmatch(incoming) else uuid.uuid4().hex

        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        scope.setdefault("state", {})["request_id"] = request_id

        status = 0
        started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status, started
            if message["type"] == "http.response.start":
                started = True
                status = message["status"]
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        begin = time.perf_counter()
        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            _log.error("unhandled_exception", exc_info=exc)
            sentry_sdk.capture_exception(exc)
            if not started:
                response = error_response(
                    500, "internal_error", "An unexpected error occurred.", request_id
                )
                await response(scope, receive, send_wrapper)
        finally:
            _log.info(
                "request_completed",
                method=scope["method"],
                path=scope["path"],
                status=status,
                duration_ms=round((time.perf_counter() - begin) * 1000, 2),
            )
