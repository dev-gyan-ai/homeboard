"""S1-014: the dashboard routes. Read-only aggregates, no tables of their own."""

from __future__ import annotations

from tests.tenancy.spec import ScopedRoute, TenantResource

PROOF = "tests/dashboard/test_dashboard_isolation.py::test_two_orgs_never_mix"

RESOURCES: list[TenantResource] = []
GLOBAL_TABLES: dict[str, str] = {}
GLOBAL_ROUTES: dict[str, str] = {}
SCOPED_ROUTES: list[ScopedRoute] = [
    ScopedRoute("GET /api/v1/dashboard/leads-summary", proof=PROOF),
    ScopedRoute("GET /api/v1/dashboard/follow-ups", proof=PROOF),
    ScopedRoute("GET /api/v1/dashboard/active-jobs", proof=PROOF),
    ScopedRoute("GET /api/v1/dashboard/getting-started", proof=PROOF),
]
