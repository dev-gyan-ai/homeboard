"""S0-008 AC8: providers come from environment variables only; `/auth/config` lists them."""

import pytest

from app.core.config import Settings, SettingsError, get_settings, load_settings
from app.main import create_app
from app.modules.auth import oidc
from tests.auth.oidc.fake_provider import CLIENT_ID, ISSUER
from tests.helpers.client import ApiClient


def test_providers_from_settings_only(settings: Settings) -> None:
    [google] = oidc.enabled_providers(settings).values()
    assert (google.name, google.issuer, google.client_id) == ("google", ISSUER, CLIENT_ID)
    assert google.use_pkce
    assert "test-google-secret" not in repr(google)
    for missing in ("google_oidc_issuer", "google_oidc_client_id"):
        assert oidc.enabled_providers(settings.model_copy(update={missing: None})) == {}


async def test_config_lists_enabled_providers(client: ApiClient) -> None:
    response = await client.get("/api/v1/auth/config")
    assert response.status_code == 200
    assert response.json() == {"providers": ["google"], "dev_login": False}


async def test_config_is_empty_without_oidc_settings(settings: Settings) -> None:
    bare = settings.model_copy(update={"google_oidc_issuer": None, "google_oidc_client_id": None})
    app = create_app(bare)
    app.dependency_overrides[get_settings] = lambda: bare
    async with ApiClient(app) as anonymous:
        response = await anonymous.get("/api/v1/auth/config")
        assert response.json() == {"providers": [], "dev_login": False}
        start = await anonymous.get("/api/v1/auth/oidc/google/start")
        assert start.status_code == 404


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in (
        "GOOGLE_OIDC_ISSUER",
        "GOOGLE_OIDC_CLIENT_ID",
        "GOOGLE_OIDC_CLIENT_SECRET",
        "MOCK_OIDC_INTERNAL_URL",
        "VERCEL_BRANCH_URL",
        "JOBS_BACKEND",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    monkeypatch.setenv("SECRET_KEY", "abcdefghijklmnopqrstuvwxyz0123456789")
    monkeypatch.setenv("CLIENT_IP_HEADER", "x-real-ip")
    # deployed environments need https:// storage endpoints (S1-011 review A2)
    monkeypatch.setenv("S3_ENDPOINT_URL", "https://acct.r2.cloudflarestorage.com")
    monkeypatch.setenv("S3_PUBLIC_ENDPOINT_URL", "https://acct.r2.cloudflarestorage.com")
    monkeypatch.setenv("APP_BASE_URL", "https://app.example.com")
    return monkeypatch


@pytest.mark.parametrize("app_env", ["local", "test", "preview", "staging", "production"])
def test_no_oidc_variable_is_required(env: pytest.MonkeyPatch, app_env: str) -> None:
    env.setenv("APP_ENV", app_env)
    loaded = load_settings()
    assert oidc.enabled_providers(loaded) == {}


def test_real_google_needs_no_code_change(env: pytest.MonkeyPatch) -> None:
    env.setenv("APP_ENV", "production")
    env.setenv("GOOGLE_OIDC_ISSUER", "https://accounts.google.com")
    env.setenv("GOOGLE_OIDC_CLIENT_ID", "123.apps.googleusercontent.com")
    env.setenv("GOOGLE_OIDC_CLIENT_SECRET", "real-secret")
    loaded = load_settings()
    assert oidc.enabled_providers(loaded)["google"].issuer == "https://accounts.google.com"
    assert oidc.redirect_uri_for(loaded, "google") == (
        "https://app.example.com/api/v1/auth/oidc/google/callback"
    )
    assert "real-secret" not in repr(loaded)


def test_google_enabled_requires_a_client_secret(env: pytest.MonkeyPatch) -> None:
    env.setenv("APP_ENV", "staging")
    env.setenv("GOOGLE_OIDC_ISSUER", "https://accounts.google.com")
    env.setenv("GOOGLE_OIDC_CLIENT_ID", "123.apps.googleusercontent.com")
    with pytest.raises(SettingsError, match="GOOGLE_OIDC_CLIENT_SECRET"):
        load_settings()


def test_issuer_must_be_a_url(env: pytest.MonkeyPatch) -> None:
    env.setenv("APP_ENV", "local")
    env.setenv("GOOGLE_OIDC_ISSUER", "accounts.google.com")
    with pytest.raises(SettingsError, match="GOOGLE_OIDC_ISSUER"):
        load_settings()


@pytest.mark.parametrize("app_env", ["preview", "staging", "production"])
def test_mock_oidc_internal_url_refused_outside_local(
    env: pytest.MonkeyPatch, app_env: str
) -> None:
    env.setenv("APP_ENV", app_env)
    env.setenv("MOCK_OIDC_INTERNAL_URL", "http://mock-oidc:8080")
    with pytest.raises(SettingsError, match="MOCK_OIDC_INTERNAL_URL"):
        load_settings()


@pytest.mark.parametrize("app_env", ["local", "test"])
def test_mock_oidc_internal_url_allowed_locally(env: pytest.MonkeyPatch, app_env: str) -> None:
    env.setenv("APP_ENV", app_env)
    env.setenv("MOCK_OIDC_INTERNAL_URL", "http://mock-oidc:8080")
    assert load_settings().mock_oidc_internal_url == "http://mock-oidc:8080"
