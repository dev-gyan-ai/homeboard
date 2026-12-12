"""Global (not tenant-scoped) operational checks."""

import asyncio

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

_log = structlog.get_logger("app.system")


async def check_database(engine: AsyncEngine) -> bool:
    try:
        async with asyncio.timeout(2), engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        _log.warning("database_check_failed", error_type=type(exc).__name__)
        return False
    return True
