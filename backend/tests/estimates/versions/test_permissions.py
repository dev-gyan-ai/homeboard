"""S2-009 AC8: Owner and Project Manager change status, Office reads, Field/Client/Sub get 403,
and a project manager who can't see the project gets 404."""

from dataclasses import replace

import pytest

from app.core.errors import NotFoundError
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.versions import service as versions
from app.modules.projects import service as projects
from tests.estimates.header.kit import Crew, insert_estimate
from tests.estimates.versions.kit import BASE, sent_estimate, status_rows

ACTIONS = ("mark-sent", "mark-accepted", "reopen", "new-version")
READS = ("versions", "status-history")


@pytest.mark.parametrize("role", ["owner", "project_manager"])
async def test_owner_and_pm_can_change_status_and_read(crew: Crew, role: str) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await sent_estimate(crew.db, ctx)
    async with await crew.client(role) as c:
        assert (await c.post(f"{BASE}/{estimate_id}/mark-accepted", json={})).status_code == 200
        for read in READS:
            assert (await c.get(f"{BASE}/{estimate_id}/{read}")).status_code == 200
    other = await sent_estimate(crew.db, ctx)
    async with await crew.client(role) as c:
        assert (await c.post(f"{BASE}/{other}/new-version", json={})).status_code == 201


async def test_office_reads_but_cannot_transition(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await sent_estimate(crew.db, ctx)
    before = len(await status_rows(crew.db, estimate_id))
    async with await crew.client("office") as c:
        for read in READS:
            r = await c.get(f"{BASE}/{estimate_id}/{read}")
            assert r.status_code == 200, r.text
        assert (await c.get(f"{BASE}/{estimate_id}")).json()["editable"] is False
        for action in ACTIONS:
            r = await c.post(f"{BASE}/{estimate_id}/{action}", json={})
            assert r.status_code == 403, action
            assert r.json()["error"]["code"] == "permission_denied"
    assert len(await status_rows(crew.db, estimate_id)) == before
    row = await crew.db.get(Estimate, estimate_id, populate_existing=True)
    assert row is not None
    assert row.status == "sent"


@pytest.mark.parametrize("role", ["field", "client", "sub"])
async def test_field_client_sub_get_403_on_all_six_routes(crew: Crew, role: str) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await sent_estimate(crew.db, ctx)
    async with await crew.client(role) as c:
        for action in ACTIONS:
            r = await c.post(f"{BASE}/{estimate_id}/{action}", json={})
            assert r.status_code == 403, action
            assert str(estimate_id) not in r.text
        for read in READS:
            r = await c.get(f"{BASE}/{estimate_id}/{read}")
            assert r.status_code == 403, read
    row = await crew.db.get(Estimate, estimate_id, populate_existing=True)
    assert row is not None
    assert row.status == "sent"


async def test_service_checks_permission_too(crew: Crew) -> None:
    from app.core.errors import PermissionDeniedError

    ctx = await crew.ctx("owner")
    estimate_id = await sent_estimate(crew.db, ctx)
    office = await crew.ctx("office")
    with pytest.raises(PermissionDeniedError):
        await versions.mark_accepted(crew.db, office, estimate_id)
    with pytest.raises(PermissionDeniedError):
        await versions.create_new_version(crew.db, office, estimate_id)
    assert len(await versions.list_versions(crew.db, office, estimate_id)) == 1


async def test_project_without_visibility_is_404_for_every_service_call(crew: Crew) -> None:
    """A caller limited to assigned projects (`projects.view_assigned`) gets 404 for the
    estimates of a project they aren't on, and nothing changes."""
    owner_ctx = await crew.ctx("owner")
    seen, unseen = await crew.project("Mine"), await crew.project("Not mine")
    on_seen = await insert_estimate(crew.db, crew.org_id, project_id=seen, status="sent")
    on_unseen = await insert_estimate(crew.db, crew.org_id, project_id=unseen, status="sent")
    seen_id, unseen_id = on_seen.id, on_unseen.id
    pm = crew.users["project_manager"]
    await projects.add_team_member_rows(crew.db, owner_ctx, seen, [pm.id])
    base = await crew.ctx("project_manager")
    ctx = replace(
        base,
        permissions=frozenset(
            {"app.access", "financials.view", "estimates.manage", "projects.view_assigned"}
        ),
    )
    assert len(await versions.list_versions(crew.db, ctx, seen_id)) == 1
    for call in (
        versions.mark_sent,
        versions.mark_accepted,
        versions.reopen_as_draft,
        versions.create_new_version,
        versions.list_versions,
        versions.list_status_history,
    ):
        with pytest.raises(NotFoundError):
            await call(crew.db, ctx, unseen_id)
    row = await crew.db.get(Estimate, unseen_id, populate_existing=True)
    assert row is not None
    assert row.status == "sent"
    assert row.is_latest is True
    assert await status_rows(crew.db, unseen_id) == []
