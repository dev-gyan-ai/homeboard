"""S2-009 AC1 and AC2: the transition matrix, who and when, locking of non-draft estimates."""

from uuid import UUID

import pytest
from sqlalchemy import select

from app.modules.estimates.header.models import Estimate
from app.modules.estimates.versions import service as versions
from tests.estimates.header.kit import Crew
from tests.estimates.versions.kit import (
    BASE,
    audit_rows,
    in_status,
    status_rows,
)

STATUSES = ["draft", "sent", "accepted", "superseded"]
ACTIONS = ["mark-sent", "mark-accepted", "reopen", "new-version"]

# (status, action) -> expected HTTP status; 200/201 changes or tolerates, 409 refuses
ALLOWED: dict[tuple[str, str], int] = {
    ("draft", "mark-sent"): 200,
    ("sent", "mark-sent"): 200,  # already Sent: tolerated no-op
    ("sent", "mark-accepted"): 200,
    ("sent", "reopen"): 200,
    ("draft", "reopen"): 200,  # already Draft: tolerated no-op
    ("sent", "new-version"): 201,
}
NO_OP = {("sent", "mark-sent"), ("draft", "reopen")}


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("status", STATUSES)
async def test_every_status_action_pair(crew: Crew, status: str, action: str) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await in_status(crew.db, ctx, status)
    before = len(await status_rows(crew.db, estimate_id))
    row = await crew.db.get(Estimate, estimate_id, populate_existing=True)
    assert row is not None
    assert row.status == status
    version_before = row.lock_version
    expected = ALLOWED.get((status, action), 409)
    async with await crew.client("owner") as c:
        r = await c.post(f"{BASE}/{estimate_id}/{action}", json={})
    assert r.status_code == expected, (status, action, r.text)
    after = await status_rows(crew.db, estimate_id)
    await crew.db.refresh(row)
    if expected == 409:
        err = r.json()["error"]
        assert err["code"] == "invalid_transition"
        assert f"A {status} estimate can't be" in err["message"]
        assert len(after) == before
        assert row.status == status
        assert row.lock_version == version_before
    elif (status, action) in NO_OP:
        assert len(after) == before
        assert row.lock_version == version_before
    else:
        assert len(after) == before + 1
        assert row.lock_version == version_before + 1


async def test_transition_records_who_when_and_audit(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await in_status(crew.db, ctx, "draft")
    async with await crew.client("project_manager") as c:
        assert (await c.post(f"{BASE}/{estimate_id}/mark-sent", json={})).status_code == 200
        assert (await c.post(f"{BASE}/{estimate_id}/mark-accepted", json={})).status_code == 200
    pm = crew.users["project_manager"].id
    rows = await status_rows(crew.db, estimate_id)
    assert [(r.from_status, r.to_status, r.actor_kind) for r in rows] == [
        ("draft", "sent", "user"),
        ("sent", "accepted", "user"),
    ]
    assert all(r.changed_by_user_id == pm and r.changed_at is not None for r in rows)
    audits = await audit_rows(crew.db, estimate_id, "estimate.status_changed")
    assert len(audits) == 2
    assert {a.actor_user_id for a in audits} == {pm}
    assert {a.organization_id for a in audits} == {crew.org_id}
    assert sorted(a.metadata_["to"] for a in audits) == ["accepted", "sent"]
    assert all(a.metadata_["version"] == 1 for a in audits)
    row = await crew.db.get(Estimate, estimate_id, populate_existing=True)
    assert row is not None
    assert row.status_changed_by_user_id == pm
    assert row.accepted_at is not None
    assert row.sent_at is not None


async def test_reopen_returns_to_draft_and_is_editable(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await in_status(crew.db, ctx, "sent")
    async with await crew.client("owner") as c:
        r = await c.post(f"{BASE}/{estimate_id}/reopen", json={})
        assert r.status_code == 200
        assert r.json()["status"] == "draft"
        assert r.json()["editable"] is True
        assert (await c.patch(f"{BASE}/{estimate_id}", json={"name": "Again"})).status_code == 200


async def test_sent_accepted_superseded_reject_sheet_and_header_edits(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    async with await crew.client("owner") as c:
        for status in ("sent", "accepted", "superseded"):
            estimate_id = await in_status(crew.db, ctx, status)
            sheet = (await c.get(f"{BASE}/{estimate_id}/sheet")).json()
            line_id, group_id = sheet["lines"][0]["id"], sheet["groups"][0]["id"]
            calls = [
                ("PATCH", f"{BASE}/{estimate_id}", {"name": "Nope"}),
                ("POST", f"{BASE}/{estimate_id}/groups", {"name": "New"}),
                ("PATCH", f"/api/v1/estimate-groups/{group_id}", {"name": "Nope"}),
                ("DELETE", f"/api/v1/estimate-groups/{group_id}", None),
                ("PATCH", f"/api/v1/estimate-lines/{line_id}", {"quantity": "9"}),
                ("DELETE", f"/api/v1/estimate-lines/{line_id}", None),
                ("POST", f"/api/v1/estimate-lines/{line_id}/duplicate", {}),
                (
                    "POST",
                    f"{BASE}/{estimate_id}/lines",
                    {
                        "description": "New",
                        "cost_code_id": sheet["lines"][0]["cost_code"]["id"],
                        "quantity": "1",
                        "unit": "ea",
                        "unit_cost": "5.00",
                    },
                ),
                (
                    "POST",
                    f"/api/v1/estimate-lines/{line_id}/move",
                    {"group_id": group_id, "position": 0},
                ),
                ("POST", f"{BASE}/{estimate_id}/groups/reorder", {"group_ids": [group_id]}),
            ]
            for method, url, body in calls:
                r = await c.request(method, url, json=body)
                assert r.status_code == 409, (status, method, url, r.text)
                assert r.json()["error"]["code"] == "estimate_locked"
            assert (await c.get(f"{BASE}/{estimate_id}/sheet")).json() == sheet


async def test_accepted_cannot_reopen_archive_or_revise(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await in_status(crew.db, ctx, "accepted")
    async with await crew.client("owner") as c:
        assert (await c.post(f"{BASE}/{estimate_id}/reopen", json={})).status_code == 409
        assert (await c.post(f"{BASE}/{estimate_id}/new-version", json={})).status_code == 409
        r = await c.delete(f"{BASE}/{estimate_id}")
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "estimate_not_archivable"
        got = (await c.get(f"{BASE}/{estimate_id}")).json()
    assert got["status"] == "accepted"
    assert got["editable"] is False
    rows = (await crew.db.execute(select(Estimate).where(Estimate.id == UUID(got["id"])))).all()
    assert len(rows) == 1


async def test_stale_base_version_is_409_and_changes_nothing(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await in_status(crew.db, ctx, "draft")
    row = await crew.db.get(Estimate, estimate_id, populate_existing=True)
    assert row is not None
    current = row.lock_version
    stale = current - 1
    async with await crew.client("owner") as c:
        r = await c.post(f"{BASE}/{estimate_id}/mark-sent", json={"base_version": stale})
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "estimate_stale"
        ok = await c.post(f"{BASE}/{estimate_id}/mark-sent", json={"base_version": current})
        assert ok.status_code == 200
    assert [r.to_status for r in await status_rows(crew.db, estimate_id)] == ["sent"]
    assert versions.TransitionOutcome.DONE.value == "done"


@pytest.mark.parametrize(
    "body", [{"base_version": 0}, {"base_version": "x"}, {"base_version": 1.5}]
)
async def test_bad_base_version_is_422(crew: Crew, body: dict[str, object]) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await in_status(crew.db, ctx, "draft")
    async with await crew.client("owner") as c:
        r = await c.post(f"{BASE}/{estimate_id}/mark-sent", json=body)
    assert r.status_code == 422
