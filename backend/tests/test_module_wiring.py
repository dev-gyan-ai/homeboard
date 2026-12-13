"""S1-001 AC4: the Sprint 1 module packages are wired into the API, OpenAPI, migration
discovery and the job registry, so later tickets add files only inside their own module."""

import importlib

import pytest
from fastapi import APIRouter, FastAPI
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app import main
from app.core.config import Settings
from app.core.csrf import verify_csrf
from app.core.jobs import JobContext, JobSpec
from app.jobs.registry import AUTH_JOBS, JOBS
from app.modules import registry
from app.modules.leads.lead_forms.public_router import router as public_router
from tests.helpers.client import ApiClient
from tests.tenancy.harness import app_routes, route_uses_tenant_context
from tests.tenancy.registry import TENANT_DEPENDENCIES

MODULES = ("contacts", "leads", "projects", "files", "dashboard")
S2_MODULES = ("catalog", "estimates", "seeding")


@pytest.fixture
def no_global_setup(monkeypatch: pytest.MonkeyPatch) -> None:
    """Logging and Sentry setup are global side effects; skip them when building an app."""
    monkeypatch.setattr(main, "configure_logging", lambda _settings: None)
    monkeypatch.setattr(main, "init_sentry", lambda _settings: False)


def test_openapi_lists_every_module_tag(app: FastAPI) -> None:
    tags = {tag["name"] for tag in app.openapi().get("tags", [])}
    assert {*MODULES, *S2_MODULES, "public"} <= tags


def test_module_routers_are_included(app: FastAPI) -> None:
    assert len(registry.V1_MODULE_ROUTERS) == len(MODULES) + len(S2_MODULES)
    for router, module in zip(registry.V1_MODULE_ROUTERS, (*MODULES, *S2_MODULES), strict=True):
        assert router.tags == [module]
        assert router.prefix == ""  # modules declare their own full paths


def test_operation_ids_are_unique(app: FastAPI) -> None:
    ids = [
        op["operationId"]
        for path in app.openapi()["paths"].values()
        for op in path.values()
        if isinstance(op, dict) and "operationId" in op
    ]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("module", MODULES)
def test_module_package_layout(module: str) -> None:
    for part in ("models", "schemas", "service", "router", "jobs"):
        importlib.import_module(f"app.modules.{module}.{part}")
    jobs = importlib.import_module(f"app.modules.{module}.jobs")
    # S1-013: files declares its media job; every other module has none yet
    assert set(jobs.JOBS) == ({"files.generate_media"} if module == "files" else set())


def test_models_registry_imports_every_module() -> None:
    import app.models_registry as models_registry

    for module in (*MODULES, *S2_MODULES, "orgs", "auth", "audit"):
        assert getattr(models_registry, f"{module}_models").__name__ == (
            f"app.modules.{module}.models"
        )


def test_sub_router_stubs_are_included() -> None:
    from app.modules.files import router_folders, router_media
    from app.modules.files.router import router as files_router
    from app.modules.projects import router_overview, router_people
    from app.modules.projects.router import router as projects_router

    for parent, children in (
        (projects_router, (router_people.router, router_overview.router)),
        (files_router, (router_folders.router, router_media.router)),
    ):
        for child in children:
            assert child.tags == parent.tags


async def test_public_routes_are_mounted_without_csrf_or_tenant(
    no_global_setup: None, settings: Settings
) -> None:
    """A route a ticket declares in `lead_forms/public_router.py` is served under
    `/api/v1/public/...`, accepts an unsafe request with no CSRF token and no cookies, and does
    not resolve a tenant."""

    class Ping(BaseModel):
        ok: bool

    before = list(public_router.routes)

    @public_router.post("/lead-forms/{public_key}/wiring-probe")
    async def wiring_probe(public_key: str) -> Ping:
        return Ping(ok=True)

    try:
        app = main.create_app(settings)
        routes = app_routes(app)
        public = {k: r for k, r in routes.items() if "/v1/public/" in k}
        # S1-006 serves its own public routes here too; the probe must be among them.
        assert "POST /api/v1/public/lead-forms/{public_key}/wiring-probe" in public
        for route in public.values():
            assert route.path.startswith("/api/v1/public/")
            assert not route_uses_tenant_context(route, {verify_csrf})
            assert not route_uses_tenant_context(route, TENANT_DEPENDENCIES)
        # Every other /api/v1 route still carries the CSRF dependency.
        v1 = [r for k, r in routes.items() if " /api/v1/" in k and k not in public]
        assert v1
        assert all(route_uses_tenant_context(r, {verify_csrf}) for r in v1)
        async with ApiClient(app, auto_csrf=False) as c:
            response = await c.post("/api/v1/public/lead-forms/abc/wiring-probe")
        assert response.status_code == 200
        assert response.json() == {"ok": True}
    finally:
        public_router.routes.pop()
    assert public_router.routes == before


def test_every_v1_public_router_entry_is_an_apirouter() -> None:
    assert (public_router,) == registry.PUBLIC_V1_ROUTERS
    assert all(isinstance(r, APIRouter) for r in registry.PUBLIC_V1_ROUTERS)


async def _handler(payload: BaseModel, ctx: JobContext) -> None:
    return None


class _Payload(BaseModel):
    organization_id: str


def test_duplicate_job_names_raise() -> None:
    spec = JobSpec(_Payload, _handler)
    assert registry.merge_jobs({"files.a": spec}, {"files.b": spec}) == {
        "files.a": spec,
        "files.b": spec,
    }
    with pytest.raises(RuntimeError, match="registered twice"):
        registry.merge_jobs({"files.a": spec}, {"files.a": spec})


def test_job_registry_merges_auth_and_modules() -> None:
    assert set(AUTH_JOBS) <= set(JOBS)
    assert set(registry.MODULE_JOBS) <= set(JOBS)
    assert all("." in name for name in JOBS)  # `<module>.<verb>`


def test_sprint2_module_packages_are_wired() -> None:
    """S2-001 AC5: catalog, estimates and seeding packages exist, with empty job maps and stub
    sub-routers named for the ticket that fills them."""
    for module in ("catalog", "estimates", "seeding"):
        for part in ("models", "router", "jobs"):
            importlib.import_module(f"app.modules.{module}.{part}")
        assert importlib.import_module(f"app.modules.{module}.jobs").JOBS == {}
    for sub in (
        "catalog.cost_codes",
        "catalog.items",
        "estimates.header",
        "estimates.lines",
        "estimates.catalog_lines",
        "estimates.versions",
        "estimates.templates",
        "estimates.listing",
    ):
        router = importlib.import_module(f"app.modules.{sub}.router").router
        assert router.tags == [sub.split(".")[0]]
    for sub in ("catalog.cost_codes", "catalog.items", "estimates.header", "estimates.lines"):
        importlib.import_module(f"app.modules.{sub}.models")
        importlib.import_module(f"app.modules.{sub}.service")
    importlib.import_module("app.modules.estimates.lines.fields")
    importlib.import_module("app.modules.catalog.cost_codes.sorting")


async def test_refresh_totals_unknown_estimate_is_not_found(db_session: AsyncSession) -> None:
    """S2-006 replaced the S2-001 no-op: an estimate that does not exist is a 404."""
    from uuid import uuid4

    from app.core.errors import NotFoundError
    from app.modules.estimates.totals import refresh_totals

    with pytest.raises(NotFoundError):
        await refresh_totals(db_session, organization_id=uuid4(), estimate_id=uuid4())


def test_sprint2_enums_are_frozen() -> None:
    from app.modules.catalog.enums import CostType
    from app.modules.estimates.enums import EstimateStatus, LineType, OwnerType

    assert [e.value for e in CostType] == [
        "labor",
        "material",
        "subcontractor",
        "equipment",
        "other",
    ]
    assert [e.value for e in EstimateStatus] == ["draft", "sent", "accepted", "superseded"]
    assert [e.value for e in LineType] == ["standard", "allowance", "optional", "alternate"]
    assert [e.value for e in OwnerType] == ["lead", "project"]
