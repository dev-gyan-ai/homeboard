"""S2-005 AC3: re-pointing a lead's estimates to a project (service only, no route)."""

from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.core.errors import NotFoundError, PermissionDeniedError
from app.modules.audit.models import AuditLog
from app.modules.estimates.header import service
from app.modules.estimates.header.models import Estimate
from tests.estimates.header.kit import Crew, build_crew, insert_estimate


async def _two_chains(crew: Crew):  # type: ignore[no-untyped-def]
    lead_id = await crew.lead()
    a = await insert_estimate(crew.db, crew.org_id, lead_id=lead_id, name="A")
    b1 = await insert_estimate(
        crew.db, crew.org_id, lead_id=lead_id, name="B", status="superseded", is_latest=False
    )
    b2 = await insert_estimate(
        crew.db, crew.org_id, lead_id=lead_id, chain_id=b1.chain_id, version=2, name="B"
    )
    archived = await insert_estimate(
        crew.db, crew.org_id, lead_id=lead_id, name="Gone", deleted_at=func.now()
    )
    return lead_id, a, b1, b2, archived


async def test_moves_all_versions_same_ids(crew: Crew) -> None:
    lead_id, a, b1, b2, archived = await _two_chains(crew)
    project_id = await crew.project()
    ctx = await crew.ctx("project_manager")
    moved = await service.attach_lead_estimates_to_project(
        crew.db, ctx, lead_id=lead_id, project_id=project_id
    )
    assert set(moved) == {a.id, b1.id, b2.id, archived.id}
    rows = (await crew.db.scalars(select(Estimate).execution_options(populate_existing=True))).all()
    assert {r.id for r in rows} == {a.id, b1.id, b2.id, archived.id}  # nothing copied
    for row in rows:
        assert row.lead_id is None
        assert row.project_id == project_id
        assert row.origin_lead_id == lead_id
    assert {(r.id, r.version, r.status) for r in rows} == {
        (a.id, 1, "draft"),
        (b1.id, 1, "superseded"),
        (b2.id, 2, "draft"),
        (archived.id, 1, "draft"),
    }
    on_project = await service.list_estimates_for_parent(crew.db, ctx, project_id=project_id)
    assert {e.id for e in on_project} == {a.id, b2.id}
    assert await service.list_estimates_for_parent(crew.db, ctx, lead_id=lead_id) == []


async def test_idempotent_second_call_empty(crew: Crew) -> None:
    lead_id, *_ = await _two_chains(crew)
    project_id = await crew.project()
    ctx = await crew.ctx("owner")
    first = await service.attach_lead_estimates_to_project(
        crew.db, ctx, lead_id=lead_id, project_id=project_id
    )
    assert len(first) == 4
    assert (
        await service.attach_lead_estimates_to_project(
            crew.db, ctx, lead_id=lead_id, project_id=project_id
        )
        == []
    )


async def test_foreign_project_404(crew: Crew, db_session, settings) -> None:  # type: ignore[no-untyped-def]
    """Proof for the tenancy action: A's ctx with B's lead or project moves nothing."""
    other = await build_crew(crew.app, db_session, settings)
    b_lead, b_project = await other.lead(), await other.project()
    b_row = await insert_estimate(db_session, other.org_id, lead_id=b_lead)
    a_lead = await crew.lead()
    a_row = await insert_estimate(db_session, crew.org_id, lead_id=a_lead)
    ctx = await crew.ctx("owner")
    with pytest.raises(NotFoundError):
        await service.attach_lead_estimates_to_project(
            db_session, ctx, lead_id=a_lead, project_id=b_project
        )
    with pytest.raises(NotFoundError):
        await service.attach_lead_estimates_to_project(
            db_session, ctx, lead_id=b_lead, project_id=await crew.project()
        )
    for row in (a_row, b_row):
        await db_session.refresh(row)
    assert a_row.lead_id == a_lead
    assert a_row.project_id is None
    assert b_row.lead_id == b_lead
    assert b_row.project_id is None


async def test_audit_per_chain(crew: Crew) -> None:
    lead_id, a, b1, *_ = await _two_chains(crew)
    project_id = await crew.project()
    await service.attach_lead_estimates_to_project(
        crew.db, await crew.ctx("owner"), lead_id=lead_id, project_id=project_id
    )
    rows = (
        await crew.db.scalars(select(AuditLog).where(AuditLog.action == "estimate.repointed"))
    ).all()
    assert len(rows) == 3  # A, B, and the archived one: one per chain
    assert {r.entity_id for r in rows} >= {a.chain_id, b1.chain_id}
    assert all(
        r.metadata_ == {"from_lead_id": str(lead_id), "to_project_id": str(project_id)}
        for r in rows
    )
    assert {r.actor_user_id for r in rows} == {crew.users["owner"].id}


async def test_system_variant_checks_org(crew: Crew, db_session, settings) -> None:  # type: ignore[no-untyped-def]
    other = await build_crew(crew.app, db_session, settings)
    lead_id = await crew.lead()
    row = await insert_estimate(db_session, crew.org_id, lead_id=lead_id)
    project_id = await crew.project()
    with pytest.raises(NotFoundError):
        await service.system_attach_lead_estimates_to_project(
            db_session, organization_id=other.org_id, lead_id=lead_id, project_id=project_id
        )
    with pytest.raises(NotFoundError):
        await service.system_attach_lead_estimates_to_project(
            db_session,
            organization_id=crew.org_id,
            lead_id=lead_id,
            project_id=await other.project(),
        )
    with pytest.raises(NotFoundError):
        await service.system_attach_lead_estimates_to_project(
            db_session, organization_id=crew.org_id, lead_id=uuid4(), project_id=project_id
        )
    await db_session.refresh(row)
    assert row.lead_id == lead_id
    moved = await service.system_attach_lead_estimates_to_project(
        db_session, organization_id=crew.org_id, lead_id=lead_id, project_id=project_id
    )
    assert moved == [row.id]
    audit = await db_session.scalar(select(AuditLog).where(AuditLog.action == "estimate.repointed"))
    assert audit is not None
    assert audit.actor_user_id is None


async def test_commit_false_rolls_back(crew: Crew) -> None:
    lead_id = await crew.lead()
    row = await insert_estimate(crew.db, crew.org_id, lead_id=lead_id)
    project_id = await crew.project()
    await service.attach_lead_estimates_to_project(
        crew.db, await crew.ctx("owner"), lead_id=lead_id, project_id=project_id, commit=False
    )
    await crew.db.rollback()
    await crew.db.refresh(row)
    assert row.lead_id == lead_id
    assert row.project_id is None


async def test_needs_write_permission(crew: Crew) -> None:
    lead_id = await crew.lead()
    project_id = await crew.project()
    for role in ("office", "field", "client", "sub"):
        with pytest.raises(PermissionDeniedError):
            await service.attach_lead_estimates_to_project(
                crew.db, await crew.ctx(role), lead_id=lead_id, project_id=project_id
            )
