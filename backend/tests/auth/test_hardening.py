# ruff: noqa: S105, S106
"""Review round 1: concurrency-safe limits, Sentry hygiene, and the advisory fixes."""

import asyncio
import hashlib
import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
import sentry_sdk
from fastapi import FastAPI
from sentry_sdk.transport import Transport
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import sentry
from app.core.config import Settings
from app.core.errors import RateLimitedError, ServiceUnavailableError
from app.core.jobs import JobQueue
from app.core.ratelimit import RateLimiter
from app.modules.audit.models import AuditLog
from app.modules.auth import service
from app.modules.auth.models import TokenPurpose, User
from app.modules.auth.schemas import ResetPasswordRequest, SignInRequest, SignUpRequest
from tests.auth.helpers import SIGN_UP_BODY, count_users, token_from
from tests.factories import make_user
from tests.helpers.client import ApiClient, ip
from tests.helpers.memory_email import MemoryEmailSender

# Built at runtime: stack-frame source context in Sentry events would otherwise contain the
# literal and make the "not in event" assertions fail for the wrong reason.
PW = "Sup3r" + "SecretPw!"
NEW_PW = "NewSecret" + "Pw-99"
TOK = "tok-SECRET" + "-123"


def _limiter(settings: Settings) -> RateLimiter:
    return RateLimiter(
        settings.upstash_redis_rest_url,
        settings.upstash_redis_rest_token,
        settings.rate_limit_prefix,
        settings.app_env,
    )


# --- B1: reservation makes the sign-in limit hold under parallel requests ---------------


async def test_parallel_wrong_password_attempts_are_capped(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    checked = 0

    async def no_user(db: object, email: str) -> None:
        return None

    async def slow_dummy_verify(s: Settings, password: str) -> None:
        nonlocal checked
        checked += 1
        await asyncio.sleep(0.15)  # the Argon2 window in which the old code raced

    async def noop(*args: object, **kwargs: object) -> None:
        return None

    monkeypatch.setattr(service, "_get_user_by_email", no_user)
    monkeypatch.setattr(service, "dummy_verify", slow_dummy_verify)
    monkeypatch.setattr(service.audit, "record", noop)
    db: Any = SimpleNamespace(commit=noop)
    rl = _limiter(settings)

    results = await asyncio.gather(
        *(
            service.sign_in_with_password(
                db,
                rl,
                settings,
                email="victim@example.com",
                password="guess",
                ip=f"10.0.0.{n}",
                user_agent=None,
            )
            for n in range(40)
        ),
        return_exceptions=True,
    )
    limited = [r for r in results if isinstance(r, RateLimitedError)]
    assert checked <= 5
    assert len(limited) >= 35
    # blocked attempts gave their slots back: the counter did not run away
    assert await rl.count("login_email", "victim@example.com") == 5


async def test_parallel_attempts_from_one_ip_are_capped_at_thirty(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    checked = 0

    async def no_user(db: object, email: str) -> None:
        return None

    async def slow_dummy_verify(s: Settings, password: str) -> None:
        nonlocal checked
        checked += 1
        await asyncio.sleep(0.1)

    async def noop(*args: object, **kwargs: object) -> None:
        return None

    monkeypatch.setattr(service, "_get_user_by_email", no_user)
    monkeypatch.setattr(service, "dummy_verify", slow_dummy_verify)
    monkeypatch.setattr(service.audit, "record", noop)
    db: Any = SimpleNamespace(commit=noop)
    rl = _limiter(settings)
    await asyncio.gather(
        *(
            service.sign_in_with_password(
                db,
                rl,
                settings,
                email=f"v{n}@example.com",
                password="g",
                ip="10.1.1.1",
                user_agent=None,
            )
            for n in range(45)
        ),
        return_exceptions=True,
    )
    assert checked == 30


async def test_decr_never_goes_negative_and_fails_open(settings: Settings) -> None:
    rl = _limiter(settings)
    await rl.decr("d", "x")  # nothing to undo
    assert await rl.count("d", "x") == 0
    await rl.hit("d", "x", 60)
    await rl.decr("d", "x")
    assert await rl.hit("d", "x", 60) == 1
    await RateLimiter("http://127.0.0.1:1", "t", "rl", "test").decr("d", "x")  # no exception


async def test_successful_sign_in_releases_its_reservation(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    for _ in range(4):
        await client.post(
            "/api/v1/auth/sign-in",
            json={"email": user.email, "password": "wrong-password-1"},
            headers=ip("10.2.2.2"),
        )
    ok = await client.post(
        "/api/v1/auth/sign-in",
        json={"email": user.email, "password": "correct-horse-1"},
        headers=ip("10.2.2.2"),
    )
    assert ok.status_code == 200
    rl = _limiter(settings)
    assert await rl.count("login_email", user.email) == 4
    assert await rl.count("login_ip", "10.2.2.2") == 4


# --- B2: nothing secret reaches Sentry ----------------------------------------------------


class _Capture(Transport):
    def __init__(self) -> None:
        super().__init__()
        self.events: list[dict[str, Any]] = []

    def capture_envelope(self, envelope: Any) -> None:
        for item in envelope.items:
            if item.headers.get("type") == "event":
                self.events.append(item.payload.json)


@pytest.fixture
def captured(settings: Settings) -> Iterator[_Capture]:
    transport = _Capture()
    sentry.init_sentry(
        settings.model_copy(update={"sentry_dsn": "http://key@localhost:9/1"}), transport=transport
    )
    yield transport
    sentry_sdk.get_client().close()
    sentry_sdk.init()  # back to disabled


async def test_sentry_event_from_a_crashing_sign_up_has_no_password(
    client: ApiClient, captured: _Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("database went away")

    monkeypatch.setattr(service, "create_session", boom)
    body = {**SIGN_UP_BODY, "password": PW}
    response = await client.post("/api/v1/auth/sign-up", json=body)
    assert response.status_code == 500
    sentry_sdk.flush()
    assert captured.events, "the exception should have been reported"
    dump = json.dumps(captured.events)
    assert PW not in dump
    assert "vars" not in dump  # no frame locals at all


async def test_sentry_event_from_a_crashing_reset_has_no_token_or_password(
    client: ApiClient, captured: _Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("database went away")

    monkeypatch.setattr(service, "consume_token", boom)
    await client.post(
        "/api/v1/auth/password/reset",
        json={"token": TOK, "new_password": NEW_PW},
    )
    sentry_sdk.flush()
    assert captured.events
    dump = json.dumps(captured.events)
    assert NEW_PW not in dump
    assert TOK not in dump


def test_scrubber_masks_credential_keys_recursively() -> None:
    event = {
        "extra": {
            "new_password": "a",
            "Refresh_Token": "b",
            "headers": [{"Authorization": "c", "cookie": "d", "x-csrf": "e", "ok": "keep"}],
        }
    }
    scrubbed = sentry.scrub_event(event, None)
    assert scrubbed["extra"]["new_password"] == "[Filtered]"
    assert scrubbed["extra"]["Refresh_Token"] == "[Filtered]"
    assert scrubbed["extra"]["headers"][0] == {
        "Authorization": "[Filtered]",
        "cookie": "[Filtered]",
        "x-csrf": "[Filtered]",
        "ok": "keep",
    }


def test_secret_fields_are_not_in_model_reprs() -> None:
    signup = SignUpRequest(name="A", email="a@example.com", password=PW)
    assert PW not in repr(signup)
    assert PW not in str(signup)
    assert "guess-pw" not in repr(SignInRequest(email="a@example.com", password="guess-pw"))
    reset = ResetPasswordRequest(token="tok-123", new_password=NEW_PW)
    assert "tok-123" not in repr(reset)
    assert NEW_PW not in repr(reset)


# --- A6: audit hash is keyed ---------------------------------------------------------------


async def test_audit_email_hash_is_keyed(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    await client.post(
        "/api/v1/auth/sign-in", json={"email": "ghost@example.com", "password": "pw-wrong-1"}
    )
    row = (
        await db_session.execute(select(AuditLog).where(AuditLog.action == "auth.sign_in.failed"))
    ).scalar_one()
    value = row.metadata_["email_hash"]
    assert value != hashlib.sha256(b"ghost@example.com").hexdigest()[:16]
    assert value == service._identifier_hash(settings, "ghost@example.com")
    other = settings.model_copy(update={"secret_key": "another-secret-key-0123456789abcdefgh"})
    assert service._identifier_hash(other, "ghost@example.com") != value


# --- A8: a queue failure after sign-up is not an error -------------------------------------


async def test_sign_up_succeeds_when_the_queue_is_down(
    app: FastAPI, client: ApiClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def down(self: JobQueue, name: str, payload: object) -> None:
        raise ServiceUnavailableError("queue down")

    monkeypatch.setattr(JobQueue, "enqueue", down)
    response = await client.post("/api/v1/auth/sign-up", json=SIGN_UP_BODY)
    assert response.status_code == 200
    assert response.json() == {"status": "signed_in"}
    assert (await client.get("/api/v1/auth/me")).status_code == 200
    assert await count_users(db_session, "ann@example.com") == 1


async def test_duplicate_sign_up_also_survives_a_queue_failure(
    client: ApiClient, db_session: AsyncSession, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    await make_user(db_session, settings, email="owner@example.com")

    async def down(self: JobQueue, name: str, payload: object) -> None:
        raise ServiceUnavailableError("queue down")

    monkeypatch.setattr(JobQueue, "enqueue", down)
    response = await client.post(
        "/api/v1/auth/sign-up", json={**SIGN_UP_BODY, "email": "owner@example.com"}
    )
    assert (response.status_code, response.json()) == (200, {"status": "check_email"})


# --- A9: notice emails are capped per recipient --------------------------------------------


async def test_sign_up_notices_are_capped_per_recipient(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    await make_user(db_session, settings, email="owner@example.com")
    for n in range(6):  # six different IPs, so the per-IP limit never interferes
        response = await client.post(
            "/api/v1/auth/sign-up",
            json={**SIGN_UP_BODY, "email": "owner@example.com"},
            headers=ip(f"10.3.3.{n}"),
        )
        assert response.status_code == 200
        assert response.json() == {"status": "check_email"}  # identical even when capped
    assert len(outbox.to("owner@example.com")) == 3


# --- A10: a reset link is bound to the account's current email -----------------------------


async def test_reset_link_for_a_changed_email_is_invalid(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    from sqlalchemy import update

    user = await make_user(db_session, settings)
    await client.post("/api/v1/auth/password/forgot", json={"email": user.email})
    token = token_from(outbox.outbox[0])
    await db_session.execute(
        update(User).where(User.id == user.id).values(email="moved@example.com")
    )
    await db_session.commit()
    response = await client.post(
        "/api/v1/auth/password/reset", json={"token": token, "new_password": "brand-new-password-9"}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "token_invalid"
    assert TokenPurpose.PASSWORD_RESET  # the purpose enum is unchanged
