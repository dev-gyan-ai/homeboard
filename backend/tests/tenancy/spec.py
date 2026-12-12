"""Types for tenancy registry entries. Section files (`tests/tenancy/sections/*.py`) import them
from here (or from `tests.tenancy.registry`, which re-exports them)."""

from __future__ import annotations

import builtins
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld

Op = Literal["list", "get", "update", "delete"]
OPS: tuple[Op, ...] = ("get", "list", "update", "delete")


@dataclass(frozen=True)
class RecordRef:
    """A sample row that lives under a parent, e.g. a file in a project. Route templates are
    filled from `{"id": id, **path_params}`, e.g. `GET /api/v1/projects/{project_id}/files`."""

    id: UUID
    path_params: dict[str, UUID] = field(default_factory=dict)


ServiceList = Callable[[TenantContext, AsyncSession], Awaitable[Sequence[Any] | Any]]
ServiceById = Callable[[TenantContext, AsyncSession, UUID], Awaitable[Any]]
CreateRow = Callable[["TenantWorld", "OrgHandle", AsyncSession], Awaitable[UUID | RecordRef]]


@dataclass(frozen=True)
class ServiceOps:
    """Each callable takes `(ctx, session[, id])` and calls the real service function. A list
    may return a sequence or a page object with `.items`. `actions` are other id-addressed
    service calls (complete, rotate, link...): B's id must be not found, A's own must work."""

    list: ServiceList | None = None
    get: ServiceById | None = None
    update: ServiceById | None = None
    delete: ServiceById | None = None
    actions: tuple[ServiceById, ...] = ()


@dataclass(frozen=True)
class ApiAction:
    """An id-addressed route that is not a plain get/update/delete, e.g.
    `ApiAction("POST /api/v1/projects/{id}/status", lambda: {"status": "in_progress"})`."""

    route: str
    body: Callable[[], dict[str, Any]] | None = None


@dataclass(frozen=True)
class ApiOps:
    """`"METHOD /path/{param}"` templates with the full served path, as `harness.app_routes`
    lists it. A template with one path parameter (whatever its name) receives the record id;
    with several, they are filled from the record's `RecordRef` (`id` plus `path_params`), and
    every by-id route with several is also called with each mix of A's and B's values (A's
    parent with B's child and the reverse), which must be a 404 that leaves B's row alone."""

    list: str | None = None
    get: str | None = None
    update: tuple[str, Callable[[], dict[str, Any]]] | None = None  # (template, valid body)
    delete: str | None = None
    actions: tuple[ApiAction, ...] = ()
    # When set, the record id travels in this request header instead of a path parameter (the
    # routes then take none). Used for the tenant root, selected by `X-Organization-Id`.
    id_header: str | None = None

    def route_keys(self) -> builtins.list[str]:
        keys = [self.list, self.get, self.update[0] if self.update else None, self.delete]
        keys += [action.route for action in self.actions]
        return [k for k in keys if k is not None]


@dataclass(frozen=True)
class TenantResource:
    name: str  # test id, e.g. "membership"; unique across all sections
    table: str  # SQL table name; several resources may share one table
    create: CreateRow  # makes one row owned by the org and returns its id (or a RecordRef)
    org_column: str = "organization_id"  # "id" only for the tenant root table (organizations)
    id_column: str = "id"  # primary key used to snapshot the row
    service: ServiceOps | None = None
    api: ApiOps | None = None
    no_access_path_reason: str | None = None  # required when service and api are both None
    nullable_reason: str | None = None  # required when `org_column` is nullable


@dataclass(frozen=True)
class ScopedRoute:
    """A tenant route that is not a get/list/update/delete/action of one record: a create, a
    link, an aggregate. Accepted only if the route resolves the tenant context and `proof` (a
    pytest node id, `tests/<path>.py::test_name`) names an existing test that shows A's user
    acting on B's ids gets 404 and B's rows are unchanged."""

    route: str
    proof: str
