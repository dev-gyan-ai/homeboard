from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncEngine

from app import __version__
from app.core.config import Settings, get_settings
from app.core.db import get_engine
from app.modules.system import service
from app.modules.system.schemas import HealthResponse

router = APIRouter(tags=["system"])


@router.get("/health", responses={503: {"model": HealthResponse}})
async def get_health(
    response: Response,
    engine: Annotated[AsyncEngine, Depends(get_engine)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> HealthResponse:
    database = await service.check_database(engine)
    if not database:
        response.status_code = 503
    return HealthResponse(
        status="ok" if database else "degraded",
        version=__version__,
        commit=settings.git_commit_sha,
        database=database,
    )
