"""Settings: environment variables only, validated at startup."""

from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import (
    AliasChoices,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict


class SettingsError(RuntimeError):
    """Raised when required environment variables are missing or invalid."""


def _rebuild(url: str, scheme: str, query: list[tuple[str, str]]) -> str:
    parts = urlsplit(url)
    return urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


# The value in .env.example is public: it must never be accepted in a deployed environment.
PUBLIC_DEV_SECRET_KEY = "local-dev-secret-not-for-prod-0123456789abcdef"  # noqa: S105


# Sign-ups allowed per client IP per hour outside APP_ENV=local.
SIGNUP_MAX_PER_IP_DEFAULT = 10


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore", populate_by_name=True)

    app_env: Literal["local", "test", "preview", "staging", "production"]
    database_url: str
    database_url_unpooled: str | None = None
    log_level: str = "INFO"
    sentry_dsn: str | None = None
    sentry_traces_sample_rate: float = 0.0
    git_commit_sha: str | None = Field(
        default=None, validation_alias=AliasChoices("GIT_COMMIT_SHA", "VERCEL_GIT_COMMIT_SHA")
    )
    # Redis over the Upstash REST API: rate limits (and the local-only dev router).
    upstash_redis_rest_url: str = Field(
        validation_alias=AliasChoices("UPSTASH_REDIS_REST_URL", "KV_REST_API_URL")
    )
    upstash_redis_rest_token: str = Field(
        validation_alias=AliasChoices("UPSTASH_REDIS_REST_TOKEN", "KV_REST_API_TOKEN"),
    )
    cron_secret: str | None = None

    # --- Auth (S0-006) ---
    secret_key: str = Field(min_length=32)
    vercel_branch_url: str | None = None
    app_base_url: str = Field(default="", validate_default=True)
    access_token_ttl_seconds: int = 900
    refresh_token_ttl_days: int = 30
    argon2_time_cost: int = 3
    argon2_memory_kib: int = 65536
    argon2_parallelism: int = 1
    client_ip_header: str | None = Field(default=None, validate_default=True)
    resend_api_key: str | None = None
    rate_limit_prefix: str = "rl"
    # Sign-ups per client IP per hour. Only APP_ENV=local may change it (the e2e suite signs up a
    # new user per spec from one IP); every other environment must keep the default.
    signup_max_per_ip: int = Field(default=SIGNUP_MAX_PER_IP_DEFAULT, ge=1)
    smtp_host: str | None = None
    smtp_port: int = 1025
    email_from: str = "Builders <no-reply@builders.local>"

    # --- Magic links and the local dev-login shortcut (S0-009) ---
    magic_link_ttl_minutes: int = Field(default=30, ge=1, le=24 * 60)
    dev_login: bool = False

    # --- Background jobs ---
    jobs_backend: Literal["qstash", "inline"] = "qstash"
    jobs_callback_base_url: str = Field(default="", validate_default=True)
    jobs_protection_bypass_secret: str | None = None
    qstash_url: str | None = None
    qstash_token: str | None = None
    qstash_current_signing_key: str | None = None
    qstash_next_signing_key: str | None = None

    # --- Social sign-in (S0-008). A provider is on only when its issuer AND client ID are set;
    # no OIDC variable is required anywhere (previews leave them unset: no buttons). ---
    google_oidc_issuer: str | None = None
    google_oidc_client_id: str | None = None
    google_oidc_client_secret: str | None = Field(default=None, repr=False, validate_default=True)
    # local/test only: how the backend reaches the mock OIDC server (back-channel host rewrite)
    mock_oidc_internal_url: str | None = Field(default=None, validate_default=True)

    # --- Object storage (S1-011): S3 API, MinIO locally and Cloudflare R2 when deployed ---
    # The internal endpoint serves head/get/put/delete; the public one is used ONLY to presign,
    # so the signature matches the host the browser talks to.
    s3_endpoint_url: str
    s3_public_endpoint_url: str
    s3_region: str = "auto"
    s3_bucket: str = Field(min_length=3)
    s3_access_key_id: str = Field(min_length=1, repr=False)
    s3_secret_access_key: str = Field(min_length=1, repr=False)
    file_upload_url_ttl_seconds: int = Field(default=900, ge=60, le=3600)
    file_link_ttl_seconds: int = Field(default=300, ge=30, le=900)

    @field_validator("secret_key")
    @classmethod
    def _no_public_secret_in_deployments(cls, value: str, info: ValidationInfo) -> str:
        if info.data.get("app_env") not in ("local", "test") and (
            value == PUBLIC_DEV_SECRET_KEY or len(set(value)) < 16
        ):
            raise ValueError("must be a real random secret outside local and test")
        return value

    @field_validator("client_ip_header")
    @classmethod
    def _client_ip_header_required_behind_proxy(
        cls, value: str | None, info: ValidationInfo
    ) -> str | None:
        if value is None and info.data.get("app_env") in ("preview", "staging", "production"):
            raise ValueError("is required on preview, staging and production (x-real-ip on Vercel)")
        return value

    @field_validator("app_base_url")
    @classmethod
    def _default_app_base_url(cls, value: str, info: ValidationInfo) -> str:
        if not value:
            branch = info.data.get("vercel_branch_url")
            if info.data.get("app_env") == "preview" and branch:
                return f"https://{branch}"
            raise ValueError("is required")
        return value.rstrip("/")

    @field_validator("jobs_backend")
    @classmethod
    def _inline_jobs_only_locally(cls, value: str, info: ValidationInfo) -> str:
        if value == "inline" and info.data.get("app_env") not in ("local", "test"):
            raise ValueError("inline is only allowed when APP_ENV is local or test")
        return value

    @field_validator("jobs_callback_base_url")
    @classmethod
    def _default_jobs_callback(cls, value: str, info: ValidationInfo) -> str:
        return (value or str(info.data.get("app_base_url", ""))).rstrip("/")

    @field_validator("database_url")
    @classmethod
    def _check_database_url(cls, value: str) -> str:
        if not value.startswith(("postgres://", "postgresql://")):
            raise ValueError("must start with postgres:// or postgresql://")
        return value

    @field_validator(
        "database_url_unpooled",
        "sentry_dsn",
        "git_commit_sha",
        "cron_secret",
        "vercel_branch_url",
        "client_ip_header",
        "resend_api_key",
        "smtp_host",
        "jobs_protection_bypass_secret",
        "qstash_url",
        "qstash_token",
        "qstash_current_signing_key",
        "qstash_next_signing_key",
        "google_oidc_issuer",
        "google_oidc_client_id",
        "google_oidc_client_secret",
        "mock_oidc_internal_url",
        mode="before",
    )
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("s3_endpoint_url", "s3_public_endpoint_url")
    @classmethod
    def _check_s3_endpoint(cls, value: str, info: ValidationInfo) -> str:
        if not value.startswith(("https://", "http://")):
            raise ValueError("must be an http(s) URL")
        # Presigned URLs carry their signature in the query string: outside local and test they
        # must never travel in clear text (S1-011 review A2).
        if not value.startswith("https://") and info.data.get("app_env") not in ("local", "test"):
            raise ValueError("must be an https:// URL outside local and test")
        return value.rstrip("/")

    @field_validator("dev_login", mode="before")
    @classmethod
    def _empty_dev_login_is_false(cls, value: object) -> object:
        return False if value == "" else value

    @model_validator(mode="after")
    def _dev_login_only_locally(self) -> "Settings":
        if self.dev_login and self.app_env != "local":
            raise ValueError("DEV_LOGIN=true is only allowed when APP_ENV=local")
        return self

    @model_validator(mode="after")
    def _signup_limit_only_changed_locally(self) -> "Settings":
        if self.signup_max_per_ip != SIGNUP_MAX_PER_IP_DEFAULT and self.app_env != "local":
            raise ValueError(
                f"SIGNUP_MAX_PER_IP may differ from {SIGNUP_MAX_PER_IP_DEFAULT} "
                "only when APP_ENV=local"
            )
        return self

    @property
    def dev_login_enabled(self) -> bool:
        """The dev-login shortcut is live: the flag is on AND the environment is local."""
        return self.dev_login and self.app_env == "local"

    @field_validator("google_oidc_issuer")
    @classmethod
    def _check_oidc_issuer(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith(("https://", "http://")):
            raise ValueError("must be an http(s) URL (compared exactly with the token's iss)")
        return value

    @field_validator("google_oidc_client_secret")
    @classmethod
    def _google_secret_when_enabled(cls, value: str | None, info: ValidationInfo) -> str | None:
        enabled = info.data.get("google_oidc_issuer") and info.data.get("google_oidc_client_id")
        if enabled and not value:
            raise ValueError("is required when the Google issuer and client ID are set")
        return value

    @field_validator("mock_oidc_internal_url")
    @classmethod
    def _mock_oidc_only_locally(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is not None and info.data.get("app_env") not in ("local", "test"):
            raise ValueError("is only allowed when APP_ENV is local or test")
        return value

    @property
    def cookie_secure(self) -> bool:
        return self.app_env not in ("local", "test")

    @property
    def async_database_url(self) -> str:
        """asyncpg URL; accepts Neon's `sslmode=…&channel_binding=…` query."""
        query: list[tuple[str, str]] = []
        for key, val in parse_qsl(urlsplit(self.database_url).query, keep_blank_values=True):
            if key == "channel_binding":
                continue
            query.append(("ssl", val) if key == "sslmode" else (key, val))
        return _rebuild(self.database_url, "postgresql+asyncpg", query)

    @property
    def sync_database_url(self) -> str:
        """psycopg 3 URL for Alembic; prefers the unpooled connection."""
        url = self.database_url_unpooled or self.database_url
        query = parse_qsl(urlsplit(url).query, keep_blank_values=True)
        return _rebuild(url, "postgresql+psycopg", query)


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as exc:
        problems = ", ".join(
            f"{str(err['loc'][0] if err['loc'] else 'settings').upper()} "
            f"({'missing' if err['type'] == 'missing' else err['msg']})"
            for err in exc.errors()
        )
        raise SettingsError(f"Invalid or missing environment variable(s): {problems}") from None


@lru_cache
def get_settings() -> Settings:
    return load_settings()
