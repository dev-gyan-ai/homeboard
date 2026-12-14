"""S2-010 AC9: creating, editing and archiving a template, and starting an estimate from one,
write audit rows (money content) and no secrets."""

from typing import Any
from uuid import UUID

from sqlalchemy import select

from app.modules.audit.models import AuditLog
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import body, make_estimate
from tests.estimates.templates.kit import (
    T_GROUPS,
    T_LINES,
    TEMPLATES,
    build_rich_estimate,
    save_template,
)


async def _rows(crew: Crew, entity_id: Any, action: str | None = None) -> list[AuditLog]:
    stmt = select(AuditLog).where(AuditLog.entity_id == UUID(str(entity_id)))
    if action:
        stmt = stmt.where(AuditLog.action == action)
    return list((await crew.db.execute(stmt.order_by(AuditLog.created_at, AuditLog.id))).scalars())


async def test_create_edit_archive_start_each_write_a_row(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id, code = await build_rich_estimate(crew.db, ctx)
    pm = crew.users["project_manager"].id
    lead_id = await crew.lead()
    async with await crew.client("project_manager") as c:
        created = (
            await c.post(
                f"{TEMPLATES}/from-estimate",
                json={"estimate_id": str(estimate_id), "name": "Audited"},
            )
        ).json()
        tid = created["id"]
        rows = await _rows(crew, tid, "estimate_template.created")
        assert len(rows) == 1
        assert rows[0].actor_user_id == pm
        assert rows[0].organization_id == crew.org_id
        assert rows[0].entity_type == "estimate_template"
        assert rows[0].metadata_["source_estimate_id"] == str(estimate_id)
        assert rows[0].metadata_["grand_total"] == created["grand_total"]
        assert rows[0].metadata_["line_count"] == 4

        # header edit
        r = await c.patch(f"{TEMPLATES}/{tid}", json={"name": "Audited 2", "tax_rate_pct": "0"})
        assert r.status_code == 200
        updated = await _rows(crew, tid, "estimate_template.updated")
        assert len(updated) == 1
        assert updated[0].metadata_["changes"]["name"] == ["Audited", "Audited 2"]
        assert updated[0].metadata_["changes"]["tax_rate_pct"] == ["7.50", "0.00"]
        old_total, new_total = updated[0].metadata_["grand_total"]
        assert old_total == created["grand_total"]
        assert new_total == r.json()["template"]["grand_total"]
        assert old_total != new_total
        # an edit that changes nothing writes nothing
        await c.patch(f"{TEMPLATES}/{tid}", json={"name": "Audited 2"})
        assert len(await _rows(crew, tid, "estimate_template.updated")) == 1

        # content edits: one row each, with the op and the total before and after
        sheet = r.json()
        line_id = sheet["lines"][0]["id"]
        group_id = sheet["groups"][0]["id"]
        steps: list[tuple[str, str, Any, str]] = [
            ("POST", f"{TEMPLATES}/{tid}/groups", {"name": "New"}, "group.add"),
            ("POST", f"{TEMPLATES}/{tid}/lines", body(code), "line.add"),
            ("PATCH", f"{T_LINES}/{line_id}", {"quantity": "9"}, "line.update"),
            ("POST", f"{T_LINES}/{line_id}/duplicate", {}, "line.duplicate"),
            ("PATCH", f"{T_GROUPS}/{group_id}", {"name": "Renamed"}, "group.update"),
            ("DELETE", f"{T_LINES}/{line_id}", None, "line.delete"),
        ]
        for seen, (method, url, payload, op) in enumerate(steps):
            r = await c.request(method, url, json=payload)
            assert r.status_code == 200, (op, r.text)
            rows = await _rows(crew, tid, "estimate_template.sheet_changed")
            assert len(rows) == seen + 1, op
            assert rows[-1].metadata_["op"] == op
            assert rows[-1].actor_user_id == pm
            assert rows[-1].metadata_["grand_total"][1] == r.json()["template"]["grand_total"]
        update_row = (await _rows(crew, tid, "estimate_template.sheet_changed"))[2]
        assert update_row.metadata_["changes"]["quantity"][1] == "9.000"

        # start
        r = await c.post(f"{TEMPLATES}/{tid}/start", json={"lead_id": str(lead_id)})
        assert r.status_code == 201
        started = await _rows(crew, tid, "estimate_template.started")
        assert len(started) == 1
        assert started[0].metadata_["estimate_id"] == r.json()["id"]
        assert started[0].metadata_["grand_total"] == r.json()["grand_total"]
        assert len(await _rows(crew, r.json()["id"], "estimate.created")) == 1

        # archive
        assert (await c.delete(f"{TEMPLATES}/{tid}")).status_code == 204
        archived = await _rows(crew, tid, "estimate_template.archived")
        assert len(archived) == 1
        assert archived[0].metadata_["name"] == "Audited 2"


async def test_failed_requests_write_no_audit_row(crew: Crew) -> None:
    estimate_id = await make_estimate(crew.db, await crew.ctx("owner"))
    template = await save_template(crew, estimate_id, "Quiet")
    before = len(await _rows(crew, template["id"]))
    async with await crew.client("owner") as c:
        assert (
            await c.patch(f"{TEMPLATES}/{template['id']}", json={"name": "x" * 200})
        ).status_code == 422
        assert (
            await c.patch(f"{TEMPLATES}/{template['id']}", json={"name": "New", "base_version": 99})
        ).status_code == 409
        assert (
            await c.post(f"{TEMPLATES}/{template['id']}/groups", json={"name": ""})
        ).status_code == 422
    assert len(await _rows(crew, template["id"])) == before
