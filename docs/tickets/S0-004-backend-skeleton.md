# S0-004: Backend skeleton (app factory, health, errors, logging, migrations)

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S0 / Phase 0 Foundation |
| MVP module | Groundwork |
| Size | M |
| Dependencies | S0-003 |
| Branch | `ticket/S0-004-backend-skeleton` |

---

## User story
As a **developer**, I want **a running FastAPI app with settings, database access, migrations, a consistent error format and logging**, so that **feature modules can be added on a stable base**.

## Context
Roadmap Phase 0 "Backend skeleton"; tech-stack §3 (layout, serverless rules) and §8 (API style `/api/v1`, error envelope). `TenantContext` is introduced here as a type and request dependency. Real users and organizations come with S0-005 and S0-006. The same ASGI app must be usable from a Vercel entry point `api/index.py`.

## Acceptance criteria
- [ ] AC1: Given the stack is up, when requesting `GET /api/health`, then the response is 200 with JSON containing status `ok`, the app version and a database-connectivity flag that is `true`. When Postgres is stopped, the endpoint returns 503 with `database: false`.
- [ ] AC2: `GET /openapi.json` and `/docs` are served locally, and every route is under `/api` (v1 resources under `/api/v1`).
- [ ] AC3: Any error (validation failure, not found, unhandled exception, permission denied) returns the same JSON envelope containing a machine-readable `code`, a human `message`, optional field-level `details`, and the `request_id`. An unhandled exception returns 500 with no stack trace or internal details in the body.
- [ ] AC4: Every response carries an `X-Request-ID` header (reusing an incoming one if present). Logs are JSON lines containing the request ID, and (once known) the organization and user IDs.
- [ ] AC5: Settings load only from environment variables with validation. Given a missing required variable, then the app refuses to start with a message naming the variable.
- [ ] AC6: Alembic is configured. `alembic upgrade head` and `alembic downgrade base` both succeed against an empty database. The first migration creates only the extensions needed (for example UUID and trigram support).
- [ ] AC7: A pytest suite runs inside the `api` container against `postgres-test`, each test isolated by a rolled-back transaction. At least tests for health, the error envelope (one for each error type in AC3) and the settings check pass with `make test`.
- [ ] AC8: A `TenantContext` type (organization and user) exists as a request dependency. When an endpoint needing it is called without authentication, then it returns 401 in the standard envelope. A test route proves this.
- [ ] AC9: Sentry is initialized only when a DSN is set. With no DSN, the app starts and logs that error reporting is disabled.
- [ ] AC10: `api/index.py` exposes the same ASGI app (an import test confirms it).
- [ ] AC11: Money handling: a shared money type serializes `Decimal` as a 2-decimal string (for example `"10.50"`), with a unit test that covers rounding half-up at the cent (for example `1.005` becomes `"1.01"`).
- [ ] AC12: `ruff check`, `ruff format --check` and `mypy` pass inside the container.

## Out of scope
- Users, sessions and organizations (S0-006, S0-007).
- Rate limiting, `enqueue()` and `EmailSender` implementations (these arrive with first use, but the interfaces can be added when needed).
- Production Vercel deployment (S0-011).

---

## Technical approach
*(cto-architect)*

**Data / migrations:**
- No tables yet.
- Alembic lives in `backend/migrations/`, with `backend/alembic.ini` (`script_location = migrations`, `file_template = %%(year)d%%(month).2d%%(day).2d_%%(rev)s_%%(slug)s`). Revision IDs are Alembic's random ones; filenames start with the date.
- `migrations/env.py`:
  - runs **synchronously with psycopg 3** against `Settings.sync_database_url` (from `DATABASE_URL_UNPOOLED`, falling back to `DATABASE_URL`);
  - `target_metadata = Base.metadata` after `import app.models_registry` (a module that imports every module's `models.py`, so autogenerate sees them; empty for now);
  - `compare_type=True`.
- First migration `…_extensions`:
  - upgrade: `CREATE EXTENSION IF NOT EXISTS pg_trgm`; downgrade: `DROP EXTENSION IF EXISTS pg_trgm`.
  - No UUID extension: keys are UUIDv7 generated in Python (the helper arrives with the first table, S0-006/7), and `gen_random_uuid()` is built into PG16 anyway.
- `Base` (in `app/core/db.py`) uses a naming convention, so constraint names are deterministic: `ix_%(column_0_label)s`, `uq_%(table_name)s_%(column_0_name)s`, `ck_%(table_name)s_%(constraint_name)s`, `fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s`, `pk_%(table_name)s`.

**Backend (module, services, endpoints, permissions, jobs):**

*Layout*
```
backend/
  pyproject.toml uv.lock alembic.ini Dockerfile
  app/
    __init__.py            # __version__ = "0.1.0"
    main.py                # create_app() + module-level `app = create_app()` (the ASGI entry point)
    models_registry.py     # imports all modules' models (empty now)
    core/
      config.py            # Settings, load_settings(), get_settings(), SettingsError
      db.py                # Base, get_engine(), get_sessionmaker(), get_db_session()
      errors.py            # AppError hierarchy, ErrorResponse schema, register_exception_handlers()
      middleware.py        # RequestContextMiddleware (pure ASGI)
      logging.py           # configure_logging()
      tenancy.py           # TenantContext, get_tenant_context(), CurrentTenant, bind_tenant_to_log()
      money.py             # Money type, quantize_money(), MONEY_SQL
      sentry.py            # init_sentry(settings) -> bool
    modules/
      system/              # router.py, service.py, schemas.py: health
    dev/router.py          # local-only smoke receivers moved from S0-003 (include_in_schema=False)
  devtools/                # from S0-003 (cron runner, smoke, init_storage)
  migrations/ env.py script.py.mako versions/
  tests/  conftest.py  test_*.py
api/index.py
```

*Dependencies (`pyproject.toml`, `requires-python = ">=3.12,<3.13"`)*
- **`[project.dependencies]`** (runtime only; this is what Vercel bundles): `fastapi`, `uvicorn`, `pydantic-settings`, `sqlalchemy[asyncio]`, `asyncpg`, `structlog`, `sentry-sdk[fastapi]`, `httpx`.
- **`[dependency-groups]`**:
  - `migrate = ["alembic", "psycopg[binary]"]`;
  - `dev = [{include-group = "migrate"}, "pytest", "pytest-asyncio", "ruff", "mypy", "watchfiles", "croniter", "types-croniter", "boto3", "boto3-stubs[s3]"]`.
  - boto3 moves to runtime when the files module needs it.
- **Tool config:**
  - `[tool.ruff]`: `target-version = "py312"`, `line-length = 100`, lint `select = ["E","F","W","I","B","UP","S","ASYNC","N","SIM","PT","RUF"]`, per-file ignore `S101` in `tests/**`.
  - `[tool.mypy]`: `strict = true`, `plugins = ["pydantic.mypy"]`.
  - `[tool.pytest.ini_options]`: `asyncio_mode = "auto"`, session-scoped default loop for fixtures and tests (pytest-asyncio's `asyncio_default_fixture_loop_scope` / `asyncio_default_test_loop_scope = "session"`), `testpaths = ["tests"]`.

*Settings (`core/config.py`).* `class Settings(BaseSettings)`, `model_config = SettingsConfigDict(env_file=None, extra="ignore")`: **environment only**; compose injects `.env`.

| Field | Env var | Type / default |
|---|---|---|
| `app_env` | `APP_ENV` | `Literal["local","test","preview","staging","production"]`, **required** |
| `database_url` | `DATABASE_URL` | `str`, **required**, must start with `postgres://` or `postgresql://` |
| `database_url_unpooled` | `DATABASE_URL_UNPOOLED` | `str \| None` |
| `log_level` | `LOG_LEVEL` | `str = "INFO"` |
| `sentry_dsn` | `SENTRY_DSN` | `str \| None` (empty string means None) |
| `sentry_traces_sample_rate` | `SENTRY_TRACES_SAMPLE_RATE` | `float = 0.0` |
| `git_commit_sha` | `GIT_COMMIT_SHA` or `VERCEL_GIT_COMMIT_SHA` (`AliasChoices`) | `str \| None` |

- Derived properties, which accept Neon's plain `postgresql://…?sslmode=require&channel_binding=require` URLs:
  - `async_database_url`: scheme `postgresql+asyncpg`; `sslmode=X` becomes `ssl=X`; drop `channel_binding`.
  - `sync_database_url`: scheme `postgresql+psycopg` on `database_url_unpooled or database_url`, query kept.
- `load_settings() -> Settings` catches pydantic's `ValidationError` and raises `SettingsError("Invalid or missing environment variable(s): DATABASE_URL (missing), APP_ENV (…)")`, using upper-cased field aliases. `get_settings()` is `@lru_cache`'d around it (immutable config, safe across requests).
- `create_app()` lets `SettingsError` propagate, so Uvicorn and Vercel fail to start and log a message naming the variable (AC5).
- Later tickets add their own fields here (for example `SECRET_KEY`, `DEV_LOGIN`).

*DB (`core/db.py`).*
- `get_engine()` (`lru_cache`): `create_async_engine(settings.async_database_url, poolclass=NullPool, connect_args={"statement_cache_size": 0})`.
  - **NullPool everywhere** (local and deployed, for parity): Neon's pooler does the pooling, functions are short-lived, and no connection is ever reused across event loops.
  - `statement_cache_size=0` keeps asyncpg safe behind PgBouncer in transaction mode.
- `get_sessionmaker()` returns `async_sessionmaker(engine, expire_on_commit=False)`.
- `async def get_db_session() -> AsyncIterator[AsyncSession]`: opens a session, yields it, rolls back on exception, closes.
- **Convention:** service functions that write call `await session.commit()` themselves. Don't rely on dependency teardown to commit, since FastAPI's yield-dependency timing has changed across versions.
- `DbSession = Annotated[AsyncSession, Depends(get_db_session)]`.

*App factory (`main.py`).*
```python
def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)
    init_sentry(settings)                                   # logs "error_reporting_disabled" when no DSN
    docs = settings.app_env in ("local", "test")
    app = FastAPI(title="Builders API", version=__version__,
                  openapi_url="/openapi.json" if docs else None, docs_url="/docs" if docs else None, redoc_url=None,
                  separate_input_output_schemas=False,
                  generate_unique_id_function=lambda r: f"{r.tags[0]}_{r.name}" if r.tags else r.name)
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)
    api = APIRouter(prefix="/api", responses=COMMON_ERROR_RESPONSES)   # 401/403/404/422/500 -> ErrorResponse
    api.include_router(system_router)                                 # /api/health (unversioned ops endpoint)
    v1 = APIRouter(prefix="/v1")                                      # domain module routers go here
    api.include_router(v1)
    if settings.app_env == "local":
        api.include_router(dev_router)                                # include_in_schema=False
    app.include_router(api)
    return app

app = create_app()
```
- Route conventions:
  - every route lives under `/api`; domain resources under `/api/v1`; `/api/health`, `/api/cron/*` and `/api/jobs/*` are unversioned;
  - every router sets `tags=["<module>"]`, which gives stable operation IDs like `system_get_health`.
- OpenAPI and docs are served only in `local` and `test`. The client is generated from the local server (S0-005), and `app.openapi()` still works when the route is off. Whether staging should expose docs can be revisited in S0-011.

*Error envelope (`core/errors.py`).* Every error body has this shape:
```json
{"error": {"code": "validation_error", "message": "Request validation failed.",
           "details": [{"field": "body.name", "message": "Field required", "code": "missing"}],
           "request_id": "3f2c…"}}
```
- Pydantic models: `ErrorDetail{field: str | None, message: str, code: str}`, `ErrorBody{code, message, details: list[ErrorDetail] | None, request_id: str}`, `ErrorResponse{error: ErrorBody}`. They must appear as named OpenAPI components (the frontend relies on `ErrorResponse`).
- Exception classes. Services raise these and never HTTPException:

| Class | Status | `code` |
|---|---|---|
| `AppError` (base; `__init__(message: str \| None = None, *, details: list[ErrorDetail] \| None = None)`) | 400 | `bad_request` |
| `UnauthenticatedError` | 401 | `unauthenticated` |
| `PermissionDeniedError` | 403 | `permission_denied` |
| `NotFoundError` | 404 | `not_found` |
| `ConflictError` | 409 | `conflict` |
| `BusinessRuleError` | 422 | `validation_error` |

  Further codes: `rate_limited` (429, later), `internal_error` (500), `service_unavailable` (503).
- Handlers:
  - `AppError` renders its own code and message.
  - `RequestValidationError` becomes 422 `validation_error`, with `details` built from `exc.errors()` (`field` = the `loc` joined with dots; `input` values are **never** echoed back).
  - Starlette `HTTPException` maps the status to a code: 404 `not_found`, 405 `method_not_allowed`, 401, 403; otherwise `http_error`.
- Unhandled exceptions are caught in the middleware (next section), not in an `Exception` handler, so that 500s also carry `X-Request-ID`.

*Request context and logging.* `core/middleware.py`: `RequestContextMiddleware` is a **pure ASGI** middleware (not `BaseHTTPMiddleware`). Per HTTP request it:
1. takes `X-Request-ID` from the request if it matches `^[A-Za-z0-9._-]{1,128}$`, otherwise generates `uuid4().hex`;
2. calls `structlog.contextvars.clear_contextvars()` and then `bind_contextvars(request_id=…)`, and stores the ID on `scope["state"]["request_id"]`;
3. wraps `send` to add the `X-Request-ID` header to every response;
4. on an unhandled exception: logs `unhandled_exception` with `exc_info`, calls `sentry_sdk.capture_exception(exc)` (a no-op when Sentry is off), sends a 500 envelope (`internal_error`, "An unexpected error occurred.") if the response hasn't started yet, and does **not** re-raise;
5. logs `request_completed` with `method`, `path`, `status`, `duration_ms`.

`core/logging.py`, `configure_logging(settings)`:
- structlog processors: `merge_contextvars`, `add_log_level`, `TimeStamper(fmt="iso", utc=True)`, `format_exc_info`, `JSONRenderer()`, writing to stdout;
- stdlib loggers (uvicorn, sqlalchemy) are routed through `structlog.stdlib.ProcessorFormatter`, so **every line is JSON**;
- Uvicorn's access log is off (`--no-access-log`) to avoid duplicates;
- the context keys are `request_id`, `organization_id` and `user_id`.

*Tenancy (`core/tenancy.py`).*
```python
@dataclass(frozen=True, slots=True)
class TenantContext:
    organization_id: UUID
    user_id: UUID          # S0-007 adds role/permissions

async def get_tenant_context(request: Request) -> TenantContext:
    # S0-004: no auth exists yet -> always raise UnauthenticatedError("Authentication required.")
    # S0-006 resolves the session to a user; S0-007 resolves the active organization and membership.
    ...
def bind_tenant_to_log(ctx: TenantContext) -> None: ...   # bind_contextvars(organization_id=…, user_id=…)
CurrentTenant = Annotated[TenantContext, Depends(get_tenant_context)]
```
Rule for all later modules: every service function takes `ctx: TenantContext` as its first parameter. Global endpoints (health, cron, jobs) are the documented exceptions; S0-010 registers them as "explicitly global".

*Money (`core/money.py`).*
- `CENT = Decimal("0.01")`.
- `quantize_money(v: Decimal) -> Decimal` uses `ROUND_HALF_UP` (half away from zero, so `-1.005` becomes `-1.01`).
- `Money = Annotated[Decimal, BeforeValidator(_coerce), AfterValidator(_quantize_and_bound), PlainSerializer(lambda d: f"{d:.2f}", return_type=str), WithJsonSchema({"type": "string", "format": "decimal", "pattern": r"^-?\d{1,12}\.\d{2}$"})]`.
- `_coerce` accepts `Decimal`, `int` and numeric `str`, and **rejects `float`** (including JSON numbers) with "Money must be sent as a string".
- `_quantize_and_bound` rejects absolute values of 10^12 or more (the `NUMERIC(14,2)` limit).
- `MONEY_SQL = Numeric(14, 2, asdecimal=True)`, for `mapped_column(MONEY_SQL)`.

*Health (`modules/system`).*
- `schemas.HealthResponse{status: Literal["ok","degraded"], version: str, commit: str | None, database: bool}`.
- `service.check_database(engine: AsyncEngine) -> bool`: runs `SELECT 1` inside `asyncio.timeout(2)`, returns False on any exception and logs a warning. It's global, so it takes no `TenantContext`.
- Router `GET /api/health`, tag `system`, `responses={503: {"model": HealthResponse}}`: returns 200 with `status: "ok"` when the database is reachable, and 503 with `status: "degraded", database: false` otherwise. The 503 body is a `HealthResponse`, **not** the error envelope. The engine comes in through a `get_engine` dependency, so tests can override it.

*Sentry (`core/sentry.py`).* `init_sentry(settings) -> bool`. With no DSN it logs `error_reporting_disabled` at info level and returns False. Otherwise it calls `sentry_sdk.init(dsn=…, environment=app_env, release=git_commit_sha, send_default_pii=False, traces_sample_rate=…)`.

*Vercel entry (`api/index.py`).* This is the complete file:
```python
"""Vercel Python Function entry point. vercel.json rewrites /api/* here (S0-011)."""
import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parent.parent / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.main import app  # noqa: E402

__all__ = ["app"]
```
- The repo layout is mirrored in the container (`/srv/backend`, `/srv/api`), so the same relative path resolution works in both places.
- S0-011 owns the dependency installation for Vercel and the `includeFiles: backend/app/**` setting.

*Dev router (`app/dev/router.py`).* The S0-003 smoke receivers move here unchanged, still mounted only when `local`. They now read their configuration through `Settings` fields `upstash_redis_rest_url` (alias `UPSTASH_REDIS_REST_URL` or `KV_REST_API_URL`), `upstash_redis_rest_token` (alias `UPSTASH_REDIS_REST_TOKEN` or `KV_REST_API_TOKEN`) and `cron_secret` (`CRON_SECRET`), all optional.

*Compose / Makefile.*
- The `api` command stays as in S0-003.
- The `prod` Dockerfile stage now copies `migrations/` and `alembic.ini`.
- Enable the Makefile targets `migrate`, `migration`, `test`, `lint-api` and the backend half of `fmt`.

**Frontend:** none. S0-005 consumes `GET /api/health` and the `HealthResponse` and `ErrorResponse` schemas.

**Security and tenancy:**
- No stack traces or exception text in any response.
- Validation errors never echo input values.
- `X-Request-ID` is sanitized (log-injection safe).
- Docs and OpenAPI are off outside `local`/`test`; dev routes exist only in `local`.
- `TenantContext` fails closed (401).
- Sentry runs with `send_default_pii=False`.
- Tests refuse to run against a non-test database.

**Tests to write (mapped to ACs):**

*`tests/conftest.py`*
- Before importing `app`, set `APP_ENV=test` and `DATABASE_URL=DATABASE_URL_UNPOOLED=$TEST_DATABASE_URL`. **Guard:** call `pytest.exit` unless the database name ends with `_test`.
- Session fixture, autouse: `DROP SCHEMA public CASCADE; CREATE SCHEMA public`, then Alembic `upgrade head` (via the Alembic command API).
- `db_session` (per test): connection, then `begin()`, then `AsyncSession(bind=conn, join_transaction_mode="create_savepoint")`; roll back at teardown. Service commits become savepoints.
- `app`: `create_app(test_settings)` with `dependency_overrides[get_db_session]`.
- `client`: `httpx.AsyncClient(transport=ASGITransport(app), base_url="http://test")`.
- Test-only routes (for errors and tenancy) are added to the test app instance inside the fixtures. **They are never added to app code.**

| AC | Test |
|---|---|
| AC1 | `test_health.py::test_health_ok` (200, `status=="ok"`, `version`, `database is True`); `::test_health_db_down` (override `get_engine` with an engine at `postgresql+asyncpg://x:x@127.0.0.1:1/x`, expect 503 and `database is False`) |
| AC2 | `test_app.py::test_openapi_served_and_all_routes_under_api` (every `APIRoute.path` starts with `/api`, except the docs routes) |
| AC3 | `test_errors.py`: `::test_validation_error_envelope` (422, `details[0].field == "body.name"`, no input echoed), `::test_not_found_unknown_route`, `::test_not_found_app_error`, `::test_permission_denied`, `::test_unauthenticated`, `::test_unhandled_exception_500` (body has `code=="internal_error"`, and does not contain the exception text or "Traceback"; `request_id` equals the header) |
| AC4 | `test_request_id.py`: header generated (32 hex), incoming header echoed, invalid header (newline, or more than 128 chars) replaced; one JSON log line parsed from `capsys` contains the matching `request_id` |
| AC5 | `test_settings.py`: missing `DATABASE_URL` raises `SettingsError` naming `DATABASE_URL`; invalid `APP_ENV` is named; Neon URL normalization for the async and sync URLs; `DATABASE_URL_UNPOOLED` fallback |
| AC6 | `test_migrations.py`: `upgrade head`, then `downgrade base`, then `upgrade head` all succeed; `pg_trgm` is present after upgrade; exactly one head (`ScriptDirectory.get_heads()`) |
| AC7 | the whole suite under `make test`; the guard is tested by `test_settings.py::test_conftest_guard_rejects_non_test_db` (unit-test the guard function) |
| AC8 | `test_tenancy.py::test_tenant_route_requires_auth` (test route with `CurrentTenant` returns 401 `unauthenticated`) |
| AC9 | `test_sentry.py`: no DSN gives `init_sentry` False and an `error_reporting_disabled` log; with a DSN, `sentry_sdk.init` is called (monkeypatched) |
| AC10 | `test_vercel_entry.py`: `importlib.util.spec_from_file_location` on `Path(__file__).parents[2]/"api"/"index.py"`; `module.app is app.main.app` |
| AC11 | `test_money.py`: `"10.5"` gives `"10.50"`, `Decimal("1.005")` gives `"1.01"`, `"-1.005"` gives `"-1.01"`, `10` gives `"10.00"`, a float is rejected, `10**12` is rejected, the JSON schema type is `string` |
| AC12 | `make lint-api` passes (recorded) |

**Risks / open questions:**
- NullPool opens a connection per request, which costs a few ms through Neon's pooler. Acceptable now; S0-011 records the measured latency.
- How Vercel installs from `uv.lock` with dependency groups, and whether it keeps the `/api/...` path after the rewrite: both verified in S0-011. Python 3.12 is chosen to match the Vercel runtime.
- PM note: the ticket's Context and Out-of-scope say users and organizations arrive in "S0-005, S0-006". They actually arrive in S0-006 and S0-007. This doesn't affect the build.

**Work split and order:** 1) backend-dev: everything above (including `api/index.py`, the Dockerfile `prod` stage update and the Makefile targets). 2) frontend-dev: nothing, but S0-005 starts once `/openapi.json` shows `HealthResponse` and `ErrorResponse`.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
