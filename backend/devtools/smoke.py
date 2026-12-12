"""Stack smoke check (AC4, AC7): one PASS/FAIL line per service, exit 1 on any failure.

Run against the running stack over the compose network:
    docker compose run --rm --no-deps api python -m devtools.smoke
"""

import os
import smtplib
import sys
import time
import uuid
from collections.abc import Callable
from email.message import EmailMessage
from urllib.parse import quote

import boto3
import httpx
import psycopg

NONCE = uuid.uuid4().hex[:12]


def _env(name: str) -> str:
    return os.environ[name]


def _redis(*command: str) -> object:
    response = httpx.post(
        _env("UPSTASH_REDIS_REST_URL"),
        json=list(command),
        headers={"Authorization": f"Bearer {_env('UPSTASH_REDIS_REST_TOKEN')}"},
        timeout=5,
    )
    response.raise_for_status()
    return response.json().get("result")


def _http_ok(url: str) -> str:
    response = httpx.get(url, timeout=10, follow_redirects=True)
    response.raise_for_status()
    return f"HTTP {response.status_code}"


def check_postgres() -> str:
    return _database(_env("DATABASE_URL"), "builders")


def check_postgres_test() -> str:
    return _database(_env("TEST_DATABASE_URL"), "builders_test")


def _database(url: str, expected: str) -> str:
    with psycopg.connect(url, connect_timeout=5) as conn:
        row = conn.execute("SELECT current_database()").fetchone()
    actual = row[0] if row else None
    if actual != expected:
        raise AssertionError(f"current_database() is {actual!r}, expected {expected!r}")
    return f"current_database() = {actual}"


def check_redis_http() -> str:
    result = _redis("PING")
    if result != "PONG":
        raise AssertionError(f"PING returned {result!r}")
    return "PING -> PONG"


def check_minio() -> str:
    client = boto3.client(
        "s3",
        endpoint_url=_env("S3_ENDPOINT_URL"),
        aws_access_key_id=_env("S3_ACCESS_KEY_ID"),
        aws_secret_access_key=_env("S3_SECRET_ACCESS_KEY"),
        region_name="us-east-1",
    )
    bucket, key = _env("S3_BUCKET"), f"smoke/{NONCE}.txt"
    client.put_object(Bucket=bucket, Key=key, Body=NONCE.encode())
    body = client.get_object(Bucket=bucket, Key=key)["Body"].read().decode()
    client.delete_object(Bucket=bucket, Key=key)
    if body != NONCE:
        raise AssertionError("object body differs from what was put")
    return f"put/get/delete {key}"


def check_minio_console() -> str:
    return _http_ok("http://minio:9001/")


def check_mailpit() -> str:
    subject = f"smoke {NONCE}"
    message = EmailMessage()
    message["From"] = "smoke@builders.local"
    message["To"] = "inbox@builders.local"
    message["Subject"] = subject
    message.set_content("smoke test")
    with smtplib.SMTP(_env("SMTP_HOST"), int(_env("SMTP_PORT")), timeout=10) as smtp:
        smtp.send_message(message)
    query = quote(f'subject:"{subject}"')
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        response = httpx.get(f"{_env('MAILPIT_API_URL')}/api/v1/search?query={query}", timeout=5)
        response.raise_for_status()
        if response.json().get("messages_count", 0) >= 1:
            return f"sent and found {subject!r}"
        time.sleep(0.5)
    raise AssertionError(f"message {subject!r} not found through the Mailpit API")


def check_qstash() -> str:
    target = "http://api:8000/api/jobs/_smoke"
    response = httpx.post(
        f"{_env('QSTASH_URL')}/v2/publish/{target}",
        json={"nonce": NONCE},
        headers={"Authorization": f"Bearer {_env('QSTASH_TOKEN')}"},
        timeout=10,
    )
    response.raise_for_status()
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if _redis("GET", f"smoke:qstash:{NONCE}") == "1":
            return "published, api received the callback"
        time.sleep(0.5)
    raise AssertionError("no callback reached the api within 20 s")


def check_cron() -> str:
    deadline = time.monotonic() + 75
    while time.monotonic() < deadline:
        value = _redis("GET", "smoke:cron:last")
        if isinstance(value, str) and time.time() - int(value) <= 120:
            return f"last tick {int(time.time() - int(value))} s ago"
        time.sleep(3)
    raise AssertionError("no recent cron tick reached the api within 75 s")


def check_api() -> str:
    return _http_ok("http://api:8000/api/health")


def check_web() -> str:
    # Vite rejects unknown Host headers (403), so present the host a browser would use.
    response = httpx.get("http://web:5173/", headers={"Host": "localhost:5173"}, timeout=10)
    response.raise_for_status()
    return f"HTTP {response.status_code}"


def check_mock_oidc() -> str:
    base = os.environ.get("MOCK_OIDC_INTERNAL_URL", "http://mock-oidc:8080")
    # Apple sign-in is deferred (2026-12-11), so only the Google issuer exists for now.
    response = httpx.get(f"{base}/google/.well-known/openid-configuration", timeout=5)
    response.raise_for_status()
    if "issuer" not in response.json():
        raise AssertionError("discovery document has no issuer")
    return "google discovery document"


def check_mock_oidc_issuer() -> str:
    """Discovery through the app's back-channel rewrite must report exactly GOOGLE_OIDC_ISSUER,
    or every ID token would fail the strict `iss` check (S0-008)."""
    import asyncio

    from app.core.config import get_settings
    from app.modules.auth import oidc

    settings = get_settings()
    config = oidc.enabled_providers(settings).get("google")
    if config is None:
        raise AssertionError("GOOGLE_OIDC_ISSUER / GOOGLE_OIDC_CLIENT_ID are not set")

    async def _issuer() -> str:
        async with oidc.OidcClient(config, oidc.default_transport(settings, config)) as client:
            return (await client.metadata()).issuer  # raises issuer_mismatch on any difference

    issuer = asyncio.run(_issuer())
    return f"issuer {issuer} matches GOOGLE_OIDC_ISSUER"


CHECKS: list[tuple[str, Callable[[], str]]] = [
    ("postgres", check_postgres),
    ("postgres-test", check_postgres_test),
    ("redis-http", check_redis_http),
    ("minio", check_minio),
    ("minio-console", check_minio_console),
    ("mailpit", check_mailpit),
    ("mock-oidc", check_mock_oidc),
    ("mock-oidc-issuer", check_mock_oidc_issuer),
    ("api", check_api),
    ("web", check_web),
    ("qstash", check_qstash),
    ("cron", check_cron),
]


def main() -> int:
    failures = 0
    for name, check in CHECKS:
        started = time.monotonic()
        try:
            detail, status = check(), "PASS"
        except Exception as err:  # report any failure as a FAIL line, never crash the run
            detail, status = f"{type(err).__name__}: {err}", "FAIL"
            failures += 1
        elapsed = int((time.monotonic() - started) * 1000)
        print(f"{status} {name} {detail} ({elapsed}ms)", flush=True)
    print(f"{len(CHECKS) - failures}/{len(CHECKS)} checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
