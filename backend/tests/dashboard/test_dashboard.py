"""S1-014 AC1 to AC5 and AC9: what each dashboard endpoint returns, and to whom."""

import pytest

from app.modules.leads import service as leads_service
from app.modules.leads.options import LeadStatus
from app.modules.projects import service_people
from tests.dashboard.conftest import (
    ACTIVE_JOBS,
    ALL_URLS,
    FOLLOW_UPS,
    GETTING_STARTED,
    LEADS_SUMMARY,
    Crew,
    make_active_job,
    make_follow_up,
    make_lead,
)
from tests.leads.leadkit import contact


async def test_leads_summary_counts_and_value(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    await make_lead(crew.db, ctx, value="0.10")
    await make_lead(crew.db, ctx, status=LeadStatus.CONTACTED, value="0.20")
    await make_lead(crew.db, ctx, status=LeadStatus.PROPOSAL_SENT)
    await make_lead(crew.db, ctx, status=LeadStatus.WON, value="500.00")
    await make_lead(crew.db, ctx, status=LeadStatus.LOST, value="700.00")
    async with await crew.client("owner") as c:
        body = (await c.get(LEADS_SUMMARY)).json()
    # Decimal sum, never a float: 0.10 + 0.20 is exactly "0.30"
    assert body == {"new_count": 1, "open_count": 3, "open_value": "0.30"}


async def test_leads_summary_leaves_out_possible_spam(crew: Crew) -> None:
    """S1-007: possible-spam leads from the public form are not counted on the home dashboard,
    nor are they a reason to hide the getting-started card."""
    ctx = await crew.ctx("owner")
    await leads_service.system_create_inbound_lead(
        crew.db,
        organization_id=ctx.organization_id,
        contact_id=None,
        title="Bot",
        address=None,
        project_type=None,
        notes=None,
        possible_spam=True,
    )
    async with await crew.client("owner") as c:
        body = (await c.get(LEADS_SUMMARY)).json()
        started = (await c.get(GETTING_STARTED)).json()
    assert body == {"new_count": 0, "open_count": 0, "open_value": "0.00"}
    assert started["show"] is True


async def test_leads_summary_empty_org(crew: Crew) -> None:
    async with await crew.client("owner") as c:
        body = (await c.get(LEADS_SUMMARY)).json()
    assert body == {"new_count": 0, "open_count": 0, "open_value": "0.00"}


@pytest.mark.parametrize("role", ["field", "office", "client", "sub"])
async def test_leads_endpoints_403_without_leads_manage(crew: Crew, role: str) -> None:
    await make_lead(crew.db, await crew.ctx("owner"), value="10.00")
    async with await crew.client(role) as c:
        for url in (LEADS_SUMMARY, FOLLOW_UPS):
            response = await c.get(url)
            assert response.status_code == 403, (role, url)
            assert "10.00" not in response.text


async def test_project_manager_may_read_leads_cards(crew: Crew) -> None:
    async with await crew.client("project_manager") as c:
        assert (await c.get(LEADS_SUMMARY)).status_code == 200
        assert (await c.get(FOLLOW_UPS)).status_code == 200


async def test_follow_ups_mine_only_max_five(crew: Crew) -> None:
    owner = await crew.ctx("owner")
    mine: list[str] = []
    for days in (-5, -4, -3, -2, -1, 0, 0):  # 5 overdue, 2 today
        target = await make_lead(crew.db, owner, title=f"Mine {days} {len(mine)}")
        await make_follow_up(crew.db, owner, target.id, days_from_today=days)
        mine.append(str(target.id))
    upcoming = await make_lead(crew.db, owner, title="Upcoming")
    await make_follow_up(crew.db, owner, upcoming.id, days_from_today=3)  # not due yet
    pm_lead = await make_lead(crew.db, owner, title="PM lead")
    await make_follow_up(
        crew.db, owner, pm_lead.id, days_from_today=-1, assignee=crew.pm.id
    )  # someone else's
    async with await crew.client("owner") as c:
        body = (await c.get(FOLLOW_UPS)).json()
    assert (body["overdue_count"], body["due_today_count"]) == (5, 2)
    assert len(body["items"]) == 5
    assert [i["bucket"] for i in body["items"]] == ["overdue"] * 5  # oldest first
    assert {i["lead_id"] for i in body["items"]} <= set(mine)
    assert str(upcoming.id) not in {i["lead_id"] for i in body["items"]}
    async with await crew.client("project_manager") as c:
        theirs = (await c.get(FOLLOW_UPS)).json()
    assert (theirs["overdue_count"], theirs["due_today_count"]) == (1, 0)
    assert [i["lead_id"] for i in theirs["items"]] == [str(pm_lead.id)]


async def test_follow_ups_use_org_today_not_utc(crew: Crew) -> None:
    from datetime import UTC, datetime
    from zoneinfo import ZoneInfo

    from tests.leads.activity.kit import set_timezone

    # Pick a zone whose calendar date differs from UTC's right now.
    now = datetime.now(UTC)
    zone = next(
        z
        for z in ("Pacific/Kiritimati", "Pacific/Pago_Pago")
        if datetime.now(ZoneInfo(z)).date() != now.date()
    )
    await set_timezone(crew.db, crew.org_id, zone)
    owner = await crew.ctx("owner")
    target = await make_lead(crew.db, owner)
    await make_follow_up(crew.db, owner, target.id, days_from_today=0)  # today in that zone
    async with await crew.client("owner") as c:
        body = (await c.get(FOLLOW_UPS)).json()
    assert (body["overdue_count"], body["due_today_count"]) == (0, 1)
    assert body["items"][0]["bucket"] == "today"


async def test_active_jobs_in_progress_only_ordered_limit_10(crew: Crew) -> None:
    await crew.create(name="Pre-construction job")  # not in progress
    old = await make_active_job(crew, "Old start", start="2026-01-01")
    no_start = await make_active_job(crew, "No start")
    ids = [await make_active_job(crew, f"Job {i}", start=f"2026-03-{i + 1:02d}") for i in range(10)]
    async with await crew.client("owner") as c:
        body = (await c.get(ACTIVE_JOBS)).json()
    assert len(body["items"]) == 10
    assert [i["id"] for i in body["items"]] == [str(i) for i in reversed(ids)]  # newest start first
    assert str(old) not in {i["id"] for i in body["items"]}  # cut by the limit
    assert str(no_start) not in {i["id"] for i in body["items"]}
    assert all(i["name"] != "Pre-construction job" for i in body["items"])


async def test_active_jobs_fields_and_client_names(crew: Crew) -> None:
    job = await make_active_job(
        crew,
        "Smith kitchen",
        start="2026-02-01",
        contract_value="1250.50",
        projected_completion_date="2026-06-30",
    )
    client_contact = await contact(crew.db, await crew.ctx("owner"), "Sally Smith")
    await service_people.add_client(crew.db, await crew.ctx("owner"), job, client_contact)
    async with await crew.client("owner") as c:
        item = (await c.get(ACTIVE_JOBS)).json()["items"][0]
    assert item["id"] == str(job)
    assert item["name"] == "Smith kitchen"
    assert item["number"].startswith("P-")
    assert item["client_names"] == ["Sally Smith"]
    assert item["projected_completion_date"] == "2026-06-30"
    assert item["contract_value"] == "1250.50"


async def test_field_sees_assigned_only_no_contract_value_key(crew: Crew) -> None:
    from app.modules.projects import service

    assigned = await make_active_job(crew, "Assigned", contract_value="9999.00")
    await make_active_job(crew, "Hidden", contract_value="8888.00")
    await service.add_team_member_rows(crew.db, await crew.ctx("owner"), assigned, [crew.field.id])
    async with await crew.client("field") as c:
        response = await c.get(ACTIVE_JOBS)
    items = response.json()["items"]
    assert [i["id"] for i in items] == [str(assigned)]
    assert "contract_value" not in items[0]
    assert "9999" not in response.text
    assert "8888" not in response.text


async def test_contract_value_only_with_financials_view(crew: Crew) -> None:
    await make_active_job(crew, "Priced", contract_value="100.00")
    for role, expected in (("owner", True), ("office", True), ("project_manager", True)):
        async with await crew.client(role) as c:
            item = (await c.get(ACTIVE_JOBS)).json()["items"][0]
        assert ("contract_value" in item) is expected, role


@pytest.mark.parametrize("role", ["client", "sub"])
async def test_portal_users_cannot_read_any_card(crew: Crew, role: str) -> None:
    async with await crew.client(role) as c:
        for url in ALL_URLS:
            assert (await c.get(url)).status_code == 403, url


async def test_getting_started_true_for_new_org_false_after_project(crew: Crew) -> None:
    async with await crew.client("owner") as c:
        assert (await c.get(GETTING_STARTED)).json() == {"show": True}
        await crew.create(name="First job")
        assert (await c.get(GETTING_STARTED)).json() == {"show": False}


async def test_getting_started_false_when_org_has_a_lead(crew: Crew) -> None:
    await make_lead(crew.db, await crew.ctx("owner"), status=LeadStatus.LOST)
    async with await crew.client("owner") as c:
        assert (await c.get(GETTING_STARTED)).json() == {"show": False}
    async with await crew.client("field") as c:  # Field: leads are skipped, only a boolean
        assert (await c.get(GETTING_STARTED)).json() == {"show": True}


async def test_getting_started_for_field_is_boolean_only(crew: Crew) -> None:
    async with await crew.client("field") as c:
        response = await c.get(GETTING_STARTED)
    assert response.status_code == 200
    assert response.json() == {"show": True}
