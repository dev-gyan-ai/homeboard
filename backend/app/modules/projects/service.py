"""Projects services (S1-008): `ctx: TenantContext` first, `ctx.require(...)` before anything else.

Public interface for other modules (AC11): `require_visible_project` (the single "may this user
see this project" check), `visible_projects_clause` (SQL predicate for cross-project queries),
`get_project`, `list_active_jobs`, `org_has_projects`, and the team-row helpers used by S1-009.

Visibility: a project is visible when it belongs to `ctx.organization_id`, is not archived, and
the caller holds `projects.view_all` or holds `projects.view_assigned` and is on its team.
Anything else (missing, archived, another organization's, not assigned) is a 404, never a 403.
Write permission (`projects.manage`) is checked before the lookup, so a write without it is a 403.
"""

from collections.abc import Collection, Iterable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Select,
    and_,
    delete,
    exists,
    false,
    func,
    literal,
    select,
    true,
    tuple_,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, ConflictError, ErrorDetail, NotFoundError
from app.core.ids import uuid7
from app.core.pagination import (
    DEFAULT_LIMIT,
    cursor_datetime,
    cursor_uuid,
    decode_cursor,
    encode_cursor,
)
from app.core.permissions import Perm
from app.core.tenancy import TenantContext
from app.core.text import has_forbidden_characters
from app.modules.audit import service as audit
from app.modules.orgs import service as orgs
from app.modules.projects import service_people
from app.modules.projects.models import (
    NUMBER_UNIQUE_INDEX,
    ContractType,
    Project,
    ProjectNumberSequence,
    ProjectStatus,
    ProjectTeamMember,
)
from app.modules.projects.schemas import (
    SEARCH_MAX,
    Address,
    ProjectCreate,
    ProjectOut,
    ProjectPage,
    ProjectPeopleSummary,
    ProjectRef,
    ProjectRefOut,
    ProjectUpdate,
)

PROJECT_NOT_FOUND = "Project not found."
VIEW_PERMS = (Perm.PROJECTS_VIEW_ALL, Perm.PROJECTS_VIEW_ASSIGNED)
DEFAULT_STATUSES: frozenset[ProjectStatus] = frozenset(ProjectStatus) - {ProjectStatus.CLOSED}
NUMBER_ATTEMPTS = 50
ENTITY = "project"


# --- Visibility ---------------------------------------------------------------------------------


def _visibility_clause(ctx: TenantContext, *, include_archived: bool) -> ColumnElement[bool]:
    if ctx.has(Perm.PROJECTS_VIEW_ALL):
        access: ColumnElement[bool] = true()
    elif ctx.has(Perm.PROJECTS_VIEW_ASSIGNED):
        access = exists().where(
            ProjectTeamMember.organization_id == ctx.organization_id,
            ProjectTeamMember.project_id == Project.id,
            ProjectTeamMember.user_id == ctx.user_id,
        )
    else:
        return false()
    conditions = [Project.organization_id == ctx.organization_id, access]
    if not include_archived:
        conditions.append(Project.deleted_at.is_(None))
    return and_(*conditions)


def visible_projects_clause(ctx: TenantContext) -> ColumnElement[bool]:
    """SQL predicate on `Project`: in the caller's organization, not archived, and visible to the
    caller (`view_all`, or `view_assigned` plus a team row). Neither permission: `false()`."""
    return _visibility_clause(ctx, include_archived=False)


def visible_project_ids_select(
    ctx: TenantContext, *, include_archived: bool = False
) -> Select[tuple[UUID]]:
    """`SELECT projects.id` for the projects visible to `ctx` (same rule as
    `visible_projects_clause`; archived ones only with `include_archived`). Other modules embed it
    as `project_id IN (...)`."""
    stmt: Select[tuple[UUID]] = select(Project.id)
    return stmt.where(_visibility_clause(ctx, include_archived=include_archived))


async def require_visible_project(
    db: AsyncSession, ctx: TenantContext, project_id: UUID
) -> ProjectRef:
    """The project if the caller may see it; `NotFoundError` if it is missing, archived, in
    another organization or not visible to the caller (including callers with no project view
    permission). The single check other modules (files, dashboard) use."""
    row = (
        await db.execute(
            select(Project.id, Project.name, Project.number, Project.status).where(
                Project.id == project_id, visible_projects_clause(ctx)
            )
        )
    ).one_or_none()
    if row is None:
        raise NotFoundError(PROJECT_NOT_FOUND)
    return ProjectRef(id=row.id, name=row.name, number=row.number, status=ProjectStatus(row.status))


# --- Output -------------------------------------------------------------------------------------


def _money_str(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:.2f}"


def _to_out(project: Project, ctx: TenantContext, people: ProjectPeopleSummary) -> ProjectOut:
    data: dict[str, Any] = {
        "id": project.id,
        "number": project.number,
        "name": project.name,
        "address": Address(
            street=project.street,
            city=project.city,
            state=project.state,
            postal_code=project.postal_code,
        ),
        "contract_type": ContractType(project.contract_type) if project.contract_type else None,
        "start_date": project.start_date,
        "projected_completion_date": project.projected_completion_date,
        "status": ProjectStatus(project.status),
        "status_changed_at": project.status_changed_at,
        "created_at": project.created_at,
        "people": people,
    }
    if ctx.has(Perm.FINANCIALS_VIEW):  # AC9: otherwise the key stays unset (absent in JSON)
        data["contract_value"] = project.contract_value
    return ProjectOut(**data)


async def _outs(
    db: AsyncSession, ctx: TenantContext, projects: Sequence[Project]
) -> list[ProjectOut]:
    people = await service_people.summaries_for(db, ctx, [p.id for p in projects])
    return [_to_out(p, ctx, people[p.id]) for p in projects]


# --- Numbering ----------------------------------------------------------------------------------


def _number_taken(number: str) -> BusinessRuleError:
    return BusinessRuleError(
        "This project number is already used.",
        details=[
            ErrorDetail(
                field="body.number",
                code="number_taken",
                message=f"Project number {number} is already used.",
            )
        ],
    )


def _is_number_conflict(exc: IntegrityError) -> bool:
    orig = exc.orig
    for candidate in (getattr(orig, "__cause__", None), orig):
        name = getattr(candidate, "constraint_name", None)
        if name:
            return bool(name == NUMBER_UNIQUE_INDEX)
    return NUMBER_UNIQUE_INDEX in str(orig)


async def _flush_in_savepoint(db: AsyncSession, project: Project) -> bool:
    """Flush `project` inside a savepoint. False when the number index rejected it (the
    savepoint is rolled back; the outer transaction stays usable)."""
    try:
        async with db.begin_nested():
            db.add(project)
            await db.flush()
    except IntegrityError as exc:
        if _is_number_conflict(exc):
            return False
        raise
    return True


async def _next_auto_number(db: AsyncSession, organization_id: UUID) -> str:
    """Atomically bump the organization's counter. The upsert locks the counter row until the
    transaction ends, so concurrent creators in one organization take turns."""
    stmt = (
        pg_insert(ProjectNumberSequence)
        .values(organization_id=organization_id, last_value=1)
        .on_conflict_do_update(
            index_elements=[ProjectNumberSequence.organization_id],
            set_={"last_value": ProjectNumberSequence.last_value + 1},
        )
        .returning(ProjectNumberSequence.last_value)
    )
    value = (await db.execute(stmt)).scalar_one()
    return f"P-{value:04d}"


async def _number_exists(db: AsyncSession, organization_id: UUID, number: str) -> bool:
    found = await db.scalar(
        select(
            exists().where(
                Project.organization_id == organization_id,
                func.lower(Project.number) == func.lower(number),
            )
        )
    )
    return bool(found)


async def _insert_project(db: AsyncSession, ctx: TenantContext, data: ProjectCreate) -> Project:
    address = data.address or Address()

    def build(number: str) -> Project:
        return Project(
            id=uuid7(),
            organization_id=ctx.organization_id,
            number=number,
            name=data.name,
            street=address.street,
            city=address.city,
            state=address.state,
            postal_code=address.postal_code,
            contract_type=data.contract_type.value if data.contract_type else None,
            contract_value=data.contract_value,
            start_date=data.start_date,
            projected_completion_date=data.projected_completion_date,
            status=ProjectStatus.PRE_CONSTRUCTION.value,
            status_changed_by_user_id=ctx.user_id,
            created_by_user_id=ctx.user_id,
        )

    if data.number is not None:
        project = build(data.number)
        if not await _flush_in_savepoint(db, project):
            raise _number_taken(data.number)
        return project
    for _ in range(NUMBER_ATTEMPTS):
        number = await _next_auto_number(db, ctx.organization_id)
        if await _number_exists(db, ctx.organization_id, number):
            continue  # a user typed this number earlier: take the next one
        project = build(number)
        if await _flush_in_savepoint(db, project):
            return project
    raise ConflictError("Couldn't assign a project number. Type one in and try again.")


# --- Writes -------------------------------------------------------------------------------------


async def _audit(
    db: AsyncSession,
    ctx: TenantContext,
    action: str,
    project_id: UUID,
    metadata: dict[str, Any],
    ip: str | None,
    user_agent: str | None,
) -> None:
    await audit.record(
        db,
        action=action,
        actor_user_id=ctx.user_id,
        organization_id=ctx.organization_id,
        entity_type=ENTITY,
        entity_id=project_id,
        ip=ip,
        user_agent=user_agent,
        metadata=metadata,
    )


async def _load_for_write(db: AsyncSession, ctx: TenantContext, project_id: UUID) -> Project:
    """The visible project, locked (`FOR UPDATE`) so audit rows record the true old values."""
    project = (
        await db.execute(
            select(Project)
            .where(Project.id == project_id, visible_projects_clause(ctx))
            .with_for_update(of=Project)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if project is None:
        raise NotFoundError(PROJECT_NOT_FOUND)
    return project


async def create_project(
    db: AsyncSession,
    ctx: TenantContext,
    data: ProjectCreate,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> ProjectOut:
    """`projects.manage`. Saves the project as Pre-construction with the next `P-0001`-style
    number when none is given, adds the creator to its team and audits a contract value, in one
    transaction. Setting a contract value also needs `financials.view`."""
    ctx.require(Perm.PROJECTS_MANAGE)
    if data.contract_value is not None:
        ctx.require(Perm.FINANCIALS_VIEW)
    try:
        # The creator's membership is locked before anything else (S1-015 lock order), so a
        # concurrent removal can't leave their team row behind.
        if ctx.user_id not in await orgs.lock_team_members(db, ctx, [ctx.user_id]):
            raise NotFoundError(PROJECT_NOT_FOUND)
        project = await _insert_project(db, ctx, data)
        db.add(
            ProjectTeamMember(
                id=uuid7(),
                organization_id=ctx.organization_id,
                project_id=project.id,
                user_id=ctx.user_id,
                added_by_user_id=ctx.user_id,
            )
        )
        if project.contract_value is not None:
            await _audit(
                db,
                ctx,
                "project.contract_value_changed",
                project.id,
                {"from": None, "to": _money_str(project.contract_value)},
                ip,
                user_agent,
            )
        await db.flush()
        (out,) = await _outs(db, ctx, [project])
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return out


def _completion_before_start() -> BusinessRuleError:
    return BusinessRuleError(
        "Projected completion can't be earlier than the start date.",
        details=[
            ErrorDetail(
                field="body.projected_completion_date",
                code="completion_before_start",
                message="Projected completion can't be earlier than the start date.",
            )
        ],
    )


async def update_project(
    db: AsyncSession,
    ctx: TenantContext,
    project_id: UUID,
    data: ProjectUpdate,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> ProjectOut:
    """`projects.manage`. PATCH semantics (only the fields sent). A contract value change is
    audited with the old and new values; changing it also needs `financials.view`."""
    ctx.require(Perm.PROJECTS_MANAGE)
    sent = data.model_fields_set
    if "contract_value" in sent:
        ctx.require(Perm.FINANCIALS_VIEW)
    try:
        project = await _load_for_write(db, ctx, project_id)
        old_value = project.contract_value
        if "name" in sent and data.name is not None:
            project.name = data.name
        if "number" in sent and data.number is not None and data.number != project.number:
            project.number = data.number
        if "address" in sent:
            address = data.address or Address()
            project.street = address.street
            project.city = address.city
            project.state = address.state
            project.postal_code = address.postal_code
        if "contract_type" in sent:
            project.contract_type = data.contract_type.value if data.contract_type else None
        if "contract_value" in sent:
            project.contract_value = data.contract_value
        if "start_date" in sent:
            project.start_date = data.start_date
        if "projected_completion_date" in sent:
            project.projected_completion_date = data.projected_completion_date
        start, end = project.start_date, project.projected_completion_date
        if start is not None and end is not None and end < start:
            raise _completion_before_start()
        project.updated_by_user_id = ctx.user_id
        if not await _flush_in_savepoint(db, project):
            raise _number_taken(data.number or "")
        if "contract_value" in sent and data.contract_value != old_value:
            await _audit(
                db,
                ctx,
                "project.contract_value_changed",
                project.id,
                {"from": _money_str(old_value), "to": _money_str(data.contract_value)},
                ip,
                user_agent,
            )
        (out,) = await _outs(db, ctx, [project])
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return out


async def change_status(
    db: AsyncSession,
    ctx: TenantContext,
    project_id: UUID,
    status: ProjectStatus,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> ProjectOut:
    """`projects.manage`. Records who and when on the row and in the audit log; setting the
    current status again changes nothing."""
    ctx.require(Perm.PROJECTS_MANAGE)
    try:
        project = await _load_for_write(db, ctx, project_id)
        previous = project.status
        if previous != status.value:
            project.status = status.value
            project.status_changed_at = datetime.now(UTC)
            project.status_changed_by_user_id = ctx.user_id
            project.updated_by_user_id = ctx.user_id
            await _audit(
                db,
                ctx,
                "project.status_changed",
                project.id,
                {"from": previous, "to": status.value},
                ip,
                user_agent,
            )
            await db.flush()
        (out,) = await _outs(db, ctx, [project])
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return out


async def archive_project(
    db: AsyncSession,
    ctx: TenantContext,
    project_id: UUID,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> None:
    """`projects.manage`. Soft delete: sets `deleted_at`; the row and its team rows stay."""
    ctx.require(Perm.PROJECTS_MANAGE)
    try:
        project = await _load_for_write(db, ctx, project_id)
        project.deleted_at = datetime.now(UTC)
        project.updated_by_user_id = ctx.user_id
        await _audit(
            db, ctx, "project.archived", project.id, {"number": project.number}, ip, user_agent
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise


# --- Reads --------------------------------------------------------------------------------------


async def get_project(db: AsyncSession, ctx: TenantContext, project_id: UUID) -> ProjectOut:
    """A project the caller may see (closed ones included); otherwise `NotFoundError`."""
    ctx.require_any(*VIEW_PERMS)
    project = (
        await db.execute(
            select(Project).where(Project.id == project_id, visible_projects_clause(ctx))
        )
    ).scalar_one_or_none()
    if project is None:
        raise NotFoundError(PROJECT_NOT_FOUND)
    (out,) = await _outs(db, ctx, [project])
    return out


def _clean_query(q: str | None) -> str | None:
    if q is None:
        return None
    q = q.strip()
    if not q:
        return None
    if len(q) > SEARCH_MAX or has_forbidden_characters(q, bidi=True):
        raise BusinessRuleError(
            "Search text is not valid.",
            details=[
                ErrorDetail(
                    field="query.q",
                    code="search_invalid",
                    message=f"Use at most {SEARCH_MAX} characters, without control characters.",
                )
            ],
        )
    return q


def _like_pattern(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _parse_cursor(cursor: str | None) -> tuple[datetime, UUID] | None:
    values = decode_cursor(cursor, arity=2)
    if values is None:
        return None
    created, project_id = values
    return cursor_datetime(created), cursor_uuid(project_id)


async def list_projects(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    statuses: Iterable[ProjectStatus] | None = None,
    q: str | None = None,
    cursor: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> ProjectPage:
    """Visible projects, newest first (`created_at DESC, id DESC`, keyset cursor). Default
    statuses: everything except Closed. `q` matches name, number or address (case-insensitive
    substring)."""
    ctx.require_any(*VIEW_PERMS)
    wanted = DEFAULT_STATUSES if statuses is None else frozenset(statuses)
    search = _clean_query(q)
    after = _parse_cursor(cursor)
    limit = max(1, min(limit, 100))
    stmt = select(Project).where(
        visible_projects_clause(ctx), Project.status.in_(sorted(s.value for s in wanted))
    )
    if search is not None:
        stmt = stmt.where(
            Project.search_text.like(func.lower(literal(_like_pattern(search))), escape="\\")
        )
    if after is not None:
        stmt = stmt.where(tuple_(Project.created_at, Project.id) < tuple_(*after))
    stmt = stmt.order_by(Project.created_at.desc(), Project.id.desc()).limit(limit + 1)
    rows = list((await db.execute(stmt)).scalars())
    page, more = rows[:limit], len(rows) > limit
    next_cursor = encode_cursor([page[-1].created_at, page[-1].id]) if more else None
    return ProjectPage(items=await _outs(db, ctx, page), next_cursor=next_cursor)


async def list_active_jobs(
    db: AsyncSession, ctx: TenantContext, *, limit: int = 10
) -> list[ProjectOut]:
    """Visible In-progress projects, latest start first (no start date last). For S1-014."""
    ctx.require_any(*VIEW_PERMS)
    limit = max(1, min(limit, 100))
    rows = (
        await db.execute(
            select(Project)
            .where(visible_projects_clause(ctx), Project.status == ProjectStatus.IN_PROGRESS.value)
            .order_by(
                Project.start_date.desc().nulls_last(),
                Project.created_at.desc(),
                Project.id.desc(),
            )
            .limit(limit)
        )
    ).scalars()
    return await _outs(db, ctx, list(rows))


async def org_has_projects(db: AsyncSession, ctx: TenantContext) -> bool:
    """Whether the organization has any non-archived project (whoever can see it). For S1-014's
    getting-started checklist; any builder user may ask."""
    ctx.require(Perm.APP_ACCESS)
    found = await db.scalar(
        select(
            exists().where(
                Project.organization_id == ctx.organization_id, Project.deleted_at.is_(None)
            )
        )
    )
    return bool(found)


# --- Team rows (no permission logic: callers such as S1-009 check first) ------------------------


async def is_team_member(
    db: AsyncSession, ctx: TenantContext, project_id: UUID, user_id: UUID
) -> bool:
    found = await db.scalar(
        select(
            exists().where(
                ProjectTeamMember.organization_id == ctx.organization_id,
                ProjectTeamMember.project_id == project_id,
                ProjectTeamMember.user_id == user_id,
            )
        )
    )
    return bool(found)


async def add_team_member_rows(
    db: AsyncSession,
    ctx: TenantContext,
    project_id: UUID,
    user_ids: Iterable[UUID],
    *,
    commit: bool = True,
) -> list[UUID]:
    """Insert team rows that don't exist yet; returns the user ids actually added. The project
    must be a live project of `ctx`'s organization (else `NotFoundError`). Only current
    builder-side members of `ctx`'s organization (`orgs.service.list_team_members`) can be
    added: any other id (another organization's user, a Client or Sub, a removed member, an
    unknown id) is ignored, so it never appears in the returned list. Callers still validate a
    picked person (`orgs.service.get_team_member`) to give a proper error, and check
    permissions."""
    ids = list(dict.fromkeys(user_ids))
    live = await db.scalar(
        select(
            exists().where(
                Project.id == project_id,
                Project.organization_id == ctx.organization_id,
                Project.deleted_at.is_(None),
            )
        )
    )
    if not live:
        raise NotFoundError(PROJECT_NOT_FOUND)
    if ids:
        teammates = {member.user_id for member in await orgs.list_team_members(db, ctx)}
        ids = [user_id for user_id in ids if user_id in teammates]
    if not ids:
        return []
    stmt = (
        pg_insert(ProjectTeamMember)
        .values(
            [
                {
                    "id": uuid7(),
                    "organization_id": ctx.organization_id,
                    "project_id": project_id,
                    "user_id": user_id,
                    "added_by_user_id": ctx.user_id,
                }
                for user_id in ids
            ]
        )
        .on_conflict_do_nothing(
            constraint="uq_project_team_members_organization_id_project_id_user_id"
        )
        .returning(ProjectTeamMember.user_id)
    )
    added = list((await db.execute(stmt)).scalars())
    if commit:
        await db.commit()
    return added


async def system_delete_team_rows(db: AsyncSession, organization_id: UUID, user_id: UUID) -> int:
    """SYSTEM FUNCTION (no TenantContext): delete every project-team row of `user_id` in the
    organization and return how many. Called when a membership is (re)created, so leftovers
    from a removal never come back to life. Does not commit."""
    deleted = (
        await db.execute(
            delete(ProjectTeamMember)
            .where(
                ProjectTeamMember.organization_id == organization_id,
                ProjectTeamMember.user_id == user_id,
            )
            .returning(ProjectTeamMember.id)
        )
    ).all()
    return len(deleted)


async def remove_team_member_row(
    db: AsyncSession,
    ctx: TenantContext,
    project_id: UUID,
    user_id: UUID,
    *,
    commit: bool = True,
) -> bool:
    """Delete one team row; False when there was none (in this organization)."""
    removed = await db.scalar(
        delete(ProjectTeamMember)
        .where(
            ProjectTeamMember.organization_id == ctx.organization_id,
            ProjectTeamMember.project_id == project_id,
            ProjectTeamMember.user_id == user_id,
        )
        .returning(ProjectTeamMember.id)
    )
    if commit:
        await db.commit()
    return removed is not None


async def list_team_user_ids(
    db: AsyncSession, ctx: TenantContext, project_id: UUID, *, lock: bool = False
) -> list[UUID]:
    """User ids on the project's team (oldest first). `lock=True` takes `FOR UPDATE` on those
    rows (S1-009's last-manager rule)."""
    stmt = (
        select(ProjectTeamMember.user_id)
        .where(
            ProjectTeamMember.organization_id == ctx.organization_id,
            ProjectTeamMember.project_id == project_id,
        )
        .order_by(ProjectTeamMember.created_at, ProjectTeamMember.id)
    )
    if lock:
        stmt = stmt.with_for_update()
    return list((await db.execute(stmt)).scalars())


# --- Cross-module read helpers for estimates (S2-001) -------------------------------------------


def _optional_perms(*values: str) -> tuple[Perm, ...]:
    """The `Perm` members whose value exists, so a permission a later sprint adds (for example
    `proposals.view`) is picked up with no change here."""
    return tuple(perm for perm in Perm if perm.value in values)


_REF_READ_PERMS: tuple[Perm, ...] = (
    Perm.LEADS_MANAGE,
    Perm.FINANCIALS_VIEW,
    *_optional_perms("proposals.view"),
)


async def get_project_refs(
    db: AsyncSession, ctx: TenantContext, project_ids: Collection[UUID]
) -> dict[UUID, ProjectRefOut]:
    """Names for the projects among `project_ids` that `ctx` may see (archived ones included and
    flagged); others, including other organizations' projects, are simply absent."""
    ctx.require_any(*_REF_READ_PERMS)
    wanted = set(project_ids)
    if not wanted:
        return {}
    rows = await db.execute(
        select(Project.id, Project.name, Project.number, Project.deleted_at).where(
            Project.id.in_(wanted), _visibility_clause(ctx, include_archived=True)
        )
    )
    return {
        row.id: ProjectRefOut(
            id=row.id, name=row.name, number=row.number, archived=row.deleted_at is not None
        )
        for row in rows
    }


async def search_project_ids(
    db: AsyncSession, ctx: TenantContext, q: str, *, limit: int = 500
) -> list[UUID]:
    """Ids of the visible projects (archived included) whose searchable text contains `q`."""
    ctx.require_any(*_REF_READ_PERMS)
    cleaned = _clean_query(q)
    if cleaned is None:
        return []
    stmt = (
        select(Project.id)
        .where(
            _visibility_clause(ctx, include_archived=True),
            Project.search_text.ilike(_like_pattern(cleaned), escape="\\"),
        )
        .order_by(Project.created_at.desc(), Project.id.desc())
        .limit(max(1, min(limit, 500)))
    )
    return list((await db.scalars(stmt)).all())


async def system_project_in_org(
    db: AsyncSession, *, organization_id: UUID, project_id: UUID
) -> bool:
    """Whether `project_id` is a non-archived project of `organization_id`. No user context
    (system use); returns only a boolean."""
    found = await db.scalar(
        select(Project.id).where(
            Project.id == project_id,
            Project.organization_id == organization_id,
            Project.deleted_at.is_(None),
        )
    )
    return found is not None
