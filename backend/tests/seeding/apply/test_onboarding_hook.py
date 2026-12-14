"""S2-012 AC7: the function the Sprint 6 wizard calls, with no HTTP request."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.seeding import service
from app.modules.seeding.packs import PACKS, PackId
from tests.factories import make_org, make_user, tenant_context
from tests.seeding.apply.kit import EMPTY, counts


async def test_apply_for_new_org_like_wizard(db_session: AsyncSession, settings: Settings) -> None:
    owner = await make_user(db_session, settings, name="New Owner")
    org = await make_org(db_session, owner, name="Fresh Builders")
    ctx = await tenant_context(db_session, owner.id, org.id)
    out = await service.apply_pack_for_new_organization(
        db_session, ctx, business_type=PackId.REMODELER
    )
    pack = PACKS[PackId.REMODELER]
    assert out.pack_id == PackId.REMODELER
    assert out.cost_codes.added == len(pack.cost_codes)
    assert out.items.added == len(pack.items)
    assert out.templates.added == len(pack.templates)
    assert out.skipped == []
    now = await counts(db_session, org.id)
    assert now["applied"] == 1
    assert now["templates"] == len(pack.templates)
    # a plain string, as the wizard's form would hand it over
    again = await service.apply_pack_for_new_organization(
        db_session, ctx, business_type="remodeler"
    )
    assert again.cost_codes.added == 0
    assert again.templates.added == 0


async def test_unknown_business_type_nothing_applied(
    db_session: AsyncSession, settings: Settings
) -> None:
    owner = await make_user(db_session, settings, name="New Owner")
    org = await make_org(db_session, owner, name="Fresh Builders")
    ctx = await tenant_context(db_session, owner.id, org.id)
    with pytest.raises(AppError) as err:
        await service.apply_pack_for_new_organization(db_session, ctx, business_type="plumber")
    assert err.value.code == "unknown_business_type"
    assert err.value.status_code == 422
    assert await counts(db_session, org.id) == EMPTY


async def test_commit_false_leaves_commit_to_caller(
    db_session: AsyncSession, settings: Settings
) -> None:
    owner = await make_user(db_session, settings, name="New Owner")
    org = await make_org(db_session, owner, name="Fresh Builders")
    ctx = await tenant_context(db_session, owner.id, org.id)
    await service.apply_pack_for_new_organization(
        db_session, ctx, business_type="specialty", commit=False
    )
    assert (await counts(db_session, org.id))["applied"] == 1
    await db_session.rollback()
    assert await counts(db_session, org.id) == EMPTY
