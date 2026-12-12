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
        "VERCEL_BRANCH_URL",
        "CLIENT_IP_HEADER",
        "APP_BASE_URL",
        "JOBS_BACKEND",
        "JOBS_CALLBACK_BASE_URL",
        "DEV_LOGIN",
        "SIGNUP_MAX_PER_IP",
        "MAGIC_LINK_TTL_MINUTES",
        # S0-008: the local .env enables the mock provider; MOCK_OIDC_INTERNAL_URL is refused
        # outside local/test, so it must not leak into the preview/staging/production cases.
        "GOOGLE_OIDC_ISSUER",
        "GOOGLE_OIDC_CLIENT_ID",
        "GOOGLE_OIDC_CLIENT_SECRET",
        "MOCK_OIDC_INTERNAL_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    # the other required variables
    monkeypatch.setenv("SECRET_KEY", "abcdefghijklmnopqrstuvwxyz0123456789")
    monkeypatch.setenv("CLIENT_IP_HEADER", "x-real-ip")
    # deployed environments need https:// storage endpoints (S1-011 review A2)
    monkeypatch.setenv("S3_ENDPOINT_URL", "https://acct.r2.cloudflarestorage.com")
    monkeypatch.setenv("S3_PUBLIC_ENDPOINT_URL", "https://acct.r2.cloudflarestorage.com")
    monkeypatch.setenv("APP_BASE_URL", "http://localhost:5173")
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "http://redis")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "token")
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


def test_secret_key_is_required_and_long_enough(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("APP_ENV", "local")
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    clean_env.delenv("SECRET_KEY")
    with pytest.raises(SettingsError, match="SECRET_KEY"):
        load_settings()
    clean_env.setenv("SECRET_KEY", "short-secret-value")
    with pytest.raises(SettingsError, match="SECRET_KEY") as info:
        load_settings()
    assert "short-secret-value" not in str(info.value)


def test_upstash_redis_is_required(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("APP_ENV", "local")
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    clean_env.delenv("UPSTASH_REDIS_REST_URL")
    with pytest.raises(SettingsError, match="UPSTASH_REDIS_REST_URL"):
        load_settings()


def test_app_base_url_required_except_on_preview(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    clean_env.delenv("APP_BASE_URL")
    clean_env.setenv("VERCEL_BRANCH_URL", "my-branch-builders.vercel.app")
    for env in ("local", "staging", "production"):
        clean_env.setenv("APP_ENV", env)
        with pytest.raises(SettingsError, match="APP_BASE_URL"):
            load_settings()


def test_app_base_url_from_vercel_branch_url_on_preview_only(
    clean_env: pytest.MonkeyPatch,
) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    clean_env.delenv("APP_BASE_URL")
    clean_env.setenv("VERCEL_BRANCH_URL", "my-branch-builders.vercel.app")
    clean_env.setenv("APP_ENV", "preview")
    settings = load_settings()
    assert settings.app_base_url == "https://my-branch-builders.vercel.app"
    assert settings.jobs_callback_base_url == settings.app_base_url
    # an explicit value always wins
    clean_env.setenv("APP_BASE_URL", "https://preview.example.test/")
    assert load_settings().app_base_url == "https://preview.example.test"


def test_inline_jobs_only_in_local_or_test(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    clean_env.setenv("JOBS_BACKEND", "inline")
    clean_env.setenv("APP_ENV", "test")
    assert load_settings().jobs_backend == "inline"
    clean_env.setenv("APP_ENV", "production")
    with pytest.raises(SettingsError, match="JOBS_BACKEND"):
        load_settings()


def test_cookie_secure_outside_local_and_test(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    for env, secure in (("local", False), ("test", False), ("staging", True), ("production", True)):
        clean_env.setenv("APP_ENV", env)
        assert load_settings().cookie_secure is secure


def test_public_dev_secret_key_is_rejected_outside_local_and_test(
    clean_env: pytest.MonkeyPatch,
) -> None:
    from app.core.config import PUBLIC_DEV_SECRET_KEY

    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    clean_env.setenv("SECRET_KEY", PUBLIC_DEV_SECRET_KEY)
    for env in ("local", "test"):
        clean_env.setenv("APP_ENV", env)
        assert load_settings().secret_key == PUBLIC_DEV_SECRET_KEY
    for env in ("preview", "staging", "production"):
        clean_env.setenv("APP_ENV", env)
        with pytest.raises(SettingsError, match="SECRET_KEY") as info:
            load_settings()
        assert PUBLIC_DEV_SECRET_KEY not in str(info.value)
    clean_env.setenv("SECRET_KEY", "a" * 40)  # long but not random
    with pytest.raises(SettingsError, match="SECRET_KEY"):
        load_settings()


def test_client_ip_header_required_behind_a_proxy(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    clean_env.delenv("CLIENT_IP_HEADER")
    for env in ("local", "test"):
        clean_env.setenv("APP_ENV", env)
        assert load_settings().client_ip_header is None
    for env in ("preview", "staging", "production"):
        clean_env.setenv("APP_ENV", env)
        clean_env.setenv("VERCEL_BRANCH_URL", "b.vercel.app")
        with pytest.raises(SettingsError, match="CLIENT_IP_HEADER"):
            load_settings()
        clean_env.setenv("CLIENT_IP_HEADER", "x-real-ip")
        assert load_settings().client_ip_header == "x-real-ip"
        clean_env.delenv("CLIENT_IP_HEADER")


# --- S0-009: DEV_LOGIN and magic-link TTL ------------------------------------------------


@pytest.mark.parametrize("env", ["test", "preview", "staging", "production"])
def test_dev_login_refused_outside_local(clean_env: pytest.MonkeyPatch, env: str) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    clean_env.setenv("APP_ENV", env)
    clean_env.setenv("DEV_LOGIN", "true")
    with pytest.raises(SettingsError, match="DEV_LOGIN=true is only allowed when APP_ENV=local"):
        load_settings()
    clean_env.setenv("DEV_LOGIN", "false")
    assert load_settings().dev_login_enabled is False  # the same settings start without it


@pytest.mark.parametrize(
    ("raw", "expected"), [("true", True), ("1", True), ("false", False), ("", False)]
)
def test_dev_login_allowed_locally(clean_env: pytest.MonkeyPatch, raw: str, expected: bool) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    clean_env.setenv("APP_ENV", "local")
    clean_env.setenv("DEV_LOGIN", raw)
    settings = load_settings()
    assert settings.dev_login is expected
    assert settings.dev_login_enabled is expected


def test_dev_login_defaults_off(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    clean_env.setenv("APP_ENV", "local")
    assert load_settings().dev_login is False


def test_dev_login_enabled_needs_local_even_if_validation_is_bypassed(
    test_settings: Settings,
) -> None:
    forced = test_settings.model_copy(update={"dev_login": True})  # app_env stays "test"
    assert forced.dev_login_enabled is False


def test_magic_link_ttl_configurable(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    clean_env.setenv("APP_ENV", "local")
    assert load_settings().magic_link_ttl_minutes == 30
    clean_env.setenv("MAGIC_LINK_TTL_MINUTES", "45")
    assert load_settings().magic_link_ttl_minutes == 45
    for bad in ("0", "-5", "1441", "1e3", "thirty"):
        clean_env.setenv("MAGIC_LINK_TTL_MINUTES", bad)
        with pytest.raises(SettingsError, match="MAGIC_LINK_TTL_MINUTES"):
            load_settings()


# --- chore: SIGNUP_MAX_PER_IP (raised only for the local e2e stack) ----------------------


def test_signup_max_per_ip_defaults_to_10(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    for env in ("local", "test", "preview", "staging", "production"):
        clean_env.setenv("APP_ENV", env)
        assert load_settings().signup_max_per_ip == 10, env


def test_signup_max_per_ip_override_allowed_locally(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    clean_env.setenv("APP_ENV", "local")
    clean_env.setenv("SIGNUP_MAX_PER_IP", "100")
    assert load_settings().signup_max_per_ip == 100


@pytest.mark.parametrize("env", ["test", "preview", "staging", "production"])
@pytest.mark.parametrize("value", ["100", "11", "9", "1"])
def test_signup_max_per_ip_refused_outside_local(
    clean_env: pytest.MonkeyPatch, env: str, value: str
) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    clean_env.setenv("APP_ENV", env)
    clean_env.setenv("SIGNUP_MAX_PER_IP", value)
    with pytest.raises(SettingsError, match="SIGNUP_MAX_PER_IP may differ from 10 only"):
        load_settings()
    clean_env.setenv("SIGNUP_MAX_PER_IP", "10")  # the explicit default is accepted everywhere
    assert load_settings().signup_max_per_ip == 10


@pytest.mark.parametrize("value", ["0", "-5", "abc", "1e3", "\u0661\u0661", ""])
def test_signup_max_per_ip_rejects_invalid_values(
    clean_env: pytest.MonkeyPatch, value: str
) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    clean_env.setenv("APP_ENV", "local")
    clean_env.setenv("SIGNUP_MAX_PER_IP", value)
    with pytest.raises(SettingsError, match="SIGNUP_MAX_PER_IP"):
        load_settings()
