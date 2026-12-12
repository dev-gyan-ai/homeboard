"""S1-008 AC4: contract value set and changed are audited with the old and new values (strings,
never floats) and the actor; an unchanged value writes nothing."""

from uuid import UUID

from sqlalchemy import select

from app.modules.audit.models import AuditLog
from tests.projects.conftest import PROJECTS, Crew

ACTION = "project.contract_value_changed"


async def _value_audits(crew: Crew, project_id: UUID | str) -> list[AuditLog]:
    rows = await crew.db.scalars(
        select(AuditLog)
        .where(AuditLog.entity_id == UUID(str(project_id)), AuditLog.action == ACTION)
        .order_by(AuditLog.created_at, AuditLog.id)
    )
    return list(rows)


async def test_set_at_create_is_audited(crew: Crew) -> None:
    async with await crew.client("project_manager") as c:
        with_value = await c.post(PROJECTS, json={"name": "A", "contract_value": "1500"})
        without = await c.post(PROJECTS, json={"name": "B"})
    (row,) = await _value_audits(crew, with_value.json()["id"])
    assert row.actor_user_id == crew.pm.id
    assert row.organization_id == crew.org_id
    assert row.entity_type == "project"
    assert row.metadata_ == {"from": None, "to": "1500.00"}
    assert row.ip is not None
    assert await _value_audits(crew, without.json()["id"]) == []


async def test_change_is_audited_and_unchanged_writes_nothing(crew: Crew) -> None:
    project = await crew.create(contract_value="100.10")
    url = f"{PROJECTS}/{project.id}"
    async with await crew.client("owner") as c:
        changed = await c.patch(url, json={"contract_value": "2500.5"})
        same = await c.patch(url, json={"contract_value": "2500.50"})
        name_only = await c.patch(url, json={"name": "Renamed"})
        cleared = await c.patch(url, json={"contract_value": None})
        set_again = await c.patch(url, json={"contract_value": "0"})
    for response in (changed, same, name_only, cleared, set_again):
        assert response.status_code == 200, response.text
    assert cleared.json()["contract_value"] is None
    rows = await _value_audits(crew, project.id)
    assert [r.metadata_ for r in rows] == [
        {"from": None, "to": "100.10"},
        {"from": "100.10", "to": "2500.50"},
        {"from": "2500.50", "to": None},
        {"from": None, "to": "0.00"},
    ]
    assert [r.actor_user_id for r in rows[1:]] == [crew.owner.id] * 3
    for row in rows:  # strings (or null), never floats
        assert all(v is None or isinstance(v, str) for v in row.metadata_.values())


async def test_rejected_change_writes_no_audit(crew: Crew) -> None:
    project = await crew.create(contract_value="1.00")
    async with await crew.client("owner") as c:
        bad = await c.patch(f"{PROJECTS}/{project.id}", json={"contract_value": "1.001"})
    async with await crew.client("office") as c:
        forbidden = await c.patch(f"{PROJECTS}/{project.id}", json={"contract_value": "9"})
    assert bad.status_code == 422
    assert forbidden.status_code == 403
    assert len(await _value_audits(crew, project.id)) == 1  # only the create
