"""S2-005 AC1, AC2, AC5, AC6, AC7, AC9 through the real routes."""

from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.modules.audit.models import AuditLog
from app.modules.estimates.header import service
from app.modules.estimates.header.models import Estimate
from tests.estimates.header.kit import ESTIMATES, Crew, build_crew, insert_estimate


async def _create(c: Any, **body: Any) -> Any:
    return await c.post(ESTIMATES, json=body)


async def test_create_on_lead_is_v1_draft_defaults(crew: Crew) -> None:
    lead_id = await crew.lead("Kitchen lead")
    async with await crew.client("project_manager") as c:
        r = await _create(c, lead_id=str(lead_id))
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["version"] == 1
        assert body["status"] == "draft"
        assert body["name"] == "Estimate"
        assert body["chain_id"] == body["id"]
        assert body["is_latest"] is True
        assert body["editable"] is True
        assert body["global_markup_pct"] == "0.00"
        assert body["tax_rate_pct"] == "0.00"
        assert body["grand_total"] == "0.00"
        assert body["line_count"] == 0
        assert body["owner"] == {
            "type": "lead",
            "id": str(lead_id),
            "name": "Kitchen lead",
            "archived": False,
        }
        assert body["created_by"]["display_name"] == "Pat Manager"
        listed = await c.get(f"/api/v1/leads/{lead_id}/estimates")
        assert [e["id"] for e in listed.json()] == [body["id"]]


async def test_create_on_project(crew: Crew) -> None:
    project_id = await crew.project("Bath")
    async with await crew.client("owner") as c:
        r = await _create(c, project_id=str(project_id), name="  Bath estimate ")
        assert r.status_code == 201, r.text
        assert r.json()["name"] == "Bath estimate"
        assert r.json()["owner"]["type"] == "project"
        assert r.json()["owner"]["name"] == "Bath"
        listed = await c.get(f"/api/v1/projects/{project_id}/estimates")
        assert [e["name"] for e in listed.json()] == ["Bath estimate"]


async def test_name_default_and_120(crew: Crew) -> None:
    lead_id = str(await crew.lead())
    async with await crew.client("owner") as c:
        assert (await _create(c, lead_id=lead_id, name="x" * 120)).status_code == 201
        for bad in ("x" * 121, "", "   ", "bad\x00name", "line\nbreak", 5):
            r = await _create(c, lead_id=lead_id, name=bad)
            assert r.status_code == 422, (bad, r.text)


async def test_owner_exactly_one(crew: Crew) -> None:
    lead_id, project_id = str(await crew.lead()), str(await crew.project())
    async with await crew.client("owner") as c:
        for body in ({}, {"lead_id": lead_id, "project_id": project_id}):
            r = await _create(c, **body)
            assert r.status_code == 422
            assert r.json()["error"]["details"][0]["code"] == "owner_required"
            assert r.json()["error"]["details"][0]["field"] == "body.lead_id"
        bad = await _create(c, lead_id="not-a-uuid")
        assert bad.status_code == 422
    count = await crew.db.scalar(select(func.count()).select_from(Estimate))
    assert count == 0


async def test_check_constraint(crew: Crew) -> None:
    lead_id, project_id = await crew.lead(), await crew.project()
    with pytest.raises(IntegrityError):
        await insert_estimate(crew.db, crew.org_id, lead_id=lead_id, project_id=project_id)
    await crew.db.rollback()
    with pytest.raises(IntegrityError):
        await insert_estimate(crew.db, crew.org_id)
    await crew.db.rollback()


async def test_several_estimates_per_owner(crew: Crew) -> None:
    lead_id = str(await crew.lead())
    async with await crew.client("owner") as c:
        for name in ("Kitchen", "Bath"):
            assert (await _create(c, lead_id=lead_id, name=name)).status_code == 201
        listed = await c.get(f"/api/v1/leads/{lead_id}/estimates")
        assert {e["name"] for e in listed.json()} == {"Kitchen", "Bath"}


async def test_create_on_foreign_lead_or_project_404(
    crew: Crew, db_session: Any, settings: Any
) -> None:
    """Proof for the `POST /api/v1/estimates` scoped route: the organization comes from the
    caller; B's lead or project is a 404 and nothing is saved; B's rows are unchanged."""
    other = await build_crew(crew.app, db_session, settings)
    b_lead, b_project = await other.lead(), await other.project()
    before = await db_session.scalar(select(func.count()).select_from(Estimate))
    async with await crew.client("owner") as c:
        for body in ({"lead_id": str(b_lead)}, {"project_id": str(b_project)}):
            r = await _create(c, **body, organization_id=str(other.org_id))
            assert r.status_code == 404, r.text
    assert await db_session.scalar(select(func.count()).select_from(Estimate)) == before
    # A's own lead works and lands in A's organization even with a body organization_id.
    async with await crew.client("owner") as c:
        r = await _create(c, lead_id=str(await crew.lead()), organization_id=str(other.org_id))
        assert r.status_code == 201
    row = await db_session.get(Estimate, r.json()["id"])
    assert row is not None
    assert row.organization_id == crew.org_id


async def test_owner_lists_latest_newest_first_hides_archived(crew: Crew) -> None:
    lead_id = await crew.lead()
    first = await insert_estimate(crew.db, crew.org_id, lead_id=lead_id, name="First")
    second = await insert_estimate(crew.db, crew.org_id, lead_id=lead_id, name="Second")
    await insert_estimate(crew.db, crew.org_id, lead_id=lead_id, name="Gone", deleted_at=func.now())
    old = await insert_estimate(
        crew.db, crew.org_id, lead_id=lead_id, name="Chain", status="superseded", is_latest=False
    )
    await insert_estimate(
        crew.db, crew.org_id, lead_id=lead_id, chain_id=old.chain_id, version=2, name="Chain v2"
    )
    await crew.db.execute(
        text("UPDATE estimates SET updated_at = now() - interval '1 day' WHERE id = :id"),
        {"id": first.id},
    )
    await crew.db.commit()
    async with await crew.client("office") as c:
        r = await c.get(f"/api/v1/leads/{lead_id}/estimates")
    assert r.status_code == 200
    rows = r.json()
    assert [e["name"] for e in rows] == ["Chain v2", "Second", "First"]
    assert rows[0]["version"] == 2
    assert all(e["grand_total"] == "0.00" and e["line_count"] == 0 for e in rows)
    assert set(rows[0]) == {
        "id",
        "chain_id",
        "name",
        "version",
        "status",
        "grand_total",
        "line_count",
        "updated_at",
    }
    assert str(second.id) in {e["id"] for e in rows}


async def test_list_unknown_parent_404(crew: Crew) -> None:
    from uuid import uuid4

    async with await crew.client("owner") as c:
        assert (await c.get(f"/api/v1/leads/{uuid4()}/estimates")).status_code == 404
        assert (await c.get(f"/api/v1/projects/{uuid4()}/estimates")).status_code == 404
        assert (await c.get("/api/v1/leads/not-a-uuid/estimates")).status_code == 422


async def test_header_update_draft_only(crew: Crew) -> None:
    lead_id = await crew.lead()
    sent = await insert_estimate(crew.db, crew.org_id, lead_id=lead_id, status="sent")
    async with await crew.client("owner") as c:
        r = await c.patch(f"{ESTIMATES}/{sent.id}", json={"name": "New"})
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "estimate_locked"
        assert "sent" in r.json()["error"]["message"]
        draft = (await _create(c, lead_id=str(lead_id))).json()
        r = await c.patch(
            f"{ESTIMATES}/{draft['id']}",
            json={"name": "Kitchen", "global_markup_pct": "12.50", "tax_rate_pct": "7.25"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["name"] == "Kitchen"
        assert r.json()["global_markup_pct"] == "12.50"
        assert r.json()["tax_rate_pct"] == "7.25"
        assert r.json()["lock_version"] == draft["lock_version"] + 1
        got = await c.get(f"{ESTIMATES}/{draft['id']}")
        assert got.json()["name"] == "Kitchen"
    await crew.db.refresh(sent)
    assert sent.name == "Estimate"


async def test_percent_rules(crew: Crew) -> None:
    lead_id = await crew.lead()
    async with await crew.client("owner") as c:
        eid = (await _create(c, lead_id=str(lead_id))).json()["id"]
        ok = await c.patch(f"{ESTIMATES}/{eid}", json={"global_markup_pct": "999.99"})
        assert ok.status_code == 200
        assert ok.json()["global_markup_pct"] == "999.99"
        for bad in ("1000", "1.234", 10, 10.5, "-1", "\uff11\uff12", "1e2", " 5", "", "abc"):
            r = await c.patch(f"{ESTIMATES}/{eid}", json={"tax_rate_pct": bad})
            assert r.status_code == 422, (bad, r.text)
        for bad_version in (0, -1, "x", 2**40, 1.5, True):
            r = await c.patch(f"{ESTIMATES}/{eid}", json={"name": "A", "base_version": bad_version})
            assert r.status_code == 422, (bad_version, r.text)


async def test_header_audit_old_new(crew: Crew) -> None:
    lead_id = await crew.lead()
    async with await crew.client("owner") as c:
        eid = (await _create(c, lead_id=str(lead_id))).json()["id"]
        await c.patch(f"{ESTIMATES}/{eid}", json={"name": "Kitchen", "global_markup_pct": "10.00"})
        # No change: no audit row, no version bump.
        again = await c.patch(f"{ESTIMATES}/{eid}", json={"name": "Kitchen"})
        assert again.json()["lock_version"] == 2
    rows = (
        await crew.db.scalars(
            select(AuditLog).where(AuditLog.action == "estimate.updated", AuditLog.entity_id == eid)
        )
    ).all()
    assert len(rows) == 1
    assert rows[0].metadata_["changes"] == {
        "name": ["Estimate", "Kitchen"],
        "global_markup_pct": ["0.00", "10.00"],
    }
    assert rows[0].metadata_["grand_total"] == ["0.00", "0.00"]
    created = await crew.db.scalar(
        select(AuditLog).where(AuditLog.action == "estimate.created", AuditLog.entity_id == eid)
    )
    assert created is not None
    assert created.metadata_["owner_type"] == "lead"


async def test_stale_base_version_409(crew: Crew) -> None:
    lead_id = await crew.lead()
    async with await crew.client("owner") as c:
        made = (await _create(c, lead_id=str(lead_id))).json()
        eid = made["id"]
        assert (
            await c.patch(f"{ESTIMATES}/{eid}", json={"name": "B", "base_version": 1})
        ).status_code == 200
        r = await c.patch(f"{ESTIMATES}/{eid}", json={"name": "C", "base_version": 1})
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "estimate_stale"
        assert r.json()["error"]["message"] == "This estimate changed, reload to continue"
        r = await c.delete(f"{ESTIMATES}/{eid}", params={"base_version": 1})
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "estimate_stale"
        assert (
            await c.delete(f"{ESTIMATES}/{eid}", params={"base_version": "x"})
        ).status_code == 422
        assert (await c.delete(f"{ESTIMATES}/{eid}", params={"base_version": 2})).status_code == 204


async def test_archive_draft_v1(crew: Crew) -> None:
    lead_id = await crew.lead()
    async with await crew.client("project_manager") as c:
        eid = (await _create(c, lead_id=str(lead_id))).json()["id"]
        assert (await c.delete(f"{ESTIMATES}/{eid}")).status_code == 204
        assert (await c.get(f"{ESTIMATES}/{eid}")).status_code == 404
        assert (await c.delete(f"{ESTIMATES}/{eid}")).status_code == 404
        assert (await c.get(f"/api/v1/leads/{lead_id}/estimates")).json() == []
    audit = await crew.db.scalar(
        select(AuditLog).where(AuditLog.action == "estimate.archived", AuditLog.entity_id == eid)
    )
    assert audit is not None


@pytest.mark.parametrize("status", ["sent", "accepted", "superseded"])
async def test_archive_sent_409(crew: Crew, status: str) -> None:
    lead_id = await crew.lead()
    row = await insert_estimate(crew.db, crew.org_id, lead_id=lead_id, status=status)
    async with await crew.client("owner") as c:
        r = await c.delete(f"{ESTIMATES}/{row.id}")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "estimate_not_archivable"
    await crew.db.refresh(row)
    assert row.deleted_at is None


async def test_archive_draft_v2_409(crew: Crew) -> None:
    lead_id = await crew.lead()
    v1 = await insert_estimate(
        crew.db, crew.org_id, lead_id=lead_id, status="superseded", is_latest=False
    )
    v2 = await insert_estimate(
        crew.db, crew.org_id, lead_id=lead_id, chain_id=v1.chain_id, version=2
    )
    async with await crew.client("owner") as c:
        r = await c.delete(f"{ESTIMATES}/{v2.id}")
    assert r.status_code == 409
    assert "Earlier versions" in r.json()["error"]["message"]


async def test_archived_row_kept(crew: Crew) -> None:
    lead_id = await crew.lead()
    async with await crew.client("owner") as c:
        eid = (await _create(c, lead_id=str(lead_id))).json()["id"]
        await c.delete(f"{ESTIMATES}/{eid}")
    row = await crew.db.scalar(select(Estimate).where(Estimate.id == eid))
    assert row is not None
    assert row.deleted_at is not None


async def test_other_org_gets_404_everywhere(crew: Crew, db_session: Any, settings: Any) -> None:
    other = await build_crew(crew.app, db_session, settings)
    b_lead = await other.lead()
    row = await insert_estimate(db_session, other.org_id, lead_id=b_lead)
    row_id = row.id
    async with await crew.client("owner") as c:
        assert (await c.get(f"{ESTIMATES}/{row_id}")).status_code == 404
        assert (await c.patch(f"{ESTIMATES}/{row_id}", json={"name": "X"})).status_code == 404
        assert (await c.delete(f"{ESTIMATES}/{row_id}")).status_code == 404
        assert (await c.get(f"/api/v1/leads/{b_lead}/estimates")).status_code == 404
    await db_session.refresh(row)
    assert row.name == "Estimate"
    assert row.deleted_at is None


async def test_service_percent_change_calls_totals(
    crew: Crew, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[Any] = []

    async def fake(db: Any, *, organization_id: Any, estimate_id: Any) -> None:
        calls.append(estimate_id)

    monkeypatch.setattr(service.totals, "refresh_totals", fake)
    lead_id = await crew.lead()
    async with await crew.client("owner") as c:
        eid = (await _create(c, lead_id=str(lead_id))).json()["id"]
        await c.patch(f"{ESTIMATES}/{eid}", json={"name": "Only name"})
        assert calls == []
        await c.patch(f"{ESTIMATES}/{eid}", json={"tax_rate_pct": "5.00"})
    assert [str(x) for x in calls] == [eid]
