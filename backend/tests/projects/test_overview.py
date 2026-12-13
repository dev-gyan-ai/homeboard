"""S1-010: the job dashboard read (AC1, AC2, AC3, AC7, AC10 and the S1-009 review carry-over A1).
Isolation (AC8) is in the registry section `tests/tenancy/sections/projects_overview.py`."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select

from app.core.permissions import Role
from app.modules.contacts import service as contacts
from app.modules.contacts.schemas import ContactCreate
from app.modules.orgs import service as orgs
from app.modules.orgs.models import Membership
from app.modules.projects import service, service_overview, service_people
from app.modules.projects.models import ProjectStatus
from tests.projects.conftest import PROJECTS, Crew


def overview_url(project_id: UUID) -> str:
    return f"{PROJECTS}/{project_id}/overview"


async def _add_client(crew: Crew, project_id: UUID, name: str) -> None:
    owner = await crew.ctx("owner")
    contact = await contacts.create_contact(
        crew.db, owner, ContactCreate.model_validate({"type": "client", "name": name})
    )
    await service_people.add_client(crew.db, owner, project_id, contact.id)


async def test_overview_shape(crew: Crew) -> None:
    project = await crew.create(
        "project_manager",
        name="Oak kitchen",
        address={"street": "12 Oak Ave", "city": "Austin", "state": "TX", "postal_code": "78701"},
        contract_type="cost_plus",
        contract_value="250000.5",
        start_date="2027-01-04",
        projected_completion_date="2027-06-30",
    )
    await _add_client(crew, project.id, "Casey Client")
    async with await crew.client("project_manager") as c:
        response = await c.get(overview_url(project.id))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["project"]["name"] == "Oak kitchen"
    assert body["project"]["number"] == "P-0001"
    assert body["project"]["contract_value"] == "250000.50"
    assert body["project"]["address"]["street"] == "12 Oak Ave"
    assert [m["name"] for m in body["people"]["team"]] == ["Pat Manager"]
    assert [x["display_name"] for x in body["people"]["clients"]] == ["Casey Client"]
    assert body["manager"]["name"] == "Pat Manager"
    assert set(body["timeline"]) == {
        "org_today",
        "state",
        "days_until_start",
        "days_remaining",
        "overdue_days",
    }


async def test_office_sees_contract_value(crew: Crew) -> None:
    project = await crew.create(contract_value="1000")
    async with await crew.client("office") as c:
        response = await c.get(overview_url(project.id))
    assert response.status_code == 200
    assert response.json()["project"]["contract_value"] == "1000.00"


async def test_field_overview_has_no_contract_value_key(crew: Crew) -> None:
    project = await crew.create(contract_value="1000")
    await service_people.add_team_members(
        crew.db, await crew.ctx("owner"), project.id, [crew.field.id]
    )
    async with await crew.client("field") as c:
        response = await c.get(overview_url(project.id))
    assert response.status_code == 200, response.text
    assert "contract_value" not in response.json()["project"]
    assert "1000" not in response.text
    # S1-009 AC7 still holds through this route: no email/company for Field
    assert all("email" not in x for x in response.json()["people"]["clients"])


async def test_field_not_on_team_404(crew: Crew) -> None:
    project = await crew.create()
    async with await crew.client("field") as c:
        response = await c.get(overview_url(project.id))
        missing = await c.get(overview_url(uuid4()))
    assert response.status_code == 404
    assert missing.status_code == 404


async def test_client_sub_403(crew: Crew) -> None:
    project = await crew.create()
    for role in ("client", "sub"):
        async with await crew.client(role) as c:
            response = await c.get(overview_url(project.id))
        assert response.status_code == 403, role


async def test_archived_project_404(crew: Crew) -> None:
    project = await crew.create()
    async with await crew.client("owner") as c:
        assert (await c.delete(f"{PROJECTS}/{project.id}")).status_code == 204
        response = await c.get(overview_url(project.id))
    assert response.status_code == 404


async def test_no_dates_no_clients(crew: Crew) -> None:
    project = await crew.create()
    async with await crew.client("owner") as c:
        body = (await c.get(overview_url(project.id))).json()
    assert body["timeline"]["state"] == "no_dates"
    assert body["timeline"]["days_until_start"] is None
    assert body["people"]["clients"] == []


async def test_org_today_used(crew: Crew) -> None:
    """At 2027-03-01 03:00 UTC it is still 2027-02-28 in Los Angeles but already 2027-03-01 in
    Auckland, so the day counts follow the organization's zone."""
    project = await crew.create(projected_completion_date="2027-03-10")
    owner = await crew.ctx("owner")
    now = datetime(2027, 3, 1, 3, 0, tzinfo=UTC)

    await orgs.update_timezone(crew.db, owner, timezone="America/Los_Angeles")
    la = await service_overview.get_overview(crew.db, owner, project.id, now=now)
    await orgs.update_timezone(crew.db, owner, timezone="Pacific/Auckland")
    nz = await service_overview.get_overview(crew.db, owner, project.id, now=now)

    assert la.timeline.org_today.isoformat() == "2027-02-28"
    assert la.timeline.days_remaining == 10
    assert nz.timeline.org_today.isoformat() == "2027-03-01"
    assert nz.timeline.days_remaining == 9


async def test_overdue_and_closed(crew: Crew) -> None:
    past = await crew.create(start_date="2020-01-01", projected_completion_date="2020-02-01")
    closed = await crew.create(projected_completion_date="2020-02-01")
    owner = await crew.ctx("owner")
    await service.change_status(crew.db, owner, closed.id, ProjectStatus.CLOSED)
    over = await service_overview.get_overview(crew.db, owner, past.id)
    done = await service_overview.get_overview(crew.db, owner, closed.id)
    assert over.timeline.state == "overdue"
    assert over.timeline.overdue_days is not None
    assert over.timeline.overdue_days > 0
    assert done.timeline.state == "closed"
    assert done.timeline.overdue_days is None


async def test_manager_falls_back_to_owner_when_manager_demoted(crew: Crew) -> None:
    """S1-009 review carry-over A1: the only PM on the team is demoted to Field."""
    project = await crew.create("project_manager")
    membership_id = await crew.db.scalar(
        select(Membership.id).where(
            Membership.organization_id == crew.org_id, Membership.user_id == crew.pm.id
        )
    )
    assert membership_id is not None
    await orgs.change_member_role(
        crew.db, await crew.ctx("owner"), membership_id=membership_id, role=Role.FIELD
    )
    async with await crew.client("owner") as c:
        body = (await c.get(overview_url(project.id))).json()
    assert body["manager"] is not None
    assert body["manager"]["name"] == "Olive Owner"
    assert body["manager"]["role"] == "owner"
