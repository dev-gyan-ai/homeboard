"""Estimate groups and lines tenancy section (S2-001: empty; S2-006 fills it)."""

from __future__ import annotations

from tests.tenancy.spec import ScopedRoute, TenantResource

RESOURCES: list[TenantResource] = []
GLOBAL_TABLES: dict[str, str] = {}
GLOBAL_ROUTES: dict[str, str] = {}
SCOPED_ROUTES: list[ScopedRoute] = []
