import base64
import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import jwt
import pytest
from fastapi import FastAPI

from app.core.config import Settings, get_settings
from app.core.errors import ServiceUnavailableError, UnauthenticatedError
from app.core.jobs import JobContext, JobQueue, verify_qstash_signature
from app.jobs.auth import UserPayload
from tests.factories import make_user
from tests.helpers.client import ApiClient
from tests.helpers.memory_email import MemoryEmailSender

CURRENT = "sig_current_key_for_tests_0000000000"
NEXT = "sig_next_key_for_tests_00000000000000"


BASE = get_settings().jobs_callback_base_url
JOB = "auth.send_verification_email"


def _url(name: str = JOB) -> str:
    return f"{BASE}/api/jobs/{name}"


def _signed(payload: bytes, key: str = CURRENT, name: str = JOB, **overrides: object) -> str:
    now = datetime.now(UTC)
    claims: dict[str, object] = {
        "iss": "Upstash",
        "sub": _url(name),
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()) - 1,
        "exp": int((now + timedelta(minutes=5)).timestamp()),
        "jti": uuid4().hex,
        "body": base64.urlsafe_b64encode(hashlib.sha256(payload).digest()).decode(),
    }
    claims.update(overrides)
    return jwt.encode(claims, key, algorithm="HS256")


@pytest.fixture
def job_settings(settings: Settings) -> Settings:
    return settings.model_copy(
        update={"qstash_current_signing_key": CURRENT, "qstash_next_signing_key": NEXT}
    )


@pytest.fixture
def job_app(app: FastAPI, job_settings: Settings) -> FastAPI:
    from app.core.config import get_settings

    app.dependency_overrides[get_settings] = lambda: job_settings
    return app


def test_signature_accepts_current_and_next_key(job_settings: Settings) -> None:
    body = b'{"a":1}'
    verify_qstash_signature(job_settings, body, _signed(body), _url())
    verify_qstash_signature(job_settings, body, _signed(body, key=NEXT), _url())


@pytest.mark.parametrize(
    "case",
    [
        "wrong_key",
        "tampered_body",
        "expired",
        "not_yet_valid",
        "wrong_issuer",
        "wrong_job",
        "wrong_environment",
        "missing",
        "junk",
    ],
)
def test_signature_rejections(job_settings: Settings, case: str) -> None:
    body = b'{"a":1}'
    now = datetime.now(UTC)
    signature: str | None = {
        "wrong_key": _signed(body, key="sig_attacker_key_0000000000000000"),
        "tampered_body": _signed(b'{"a":2}'),
        "expired": _signed(body, exp=int((now - timedelta(minutes=5)).timestamp())),
        "not_yet_valid": _signed(body, nbf=int((now + timedelta(minutes=5)).timestamp())),
        "wrong_issuer": _signed(body, iss="Mallory"),
        "wrong_job": _signed(body, name="auth.send_password_reset_email"),
        "wrong_environment": _signed(body, sub="https://staging.example.test/api/jobs/" + JOB),
        "missing": None,
        "junk": "not.a.jwt",
    }[case]
    with pytest.raises(UnauthenticatedError):
        verify_qstash_signature(job_settings, body, signature, _url())


def test_signature_body_claim_padding_is_ignored(job_settings: Settings) -> None:
    body = b"{}"
    padded = base64.urlsafe_b64encode(hashlib.sha256(body).digest()).decode()
    assert padded.endswith("=")
    verify_qstash_signature(job_settings, body, _signed(body, body=padded.rstrip("=")), _url())
    verify_qstash_signature(job_settings, body, _signed(body, body=padded), _url())


async def test_endpoint_runs_handler_for_valid_signature(
    job_app: FastAPI,
    client: ApiClient,
    db_session: object,
    settings: Settings,
    outbox: MemoryEmailSender,
) -> None:
    user = await make_user(db_session, settings, verified=False)  # type: ignore[arg-type]
    body = json.dumps({"user_id": str(user.id)}).encode()
    response = await client.post(
        "/api/jobs/auth.send_verification_email",
        content=body,
        headers={"Upstash-Signature": _signed(body), "Content-Type": "application/json"},
    )
    assert response.status_code == 200
    assert [m.to for m in outbox.outbox] == [user.email]
    assert "/verify-email#token=" in outbox.outbox[0].text


async def test_endpoint_needs_no_csrf_but_rejects_bad_signatures(
    job_app: FastAPI, client: ApiClient
) -> None:
    body = b'{"user_id": "' + str(uuid4()).encode() + b'"}'
    for headers in (
        {},
        {"Upstash-Signature": _signed(body, key="sig_attacker_key_0000000000000000")},
        {"Upstash-Signature": _signed(b"other")},
        {
            "Upstash-Signature": _signed(
                body, exp=int((datetime.now(UTC) - timedelta(hours=1)).timestamp())
            )
        },
    ):
        response = await client.post(
            "/api/jobs/auth.send_verification_email", content=body, headers=headers
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthenticated"


async def test_unknown_job_is_404_but_only_after_signature(
    job_app: FastAPI, client: ApiClient
) -> None:
    body = b"{}"
    unsigned = await client.post("/api/jobs/nope", content=body)
    assert unsigned.status_code == 401
    signed = await client.post(
        "/api/jobs/nope",
        content=body,
        headers={"Upstash-Signature": _signed(body, name="nope")},
    )
    assert signed.status_code == 404


async def test_bad_payload_is_400(job_app: FastAPI, client: ApiClient) -> None:
    body = b'{"user_id": "not-a-uuid"}'
    response = await client.post(
        "/api/jobs/auth.send_verification_email",
        content=body,
        headers={"Upstash-Signature": _signed(body)},
    )
    assert response.status_code == 400


async def test_inline_enqueue_runs_the_handler(
    db_session: object, settings: Settings, outbox: MemoryEmailSender
) -> None:
    user = await make_user(db_session, settings, verified=False)  # type: ignore[arg-type]
    queue = JobQueue(JobContext(db=db_session, sender=outbox, settings=settings))  # type: ignore[arg-type]
    await queue.enqueue("auth.send_verification_email", UserPayload(user_id=user.id))
    assert len(outbox.outbox) == 1


def _qstash_settings(settings: Settings, **extra: object) -> Settings:
    return settings.model_copy(
        update={
            "jobs_backend": "qstash",
            "qstash_url": "http://qstash:8080",
            "qstash_token": "qtoken",
            "jobs_callback_base_url": "http://api:8000",
            **extra,
        }
    )


async def _publish(settings: Settings, status: int = 201) -> httpx.Request:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json={"messageId": "m"})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    queue = JobQueue(
        JobContext(db=None, sender=MemoryEmailSender(), settings=settings),  # type: ignore[arg-type]
        http=http,
    )
    try:
        await queue.enqueue("auth.send_verification_email", UserPayload(user_id=uuid4()))
    finally:
        await http.aclose()
    return seen[0]


async def test_publish_request_shape(settings: Settings) -> None:
    request = await _publish(_qstash_settings(settings))
    assert str(request.url) == (
        "http://qstash:8080/v2/publish/http://api:8000/api/jobs/auth.send_verification_email"
    )
    assert request.headers["authorization"] == "Bearer qtoken"
    assert request.headers["upstash-retries"] == "3"
    assert "upstash-forward-x-vercel-protection-bypass" not in request.headers
    assert set(json.loads(request.content)) == {"user_id"}  # ids only, never tokens


async def test_publish_forwards_protection_bypass_only_when_configured(
    settings: Settings,
) -> None:
    request = await _publish(_qstash_settings(settings, jobs_protection_bypass_secret="bypass-1"))  # noqa: S106
    assert request.headers["upstash-forward-x-vercel-protection-bypass"] == "bypass-1"


async def test_publish_failure_is_service_unavailable(settings: Settings) -> None:
    with pytest.raises(ServiceUnavailableError):
        await _publish(_qstash_settings(settings), status=500)
