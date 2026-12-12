import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import BaseModel

from app.core.errors import NotFoundError, PermissionDeniedError, UnauthenticatedError
from app.core.money import Money

SECRET = "super-secret-internal-detail"  # noqa: S105


class Payload(BaseModel):
    name: str


@pytest.fixture(autouse=True)
def _error_routes(app: FastAPI) -> None:
    @app.post("/api/_test/validate")
    async def validate(body: Payload) -> dict[str, str]:
        return {"name": body.name}

    @app.get("/api/_test/not-found")
    async def not_found() -> None:
        raise NotFoundError("Widget not found.")

    @app.get("/api/_test/forbidden")
    async def forbidden() -> None:
        raise PermissionDeniedError()

    @app.get("/api/_test/unauthenticated")
    async def unauthenticated() -> None:
        raise UnauthenticatedError()

    @app.get("/api/_test/boom")
    async def boom() -> None:
        raise RuntimeError(SECRET)


def _assert_envelope(
    response_json: dict[str, object], code: str, header_id: str
) -> dict[str, object]:
    error = response_json["error"]
    assert isinstance(error, dict)
    assert error["code"] == code
    assert error["message"]
    assert error["request_id"] == header_id
    return error


async def test_validation_error_envelope(client: AsyncClient) -> None:
    response = await client.post("/api/_test/validate", json={"nam": "leak-me-not"})
    assert response.status_code == 422
    error = _assert_envelope(response.json(), "validation_error", response.headers["x-request-id"])
    details = error["details"]
    assert isinstance(details, list)
    assert details[0]["field"] == "body.name"
    assert details[0]["code"] == "missing"
    assert "leak-me-not" not in response.text


async def test_not_found_unknown_route(client: AsyncClient) -> None:
    response = await client.get("/api/nope")
    assert response.status_code == 404
    _assert_envelope(response.json(), "not_found", response.headers["x-request-id"])


async def test_not_found_app_error(client: AsyncClient) -> None:
    response = await client.get("/api/_test/not-found")
    assert response.status_code == 404
    error = _assert_envelope(response.json(), "not_found", response.headers["x-request-id"])
    assert error["message"] == "Widget not found."


async def test_permission_denied(client: AsyncClient) -> None:
    response = await client.get("/api/_test/forbidden")
    assert response.status_code == 403
    _assert_envelope(response.json(), "permission_denied", response.headers["x-request-id"])


async def test_unauthenticated(client: AsyncClient) -> None:
    response = await client.get("/api/_test/unauthenticated")
    assert response.status_code == 401
    _assert_envelope(response.json(), "unauthenticated", response.headers["x-request-id"])


async def test_method_not_allowed(client: AsyncClient) -> None:
    response = await client.post("/api/health")
    assert response.status_code == 405
    _assert_envelope(response.json(), "method_not_allowed", response.headers["x-request-id"])


async def test_unhandled_exception_500(client: AsyncClient) -> None:
    response = await client.get("/api/_test/boom")
    assert response.status_code == 500
    _assert_envelope(response.json(), "internal_error", response.headers["x-request-id"])
    assert SECRET not in response.text
    assert "Traceback" not in response.text


class MoneyPayload(BaseModel):
    amount: Money


async def test_money_out_of_range_is_422_not_500(app: FastAPI, client: AsyncClient) -> None:
    @app.post("/api/_test/money")
    async def money(body: MoneyPayload) -> MoneyPayload:
        return body

    for bad in ("1e30", "1E+999999", "9" * 29):
        response = await client.post("/api/_test/money", json={"amount": bad})
        assert response.status_code == 422, bad
        error = response.json()["error"]
        assert error["code"] == "validation_error"
        assert error["details"][0]["field"] == "body.amount"
    ok = await client.post("/api/_test/money", json={"amount": "1.005"})
    assert ok.json() == {"amount": "1.01"}


async def test_http_error_keeps_headers(client: AsyncClient) -> None:
    response = await client.post("/api/health")
    assert response.status_code == 405
    assert "GET" in response.headers["allow"]
