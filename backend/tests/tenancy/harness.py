"""Tenant-isolation harness: registry coverage checks and isolation assertions.

Generic on purpose: nothing here imports a domain module. `adapters.py` is the only file that
knows how users, organizations and sessions are made.

- `check_table_registry` / `check_route_registry` are pure: they take metadata, table names and an
  app, and return one readable message per problem (an empty list means "all registered").
- `assert_service_isolation` / `assert_api_isolation` run one operation as organization A against
  organization B's record and raise `IsolationViolation` if anything of B's is reachable. Each also
  runs the same operation on A's own record (the positive control), so a broken route or a
  service that always says "not found" can never pass vacuously.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import httpx
from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, APIWebSocketRoute, iter_route_contexts
from sqlalchemy import (
    MetaData,
    Select,
    Table,
    UniqueConstraint,
    Uuid,
    column,
    literal_column,
    select,
    table,
)
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.routing import BaseRoute, Host, Mount, Route, WebSocketRoute

from app.core.errors import NotFoundError
from app.core.tenancy import TenantContext
from tests.tenancy.registry import Op, TenantResource


class IsolationViolation(AssertionError):  # noqa: N818 (name fixed by the S0-010 design)
    """One tenant's data was reachable by another, or an isolation check proved nothing."""


# --- The two-organization world (AC1) ---------------------------------------------------------


@dataclass
class OrgHandle:
    organization_id: UUID
    owner_user_id: UUID
    ctx: TenantContext
    client: httpx.AsyncClient  # signed in as the owner, with this organization active
    records: dict[str, UUID] = field(default_factory=dict)  # resource.name -> sample row id


@dataclass
class TenantWorld:
    a: OrgHandle
    b: OrgHandle
    extras: dict[str, Any] = field(default_factory=dict)  # fixture objects (e.g. settings)

    async def call(
        self, org: OrgHandle, route: str, *, json: Any = None, **params: object
    ) -> httpx.Response:
        """Call `"METHOD /path/{param}"` as `org`'s user, e.g.
        `await world.call(world.a, "GET /api/v1/x/{id}", id=world.b.records["x"])`."""
        method, path = split_route(route)
        return await org.client.request(method, fill_path(path, params), json=json)


async def populate(
    world: TenantWorld, resources: Sequence[TenantResource], session: AsyncSession
) -> None:
    """Create one sample row of every resource for each organization (A first, then B)."""
    for org in (world.a, world.b):
        for resource in resources:
            org.records[resource.name] = await resource.create(world, org, session)


# --- Route templates --------------------------------------------------------------------------

_PATH_PARAM = re.compile(r"\{([^}/]+)\}")


def split_route(key: str) -> tuple[str, str]:
    """`"GET /api/x"` -> `("GET", "/api/x")`."""
    method, _, path = key.strip().partition(" ")
    path = path.strip()
    if not method or not path.startswith("/"):
        raise ValueError(f"route must look like 'METHOD /path', got {key!r}")
    return method.upper(), path


def route_key(key: str) -> str:
    method, path = split_route(key)
    return f"{method} {path}"


def path_params(path: str) -> list[str]:
    return [m.split(":", 1)[0] for m in _PATH_PARAM.findall(path)]


def fill_path(path: str, params: Mapping[str, object]) -> str:
    def _sub(match: re.Match[str]) -> str:
        name = match.group(1).split(":", 1)[0]
        if name not in params:
            raise KeyError(f"no value for path parameter {name!r} in {path}")
        return str(params[name])

    return _PATH_PARAM.sub(_sub, path)


def _fill_record_id(path: str, record_id: UUID) -> str:
    names = path_params(path)
    if len(names) != 1:
        raise ValueError(f"{path}: an isolation route needs exactly one path parameter: {names}")
    return fill_path(path, {names[0]: record_id})


# --- Registry coverage checks (AC2) -----------------------------------------------------------


def _leading_columns(tbl: Table) -> Iterable[str | None]:
    pk = list(tbl.primary_key.columns)
    if pk:
        yield pk[0].name
    for index in tbl.indexes:
        first = index.expressions[0] if index.expressions else None
        yield first if isinstance(first, str) else getattr(first, "name", None)
    for constraint in tbl.constraints:
        if isinstance(constraint, UniqueConstraint):
            cols = list(constraint.columns)
            if cols:
                yield cols[0].name


def _check_tenant_table(tbl: Table, resource: TenantResource, root_table: str) -> list[str]:
    col = tbl.c.get(resource.org_column)
    if col is None:
        return [f"{tbl.name}: tenant table has no {resource.org_column!r} column"]
    problems = []
    if col.nullable and not (resource.nullable_reason or "").strip():
        problems.append(f"{tbl.name}.{col.name} is nullable and the entry has no nullable_reason")
    if tbl.name != root_table and not any(
        fk.target_fullname == f"{root_table}.id" for fk in col.foreign_keys
    ):
        problems.append(f"{tbl.name}.{col.name} has no foreign key to {root_table}.id")
    if col.name not in set(_leading_columns(tbl)):
        problems.append(
            f"{tbl.name}: no index, primary key or unique constraint starts with {col.name}"
        )
    return problems


def check_table_registry(
    metadata: MetaData,
    db_tables: Collection[str],
    resources: Sequence[TenantResource],
    global_tables: Mapping[str, str],
    *,
    db_tables_with_org_column: Collection[str] = (),
    root_table: str = "organizations",
) -> list[str]:
    """Every table (in the models or only in the live database) is registered exactly once;
    tenant tables are scoped, foreign-keyed and indexed by organization; global tables hold no
    organization column and say why they are global; no entry is stale."""
    problems: list[str] = []
    tenant_by_table: dict[str, TenantResource] = {}
    seen_names: set[str] = set()
    for resource in resources:
        if resource.name in seen_names:
            problems.append(f"resource name {resource.name!r} is registered twice")
        seen_names.add(resource.name)
        if resource.table in tenant_by_table:
            problems.append(f"{resource.table}: registered by two tenant resources")
        tenant_by_table.setdefault(resource.table, resource)

    known = set(metadata.tables) | set(db_tables)
    for name in sorted(known):
        tenant, global_ = name in tenant_by_table, name in global_tables
        if not tenant and not global_:
            problems.append(
                f"{name}: unregistered table; add a TenantResource to tests/tenancy/registry.py "
                "or a GLOBAL_TABLES entry with a reason"
            )
        elif tenant and global_:
            problems.append(f"{name}: registered as both tenant and global")

    org_tables = set(db_tables_with_org_column) | {
        name for name, tbl in metadata.tables.items() if "organization_id" in tbl.c
    }
    for name, reason in sorted(global_tables.items()):
        if not reason.strip():
            problems.append(f"{name}: a GLOBAL_TABLES entry needs a reason")
        if name not in known:
            problems.append(f"{name}: stale GLOBAL_TABLES entry (no such table)")
        if name in org_tables:
            problems.append(f"{name}: has an organization_id column but is registered as global")

    for name, resource in sorted(tenant_by_table.items()):
        if name not in known:
            problems.append(f"{name}: stale tenant resource {resource.name!r} (no such table)")
        elif name not in metadata.tables:
            problems.append(f"{name}: tenant table has no model, so its scoping can't be checked")
        else:
            problems.extend(_check_tenant_table(metadata.tables[name], resource, root_table))
    return problems


def _depends_on(dependant: Dependant, tenant_deps: Collection[Any]) -> bool:
    for sub in dependant.dependencies:
        if any(sub.call is dep for dep in tenant_deps) or _depends_on(sub, tenant_deps):
            return True
    return False


@dataclass(frozen=True)
class AppRoute:
    """One served API route: the full path (with every router prefix) and the effective
    dependencies (including those added by `include_router(..., dependencies=...)`)."""

    method: str
    path: str
    name: str
    dependant: Dependant


def route_uses_tenant_context(route: AppRoute | APIRoute, tenant_deps: Collection[Any]) -> bool:
    """True if any dependency of the route, at any depth, is a tenant dependency."""
    return _depends_on(route.dependant, tenant_deps)


# Starlette routes FastAPI itself adds for the API docs. They are the only non-API routes the
# coverage check accepts, and only when FastAPI's own code serves them (so an app route that
# happens to reuse one of these paths is still reported).
FRAMEWORK_ROUTES: frozenset[str] = frozenset(
    {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
)
_FRAMEWORK_MODULE = "fastapi.applications"


def _is_framework_route(route: BaseRoute, path: str) -> bool:
    endpoint = getattr(route, "endpoint", None)
    return (
        type(route) is Route
        and path in FRAMEWORK_ROUTES
        and getattr(endpoint, "__module__", None) == _FRAMEWORK_MODULE
    )


def _walk_routes(
    routes: Sequence[BaseRoute], prefix: str, api: dict[str, AppRoute], other: list[str]
) -> None:
    """Collect API routes into `api` (keyed `"METHOD path"`) and describe everything else in
    `other`, so nothing the app serves is silently skipped (fail closed)."""
    for context in iter_route_contexts(routes):
        original = context.original_route
        path = prefix + (context.path or getattr(original, "path", "") or "")
        if isinstance(original, APIRoute):
            dependant = getattr(context, "dependant", None) or original.dependant
            for method in sorted(context.methods or original.methods or ()):
                api[f"{method} {path}"] = AppRoute(method, path, original.name, dependant)
        elif isinstance(original, Mount):
            inner = list(original.routes)
            other.append(
                f"MOUNT {path or '/'}: mounted app ({type(original.app).__name__}); "
                + (
                    "its routes are listed separately and can't be registered"
                    if inner
                    else "its routes can't be inspected"
                )
            )
            inner_api: dict[str, AppRoute] = {}
            _walk_routes(inner, path, inner_api, other)
            for key in sorted(inner_api):
                other.append(f"{key}: API route inside the mount at {path or '/'}")
        elif isinstance(original, Host):
            other.append(f"HOST {original.host}: host-routed app; its routes can't be inspected")
        elif isinstance(original, WebSocketRoute | APIWebSocketRoute):
            other.append(f"WEBSOCKET {path}: WebSocket route")
        elif isinstance(original, Route):
            if _is_framework_route(original, path):
                continue
            methods = ",".join(sorted(original.methods or ())) or "ANY"
            other.append(f"{methods} {path}: raw Starlette route (not a FastAPI APIRoute)")
        else:
            other.append(f"{path or '?'}: unknown route type {type(original).__name__}")


def app_routes(app: FastAPI) -> dict[str, AppRoute]:
    """`"METHOD path"` -> route, for every API route and method the app serves.

    FastAPI (0.16x) keeps included routers as nested `_IncludedRouter` entries in `app.routes`,
    so a flat `isinstance(route, APIRoute)` scan would miss nearly every route. The public
    `iter_route_contexts` resolves them the same way the OpenAPI generator does. Routes that
    aren't API routes are reported by `unsupported_routes`.
    """
    api: dict[str, AppRoute] = {}
    _walk_routes(app.routes, "", api, [])
    return api


def unsupported_routes(app: FastAPI) -> list[str]:
    """Everything the app serves that isn't a FastAPI API route at the top level: mounts (and
    every route inside them), raw Starlette routes, WebSocket routes, host routes and FastAPI's
    low-priority (`frontend(...)`) routes, which live outside `app.routes`. The registry can't
    classify these, so each one is a coverage problem. Only FastAPI's own docs routes
    (`FRAMEWORK_ROUTES`) are exempt."""
    other: list[str] = []
    _walk_routes(app.routes, "", {}, other)
    # Private in FastAPI 0.16x; if it is renamed, the frontend self-test fails (not silently).
    low_priority = getattr(app.router, "_iter_low_priority_routes", None)
    for candidate in low_priority() if low_priority else ():
        route = getattr(candidate, "original_route", candidate)
        prefix = getattr(candidate, "frontend_prefix", "") or ""
        inner = getattr(route, "routes", None) or [route]
        paths = [prefix + str(getattr(r, "path", "?")) for r in inner]
        other.append(
            f"LOW-PRIORITY {', '.join(map(str, paths))}: {type(route).__name__} "
            "(served after every other route)"
        )
    return other


def check_route_registry(
    apps: FastAPI | Sequence[FastAPI],
    resources: Sequence[TenantResource],
    global_routes: Mapping[str, str],
    tenant_deps: Collection[Any],
) -> list[str]:
    """Every route is registered exactly once (a resource's ApiOps or GLOBAL_ROUTES with a
    reason), no entry is stale, every resource has a way to be reached or says why not, and the
    app serves nothing the registry can't classify (mounts, raw or WebSocket routes).

    Pass several apps (e.g. one per `APP_ENV`) to check the union of what they serve: an entry is
    stale only if no app serves it."""
    problems: list[str] = []
    routes: dict[str, AppRoute] = {}
    unsupported: set[str] = set()
    for app in [apps] if isinstance(apps, FastAPI) else apps:
        routes.update(app_routes(app))
        for entry in unsupported_routes(app):
            if entry not in unsupported:
                unsupported.add(entry)
                problems.append(
                    f"{entry}: unsupported route; the tenancy registry only understands FastAPI "
                    "API routes (APIRouter). Serve it from an APIRouter and register it, or "
                    "teach tests/tenancy/harness.py to classify it"
                )
    owned: dict[str, list[str]] = {}
    for resource in resources:
        unreachable = resource.service is None and resource.api is None
        if unreachable and not (resource.no_access_path_reason or "").strip():
            problems.append(
                f"resource {resource.name!r}: no service or API ops and no no_access_path_reason"
            )
        for key in resource.api.route_keys() if resource.api else []:
            try:
                owned.setdefault(route_key(key), []).append(resource.name)
            except ValueError as exc:
                problems.append(f"resource {resource.name!r}: {exc}")

    global_keys: dict[str, str] = {}
    for key, reason in global_routes.items():
        try:
            global_keys[route_key(key)] = reason
        except ValueError as exc:
            problems.append(f"GLOBAL_ROUTES: {exc}")

    for key, names in sorted(owned.items()):
        if key not in routes:
            problems.append(f"{key}: stale ApiOps entry of {sorted(set(names))} (no such route)")
    for key, reason in sorted(global_keys.items()):
        if key not in routes:
            problems.append(f"{key}: stale GLOBAL_ROUTES entry (no such route)")
        if not reason.strip():
            problems.append(f"{key}: a GLOBAL_ROUTES entry needs a reason")

    for key, route in sorted(routes.items()):
        in_resource, in_global = key in owned, key in global_keys
        if not in_resource and not in_global:
            uses = "uses" if route_uses_tenant_context(route, tenant_deps) else "does not use"
            problems.append(
                f"{key}: unregistered route ({uses} the tenant context); add it to a "
                "TenantResource's ApiOps or to GLOBAL_ROUTES with a reason"
            )
        elif in_resource and in_global:
            problems.append(f"{key}: registered both in ApiOps and in GLOBAL_ROUTES")
    return problems


# --- Isolation assertions (AC3) ---------------------------------------------------------------


async def snapshot_row(
    session: AsyncSession, resource: TenantResource, record_id: UUID
) -> dict[str, Any] | None:
    """The row as the database holds it, read with plain SQL (independent of module code)."""
    tbl = table(resource.table, column(resource.id_column, Uuid))
    stmt: Select[Any] = (
        select(literal_column("*")).select_from(tbl).where(tbl.c[resource.id_column] == record_id)
    )
    row = (await session.execute(stmt)).mappings().first()
    return dict(row) if row is not None else None


def _field(item: Any, name: str) -> Any:
    if isinstance(item, Mapping):
        return item.get(name)
    return getattr(item, name, None)


def _same_id(value: Any, target: UUID) -> bool:
    return value is not None and str(value) == str(target)


def _b_identifiers(world: TenantWorld) -> set[str]:
    b = world.b
    return {str(b.organization_id), str(b.owner_user_id), *(str(v) for v in b.records.values())}


def _error_code(response: httpx.Response) -> str | None:
    try:
        return str(response.json()["error"]["code"])
    except (ValueError, KeyError, TypeError):
        return None


async def _require_row(session: AsyncSession, resource: TenantResource, record_id: UUID) -> Any:
    before = await snapshot_row(session, resource, record_id)
    if before is None:
        raise ValueError(f"{resource.name}: B's sample record {record_id} does not exist")
    return before


async def _require_unchanged(
    where: str, session: AsyncSession, resource: TenantResource, record_id: UUID, before: Any
) -> None:
    after = await snapshot_row(session, resource, record_id)
    if after is None:
        raise IsolationViolation(f"{where}: B's record {record_id} was deleted")
    if after != before:
        changed = sorted(k for k in before if before.get(k) != after.get(k))
        raise IsolationViolation(f"{where}: B's record {record_id} changed (columns {changed})")


async def assert_service_isolation(
    resource: TenantResource, op: Op, world: TenantWorld, session: AsyncSession
) -> None:
    """With A's context: B's record is not found (and not changed); A's own record works."""
    fn = getattr(resource.service, op, None) if resource.service else None
    if fn is None:
        raise ValueError(f"{resource.name}: no service {op!r} op registered")
    where = f"{resource.name}-{op}-service"
    a, b = world.a, world.b
    a_id, b_id = a.records[resource.name], b.records[resource.name]

    if op == "list":
        items = list(await fn(a.ctx, session))
        leaked = [
            _field(i, "id")
            for i in items
            if _same_id(_field(i, "id"), b_id)
            or _same_id(_field(i, "organization_id"), b.organization_id)
        ]
        if leaked:
            raise IsolationViolation(f"{where}: A's list contains B's record(s) {leaked}")
        if not any(_same_id(_field(i, "id"), a_id) for i in items):
            raise IsolationViolation(
                f"{where}: positive control failed: op not exercised "
                f"(A's own record {a_id} is missing from A's list)"
            )
        return

    before = await _require_row(session, resource, b_id)
    try:
        await fn(a.ctx, session, b_id)
    except NotFoundError:
        pass
    except Exception as exc:
        raise IsolationViolation(
            f"{where}: B's record must be not found for A, got {type(exc).__name__}"
        ) from exc
    else:
        raise IsolationViolation(f"{where}: A's context reached B's record {b_id}")
    await _require_unchanged(where, session, resource, b_id, before)

    try:
        await fn(a.ctx, session, a_id)
    except Exception as exc:
        raise IsolationViolation(
            f"{where}: positive control failed: op not exercised "
            f"({type(exc).__name__} on A's own record)"
        ) from exc


async def assert_api_isolation(
    resource: TenantResource, op: Op, world: TenantWorld, session: AsyncSession
) -> None:
    """With A's client: B's record is a 404 `not_found` that does not echo its id (and is not
    changed); a list shows none of B's ids; the same call on A's own record succeeds."""
    spec = getattr(resource.api, op, None) if resource.api else None
    if spec is None:
        raise ValueError(f"{resource.name}: no API {op!r} op registered")
    template, body_factory = spec if isinstance(spec, tuple) else (spec, None)
    method, path = split_route(template)
    where = f"{resource.name}-{op}-api ({method} {path})"
    a, b = world.a, world.b
    a_id, b_id = a.records[resource.name], b.records[resource.name]

    if op == "list":
        if path_params(path):
            raise ValueError(f"{path}: a list route must not take path parameters")
        response = await a.client.request(method, path)
        if response.status_code != 200:
            raise IsolationViolation(
                f"{where}: positive control failed: op not exercised "
                f"(A's list returned {response.status_code})"
            )
        leaked = sorted(uid for uid in _b_identifiers(world) if uid in response.text)
        if leaked:
            raise IsolationViolation(f"{where}: A's list response contains B's ids {leaked}")
        if str(a_id) not in response.text:
            raise IsolationViolation(
                f"{where}: positive control failed: op not exercised "
                f"(A's own record {a_id} is missing from A's list)"
            )
        return

    id_header = resource.api.id_header if resource.api else None

    async def _send(record_id: UUID) -> httpx.Response:
        body = body_factory() if body_factory else None
        if id_header is None:
            return await a.client.request(method, _fill_record_id(path, record_id), json=body)
        if path_params(path):
            raise ValueError(f"{path}: a route selected by {id_header} takes no path parameters")
        return await a.client.request(method, path, json=body, headers={id_header: str(record_id)})

    before = await _require_row(session, resource, b_id)
    response = await _send(b_id)
    if response.status_code != 404:
        raise IsolationViolation(
            f"{where}: B's record must be 404 for A, got {response.status_code}"
        )
    if _error_code(response) != "not_found":
        raise IsolationViolation(f"{where}: 404 without the not_found error envelope")
    echoed = sorted(uid for uid in _b_identifiers(world) if uid in response.text)
    if echoed:
        raise IsolationViolation(f"{where}: the 404 body echoes B's ids {echoed}")
    await _require_unchanged(where, session, resource, b_id, before)

    response = await _send(a_id)
    if not response.is_success:
        raise IsolationViolation(
            f"{where}: positive control failed: op not exercised "
            f"(A's own record returned {response.status_code})"
        )
