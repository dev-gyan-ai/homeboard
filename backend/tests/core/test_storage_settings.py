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
