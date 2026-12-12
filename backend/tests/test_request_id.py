import json
import re
from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
async def log_client(
    capsys: pytest.CaptureFixture[str], test_settings: Settings
) -> AsyncIterator[AsyncClient]:
    # Built inside the test so the log handler binds to the captured stdout.
    application: FastAPI = create_app(test_settings)
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as c:
        yield c


async def test_request_id_generated(log_client: AsyncClient) -> None:
    response = await log_client.get("/api/health")
    assert re.fullmatch(r"[0-9a-f]{32}", response.headers["x-request-id"])


async def test_incoming_request_id_echoed(log_client: AsyncClient) -> None:
    response = await log_client.get("/api/health", headers={"X-Request-ID": "abc-123.X_y"})
    assert response.headers["x-request-id"] == "abc-123.X_y"


@pytest.mark.parametrize("bad", ["a" * 129, "bad id", "semi;colon", "tab\tchar"])
async def test_invalid_request_id_replaced(log_client: AsyncClient, bad: str) -> None:
    response = await log_client.get("/api/health", headers={"X-Request-ID": bad})
    assert re.fullmatch(r"[0-9a-f]{32}", response.headers["x-request-id"])


async def test_json_log_line_has_request_id(
    test_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # The app is built inside the test body so the log handler binds to the captured stdout.
    application = create_app(test_settings)
    transport = ASGITransport(app=application)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await client.get("/api/health", headers={"X-Request-ID": "log-me-1"})
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    completed = [entry for entry in lines if entry.get("event") == "request_completed"]
    assert completed
    assert completed[-1]["request_id"] == "log-me-1"
    assert completed[-1]["status"] == 200
    assert completed[-1]["level"] == "info"
