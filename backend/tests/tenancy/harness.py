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

import importlib
import itertools
import re
from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping, Sequence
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
from tests.tenancy.registry import ApiAction, Op, RecordRef, ScopedRoute, TenantResource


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
    refs: dict[str, RecordRef] = field(default_factory=dict)  # resource.name -> id + parent ids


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
            created = await resource.create(world, org, session)
            ref = created if isinstance(created, RecordRef) else RecordRef(created)
            org.records[resource.name] = ref.id
            org.refs[resource.name] = ref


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


def _fill_record(path: str, ref: RecordRef) -> str:
    """Fill a template for one record. Values come from `{"id": ref.id, **ref.path_params}`; a
    template with a single parameter that neither names gets the record id (S0 style:
    `/items/{item_id}`)."""
    names = path_params(path)
    values: dict[str, object] = {"id": ref.id, **ref.path_params}
    if len(names) == 1 and names[0] not in values:
        return fill_path(path, {names[0]: ref.id})
    if not names:
        raise ValueError(f"{path}: an isolation route needs a path parameter for the record")
    missing = [name for name in names if name not in values]
    if missing:
        raise ValueError(
            f"{path}: no value for path parameters {missing}; return a RecordRef with "
            "path_params from the resource's create"
        )
    return fill_path(path, values)


def _record_values(path: str, ref: RecordRef) -> dict[str, object]:
    """The value `_fill_record` puts in each of the template's path parameters."""
    names = path_params(path)
    values: dict[str, object] = {"id": ref.id, **ref.path_params}
    if len(names) == 1 and names[0] not in values:
        return {names[0]: ref.id}
    return {name: values[name] for name in names}


def _mixed_path_values(
    path: str, a_ref: RecordRef, b_ref: RecordRef
) -> list[tuple[str, dict[str, object]]]:
    """Every way to fill a multi-parameter template with some values from A's record and the rest
    from B's, e.g. `(A's parent_id, B's id)` and `(B's parent_id, A's id)`. All-A (the positive
    control) and all-B (the plain negative case) are left out, and so is a parameter whose value
    is the same for both (it cannot tell the organizations apart). Each entry is
    `(label, values)`; the label names where each value came from."""
    a_values, b_values = _record_values(path, a_ref), _record_values(path, b_ref)
    varied = [name for name in a_values if str(a_values[name]) != str(b_values[name])]
    if len(varied) < 2:
        return []
    mixes = []
    for sources in itertools.product("AB", repeat=len(varied)):
        if len(set(sources)) == 1:
            continue
        values = dict(a_values)
        for name, source in zip(varied, sources, strict=True):
            values[name] = a_values[name] if source == "A" else b_values[name]
        label = ", ".join(
            f"{name} from {source}" for name, source in zip(varied, sources, strict=True)
        )
        mixes.append((label, values))
    return mixes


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
        # Several resources may share a table (e.g. a project and its overview), but they must
        # agree on how the table is scoped and keyed.
        first = tenant_by_table.setdefault(resource.table, resource)
        if (first.org_column, first.id_column) != (resource.org_column, resource.id_column):
            problems.append(
                f"{resource.table}: resources {first.name!r} and {resource.name!r} disagree on "
                "org_column/id_column"
            )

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


def resolve_proof(proof: str) -> str | None:
    """`None` if `proof` (`tests/<path>.py::test_name`, optionally `::Class::test_name` and a
    `[param]` suffix) names an existing test function; otherwise the problem."""
    path, sep, rest = proof.strip().partition("::")
    if not sep or not path.endswith(".py") or not rest:
        return f"proof {proof!r} must look like 'tests/<path>.py::test_name'"
    module_name = path[: -len(".py")].replace("\\", "/").strip("/").replace("/", ".")
    if not module_name.startswith("tests."):
        return f"proof {proof!r} must point into tests/"
    try:
        target: Any = importlib.import_module(module_name)
    except ImportError as exc:
        return f"proof {proof!r}: can't import {module_name} ({exc})"
    parts = rest.split("[", 1)[0].split("::")
    for part in parts:
        target = getattr(target, part, None)
        if target is None:
            return f"proof {proof!r}: {part!r} not found"
    if not callable(target) or not parts[-1].startswith("test"):
        return f"proof {proof!r} is not a test function"
    return None


def check_route_registry(
    apps: FastAPI | Sequence[FastAPI],
    resources: Sequence[TenantResource],
    global_routes: Mapping[str, str],
    tenant_deps: Collection[Any],
    scoped_routes: Sequence[ScopedRoute] = (),
) -> list[str]:
    """Every route is registered exactly once (a resource's ApiOps, a ScopedRoute with a proof
    test, or GLOBAL_ROUTES with a reason), no entry is stale, every resource has a way to be
    reached or says why not, and the app serves nothing the registry can't classify (mounts, raw
    or WebSocket routes).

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

    scoped_keys: dict[str, ScopedRoute] = {}
    for scoped in scoped_routes:
        try:
            key = route_key(scoped.route)
        except ValueError as exc:
            problems.append(f"SCOPED_ROUTES: {exc}")
            continue
        if key in scoped_keys:
            problems.append(f"{key}: registered twice in SCOPED_ROUTES")
        scoped_keys[key] = scoped

    for key, names in sorted(owned.items()):
        if key not in routes:
            problems.append(f"{key}: stale ApiOps entry of {sorted(set(names))} (no such route)")
        if len(names) > 1:
            problems.append(f"{key}: registered by several resources' ApiOps {sorted(names)}")
    for key, reason in sorted(global_keys.items()):
        if key not in routes:
            problems.append(f"{key}: stale GLOBAL_ROUTES entry (no such route)")
        if not reason.strip():
            problems.append(f"{key}: a GLOBAL_ROUTES entry needs a reason")
    for key, scoped in sorted(scoped_keys.items()):
        if key not in routes:
            problems.append(f"{key}: stale SCOPED_ROUTES entry (no such route)")
        elif not route_uses_tenant_context(routes[key], tenant_deps):
            problems.append(
                f"{key}: a SCOPED_ROUTES entry must resolve the tenant context (it does not)"
            )
        proof_problem = resolve_proof(scoped.proof)
        if proof_problem:
            problems.append(f"{key}: {proof_problem}")

    for key, route in sorted(routes.items()):
        homes = [
            label
            for label, keys in (
                ("ApiOps", owned),
                ("SCOPED_ROUTES", scoped_keys),
                ("GLOBAL_ROUTES", global_keys),
            )
            if key in keys
        ]
        if not homes:
            uses = "uses" if route_uses_tenant_context(route, tenant_deps) else "does not use"
            problems.append(
                f"{key}: unregistered route ({uses} the tenant context); add it to a "
                "TenantResource's ApiOps, to SCOPED_ROUTES with a proof test, or to "
                "GLOBAL_ROUTES with a reason"
            )
        elif len(homes) > 1:
            problems.append(f"{key}: registered both in {' and in '.join(homes)}")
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
    parents = {str(v) for ref in b.refs.values() for v in ref.path_params.values()}
    return {
        str(b.organization_id),
        str(b.owner_user_id),
        *(str(v) for v in b.records.values()),
        *parents,
    }


def _ref(org: OrgHandle, resource: TenantResource) -> RecordRef:
    return org.refs.get(resource.name) or RecordRef(org.records[resource.name])


def _service_items(result: Any) -> list[Any]:
    """A service list result: a sequence, or a page object with `.items` (CursorPage)."""
    items = getattr(result, "items", None)
    if items is not None and not callable(items):
        return list(items)
    if isinstance(result, Mapping):
        raise ValueError("a service list must return a sequence or an object with .items")
    return list(result)


def _response_items(where: str, response: httpx.Response) -> list[Any]:
    """A list response body: a top-level JSON array, or `{"items": [...]}` (CursorPage)."""
    try:
        body = response.json()
    except ValueError:
        raise IsolationViolation(f"{where}: list response is not JSON") from None
    if isinstance(body, list):
        return body
    if isinstance(body, dict) and isinstance(body.get("items"), list):
        return list(body["items"])
    raise IsolationViolation(f"{where}: list response is neither an array nor {{items: [...]}}")


def _expect_not_found(
    where: str, world: TenantWorld, response: httpx.Response, subject: str = "B's record"
) -> None:
    if response.status_code != 404:
        raise IsolationViolation(
            f"{where}: {subject} must be 404 for A, got {response.status_code}"
        )
    if _error_code(response) != "not_found":
        raise IsolationViolation(f"{where}: 404 without the not_found error envelope")
    echoed = sorted(uid for uid in _b_identifiers(world) if uid in response.text)
    if echoed:
        raise IsolationViolation(f"{where}: the 404 body echoes B's ids {echoed}")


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


async def _service_by_id_isolation(
    where: str,
    fn: Callable[[TenantContext, AsyncSession, UUID], Awaitable[Any]],
    resource: TenantResource,
    world: TenantWorld,
    session: AsyncSession,
) -> None:
    """B's id is not found for A's context (and B's row is unchanged); A's own id works."""
    a, b = world.a, world.b
    a_id, b_id = a.records[resource.name], b.records[resource.name]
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
        items = _service_items(await fn(a.ctx, session))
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

    await _service_by_id_isolation(where, fn, resource, world, session)


async def assert_service_action_isolation(
    resource: TenantResource, index: int, world: TenantWorld, session: AsyncSession
) -> None:
    """`ServiceOps.actions[index]` as A on B's id: not found, B unchanged; on A's own: works."""
    actions = resource.service.actions if resource.service else ()
    if index >= len(actions):
        raise ValueError(f"{resource.name}: no service action {index} registered")
    where = f"{resource.name}-action{index}-service"
    await _service_by_id_isolation(where, actions[index], resource, world, session)


async def _api_list_isolation(
    where: str, method: str, path: str, resource: TenantResource, world: TenantWorld
) -> None:
    a, b = world.a, world.b
    a_id = a.records[resource.name]
    if path_params(path):
        # Nested list (e.g. a project's files): A asking with B's parent ids gets a 404 or an
        # empty-of-B 200; never B's ids.
        foreign = await a.client.request(method, _fill_record(path, _ref(b, resource)))
        if foreign.status_code == 404:
            _expect_not_found(where, world, foreign)
        elif foreign.status_code == 200:
            leaked = sorted(uid for uid in _b_identifiers(world) if uid in foreign.text)
            if leaked:
                raise IsolationViolation(
                    f"{where}: A's list under B's parent contains B's ids {leaked}"
                )
        else:
            raise IsolationViolation(
                f"{where}: A's list under B's parent must be 404 or 200, got {foreign.status_code}"
            )
        response = await a.client.request(method, _fill_record(path, _ref(a, resource)))
    else:
        response = await a.client.request(method, path)
    if response.status_code != 200:
        raise IsolationViolation(
            f"{where}: positive control failed: op not exercised "
            f"(A's list returned {response.status_code})"
        )
    leaked = sorted(uid for uid in _b_identifiers(world) if uid in response.text)
    if leaked:
        raise IsolationViolation(f"{where}: A's list response contains B's ids {leaked}")
    items = _response_items(where, response)
    if not any(_same_id(_field(i, "id"), a_id) for i in items):
        raise IsolationViolation(
            f"{where}: positive control failed: op not exercised "
            f"(A's own record {a_id} is missing from A's list)"
        )


async def _api_by_id_isolation(
    where: str,
    method: str,
    path: str,
    body_factory: Callable[[], dict[str, Any]] | None,
    resource: TenantResource,
    world: TenantWorld,
    session: AsyncSession,
) -> None:
    a, b = world.a, world.b
    id_header = resource.api.id_header if resource.api else None

    async def _send(org: OrgHandle) -> httpx.Response:
        body = body_factory() if body_factory else None
        ref = _ref(org, resource)
        if id_header is None:
            return await a.client.request(method, _fill_record(path, ref), json=body)
        if path_params(path):
            raise ValueError(f"{path}: a route selected by {id_header} takes no path parameters")
        return await a.client.request(method, path, json=body, headers={id_header: str(ref.id)})

    b_id = b.records[resource.name]
    before = await _require_row(session, resource, b_id)
    _expect_not_found(where, world, await _send(b))
    await _require_unchanged(where, session, resource, b_id, before)

    # Nested routes: every mix of A's and B's path values (A's parent with B's child, B's parent
    # with A's child, ...) must also be a 404 that leaves B's row alone. This is the classic
    # nested IDOR: the service checks the parent, then loads the child by id alone.
    if id_header is None:
        for label, values in _mixed_path_values(path, _ref(a, resource), _ref(b, resource)):
            body = body_factory() if body_factory else None
            mixed = await a.client.request(method, fill_path(path, values), json=body)
            subject = f"the mixed-organization path ({label})"
            _expect_not_found(where, world, mixed, subject)
            await _require_unchanged(f"{where} ({label})", session, resource, b_id, before)

    response = await _send(a)
    if not response.is_success:
        raise IsolationViolation(
            f"{where}: positive control failed: op not exercised "
            f"(A's own record returned {response.status_code})"
        )


async def assert_api_isolation(
    resource: TenantResource, op: Op, world: TenantWorld, session: AsyncSession
) -> None:
    """With A's client: B's record is a 404 `not_found` that does not echo its id (and is not
    changed); a list shows none of B's ids; the same call on A's own record succeeds. For a
    by-id route with several path parameters, every mix of A's and B's values (A's parent with
    B's child and the reverse) is also a 404 that echoes no B id and leaves B's row unchanged."""
    spec = getattr(resource.api, op, None) if resource.api else None
    if spec is None:
        raise ValueError(f"{resource.name}: no API {op!r} op registered")
    template, body_factory = spec if isinstance(spec, tuple) else (spec, None)
    method, path = split_route(template)
    where = f"{resource.name}-{op}-api ({method} {path})"
    if op == "list":
        await _api_list_isolation(where, method, path, resource, world)
        return
    await _api_by_id_isolation(where, method, path, body_factory, resource, world, session)


async def assert_api_action_isolation(
    resource: TenantResource, index: int, world: TenantWorld, session: AsyncSession
) -> None:
    """`ApiOps.actions[index]` as A on B's record (and, for nested routes, on every mix of A's and
    B's path values): 404 `not_found`, no B ids echoed, B's row unchanged; on A's own record:
    2xx."""
    actions: tuple[ApiAction, ...] = resource.api.actions if resource.api else ()
    if index >= len(actions):
        raise ValueError(f"{resource.name}: no API action {index} registered")
    action = actions[index]
    method, path = split_route(action.route)
    where = f"{resource.name}-action{index}-api ({method} {path})"
    await _api_by_id_isolation(where, method, path, action.body, resource, world, session)
