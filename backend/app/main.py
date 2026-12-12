"""ASGI entry point: `app.main:app` (also imported by api/index.py on Vercel)."""

from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute

from app import __version__
from app.core.config import Settings, get_settings
from app.core.errors import COMMON_ERROR_RESPONSES, register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.core.sentry import init_sentry
from app.dev.router import router as dev_router
from app.modules.system.router import router as system_router


def _operation_id(route: APIRoute) -> str:
    return f"{route.tags[0]}_{route.name}" if route.tags else route.name


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)
    init_sentry(settings)
    docs = settings.app_env in ("local", "test")
    app = FastAPI(
        title="Builders API",
        version=__version__,
        openapi_url="/openapi.json" if docs else None,
        docs_url="/docs" if docs else None,
        redoc_url=None,
        separate_input_output_schemas=False,
        generate_unique_id_function=_operation_id,
    )
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)

    api = APIRouter(prefix="/api", responses=COMMON_ERROR_RESPONSES)
    api.include_router(system_router)  # /api/health (unversioned ops endpoint)
    v1 = APIRouter(prefix="/v1")  # domain module routers are included here
    api.include_router(v1)
    if settings.app_env == "local":
        api.include_router(dev_router)
    app.include_router(api)
    return app


app = create_app()
