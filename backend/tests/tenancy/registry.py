"""The tenancy registry: every table and every route is either tenant-scoped (with an isolation
test) or explicitly global (with a reason).

RULE FOR EVERY TICKET: a new table or route is registered in the same PR, or the coverage tests
in `tests/tenancy/test_registry_coverage.py` fail.

Entries live in section files, one per module area: `tests/tenancy/sections/<module>_<area>.py`
(S0's entries are in `sections/core.py`). A ticket adds its own section file and never edits this
file or another ticket's section. Each section exports the four standard names:

- `RESOURCES: list[TenantResource]`: a tenant-owned table, how to create one sample row for an
  organization, and the service functions and API routes (get, list, update, delete, actions)
  that reach it. The isolation suite calls each of them as organization A against B's row.
- `GLOBAL_TABLES: dict[str, str]` / `GLOBAL_ROUTES: dict[str, str]`: tables and routes that hold
  no organization data, with a reason a reviewer can check (every public route goes here).
- `SCOPED_ROUTES: list[ScopedRoute]`: tenant routes with no single target record (creates,
  aggregates), each with the pytest node id of its isolation proof.

Sections are discovered automatically; a resource name, table/route key or scoped route that two
sections both register is a coverage failure (`SECTION_PROBLEMS`).
"""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from types import ModuleType
from typing import Any

from app.core.tenancy import get_tenant_context
from tests.tenancy.spec import (
    OPS,
    ApiAction,
    ApiOps,
    CreateRow,
    Op,
    RecordRef,
    ScopedRoute,
    ServiceById,
    ServiceList,
    ServiceOps,
    TenantResource,
)

__all__ = [
    "GLOBAL_ROUTES",
    "GLOBAL_TABLES",
    "OPS",
    "SCOPED_ROUTES",
    "SECTIONS_PACKAGE",
    "SECTION_NAMES",
    "SECTION_PROBLEMS",
    "TENANT_DEPENDENCIES",
    "TENANT_RESOURCES",
    "ApiAction",
    "ApiOps",
    "CreateRow",
    "MergedRegistry",
    "Op",
    "RecordRef",
    "ScopedRoute",
    "ServiceById",
    "ServiceList",
    "ServiceOps",
    "TenantResource",
    "load_sections",
    "merge_sections",
]

SECTIONS_PACKAGE = "tests.tenancy.sections"
SECTION_NAMES = ("RESOURCES", "GLOBAL_TABLES", "GLOBAL_ROUTES", "SCOPED_ROUTES")

# Route dependencies that mean "this route resolves a tenant". S0-007's `require_permission`,
# S1-001's `require_any_permission` and `BuilderTenant` (`require_app_access`) are all built on
# `get_tenant_context`, so the recursive walk finds them without being listed here.
TENANT_DEPENDENCIES: set[Callable[..., Any]] = {get_tenant_context}


@dataclass
class MergedRegistry:
    resources: list[TenantResource] = field(default_factory=list)
    global_tables: dict[str, str] = field(default_factory=dict)
    global_routes: dict[str, str] = field(default_factory=dict)
    scoped_routes: list[ScopedRoute] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def load_sections(package: str = SECTIONS_PACKAGE) -> list[ModuleType]:
    """Every module directly inside `package`, sorted by name (deterministic test order)."""
    pkg = importlib.import_module(package)
    names = sorted(info.name for info in pkgutil.iter_modules(pkg.__path__) if not info.ispkg)
    return [importlib.import_module(f"{package}.{name}") for name in names]


def _route_key(key: str) -> str:
    method, _, path = key.strip().partition(" ")
    return f"{method.upper()} {path.strip()}"


def merge_sections(sections: Sequence[ModuleType]) -> MergedRegistry:
    """Concatenate the sections' entries. Problems (reported by the coverage test): a section
    missing one of the four names, or a key registered twice (by two sections or one)."""
    merged = MergedRegistry()
    owner: dict[tuple[str, str], str] = {}

    def _claim(kind: str, key: str, section: str) -> bool:
        previous = owner.get((kind, key))
        if previous is not None:
            merged.problems.append(f"{kind} {key!r} is registered twice ({previous}, {section})")
            return False
        owner[(kind, key)] = section
        return True

    for module in sections:
        section = module.__name__.rsplit(".", 1)[-1]
        missing = [name for name in SECTION_NAMES if not hasattr(module, name)]
        if missing:
            merged.problems.append(f"section {section!r} does not export {missing}")
            continue
        for resource in module.RESOURCES:
            if _claim("resource", resource.name, section):
                merged.resources.append(resource)
        for table, reason in module.GLOBAL_TABLES.items():
            if _claim("global table", table, section):
                merged.global_tables[table] = reason
        for route, reason in module.GLOBAL_ROUTES.items():
            if _claim("route", _route_key(route), section):
                merged.global_routes[route] = reason
        for scoped in module.SCOPED_ROUTES:
            if _claim("route", _route_key(scoped.route), section):
                merged.scoped_routes.append(scoped)
    return merged


_MERGED = merge_sections(load_sections())

TENANT_RESOURCES: list[TenantResource] = _MERGED.resources
GLOBAL_TABLES: dict[str, str] = _MERGED.global_tables
GLOBAL_ROUTES: dict[str, str] = _MERGED.global_routes
SCOPED_ROUTES: list[ScopedRoute] = _MERGED.scoped_routes
SECTION_PROBLEMS: list[str] = _MERGED.problems
