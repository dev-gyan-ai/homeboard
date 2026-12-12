"""S1-001 AC5: registry sections and the S1 harness extensions.

- sections are auto-discovered and merged; a key registered twice, or a section missing one of
  the four names, is a problem;
- `ScopedRoute` needs a tenant route and an existing proof test;
- `RecordRef` fills nested route templates; a nested list may answer B's parent with 404;
- a nested by-id route is also called with every mix of A's and B's path values, so a route
  that checks A's parent and then loads B's child by id alone (or ignores the parent) is caught;
- list ops read a top-level array or `{items: [...]}` (API) and a sequence or `.items` (service);
- `ApiAction` / `ServiceOps.actions`: a leaky action is caught, a scoped one passes;
- several resources may share a table; two resources may not own one route.

Self-contained probe: a throwaway `_sections_probe` table inside the test's rolled-back
transaction and a probe app whose tenant comes from a header (as in test_harness_selftest.py).
"""

import sys
import textwrap
from collections.abc import AsyncIterator, Iterator
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import APIRouter, FastAPI, Request
from sqlalchemy import Column, MetaData, Table, Text, Uuid, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import DbSession, get_db_session
from app.core.errors import NotFoundError, register_exception_handlers
from app.core.tenancy import CurrentTenant, TenantContext, get_tenant_context
from tests.tenancy.harness import (
    IsolationViolation,
    OrgHandle,
    TenantWorld,
    _mixed_path_values,
    assert_api_action_isolation,
    assert_api_isolation,
    assert_service_action_isolation,
    assert_service_isolation,
    check_route_registry,
    check_table_registry,
    populate,
    resolve_proof,
)
from tests.tenancy.registry import (
    ApiAction,
    ApiOps,
    RecordRef,
    ScopedRoute,
    ServiceOps,
    TenantResource,
    load_sections,
    merge_sections,
)

PROBE_HEADER = "x-probe-org"
MODES = ("scoped", "leaky")

probe = Table(
    "_sections_probe",
    MetaData(),
    Column("id", Uuid, primary_key=True),
    Column("organization_id", Uuid, nullable=False),
    Column("parent_id", Uuid, nullable=False),
    Column("name", Text, nullable=False),
)


@dataclass(frozen=True)
class _Ctx:
    organization_id: UUID
    user_id: UUID


@dataclass(frozen=True)
class _Page:
    items: list[dict[str, Any]]
    next_cursor: str | None = None


# --- Probe services ---------------------------------------------------------------------------


def _scope(stmt: Any, ctx: TenantContext, mode: str) -> Any:
    return stmt.where(probe.c.organization_id == ctx.organization_id) if mode == "scoped" else stmt


async def probe_paged(db: AsyncSession, ctx: TenantContext, mode: str) -> _Page:
    rows = await db.execute(_scope(select(probe), ctx, mode).order_by(probe.c.name))
    return _Page(items=[dict(r) for r in rows.mappings()])


async def probe_children(
    db: AsyncSession, ctx: TenantContext, parent_id: UUID, mode: str
) -> list[dict[str, Any]]:
    owned = await db.scalar(
        _scope(select(probe.c.id).where(probe.c.parent_id == parent_id), ctx, mode).limit(1)
    )
    if owned is None:
        raise NotFoundError  # the parent is not this organization's
    rows = await db.execute(_scope(select(probe).where(probe.c.parent_id == parent_id), ctx, mode))
    return [dict(r) for r in rows.mappings()]


async def probe_touch(
    db: AsyncSession, ctx: TenantContext, item_id: UUID, mode: str
) -> dict[str, Any]:
    row = (
        (await db.execute(_scope(select(probe).where(probe.c.id == item_id), ctx, mode)))
        .mappings()
        .first()
    )
    if row is None:
        raise NotFoundError
    await db.execute(update(probe).where(probe.c.id == item_id).values(name="touched"))
    return {**row, "name": "touched"}


# --- Probe app --------------------------------------------------------------------------------


def _mount(app: FastAPI, mode: str) -> None:
    router = APIRouter(prefix=f"/probe/{mode}")

    @router.get("/paged")
    async def paged(ctx: CurrentTenant, db: DbSession) -> dict[str, Any]:
        page = await probe_paged(db, ctx, mode)
        return {"items": page.items, "next_cursor": page.next_cursor}

    @router.get("/parents/{parent_id}/items")
    async def children(parent_id: UUID, ctx: CurrentTenant, db: DbSession) -> dict[str, Any]:
        return {"items": await probe_children(db, ctx, parent_id, mode), "next_cursor": None}

    @router.get("/parents/{parent_id}/items/{id}")
    async def child(parent_id: UUID, id: UUID, ctx: CurrentTenant, db: DbSession) -> Any:
        rows = await probe_children(db, ctx, parent_id, mode)
        match = [r for r in rows if r["id"] == id]
        if not match:
            raise NotFoundError
        return match[0]

    @router.post("/items/{id}/touch")
    async def touch(id: UUID, ctx: CurrentTenant, db: DbSession) -> dict[str, Any]:
        return await probe_touch(db, ctx, id, mode)

    app.include_router(router)


def build_app() -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)
    for mode in MODES:
        _mount(app, mode)
    return app


async def _create(world: TenantWorld, org: OrgHandle, db: AsyncSession) -> RecordRef:
    row_id, parent_id = uuid4(), world.extras.setdefault(f"parent-{org.organization_id}", uuid4())
    await db.execute(
        probe.insert().values(
            id=row_id, organization_id=org.organization_id, parent_id=parent_id, name=f"r-{row_id}"
        )
    )
    return RecordRef(row_id, {"parent_id": parent_id})


def _resource(mode: str) -> TenantResource:
    base = f"/probe/{mode}"
    return TenantResource(
        name=f"sections-{mode}",
        table="_sections_probe",
        create=_create,
        service=ServiceOps(
            list=lambda ctx, db: probe_paged(db, ctx, mode),
            actions=(lambda ctx, db, item_id: probe_touch(db, ctx, item_id, mode),),
        ),
        api=ApiOps(
            list=f"GET {base}/parents/{{parent_id}}/items",
            get=f"GET {base}/parents/{{parent_id}}/items/{{id}}",
            actions=(ApiAction(f"POST {base}/items/{{id}}/touch", lambda: {}),),
        ),
    )


def _paged_resource(mode: str) -> TenantResource:
    return TenantResource(
        name=f"sections-paged-{mode}",
        table="_sections_probe",
        create=_create,
        api=ApiOps(list=f"GET /probe/{mode}/paged"),
    )


RESOURCES = {mode: _resource(mode) for mode in MODES}
PAGED = {mode: _paged_resource(mode) for mode in MODES}


# --- Nested-route bugs (review round 1, B1) ---------------------------------------------------
# Mounted only on the isolation world's app (not on `_probe_routes_app`, whose registry checks
# list exactly the routes above).


async def _parent_is_mine(db: AsyncSession, ctx: TenantContext, parent_id: UUID) -> None:
    owned = await db.scalar(
        select(probe.c.id)
        .where(probe.c.parent_id == parent_id, probe.c.organization_id == ctx.organization_id)
        .limit(1)
    )
    if owned is None:
        raise NotFoundError


async def _row_by_id_alone(db: AsyncSession, item_id: UUID) -> dict[str, Any]:
    row = (await db.execute(select(probe).where(probe.c.id == item_id))).mappings().first()
    if row is None:
        raise NotFoundError
    return dict(row)


def _mount_nested_bugs(app: FastAPI) -> None:
    router = APIRouter(prefix="/probe")

    @router.get("/mixed/parents/{parent_id}/items/{id}")
    async def mixed_get(parent_id: UUID, id: UUID, ctx: CurrentTenant, db: DbSession) -> Any:
        """The classic nested IDOR: the parent is checked, the child is loaded by id alone."""
        await _parent_is_mine(db, ctx, parent_id)
        return await _row_by_id_alone(db, id)

    @router.post("/mixed/parents/{parent_id}/items/{id}/touch")
    async def mixed_touch(parent_id: UUID, id: UUID, ctx: CurrentTenant, db: DbSession) -> Any:
        """Same bug on a mutation: the child is written by id alone."""
        await _parent_is_mine(db, ctx, parent_id)
        await db.execute(update(probe).where(probe.c.id == id).values(name="touched"))
        return await _row_by_id_alone(db, id)

    @router.post("/mixed/parents/{parent_id}/items/{id}/sneak")
    async def mixed_sneak(parent_id: UUID, id: UUID, ctx: CurrentTenant, db: DbSession) -> Any:
        """The mutation bug hidden behind a 404: it writes and commits by id alone, and only
        then notices the row is not under this organization's parent."""
        await _parent_is_mine(db, ctx, parent_id)
        await db.execute(update(probe).where(probe.c.id == id).values(name="sneaked"))
        await db.commit()
        row = await _row_by_id_alone(db, id)
        if row["organization_id"] != ctx.organization_id or row["parent_id"] != parent_id:
            raise NotFoundError
        return row

    @router.get("/reverse/parents/{parent_id}/items/{id}")
    async def reverse_get(parent_id: UUID, id: UUID, ctx: CurrentTenant, db: DbSession) -> Any:
        """The child is scoped to the organization, but the parent in the path is ignored."""
        row = await _row_by_id_alone(db, id)
        if row["organization_id"] != ctx.organization_id:
            raise NotFoundError
        return row

    app.include_router(router)


MIXED = TenantResource(
    name="sections-mixed",
    table="_sections_probe",
    create=_create,
    api=ApiOps(
        get="GET /probe/mixed/parents/{parent_id}/items/{id}",
        actions=(
            ApiAction("POST /probe/mixed/parents/{parent_id}/items/{id}/touch", lambda: {}),
            ApiAction("POST /probe/mixed/parents/{parent_id}/items/{id}/sneak", lambda: {}),
        ),
    ),
)
REVERSE = TenantResource(
    name="sections-reverse",
    table="_sections_probe",
    create=_create,
    api=ApiOps(get="GET /probe/reverse/parents/{parent_id}/items/{id}"),
)


@pytest.fixture
async def world(db_session: AsyncSession) -> AsyncIterator[TenantWorld]:
    await db_session.execute(
        text(
            "CREATE TABLE _sections_probe (id uuid PRIMARY KEY, organization_id uuid NOT NULL, "
            "parent_id uuid NOT NULL, name text NOT NULL)"
        )
    )
    contexts = {str(org): cast(TenantContext, _Ctx(org, uuid4())) for org in (uuid4(), uuid4())}
    app = build_app()
    _mount_nested_bugs(app)

    async def _session() -> AsyncIterator[AsyncSession]:
        try:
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
                    headers={PROBE_HEADER: key},
                )
            )
            handles.append(OrgHandle(ctx.organization_id, ctx.user_id, ctx, client))
        w = TenantWorld(a=handles[0], b=handles[1])
        await populate(w, [*RESOURCES.values()], db_session)
        for mode in MODES:  # the paged resources reuse the same rows
            for org in (w.a, w.b):
                org.records[PAGED[mode].name] = org.records[RESOURCES[mode].name]
                org.refs[PAGED[mode].name] = org.refs[RESOURCES[mode].name]
        for org in (w.a, w.b):  # so do the nested-bug resources (on the scoped rows)
            for res in (MIXED, REVERSE):
                org.records[res.name] = org.records[RESOURCES["scoped"].name]
                org.refs[res.name] = org.refs[RESOURCES["scoped"].name]
        await db_session.commit()
        yield w


# --- RecordRef, nested lists and {items} pages ------------------------------------------------


async def test_record_ref_fills_nested_templates(
    world: TenantWorld, db_session: AsyncSession
) -> None:
    """`GET .../parents/{parent_id}/items/{id}` is filled from the RecordRef; B's record under
    B's parent is a 404 for A, and A's own works."""
    assert (
        world.a.refs["sections-scoped"].path_params["parent_id"]
        != (world.b.refs["sections-scoped"].path_params["parent_id"])
    )
    await assert_api_isolation(RESOURCES["scoped"], "get", world, db_session)
    with pytest.raises(IsolationViolation, match="must be 404 for A, got 200"):
        await assert_api_isolation(RESOURCES["leaky"], "get", world, db_session)


async def test_nested_list_404_for_foreign_parent_is_accepted(
    world: TenantWorld, db_session: AsyncSession
) -> None:
    """The scoped nested list answers B's parent with 404 and returns `{items: [...]}`."""
    await assert_api_isolation(RESOURCES["scoped"], "list", world, db_session)


async def test_nested_list_leak_is_caught(world: TenantWorld, db_session: AsyncSession) -> None:
    with pytest.raises(IsolationViolation, match="under B's parent contains B's ids"):
        await assert_api_isolation(RESOURCES["leaky"], "list", world, db_session)


async def test_items_page_shape_is_read(world: TenantWorld, db_session: AsyncSession) -> None:
    """An unparameterized list returning `{items: [...]}`: the positive control finds A's id
    among the items; a leaky one is caught by the raw-text check."""
    await assert_api_isolation(PAGED["scoped"], "list", world, db_session)
    with pytest.raises(IsolationViolation, match="contains B's ids"):
        await assert_api_isolation(PAGED["leaky"], "list", world, db_session)


async def test_service_list_reads_items_attribute(
    world: TenantWorld, db_session: AsyncSession
) -> None:
    await assert_service_isolation(RESOURCES["scoped"], "list", world, db_session)
    with pytest.raises(IsolationViolation, match="contains B's record"):
        await assert_service_isolation(RESOURCES["leaky"], "list", world, db_session)


# --- Nested by-id routes: mixed parent and child (review round 1, B1) -------------------------


async def test_mixed_parent_idor_is_caught(world: TenantWorld, db_session: AsyncSession) -> None:
    """A route that checks A's parent and then loads B's child by id alone passes the plain
    B-parent/B-child case, so only the mixed call can catch it."""
    a_parent = world.a.refs["sections-mixed"].path_params["parent_id"]
    b_id = world.b.records["sections-mixed"]
    leak = await world.call(
        world.a, "GET /probe/mixed/parents/{parent_id}/items/{id}", parent_id=a_parent, id=b_id
    )
    assert leak.status_code == 200  # the leak is real
    assert leak.json()["organization_id"] == str(world.b.organization_id)
    with pytest.raises(
        IsolationViolation,
        match=r"mixed-organization path \(parent_id from A, id from B\) must be 404 for A, got 200",
    ):
        await assert_api_isolation(MIXED, "get", world, db_session)


async def test_mixed_parent_mutation_is_caught(
    world: TenantWorld, db_session: AsyncSession
) -> None:
    b_id = world.b.records["sections-mixed"]
    with pytest.raises(IsolationViolation, match=r"\(parent_id from A, id from B\) must be 404"):
        await assert_api_action_isolation(MIXED, 0, world, db_session)
    row = (await db_session.execute(select(probe).where(probe.c.id == b_id))).mappings().one()
    assert row["name"] == "touched"  # the leak was real


async def test_mixed_parent_write_behind_a_404_is_caught(
    world: TenantWorld, db_session: AsyncSession
) -> None:
    """The mixed call answers a proper 404, but B's row was already written: still a violation."""
    with pytest.raises(
        IsolationViolation,
        match=r"\(parent_id from A, id from B\): B's record .* changed \(columns \['name'\]\)",
    ):
        await assert_api_action_isolation(MIXED, 1, world, db_session)


async def test_reverse_mix_is_caught(world: TenantWorld, db_session: AsyncSession) -> None:
    """B's parent with A's own child must not be served either (the parent is not A's)."""
    with pytest.raises(
        IsolationViolation,
        match=r"mixed-organization path \(parent_id from B, id from A\) must be 404 for A, got 200",
    ):
        await assert_api_isolation(REVERSE, "get", world, db_session)


async def test_scoped_nested_route_passes_the_mixed_cases(
    world: TenantWorld, db_session: AsyncSession
) -> None:
    """The scoped probe (parent checked, child looked up under it) answers every mix with 404."""
    a_parent = world.a.refs["sections-scoped"].path_params["parent_id"]
    b_id = world.b.records["sections-scoped"]
    mixed = await world.call(
        world.a, "GET /probe/scoped/parents/{parent_id}/items/{id}", parent_id=a_parent, id=b_id
    )
    assert mixed.status_code == 404
    await assert_api_isolation(RESOURCES["scoped"], "get", world, db_session)


def test_mixed_path_values_cover_every_mix() -> None:
    a_parent, b_parent, a_id, b_id, shared = uuid4(), uuid4(), uuid4(), uuid4(), uuid4()
    a_ref, b_ref = (
        RecordRef(a_id, {"parent_id": a_parent}),
        RecordRef(b_id, {"parent_id": b_parent}),
    )
    # One path parameter: nothing to mix (the S0 style and `/files/{id}`).
    assert _mixed_path_values("/items/{item_id}", a_ref, b_ref) == []
    assert _mixed_path_values("/files/{id}", a_ref, b_ref) == []
    assert _mixed_path_values("/parents/{parent_id}/items/{id}", a_ref, b_ref) == [
        ("parent_id from A, id from B", {"parent_id": a_parent, "id": b_id}),
        ("parent_id from B, id from A", {"parent_id": b_parent, "id": a_id}),
    ]
    # The record id need not be in the path (S1-009's `/projects/{project_id}/team/{user_id}`).
    a_team = RecordRef(uuid4(), {"project_id": a_parent, "user_id": a_id})
    b_team = RecordRef(uuid4(), {"project_id": b_parent, "user_id": b_id})
    assert [
        label for label, _ in _mixed_path_values("/p/{project_id}/t/{user_id}", a_team, b_team)
    ] == [
        "project_id from A, user_id from B",
        "project_id from B, user_id from A",
    ]
    # Three parameters: all six mixes; a value both share is not varied.
    a3 = RecordRef(a_id, {"project_id": a_parent, "folder_id": uuid4(), "kind": shared})
    b3 = RecordRef(b_id, {"project_id": b_parent, "folder_id": uuid4(), "kind": shared})
    path3 = "/p/{project_id}/f/{folder_id}/k/{kind}/i/{id}"
    mixes = _mixed_path_values(path3, a3, b3)
    assert len(mixes) == 6
    assert all(values["kind"] == shared for _, values in mixes)
    assert len({tuple(sorted((k, str(v)) for k, v in values.items())) for _, values in mixes}) == 6


# --- Actions ----------------------------------------------------------------------------------


async def test_scoped_action_passes(world: TenantWorld, db_session: AsyncSession) -> None:
    await assert_api_action_isolation(RESOURCES["scoped"], 0, world, db_session)
    await assert_service_action_isolation(RESOURCES["scoped"], 0, world, db_session)


async def test_leaky_api_action_is_caught(world: TenantWorld, db_session: AsyncSession) -> None:
    b_id = world.b.records["sections-leaky"]
    with pytest.raises(IsolationViolation, match="must be 404 for A, got 200"):
        await assert_api_action_isolation(RESOURCES["leaky"], 0, world, db_session)
    row = (await db_session.execute(select(probe).where(probe.c.id == b_id))).mappings().one()
    assert row["name"] == "touched"  # the leak was real


async def test_leaky_service_action_is_caught(world: TenantWorld, db_session: AsyncSession) -> None:
    with pytest.raises(IsolationViolation, match="reached B's record"):
        await assert_service_action_isolation(RESOURCES["leaky"], 0, world, db_session)


async def test_missing_action_index_is_an_error(
    world: TenantWorld, db_session: AsyncSession
) -> None:
    with pytest.raises(ValueError, match="no API action 1"):
        await assert_api_action_isolation(RESOURCES["scoped"], 1, world, db_session)


# --- Route registry: actions, ScopedRoute, ownership ------------------------------------------


_PROOF = "tests/tenancy/test_registry_sections.py::test_scoped_action_passes"


def _probe_routes_app() -> FastAPI:
    app = build_app()

    @app.post("/probe/scoped/create")
    async def create(ctx: CurrentTenant) -> None:
        return None

    @app.get("/probe/public")
    async def public() -> None:
        return None

    return app


def _registered(**overrides: Any) -> list[str]:
    resources = overrides.get(
        "resources", [RESOURCES["scoped"], RESOURCES["leaky"], *PAGED.values()]
    )
    scoped = overrides.get("scoped", [ScopedRoute("POST /probe/scoped/create", _PROOF)])
    globals_ = overrides.get("globals_", {"GET /probe/public": "public probe, no tenant data"})
    return check_route_registry(
        _probe_routes_app(), resources, globals_, {get_tenant_context}, scoped
    )


def test_registry_accepts_actions_and_scoped_routes() -> None:
    assert _registered() == []


def test_scoped_route_with_missing_proof_fails() -> None:
    problems = _registered(
        scoped=[ScopedRoute("POST /probe/scoped/create", "tests/tenancy/test_x.py::test_nope")]
    )
    assert len(problems) == 1
    assert problems[0].startswith("POST /probe/scoped/create: proof ")
    assert "can't import" in problems[0]
    problems = _registered(
        scoped=[
            ScopedRoute(
                "POST /probe/scoped/create",
                "tests/tenancy/test_registry_sections.py::test_does_not_exist",
            )
        ]
    )
    assert problems == [
        "POST /probe/scoped/create: proof 'tests/tenancy/test_registry_sections.py::"
        "test_does_not_exist': 'test_does_not_exist' not found"
    ]


@pytest.mark.parametrize(
    ("proof", "fragment"),
    [
        ("test_scoped_action_passes", "must look like"),
        ("app/main.py::create_app", "must point into tests/"),
        ("tests/tenancy/test_registry_sections.py::build_app", "is not a test function"),
        ("tests/tenancy/test_registry_sections.py::PROBE_HEADER", "is not a test function"),
    ],
)
def test_bad_proofs_are_reported(proof: str, fragment: str) -> None:
    problem = resolve_proof(proof)
    assert problem is not None
    assert fragment in problem


def test_good_proof_resolves_with_param_suffix() -> None:
    assert resolve_proof(_PROOF) is None
    assert resolve_proof(_PROOF + "[x-y]") is None


def test_scoped_route_must_use_the_tenant_context() -> None:
    problems = _registered(
        scoped=[
            ScopedRoute("POST /probe/scoped/create", _PROOF),
            ScopedRoute("GET /probe/public", _PROOF),
        ],
        globals_={},
    )
    assert problems == [
        "GET /probe/public: a SCOPED_ROUTES entry must resolve the tenant context (it does not)"
    ]


def test_stale_and_doubly_registered_scoped_routes() -> None:
    problems = _registered(
        scoped=[
            ScopedRoute("POST /probe/scoped/create", _PROOF),
            ScopedRoute("POST /probe/gone", _PROOF),
        ],
        globals_={
            "GET /probe/public": "public",
            "POST /probe/scoped/create": "also global",
        },
    )
    assert "POST /probe/gone: stale SCOPED_ROUTES entry (no such route)" in problems
    assert (
        "POST /probe/scoped/create: registered both in SCOPED_ROUTES and in GLOBAL_ROUTES"
        in problems
    )


def test_unregistered_action_route_is_reported() -> None:
    bare = TenantResource(
        name="sections-scoped",
        table="_sections_probe",
        create=_create,
        api=ApiOps(
            list="GET /probe/scoped/parents/{parent_id}/items",
            get="GET /probe/scoped/parents/{parent_id}/items/{id}",
        ),
    )
    problems = _registered(resources=[bare, RESOURCES["leaky"], *PAGED.values()])
    assert len(problems) == 1
    assert problems[0].startswith("POST /probe/scoped/items/{id}/touch: unregistered route")


def test_two_resources_may_not_own_one_route() -> None:
    twin = TenantResource(
        name="twin",
        table="_sections_probe",
        create=_create,
        api=ApiOps(list="GET /probe/scoped/paged"),
    )
    problems = _registered(
        resources=[RESOURCES["scoped"], RESOURCES["leaky"], *PAGED.values(), twin]
    )
    assert problems == [
        "GET /probe/scoped/paged: registered by several resources' ApiOps "
        "['sections-paged-scoped', 'twin']"
    ]


# --- Table registry: shared tables ------------------------------------------------------------


def test_resources_may_share_a_table_if_they_agree() -> None:
    metadata = MetaData()
    Table("organizations", metadata, Column("id", Uuid, primary_key=True))
    from sqlalchemy import ForeignKey

    Table(
        "projects",
        metadata,
        Column("id", Uuid, primary_key=True),
        Column("organization_id", Uuid, ForeignKey("organizations.id"), nullable=False, index=True),
    )
    root = TenantResource(name="org", table="organizations", create=_create, org_column="id")
    project = TenantResource(name="project", table="projects", create=_create)
    overview = TenantResource(name="project_overview", table="projects", create=_create)
    tables = set(metadata.tables)
    assert check_table_registry(metadata, tables, [root, project, overview], {}) == []
    odd = TenantResource(name="odd", table="projects", create=_create, id_column="other")
    assert check_table_registry(metadata, tables, [root, project, odd], {}) == [
        "projects: resources 'project' and 'odd' disagree on org_column/id_column"
    ]


# --- Section discovery and merging ------------------------------------------------------------


_GOOD_SECTION = """
from tests.tenancy.spec import ScopedRoute
RESOURCES = []
GLOBAL_TABLES = {{"{table}": "fake"}}
GLOBAL_ROUTES = {{"GET {route}": "fake"}}
SCOPED_ROUTES = [ScopedRoute("POST {route}", "tests/x.py::test_x")]
"""


@pytest.fixture
def fake_sections(tmp_path: Path) -> Iterator[str]:
    """A throwaway sections package `fake_sections_<id>` on sys.path."""
    name = f"fake_sections_{uuid4().hex[:8]}"
    pkg = tmp_path / name
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    sys.path.insert(0, str(tmp_path))
    try:
        yield name
    finally:
        sys.path.remove(str(tmp_path))
        for mod in [m for m in sys.modules if m == name or m.startswith(name + ".")]:
            del sys.modules[mod]


def _write(package: str, module: str, body: str) -> None:
    base = Path(next(p for p in sys.path if (Path(p) / package).is_dir()))
    (base / package / f"{module}.py").write_text(textwrap.dedent(body))


def test_new_section_file_is_discovered(fake_sections: str) -> None:
    _write(fake_sections, "files_core", _GOOD_SECTION.format(table="files", route="/a"))
    _write(fake_sections, "contacts", _GOOD_SECTION.format(table="contacts", route="/b"))
    sections = load_sections(fake_sections)
    assert [s.__name__.rsplit(".", 1)[-1] for s in sections] == ["contacts", "files_core"]
    merged = merge_sections(sections)
    assert merged.problems == []
    assert merged.global_tables == {"contacts": "fake", "files": "fake"}
    assert set(merged.global_routes) == {"GET /a", "GET /b"}
    assert [s.route for s in merged.scoped_routes] == ["POST /b", "POST /a"]


def test_duplicate_keys_across_sections_fail(fake_sections: str) -> None:
    _write(fake_sections, "one", _GOOD_SECTION.format(table="shared", route="/same"))
    _write(fake_sections, "two", _GOOD_SECTION.format(table="shared", route="/same"))
    merged = merge_sections(load_sections(fake_sections))
    assert merged.problems == [
        "global table 'shared' is registered twice (one, two)",
        "route 'GET /same' is registered twice (one, two)",
        "route 'POST /same' is registered twice (one, two)",
    ]


def test_global_and_scoped_route_in_two_sections_collide(fake_sections: str) -> None:
    _write(fake_sections, "one", _GOOD_SECTION.format(table="t1", route="/x"))
    _write(
        fake_sections,
        "two",
        """
        RESOURCES = []
        GLOBAL_TABLES = {}
        GLOBAL_ROUTES = {"post  /x": "lower-case method, same route"}
        SCOPED_ROUTES = []
        """,
    )
    merged = merge_sections(load_sections(fake_sections))
    assert merged.problems == ["route 'POST /x' is registered twice (one, two)"]


def test_duplicate_resource_names_fail(fake_sections: str) -> None:
    body = """
    from tests.tenancy.spec import TenantResource
    async def _c(world, org, db):
        raise AssertionError
    RESOURCES = [TenantResource(name="thing", table="things", create=_c)]
    GLOBAL_TABLES = {}
    GLOBAL_ROUTES = {}
    SCOPED_ROUTES = []
    """
    _write(fake_sections, "a_one", body)
    _write(fake_sections, "b_two", body)
    merged = merge_sections(load_sections(fake_sections))
    assert merged.problems == ["resource 'thing' is registered twice (a_one, b_two)"]
    assert [r.name for r in merged.resources] == ["thing"]


def test_section_missing_a_name_is_reported(fake_sections: str) -> None:
    _write(fake_sections, "partial", "RESOURCES = []\nGLOBAL_TABLES = {}\n")
    merged = merge_sections(load_sections(fake_sections))
    assert merged.problems == [
        "section 'partial' does not export ['GLOBAL_ROUTES', 'SCOPED_ROUTES']"
    ]


def test_real_sections_package_has_core() -> None:
    names = [s.__name__.rsplit(".", 1)[-1] for s in load_sections()]
    assert "core" in names
