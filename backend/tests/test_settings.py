import pytest

from app.core.config import Settings, SettingsError, load_settings
from tests._guard import assert_test_database

NEON = "postgresql://u:p@ep-x.neon.tech/db?sslmode=require&channel_binding=require"


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in (
        "DATABASE_URL",
        "DATABASE_URL_UNPOOLED",
        "APP_ENV",
        "SENTRY_DSN",
        "GIT_COMMIT_SHA",
        "VERCEL_GIT_COMMIT_SHA",
    ):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_missing_database_url_names_variable(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("APP_ENV", "local")
    with pytest.raises(SettingsError, match="DATABASE_URL"):
        load_settings()


def test_invalid_app_env_is_named(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql://u:secret@h/db")
    clean_env.setenv("APP_ENV", "banana")
    with pytest.raises(SettingsError, match="APP_ENV") as info:
        load_settings()
    assert "secret" not in str(info.value)


def test_bad_database_url_scheme_rejected(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("APP_ENV", "local")
    clean_env.setenv("DATABASE_URL", "mysql://u:p@h/db")
    with pytest.raises(SettingsError, match="DATABASE_URL"):
        load_settings()


def test_neon_url_normalization(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("APP_ENV", "local")
    clean_env.setenv("DATABASE_URL", NEON)
    settings = load_settings()
    assert settings.async_database_url == "postgresql+asyncpg://u:p@ep-x.neon.tech/db?ssl=require"
    assert settings.sync_database_url == (
        "postgresql+psycopg://u:p@ep-x.neon.tech/db?sslmode=require&channel_binding=require"
    )


def test_unpooled_fallback(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("APP_ENV", "local")
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@pooler/db")
    assert load_settings().sync_database_url == "postgresql+psycopg://u:p@pooler/db"
    clean_env.setenv("DATABASE_URL_UNPOOLED", "postgresql://u:p@direct/db")
    assert load_settings().sync_database_url == "postgresql+psycopg://u:p@direct/db"


def test_empty_sentry_dsn_is_none_and_vercel_sha_alias(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("APP_ENV", "local")
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    clean_env.setenv("SENTRY_DSN", "")
    clean_env.setenv("VERCEL_GIT_COMMIT_SHA", "abc123")
    settings: Settings = load_settings()
    assert settings.sentry_dsn is None
    assert settings.git_commit_sha == "abc123"


def test_conftest_guard_rejects_non_test_db() -> None:
    with pytest.raises(ValueError, match="_test"):
        assert_test_database("postgresql://u:p@h:5432/builders")
    with pytest.raises(ValueError, match="TEST_DATABASE_URL"):
        assert_test_database(None)
    assert assert_test_database("postgresql://u:p@h:5432/builders_test")
