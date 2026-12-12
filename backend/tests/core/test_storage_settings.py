"""S1-011: object storage settings are required, validated and never printed."""

import pytest

from app.core.config import SettingsError, load_settings


@pytest.mark.parametrize("name", ["S3_ENDPOINT_URL", "S3_PUBLIC_ENDPOINT_URL", "S3_BUCKET"])
def test_missing_storage_variable_is_named(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.delenv(name, raising=False)
    with pytest.raises(SettingsError, match=name):
        load_settings()


def test_endpoint_must_be_http(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("S3_ENDPOINT_URL", "minio:9000")
    with pytest.raises(SettingsError, match="S3_ENDPOINT_URL"):
        load_settings()


def test_storage_credentials_not_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("S3_ACCESS_KEY_ID", "AKIA-visible-key-id")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "very-secret-access-key")
    settings = load_settings()
    assert "very-secret-access-key" not in repr(settings)
    assert "AKIA-visible-key-id" not in repr(settings)
    assert settings.file_upload_url_ttl_seconds == 900
    assert settings.file_link_ttl_seconds == 300


@pytest.mark.parametrize(
    ("name", "value"), [("FILE_LINK_TTL_SECONDS", "86400"), ("FILE_UPLOAD_URL_TTL_SECONDS", "10")]
)
def test_link_lifetimes_are_bounded(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    """Download links last minutes, not hours (AC5)."""
    monkeypatch.setenv(name, value)
    with pytest.raises(SettingsError, match=name):
        load_settings()


@pytest.mark.parametrize("env", ["preview", "staging", "production"])
@pytest.mark.parametrize("name", ["S3_ENDPOINT_URL", "S3_PUBLIC_ENDPOINT_URL"])
def test_plain_http_endpoint_refused_when_deployed(
    monkeypatch: pytest.MonkeyPatch, env: str, name: str
) -> None:
    """Presigned URLs carry their signature: never plain HTTP outside local and test (A2)."""
    monkeypatch.setenv("APP_ENV", env)
    monkeypatch.setenv("S3_ENDPOINT_URL", "https://acct.r2.cloudflarestorage.com")
    monkeypatch.setenv("S3_PUBLIC_ENDPOINT_URL", "https://acct.r2.cloudflarestorage.com")
    monkeypatch.setenv(name, "http://acct.r2.cloudflarestorage.com")
    with pytest.raises(SettingsError) as raised:
        load_settings()
    message = str(raised.value)
    assert f"{name} (Value error, must be an https:// URL outside local and test)" in message
    other = ({"S3_ENDPOINT_URL", "S3_PUBLIC_ENDPOINT_URL"} - {name}).pop()
    assert f"{other} (" not in message  # the https:// one passes


@pytest.mark.parametrize("env", ["preview", "production"])
def test_https_endpoints_accepted_when_deployed(monkeypatch: pytest.MonkeyPatch, env: str) -> None:
    monkeypatch.setenv("APP_ENV", env)
    monkeypatch.setenv("S3_ENDPOINT_URL", "https://acct.r2.cloudflarestorage.com/")
    monkeypatch.setenv("S3_PUBLIC_ENDPOINT_URL", "https://acct.r2.cloudflarestorage.com")
    message = ""
    try:
        load_settings()
    except SettingsError as exc:  # other deployment-only settings may be missing in the test env
        message = str(exc)
    assert "S3_ENDPOINT_URL" not in message
    assert "S3_PUBLIC_ENDPOINT_URL" not in message


def test_plain_http_endpoint_allowed_locally(monkeypatch: pytest.MonkeyPatch) -> None:
    """MinIO in Docker has no TLS."""
    for env in ("local", "test"):
        monkeypatch.setenv("APP_ENV", env)
        monkeypatch.setenv("S3_ENDPOINT_URL", "http://minio:9000")
        monkeypatch.setenv("S3_PUBLIC_ENDPOINT_URL", "http://localhost:9000/")
        settings = load_settings()
        assert settings.s3_endpoint_url == "http://minio:9000"
        assert settings.s3_public_endpoint_url == "http://localhost:9000"
