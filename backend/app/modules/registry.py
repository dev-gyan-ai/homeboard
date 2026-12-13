"""The one list of Sprint 1+ domain-module routers, OpenAPI tags and jobs (S1-001).

Frozen after S1-001: a later ticket adds routes, models and jobs only inside its own module
(`router.py` or a sub-router it includes, `models.py`, `jobs.py`). The S0 routers (auth, orgs,
system, jobs, dev) keep their own wiring in `app/main.py`.

- `V1_MODULE_ROUTERS` are included into the `/api/v1` router (CSRF-protected) without a prefix;
  each module declares its own full paths.
- `PUBLIC_V1_ROUTERS` are included into `/api/v1/public` WITHOUT the CSRF dependency: no cookies,
  no TenantContext (each route is a GLOBAL_ROUTES entry in the tenancy registry, with a reason).
"""

from collections.abc import Mapping

from fastapi import APIRouter

from app.core.jobs import JobSpec
from app.modules.catalog import jobs as catalog_jobs
from app.modules.catalog.router import router as catalog_router
from app.modules.contacts import jobs as contacts_jobs
from app.modules.contacts.router import router as contacts_router
from app.modules.dashboard import jobs as dashboard_jobs
from app.modules.dashboard.router import router as dashboard_router
from app.modules.estimates import jobs as estimates_jobs
from app.modules.estimates.router import router as estimates_router
from app.modules.files import jobs as files_jobs
from app.modules.files.router import router as files_router
from app.modules.leads import jobs as leads_jobs
from app.modules.leads.lead_forms.public_router import router as lead_forms_public_router
from app.modules.leads.router import router as leads_router
from app.modules.projects import jobs as projects_jobs
from app.modules.projects.router import router as projects_router
from app.modules.seeding import jobs as seeding_jobs
from app.modules.seeding.router import router as seeding_router

V1_MODULE_ROUTERS: tuple[APIRouter, ...] = (
    contacts_router,
    leads_router,
    projects_router,
    files_router,
    dashboard_router,
    catalog_router,
    estimates_router,
    seeding_router,
)

PUBLIC_V1_ROUTERS: tuple[APIRouter, ...] = (lead_forms_public_router,)

# Empty routers create no tags, so these declarations are what makes every module visible in the
# OpenAPI document from the first merge (S1-001 AC4).
MODULE_TAGS: list[dict[str, str]] = [
    {"name": "contacts", "description": "People and companies: clients, prospects, subs, vendors"},
    {"name": "leads", "description": "Lead pipeline, activity, follow-ups and lead forms"},
    {"name": "projects", "description": "Projects (jobs), their people and overview"},
    {"name": "files", "description": "Project files, folders, previews and photos"},
    {"name": "dashboard", "description": "Builder dashboard summaries"},
    {"name": "catalog", "description": "Cost codes and catalog items"},
    {"name": "estimates", "description": "Estimates, versions and templates"},
    {"name": "seeding", "description": "Starter packs"},
    {"name": "public", "description": "Unauthenticated public endpoints (no cookies, no CSRF)"},
]


def merge_jobs(*sources: Mapping[str, JobSpec]) -> dict[str, JobSpec]:
    """Merge job maps; a name registered twice raises `RuntimeError` (at import time)."""
    merged: dict[str, JobSpec] = {}
    for source in sources:
        for name, spec in source.items():
            if name in merged:
                raise RuntimeError(f"job {name!r} is registered twice")
            merged[name] = spec
    return merged


MODULE_JOBS: dict[str, JobSpec] = merge_jobs(
    contacts_jobs.JOBS,
    leads_jobs.JOBS,
    projects_jobs.JOBS,
    files_jobs.JOBS,
    dashboard_jobs.JOBS,
    catalog_jobs.JOBS,
    estimates_jobs.JOBS,
    seeding_jobs.JOBS,
)
