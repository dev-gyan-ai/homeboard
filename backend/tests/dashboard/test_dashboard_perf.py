"""S1-014 AC7: the four dashboard calls together stay under 2 seconds with 500 leads and 100
projects."""

import time
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.leads.models import Lead
from app.modules.leads.options import LeadStatus
from app.modules.projects.models import Project, ProjectStatus
from tests.dashboard.conftest import ALL_URLS, Crew, make_follow_up, make_lead


async def test_dashboard_under_2s(crew: Crew, db_session: AsyncSession) -> None:
    ctx = await crew.ctx("owner")
    first = await make_lead(db_session, ctx, value="5.00")
    await make_follow_up(db_session, ctx, first.id, days_from_today=-1)
    # Bulk rows go in directly: the dashboard reads through services, seeding need not.
    statuses = [s.value for s in LeadStatus]
    db_session.add_all(
        Lead(
            organization_id=crew.org_id,
            title=f"Bulk lead {i}",
            status=statuses[i % len(statuses)],
            estimated_value=Decimal("100.00"),
        )
        for i in range(499)
    )
    db_session.add_all(
        Project(
            organization_id=crew.org_id,
            number=f"B-{i:04d}",
            name=f"Bulk job {i}",
            status=ProjectStatus.IN_PROGRESS.value,
            created_by_user_id=crew.owner.id,
        )
        for i in range(100)
    )
    await db_session.commit()

    async with await crew.client("owner") as c:
        started = time.perf_counter()
        responses = [await c.get(url) for url in ALL_URLS]
        elapsed = time.perf_counter() - started
    assert [r.status_code for r in responses] == [200, 200, 200, 200]
    assert responses[0].json()["new_count"] > 0
    assert len(responses[2].json()["items"]) == 10
    assert elapsed < 2.0, f"dashboard took {elapsed:.2f}s"
