"""S2-005 AC4: what other modules read through the estimates service."""

from uuid import uuid4

import pytest

from app.core.errors import NotFoundError, PermissionDeniedError
from app.modules.estimates.header import service
from tests.estimates.header.kit import Crew, insert_estimate


async def test_list_get_and_accepted(crew: Crew) -> None:
    lead_id = await crew.lead()
    ctx = await crew.ctx("office")
    assert await service.get_accepted_estimates(crew.db, ctx, lead_id=lead_id) == []
    draft = await insert_estimate(crew.db, crew.org_id, lead_id=lead_id, name="Draft one")
    accepted = await insert_estimate(
        crew.db, crew.org_id, lead_id=lead_id, name="Won", status="accepted"
    )
    listed = await service.list_estimates_for_parent(crew.db, ctx, lead_id=lead_id)
    assert {e.id for e in listed} == {draft.id, accepted.id}
    got = await service.get_estimate(crew.db, ctx, accepted.id)
    assert got.status == "accepted"
    assert got.editable is False
    assert str(got.grand_total) == "0.00"
    found = await service.get_accepted_estimates(crew.db, ctx, lead_id=lead_id)
    assert [e.id for e in found] == [accepted.id]


async def test_accepted_for_project_and_archived_hidden(crew: Crew) -> None:
    from sqlalchemy import func

    project_id = await crew.project()
    ctx = await crew.ctx("owner")
    await insert_estimate(
        crew.db, crew.org_id, project_id=project_id, status="accepted", deleted_at=func.now()
    )
    assert await service.get_accepted_estimates(crew.db, ctx, project_id=project_id) == []


async def test_owner_argument_rules(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    with pytest.raises(ValueError, match="exactly one"):
        await service.list_estimates_for_parent(crew.db, ctx)
    with pytest.raises(ValueError, match="exactly one"):
        await service.list_estimates_for_parent(crew.db, ctx, lead_id=uuid4(), project_id=uuid4())
    with pytest.raises(NotFoundError):
        await service.get_accepted_estimates(crew.db, ctx, lead_id=uuid4())
    with pytest.raises(PermissionDeniedError):
        await service.get_estimate(crew.db, await crew.ctx("field"), uuid4())


async def test_create_commit_false_and_template_source(crew: Crew) -> None:
    from app.modules.estimates.header.schemas import EstimateCreate

    ctx = await crew.ctx("owner")
    lead_id = await crew.lead()
    template_id = uuid4()
    out = await service.create_estimate(
        crew.db, ctx, EstimateCreate(lead_id=lead_id), source_template_id=template_id, commit=False
    )
    assert out.source_template_id == template_id
    await crew.db.rollback()
    assert await service.list_estimates_for_parent(crew.db, ctx, lead_id=lead_id) == []
