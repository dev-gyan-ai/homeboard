"""S1-007 (carried A2): possible-spam leads are hidden from the pipeline, counts and totals unless
an Owner or PM asks for them; other roles never reach them."""

from fastapi import FastAPI
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.permissions import Role
from app.modules.leads.models import Lead
from tests.leads.leadkit import LEADS, client_for, contact, lead, member, new_org


async def test_spam_excluded_by_default_and_listed_on_request(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    pm, _ = await member(db_session, settings, org, Role.PROJECT_MANAGER)
    real = await lead(db_session, org.ctx, title="Real", estimated_value="1000.00")
    flagged = await lead(db_session, org.ctx, title="Flagged", estimated_value="5000.00")
    await db_session.execute(update(Lead).where(Lead.id == flagged.id).values(possible_spam=True))
    await db_session.commit()
    for user in (org.owner, pm):
        async with await client_for(app, db_session, user.id, org.id) as c:
            normal = (await c.get(LEADS)).json()
            assert [i["id"] for i in normal["items"]] == [str(real.id)]
            assert normal["total_count"] == 1
            assert normal["estimated_value_total"] == "1000.00"
            assert normal["open_estimated_value_total"] == "1000.00"
            assert normal["items"][0]["possible_spam"] is False
            for params in ({"q": "Flagged"}, {"status": "new"}, {"sort": "estimated_value"}):
                page = (await c.get(LEADS, params=params)).json()
                assert str(flagged.id) not in [i["id"] for i in page["items"]]
            only = (await c.get(LEADS, params={"possible_spam": "true"})).json()
            assert [i["id"] for i in only["items"]] == [str(flagged.id)]
            assert only["total_count"] == 1
            assert only["estimated_value_total"] == "5000.00"
            assert only["items"][0]["possible_spam"] is True
            detail = (await c.get(f"{LEADS}/{flagged.id}")).json()
            assert detail["possible_spam"] is True


async def test_spam_filter_is_per_organization(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    a = await new_org(db_session, settings, name="Owner A")
    b = await new_org(db_session, settings, name="Owner B")
    theirs = await lead(
        db_session, b.ctx, title="Theirs", contact_id=await contact(db_session, b.ctx)
    )
    await db_session.execute(update(Lead).where(Lead.id == theirs.id).values(possible_spam=True))
    await db_session.commit()
    async with await client_for(app, db_session, a.owner.id, a.id) as c:
        only = (await c.get(LEADS, params={"possible_spam": "true"})).json()
        assert only["items"] == []
        assert only["total_count"] == 0
        assert (await c.get(f"{LEADS}/{theirs.id}")).status_code == 404


async def test_other_roles_cannot_list_spam(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    office, _ = await member(db_session, settings, org, Role.OFFICE)
    async with await client_for(app, db_session, office.id, org.id) as c:
        assert (await c.get(LEADS, params={"possible_spam": "true"})).status_code == 403
