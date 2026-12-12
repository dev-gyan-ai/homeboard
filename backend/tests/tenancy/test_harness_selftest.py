"""AC4 (permanent): proof that the isolation harness catches a leak, and AC2's checks on fakes.

A throwaway table `_isolation_probe` is created inside the test's rolled-back transaction, with a
model on a separate MetaData (never `Base`). Probe services and routes come in modes:

- `scoped`: filters by `ctx.organization_id` (must pass every check);
- `leaky`: no filter (must be caught at the service and the API layer);
- `blind`: always "not found" / empty (must fail the positive control, never pass vacuously);
- `forbidden`: 403 for a foreign record, which reveals that it exists (must be caught);
- `sneaky`: writes first and only then says "not found" (must be caught by the row snapshot).
"""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Annotated, Any, cast
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import APIRouter, Depends, FastAPI, Request, Response, WebSocket
from pydantic import BaseModel
from sqlalchemy import (
    Column,
    ForeignKey,
    Index,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    delete,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import DbSession, get_db_session
from app.core.errors import NotFoundError, PermissionDeniedError, register_exception_handlers
from app.core.tenancy import CurrentTenant, TenantContext, get_tenant_context
from tests.tenancy.harness import (
    IsolationViolation,
    OrgHandle,
    TenantWorld,
    app_routes,
    assert_api_isolation,
    assert_service_isolation,
    check_route_registry,
    check_table_registry,
    populate,
    route_uses_tenant_context,
    snapshot_row,
    unsupported_routes,
)
from tests.tenancy.registry import OPS, ApiOps, Op, ServiceOps, TenantResource

PROBE_HEADER = "x-probe-org"
PROBE_USER_HEADER = "x-probe-user"
MODES = ("scoped", "leaky", "blind", "forbidden", "sneaky")
API_MODES = ("scoped", "leaky", "blind", "forbidden")
ID_OPS: tuple[Op, ...] = ("get", "update", "delete")

probe_metadata = MetaData()
probe = Table(
    "_isolation_probe",
    probe_metadata,
    Column("id", Uuid, primary_key=True),
    Column("organization_id", Uuid, nullable=False, index=True),
    Column("name", Text, nullable=False),
)


@dataclass(frozen=True)
class _ProbeContext:
    organization_id: UUID
    user_id: UUID


def _ctx(organization_id: UUID, user_id: UUID) -> TenantContext:
    # The probe services read only `organization_id`. A stand-in keeps this self-test independent
    # of TenantContext's other fields (S0-007 adds the session, membership, role and permissions).
    return cast(TenantContext, _ProbeContext(organization_id, user_id))


# --- Probe services ---------------------------------------------------------------------------


async def _find(db: AsyncSession, ctx: TenantContext, item_id: UUID, mode: str) -> dict[str, Any]:
    if mode == "blind":
        raise NotFoundError
    stmt = select(probe).where(probe.c.id == item_id)
    if mode in ("scoped", "sneaky"):
        stmt = stmt.where(probe.c.organization_id == ctx.organization_id)
    row = (await db.execute(stmt)).mappings().first()
    if row is None:
        raise NotFoundError
    if mode == "forbidden" and row["organization_id"] != ctx.organization_id:
        raise PermissionDeniedError
    return dict(row)


async def probe_get(
    db: AsyncSession, ctx: TenantContext, item_id: UUID, mode: str
) -> dict[str, Any]:
    return await _find(db, ctx, item_id, mode)


async def probe_list(db: AsyncSession, ctx: TenantContext, mode: str) -> list[dict[str, Any]]:
    if mode == "blind":
        return []
    stmt = select(probe).order_by(probe.c.name)
    if mode != "leaky":
        stmt = stmt.where(probe.c.organization_id == ctx.organization_id)
    return [dict(r) for r in (await db.execute(stmt)).mappings()]


async def probe_update(
    db: AsyncSession, ctx: TenantContext, item_id: UUID, mode: str, name: str = "renamed"
) -> dict[str, Any]:
    if mode == "sneaky":  # the bug: write first, check later
        await db.execute(update(probe).where(probe.c.id == item_id).values(name=name))
    row = await _find(db, ctx, item_id, mode)
    await db.execute(update(probe).where(probe.c.id == row["id"]).values(name=name))
    return {**row, "name": name}


async def probe_delete(db: AsyncSession, ctx: TenantContext, item_id: UUID, mode: str) -> None:
    if mode == "sneaky":
        await db.execute(delete(probe).where(probe.c.id == item_id))
    row = await _find(db, ctx, item_id, mode)
    await db.execute(delete(probe).where(probe.c.id == row["id"]))


# --- Probe routes -----------------------------------------------------------------------------


class ProbeUpdate(BaseModel):
    name: str


def _mount(app: FastAPI, mode: str) -> None:
    router = APIRouter(prefix=f"/probe/{mode}/items")

    @router.get("")
    async def list_items(ctx: CurrentTenant, db: DbSession) -> list[dict[str, Any]]:
        return await probe_list(db, ctx, mode)

    @router.get("/{item_id}")
    async def get_item(item_id: UUID, ctx: CurrentTenant, db: DbSession) -> dict[str, Any]:
        return await probe_get(db, ctx, item_id, mode)

    @router.patch("/{item_id}")
    async def update_item(
        item_id: UUID, body: ProbeUpdate, ctx: CurrentTenant, db: DbSession
    ) -> dict[str, Any]:
        return await probe_update(db, ctx, item_id, mode, body.name)

    @router.delete("/{item_id}", status_code=204, response_class=Response)
    async def delete_item(item_id: UUID, ctx: CurrentTenant, db: DbSession) -> None:
        await probe_delete(db, ctx, item_id, mode)

    app.include_router(router)


def _selected(request: Request, *, check_member: bool) -> TenantContext:
    """Header-selected tenant (like `X-Organization-Id`). The scoped selector also checks that
    the caller belongs to it; the leaky one trusts the header."""
    contexts: dict[str, TenantContext] = request.app.state.contexts
    ctx = contexts.get(request.headers.get(PROBE_HEADER, ""))
    if ctx is None:
        raise NotFoundError
    if check_member and str(ctx.user_id) != request.headers.get(PROBE_USER_HEADER):
        raise NotFoundError
    return ctx


async def scoped_selector(request: Request) -> TenantContext:
    return _selected(request, check_member=True)


async def leaky_selector(request: Request) -> TenantContext:
    return _selected(request, check_member=False)


def build_probe_app() -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)
    app.state.contexts = {}
    for mode in API_MODES:
        _mount(app, mode)

    @app.get("/probe/scoped/current")
    async def scoped_current(
        ctx: Annotated[TenantContext, Depends(scoped_selector)],
    ) -> dict[str, str]:
        return {"id": str(ctx.organization_id)}

    @app.get("/probe/leaky/current")
    async def leaky_current(
        ctx: Annotated[TenantContext, Depends(leaky_selector)],
    ) -> dict[str, str]:
        return {"id": str(ctx.organization_id)}

    @app.get("/probe/ping")
    async def ping() -> dict[str, str]:
        return {"status": "ok"}

    return app


def _service_ops(mode: str) -> ServiceOps:
    return ServiceOps(
        list=lambda ctx, db: probe_list(db, ctx, mode),
        get=lambda ctx, db, item_id: probe_get(db, ctx, item_id, mode),
        update=lambda ctx, db, item_id: probe_update(db, ctx, item_id, mode),
        delete=lambda ctx, db, item_id: probe_delete(db, ctx, item_id, mode),
    )


def _api_ops(mode: str) -> ApiOps:
    base = f"/probe/{mode}/items"
    return ApiOps(
        list=f"GET {base}",
        get=f"GET {base}/{{item_id}}",
        update=(f"PATCH {base}/{{item_id}}", lambda: {"name": "renamed"}),
        delete=f"DELETE {base}/{{item_id}}",
    )


async def _create_probe_row(world: TenantWorld, org: OrgHandle, db: AsyncSession) -> UUID:
    row_id = uuid4()
    await db.execute(
        probe.insert().values(id=row_id, organization_id=org.organization_id, name=f"r-{row_id}")
    )
    return row_id


RESOURCES = {
    mode: TenantResource(
        name=f"probe-{mode}",
        table="_isolation_probe",
        create=_create_probe_row,
        service=_service_ops(mode),
        api=_api_ops(mode) if mode in API_MODES else None,
    )
    for mode in MODES
}


async def _create_org_row(world: TenantWorld, org: OrgHandle, db: AsyncSession) -> UUID:
    """The tenant root's own row (id = organization id), as for `organizations`."""
    await db.execute(
        pg_insert(probe)
        .values(id=org.organization_id, organization_id=org.organization_id, name="org")
        .on_conflict_do_nothing()
    )
    return org.organization_id


SELECTORS = {
    mode: TenantResource(
        name=f"probe-selector-{mode}",
        table="_isolation_probe",
        create=_create_org_row,
        api=ApiOps(get=f"GET /probe/{mode}/current", id_header=PROBE_HEADER),
    )
    for mode in ("scoped", "leaky")
}


@pytest.fixture
async def probe_world(db_session: AsyncSession) -> AsyncIterator[TenantWorld]:
    """Organizations A and B (bare ids), a probe app that resolves the tenant from a header, a
    client per organization, and one probe row per mode for each organization."""
    await db_session.execute(
        text(
            "CREATE TABLE _isolation_probe ("
            "id uuid PRIMARY KEY, organization_id uuid NOT NULL, name text NOT NULL)"
        )
    )
    await db_session.execute(
        text(
            "CREATE INDEX ix__isolation_probe_organization_id ON _isolation_probe (organization_id)"
        )
    )
    contexts = {str(org): _ctx(org, uuid4()) for org in (uuid4(), uuid4())}

    app = build_probe_app()
    app.state.contexts = contexts

    async def _session() -> AsyncIterator[AsyncSession]:
        try:  # mirrors the root conftest: roll back when the request fails
            yield db_session
        except Exception:
            await db_session.rollback()
            raise

    async def _tenant(request: Request) -> TenantContext:
        ctx = contexts.get(request.headers.get(PROBE_HEADER, ""))
        if ctx is None:
            raise NotFoundError
        return ctx

    app.dependency_overrides[get_db_session] = _session
    app.dependency_overrides[get_tenant_context] = _tenant

    async with AsyncExitStack() as stack:
        handles = []
        for key, ctx in contexts.items():
            client = await stack.enter_async_context(
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url="http://probe",
                    headers={PROBE_HEADER: key, PROBE_USER_HEADER: str(ctx.user_id)},
                )
            )
            handles.append(OrgHandle(ctx.organization_id, ctx.user_id, ctx, client))
        world = TenantWorld(a=handles[0], b=handles[1])
        await populate(world, [*RESOURCES.values(), *SELECTORS.values()], db_session)
        # Commit the setup into the outer (rolled-back) transaction, so a failed request's
        # rollback never undoes the probe table.
        await db_session.commit()
        yield world


# --- AC4: the scoped probe passes, every broken variant is caught -----------------------------


@pytest.mark.parametrize("op", OPS)
async def test_scoped_probe_passes_service_layer(
    op: Op, probe_world: TenantWorld, db_session: AsyncSession
) -> None:
    await assert_service_isolation(RESOURCES["scoped"], op, probe_world, db_session)


@pytest.mark.parametrize("op", OPS)
async def test_scoped_probe_passes_api_layer(
    op: Op, probe_world: TenantWorld, db_session: AsyncSession
) -> None:
    await assert_api_isolation(RESOURCES["scoped"], op, probe_world, db_session)


_LEAK_MESSAGES = {
    "get": "reached B's record",
    "list": "contains B's record",
    "update": "reached B's record",
    "delete": "reached B's record",
}


@pytest.mark.parametrize("op", OPS)
async def test_leaky_probe_is_caught_at_service_layer(
    op: Op, probe_world: TenantWorld, db_session: AsyncSession
) -> None:
    with pytest.raises(IsolationViolation, match=_LEAK_MESSAGES[op]):
        await assert_service_isolation(RESOURCES["leaky"], op, probe_world, db_session)


@pytest.mark.parametrize("op", OPS)
async def test_leaky_probe_is_caught_at_api_layer(
    op: Op, probe_world: TenantWorld, db_session: AsyncSession
) -> None:
    expected = "contains B's ids" if op == "list" else "must be 404 for A, got 2"
    with pytest.raises(IsolationViolation, match=expected):
        await assert_api_isolation(RESOURCES["leaky"], op, probe_world, db_session)


async def test_leaky_update_really_changed_b_row(
    probe_world: TenantWorld, db_session: AsyncSession
) -> None:
    """The leak the harness reports is real: B's row was renamed through A's client."""
    resource = RESOURCES["leaky"]
    b_id = probe_world.b.records[resource.name]
    with pytest.raises(IsolationViolation):
        await assert_api_isolation(resource, "update", probe_world, db_session)
    row = await snapshot_row(db_session, resource, b_id)
    assert row is not None
    assert row["name"] == "renamed"


@pytest.mark.parametrize("op", OPS)
async def test_blind_probe_fails_positive_control_at_service_layer(
    op: Op, probe_world: TenantWorld, db_session: AsyncSession
) -> None:
    with pytest.raises(IsolationViolation, match="positive control failed"):
        await assert_service_isolation(RESOURCES["blind"], op, probe_world, db_session)


@pytest.mark.parametrize("op", OPS)
async def test_blind_probe_fails_positive_control_at_api_layer(
    op: Op, probe_world: TenantWorld, db_session: AsyncSession
) -> None:
    with pytest.raises(IsolationViolation, match="positive control failed"):
        await assert_api_isolation(RESOURCES["blind"], op, probe_world, db_session)


@pytest.mark.parametrize("op", ID_OPS)
async def test_forbidden_instead_of_not_found_is_caught(
    op: Op, probe_world: TenantWorld, db_session: AsyncSession
) -> None:
    """403 for a foreign record reveals that it exists: S0-007 requires 404."""
    resource = RESOURCES["forbidden"]
    with pytest.raises(IsolationViolation, match="got PermissionDeniedError"):
        await assert_service_isolation(resource, op, probe_world, db_session)
    with pytest.raises(IsolationViolation, match="got 403"):
        await assert_api_isolation(resource, op, probe_world, db_session)


@pytest.mark.parametrize(("op", "message"), [("update", "changed"), ("delete", "was deleted")])
async def test_write_before_not_found_is_caught_by_row_snapshot(
    op: Op, message: str, probe_world: TenantWorld, db_session: AsyncSession
) -> None:
    with pytest.raises(IsolationViolation, match=message):
        await assert_service_isolation(RESOURCES["sneaky"], op, probe_world, db_session)


async def test_header_selected_tenant_root_is_checked(
    probe_world: TenantWorld, db_session: AsyncSession
) -> None:
    """`id_header`: B's organization id in the selector header must be a 404 for A's user."""
    await assert_api_isolation(SELECTORS["scoped"], "get", probe_world, db_session)
    with pytest.raises(IsolationViolation, match="must be 404 for A, got 200"):
        await assert_api_isolation(SELECTORS["leaky"], "get", probe_world, db_session)


async def test_world_call_reaches_any_endpoint_as_a_against_b(probe_world: TenantWorld) -> None:
    """AC1 helper: call an endpoint as A's user with B's record id."""
    b_id = probe_world.b.records["probe-scoped"]
    scoped = await probe_world.call(
        probe_world.a, "GET /probe/scoped/items/{item_id}", item_id=b_id
    )
    assert scoped.status_code == 404
    leaky = await probe_world.call(probe_world.a, "GET /probe/leaky/items/{item_id}", item_id=b_id)
    assert leaky.status_code == 200
    assert leaky.json()["id"] == str(b_id)
    own = await probe_world.call(probe_world.b, "GET /probe/scoped/items/{item_id}", item_id=b_id)
    assert own.status_code == 200


# --- AC2: route registry checks on the probe app ----------------------------------------------

_PING = {"GET /probe/ping": "health-style probe, no tenant data"}
_API_RESOURCES = [*(RESOURCES[m] for m in API_MODES), *SELECTORS.values()]


def test_route_registry_accepts_a_fully_registered_app() -> None:
    app = build_probe_app()
    assert check_route_registry(app, _API_RESOURCES, _PING, {get_tenant_context}) == []


def test_route_registry_flags_an_unregistered_tenant_route() -> None:
    app = build_probe_app()
    problems = check_route_registry(app, _API_RESOURCES[1:], _PING, {get_tenant_context})
    assert "GET /probe/scoped/items: unregistered route (uses the tenant context)" in "\n".join(
        problems
    )
    assert len(problems) == 4  # the scoped resource's list, get, update and delete routes


def test_route_registry_flags_an_unregistered_global_route() -> None:
    problems = check_route_registry(build_probe_app(), _API_RESOURCES, {}, {get_tenant_context})
    assert problems == [
        "GET /probe/ping: unregistered route (does not use the tenant context); add it to a "
        "TenantResource's ApiOps, to SCOPED_ROUTES with a proof test, or to GLOBAL_ROUTES with a "
        "reason"
    ]


def test_route_registry_flags_stale_and_reasonless_entries() -> None:
    globals_ = {**_PING, "GET /probe/gone": "removed long ago", "POST /probe/ping": " "}
    problems = check_route_registry(build_probe_app(), _API_RESOURCES, globals_, set())
    assert "GET /probe/gone: stale GLOBAL_ROUTES entry (no such route)" in problems
    assert "POST /probe/ping: a GLOBAL_ROUTES entry needs a reason" in problems


def test_route_registry_flags_a_stale_api_entry() -> None:
    stale = TenantResource(
        name="ghost",
        table="ghosts",
        create=_create_probe_row,
        api=ApiOps(get="GET /probe/ghosts/{id}"),
    )
    problems = check_route_registry(
        build_probe_app(), [*_API_RESOURCES, stale], _PING, {get_tenant_context}
    )
    assert problems == ["GET /probe/ghosts/{id}: stale ApiOps entry of ['ghost'] (no such route)"]


def test_route_registry_flags_a_route_registered_twice() -> None:
    globals_ = {**_PING, "GET /probe/scoped/items": "oops"}
    problems = check_route_registry(build_probe_app(), _API_RESOURCES, globals_, set())
    assert problems == ["GET /probe/scoped/items: registered both in ApiOps and in GLOBAL_ROUTES"]


def test_route_registry_requires_a_reason_for_a_resource_without_access_path() -> None:
    bare = TenantResource(name="bare", table="bare", create=_create_probe_row)
    explained = TenantResource(
        name="explained",
        table="explained",
        create=_create_probe_row,
        no_access_path_reason="written by a job, never read yet",
    )
    problems = check_route_registry(
        build_probe_app(), [*_API_RESOURCES, bare, explained], _PING, set()
    )
    assert problems == ["resource 'bare': no service or API ops and no no_access_path_reason"]


def test_route_uses_tenant_context_walks_nested_dependencies() -> None:
    async def require_something(ctx: CurrentTenant) -> TenantContext:
        return ctx

    app = build_probe_app()

    @app.get("/probe/nested")
    async def nested(ctx: Annotated[TenantContext, Depends(require_something)]) -> None:
        return None

    routes = app_routes(app)
    deps = {get_tenant_context}
    assert route_uses_tenant_context(routes["GET /probe/nested"], deps)
    assert route_uses_tenant_context(routes["GET /probe/scoped/items"], deps)
    assert not route_uses_tenant_context(routes["GET /probe/ping"], deps)


# --- AC2: routes the registry can't classify are reported (fail closed) -----------------------


def _registry_problems(app: FastAPI) -> list[str]:
    return check_route_registry(app, _API_RESOURCES, _PING, {get_tenant_context})


def test_route_registry_flags_a_mounted_sub_app_and_every_route_inside_it() -> None:
    sub = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @sub.get("/items/{item_id}")
    async def sub_item(item_id: UUID, ctx: CurrentTenant) -> None:
        return None

    async def raw_inner(request: Request) -> Response:
        return Response()

    sub.add_route("/raw", raw_inner, methods=["POST"])
    app = build_probe_app()
    app.mount("/api/v2", sub)

    problems = _registry_problems(app)
    text = "\n".join(problems)
    assert "MOUNT /api/v2: mounted app (FastAPI)" in text
    assert "GET /api/v2/items/{item_id}: API route inside the mount at /api/v2" in text
    assert "POST /api/v2/raw: raw Starlette route" in text
    assert len(problems) == 3
    assert all("unsupported route" in p for p in problems)


def test_route_registry_flags_a_mount_it_cannot_look_inside() -> None:
    async def asgi(scope: Any, receive: Any, send: Any) -> None:
        return None

    app = build_probe_app()
    app.mount("/static", asgi)
    problems = _registry_problems(app)
    assert len(problems) == 1
    assert problems[0].startswith("MOUNT /static: mounted app (function); its routes can't be")


def test_route_registry_flags_a_raw_starlette_route() -> None:
    async def webhook(request: Request) -> Response:
        return Response()

    app = build_probe_app()
    app.add_route("/api/raw/{id}", webhook, methods=["POST"])
    # A raw route inside an included APIRouter is found too, at its served path.
    router = APIRouter()
    router.add_route("/stripe", webhook, methods=["POST"])
    app.include_router(router, prefix="/api/hooks")

    problems = _registry_problems(app)
    assert len(problems) == 2
    assert problems[0].startswith("POST /api/raw/{id}: raw Starlette route (not a FastAPI")
    assert problems[1].startswith("POST /api/hooks/stripe: raw Starlette route")


def test_route_registry_flags_websocket_routes() -> None:
    app = build_probe_app()

    @app.websocket("/api/ws")
    async def ws(websocket: WebSocket) -> None:
        await websocket.close()

    router = APIRouter(prefix="/api/v1")

    @router.websocket("/live")
    async def live(websocket: WebSocket) -> None:
        await websocket.close()

    app.include_router(router)
    problems = _registry_problems(app)
    assert len(problems) == 2
    assert problems[0].startswith("WEBSOCKET /api/ws: WebSocket route")
    assert problems[1].startswith("WEBSOCKET /api/v1/live: WebSocket route")


def test_route_registry_flags_frontend_routes() -> None:
    """`frontend(...)` routes sit outside `app.routes` (FastAPI's low-priority routes)."""
    app = build_probe_app()
    app.frontend("/", directory="dist", check_dir=False)
    router = APIRouter()
    router.frontend("/app", directory="dist", check_dir=False)
    app.include_router(router, prefix="/web")
    problems = _registry_problems(app)
    assert len(problems) == 2
    assert problems[0].startswith("LOW-PRIORITY /: _FrontendRouteGroup")
    assert problems[1].startswith("LOW-PRIORITY /web/app: _FrontendRouteGroup")


def test_framework_docs_routes_are_the_only_exemption() -> None:
    """FastAPI's own docs routes pass; an app route that reuses a docs path does not."""
    probe = build_probe_app()  # FastAPI() defaults: /openapi.json, /docs, /docs/oauth2-redirect
    assert {getattr(r, "path", None) for r in probe.routes} >= {
        "/openapi.json",
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
    }
    assert _registry_problems(probe) == []

    async def fake_docs(request: Request) -> Response:
        return Response()

    impostor = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    impostor.add_route("/docs", fake_docs, methods=["GET"])
    problems = check_route_registry(impostor, [], {}, set())
    assert len(problems) == 1
    assert problems[0].startswith("GET,HEAD /docs: raw Starlette route")


def test_shipped_app_docs_routes_are_not_reported(isolation_app: FastAPI) -> None:
    paths = {getattr(r, "path", None) for r in isolation_app.routes}
    assert {"/openapi.json", "/docs", "/docs/oauth2-redirect"} <= paths  # APP_ENV=test serves docs
    assert unsupported_routes(isolation_app) == []


def test_route_registry_checks_the_union_of_several_apps() -> None:
    """An entry served by only one of the apps (an env-only router) is not stale."""
    with_extra = build_probe_app()

    @with_extra.get("/probe/local-only")
    async def local_only() -> None:
        return None

    globals_ = {**_PING, "GET /probe/local-only": "dev smoke route"}
    apps = [build_probe_app(), with_extra]
    assert check_route_registry(apps, _API_RESOURCES, globals_, {get_tenant_context}) == []
    problems = check_route_registry(apps, _API_RESOURCES, _PING, {get_tenant_context})
    assert problems == [
        "GET /probe/local-only: unregistered route (does not use the tenant context); add it to "
        "a TenantResource's ApiOps, to SCOPED_ROUTES with a proof test, or to GLOBAL_ROUTES with "
        "a reason"
    ]


# --- AC2: table registry checks on a fake schema ----------------------------------------------


async def _never(world: TenantWorld, org: OrgHandle, db: AsyncSession) -> UUID:
    raise AssertionError("not called by the table checks")


def _tenant(table: str, **kwargs: Any) -> TenantResource:
    return TenantResource(name=table, table=table, create=_never, **kwargs)


def _base_schema() -> MetaData:
    metadata = MetaData()
    Table("organizations", metadata, Column("id", Uuid, primary_key=True))
    Table(
        "widgets",
        metadata,
        Column("id", Uuid, primary_key=True),
        Column("organization_id", Uuid, ForeignKey("organizations.id"), nullable=False),
        Column("name", Text, nullable=False),
        Index("ix_widgets_org_name", "organization_id", "name"),
    )
    Table("people", metadata, Column("id", Uuid, primary_key=True))
    return metadata


BASE_RESOURCES = [_tenant("organizations", org_column="id"), _tenant("widgets")]
BASE_GLOBALS = {"people": "person-level data"}


def _check(
    metadata: MetaData,
    resources: list[TenantResource] | None = None,
    globals_: dict[str, str] | None = None,
    *,
    extra_db: tuple[str, ...] = (),
    db_org: tuple[str, ...] = (),
) -> list[str]:
    return check_table_registry(
        metadata,
        set(metadata.tables) | set(extra_db),
        BASE_RESOURCES if resources is None else resources,
        BASE_GLOBALS if globals_ is None else globals_,
        db_tables_with_org_column=db_org,
    )


def _with(metadata: MetaData, name: str, *items: Any) -> MetaData:
    Table(name, metadata, Column("id", Uuid, primary_key=True), *items)
    return metadata


def _org_fk(nullable: bool = False, index: bool = False) -> Column[Any]:
    return Column(
        "organization_id",
        Uuid,
        ForeignKey("organizations.id"),
        nullable=nullable,
        index=index,
    )


def test_table_registry_accepts_a_fully_registered_schema() -> None:
    assert _check(_base_schema()) == []


def test_table_registry_flags_an_unregistered_tenant_table() -> None:
    problems = _check(_with(_base_schema(), "gadgets", _org_fk(index=True)))
    assert len(problems) == 1
    assert problems[0].startswith("gadgets: unregistered table")


def test_table_registry_flags_a_migration_only_table() -> None:
    problems = _check(_base_schema(), extra_db=("legacy_imports",))
    assert len(problems) == 1
    assert problems[0].startswith("legacy_imports: unregistered table")


def test_table_registry_flags_a_tenant_entry_without_the_column() -> None:
    metadata = _with(_base_schema(), "notes", Column("body", Text))
    problems = _check(metadata, [*BASE_RESOURCES, _tenant("notes")])
    assert problems == ["notes: tenant table has no 'organization_id' column"]


def test_table_registry_flags_a_missing_organization_led_index() -> None:
    metadata = _with(
        _base_schema(),
        "notes",
        _org_fk(),
        Column("title", Text),
        Index("ix_notes_title_org", "title", "organization_id"),  # org is not the leading column
    )
    problems = _check(metadata, [*BASE_RESOURCES, _tenant("notes")])
    assert problems == [
        "notes: no index, primary key or unique constraint starts with organization_id"
    ]


def test_table_registry_accepts_a_unique_constraint_led_by_organization() -> None:
    metadata = _with(
        _base_schema(),
        "notes",
        _org_fk(),
        Column("title", Text),
        UniqueConstraint("organization_id", "title"),
    )
    assert _check(metadata, [*BASE_RESOURCES, _tenant("notes")]) == []


def test_table_registry_flags_a_nullable_organization_without_reason() -> None:
    metadata = _with(_base_schema(), "events", _org_fk(nullable=True, index=True))
    problems = _check(metadata, [*BASE_RESOURCES, _tenant("events")])
    assert problems == ["events.organization_id is nullable and the entry has no nullable_reason"]
    explained = _tenant("events", nullable_reason="sign-in events happen outside any org")
    assert _check(metadata, [*BASE_RESOURCES, explained]) == []


def test_table_registry_flags_a_missing_foreign_key() -> None:
    metadata = _with(
        _base_schema(), "notes", Column("organization_id", Uuid, nullable=False, index=True)
    )
    problems = _check(metadata, [*BASE_RESOURCES, _tenant("notes")])
    assert problems == ["notes.organization_id has no foreign key to organizations.id"]


def test_table_registry_flags_a_global_table_with_an_organization_column() -> None:
    metadata = _with(_base_schema(), "notes", _org_fk(index=True))
    problems = _check(metadata, globals_={**BASE_GLOBALS, "notes": "looks global"})
    assert problems == ["notes: has an organization_id column but is registered as global"]
    problems = _check(
        _base_schema(),
        globals_={**BASE_GLOBALS, "raw_rows": "migration-only"},
        extra_db=("raw_rows",),
        db_org=("raw_rows",),
    )
    assert problems == ["raw_rows: has an organization_id column but is registered as global"]


def test_table_registry_flags_stale_duplicate_and_reasonless_entries() -> None:
    problems = _check(
        _base_schema(),
        [*BASE_RESOURCES, _tenant("ghosts"), _tenant("people")],
        {**BASE_GLOBALS, "gone": "dropped", "widgets": ""},
    )
    assert set(problems) == {
        "people: registered as both tenant and global",
        "widgets: registered as both tenant and global",
        "gone: stale GLOBAL_TABLES entry (no such table)",
        "widgets: a GLOBAL_TABLES entry needs a reason",
        "widgets: has an organization_id column but is registered as global",
        "ghosts: stale tenant resource 'ghosts' (no such table)",
        "people: tenant table has no 'organization_id' column",
    }


def test_harness_modules_do_not_import_domain_modules() -> None:
    """Only adapters.py may know S0-006/S0-007 names; the harness and registry stay generic."""
    import pathlib

    here = pathlib.Path(__file__).resolve().parent
    for name in ("harness.py", "registry.py"):
        source = (here / name).read_text(encoding="utf-8")
        assert "app.modules" not in source, name


def test_route_scan_sees_routes_inside_included_routers(isolation_app: FastAPI) -> None:
    """Guards the coverage test against a vacuous pass: the shipped app's routes all sit in
    included routers, with full prefixes and router-level dependencies."""
    from app.core.csrf import verify_csrf

    routes = app_routes(isolation_app)
    assert {"GET /api/health", "POST /api/v1/auth/sign-in", "GET /api/v1/auth/me"} <= set(routes)
    assert route_uses_tenant_context(routes["POST /api/v1/auth/sign-in"], {verify_csrf})
    assert not route_uses_tenant_context(routes["GET /api/health"], {verify_csrf})
