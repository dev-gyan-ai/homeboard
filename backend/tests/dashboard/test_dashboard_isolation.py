"""S1-014 AC6: every figure covers only the signed-in organization."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.leads.options import LeadStatus
from app.modules.projects import service as projects
from app.modules.projects.models import ProjectStatus
from app.modules.projects.schemas import ProjectCreate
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
from tests.helpers.auth import signed_in_client
from tests.leads.leadkit import Org, new_org


async def _seed(db: AsyncSession, org: Org, label: str, *, news: int) -> list[str]:
    """`news` New leads (1.00 each, each with an overdue or due-today follow-up), one Contacted
    lead (10.00) and one Won lead (1000.00). Returns the ids of the open leads."""
    ids: list[str] = []
    for i in range(news):
        target = await make_lead(db, org.ctx, title=f"{label} new {i}", value="1.00")
        await make_follow_up(db, org.ctx, target.id, days_from_today=-1 if i % 2 else 0)
        ids.append(str(target.id))
    contacted = await make_lead(
        db, org.ctx, status=LeadStatus.CONTACTED, value="10.00", title=f"{label} contacted"
    )
    ids.append(str(contacted.id))
    await make_lead(db, org.ctx, status=LeadStatus.WON, value="1000.00", title=f"{label} won")
    return ids


async def test_two_orgs_never_mix(crew: Crew, db_session: AsyncSession, settings: Settings) -> None:
    other = await new_org(db_session, settings, name="Other Owner")
    mine = Org(crew.org_id, crew.owner, await crew.ctx("owner"))
    a_ids = await _seed(db_session, mine, "Alpha", news=2)
    b_ids = await _seed(db_session, other, "Bravo", news=3)
    job_a = await make_active_job(crew, "Alpha job")
    job_b = await projects.create_project(
        db_session, other.ctx, ProjectCreate.model_validate({"name": "Bravo job"})
    )
    await projects.change_status(db_session, other.ctx, job_b.id, ProjectStatus.IN_PROGRESS)

    async with await crew.client("owner") as c:
        summary = (await c.get(LEADS_SUMMARY)).json()
        follow = (await c.get(FOLLOW_UPS)).json()
        jobs = (await c.get(ACTIVE_JOBS)).json()
        started = (await c.get(GETTING_STARTED)).json()
        bodies = "".join([(await c.get(url)).text for url in ALL_URLS])
    # A: 2 New + 1 Contacted are open: value 1 + 1 + 10. B has 3 New, so its numbers differ.
    assert summary == {"new_count": 2, "open_count": 3, "open_value": "12.00"}
    assert (follow["overdue_count"], follow["due_today_count"]) == (1, 1)
    assert {i["lead_id"] for i in follow["items"]} <= set(a_ids)
    assert [i["id"] for i in jobs["items"]] == [str(job_a)]
    assert started == {"show": False}
    for needle in (*b_ids, str(job_b.id), "Bravo", str(other.id)):
        assert needle not in bodies, needle


async def test_two_orgs_never_mix_other_direction(
    crew: Crew, db_session: AsyncSession, settings: Settings
) -> None:
    other = await new_org(db_session, settings, name="Other Owner")
    mine = Org(crew.org_id, crew.owner, await crew.ctx("owner"))
    a_ids = await _seed(db_session, mine, "Alpha", news=2)
    b_ids = await _seed(db_session, other, "Bravo", news=3)
    await make_active_job(crew, "Alpha job")

    async with await signed_in_client(crew.app, db_session, other.owner.id, org_id=other.id) as c:
        summary = (await c.get(LEADS_SUMMARY)).json()
        follow = (await c.get(FOLLOW_UPS)).json()
        jobs = (await c.get(ACTIVE_JOBS)).json()
        started = (await c.get(GETTING_STARTED)).json()
        bodies = "".join([(await c.get(url)).text for url in ALL_URLS])
    assert summary == {"new_count": 3, "open_count": 4, "open_value": "13.00"}
    assert (follow["overdue_count"], follow["due_today_count"]) == (1, 2)
    assert {i["lead_id"] for i in follow["items"]} <= set(b_ids)
    assert jobs["items"] == []
    assert started == {"show": False}
    for needle in (*a_ids, "Alpha", str(crew.org_id)):
        assert needle not in bodies, needle
