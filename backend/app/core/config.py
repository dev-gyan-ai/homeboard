"""Settings: environment variables only, validated at startup."""

from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import AliasChoices, Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class SettingsError(RuntimeError):
    """Raised when required environment variables are missing or invalid."""


def _rebuild(url: str, scheme: str, query: list[tuple[str, str]]) -> str:
    parts = urlsplit(url)
    return urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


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
    # Used by the local-only dev router (smoke receivers).
    upstash_redis_rest_url: str | None = Field(
        default=None, validation_alias=AliasChoices("UPSTASH_REDIS_REST_URL", "KV_REST_API_URL")
    )
    upstash_redis_rest_token: str | None = Field(
        default=None,
        validation_alias=AliasChoices("UPSTASH_REDIS_REST_TOKEN", "KV_REST_API_TOKEN"),
    )
    cron_secret: str | None = None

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
        "upstash_redis_rest_url",
        "upstash_redis_rest_token",
        "cron_secret",
        mode="before",
    )
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        return None if value == "" else value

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
            f"{str(err['loc'][0]).upper()} "
            f"({'missing' if err['type'] == 'missing' else err['msg']})"
            for err in exc.errors()
        )
        raise SettingsError(f"Invalid or missing environment variable(s): {problems}") from None


@lru_cache
def get_settings() -> Settings:
    return load_settings()
