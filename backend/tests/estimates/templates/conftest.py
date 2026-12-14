import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from tests.estimates.header.kit import Crew, build_crew


@pytest.fixture
async def crew(app: FastAPI, db_session: AsyncSession, settings: Settings) -> Crew:
    return await build_crew(app, db_session, settings)


@pytest.fixture
async def other_crew(app: FastAPI, db_session: AsyncSession, settings: Settings) -> Crew:
    return await build_crew(app, db_session, settings)
