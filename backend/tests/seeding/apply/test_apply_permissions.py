"""S2-012 AC5: only the Owner (`org.manage`) can use the starter pack routes."""

import pytest

from app.core.errors import PermissionDeniedError
from app.modules.seeding import service
from app.modules.seeding.packs import PackId
from tests.estimates.header.kit import Crew
from tests.helpers.auth import signed_in_client
from tests.seeding.apply.kit import EMPTY, counts
from tests.seeding.apply.kit import PACKS as URL

ROLES = ["project_manager", "office", "field", "client", "sub"]


@pytest.mark.parametrize("role", ROLES)
async def test_non_owner_forbidden_on_all_routes(crew: Crew, role: str) -> None:
    async with await crew.client(role) as c:
        assert (await c.get(URL)).status_code == 403
        assert (await c.get(f"{URL}/applied")).status_code == 403
        assert (await c.post(f"{URL}/remodeler/apply")).status_code == 403
    assert await counts(crew.db, crew.org_id) == EMPTY


async def test_owner_allowed(crew: Crew) -> None:
    async with await crew.client("owner") as c:
        assert (await c.get(URL)).status_code == 200
        assert (await c.get(f"{URL}/applied")).status_code == 200
        assert (await c.post(f"{URL}/specialty/apply")).status_code == 200


async def test_non_member_is_404(crew: Crew, other_crew: Crew) -> None:
    async with await signed_in_client(
        crew.app, crew.db, other_crew.users["owner"].id, org_id=crew.org_id
    ) as c:
        assert (await c.post(f"{URL}/remodeler/apply")).status_code == 404
        assert (await c.get(URL)).status_code == 404
    assert await counts(crew.db, crew.org_id) == EMPTY


async def test_service_checks_permission_too(crew: Crew) -> None:
    pm = await crew.ctx("project_manager")
    with pytest.raises(PermissionDeniedError):
        await service.apply_starter_pack(crew.db, pm, PackId.REMODELER)
    with pytest.raises(PermissionDeniedError):
        await service.list_applied_packs(crew.db, pm)
    with pytest.raises(PermissionDeniedError):
        await service.apply_pack_for_new_organization(crew.db, pm, business_type="remodeler")
