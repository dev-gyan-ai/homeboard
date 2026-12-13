"""S2-006 AC11: every edit writes one `estimate.sheet_changed` row with what changed and the
estimate's grand total before and after."""

from typing import Any

from sqlalchemy import select

from app.modules.audit.models import AuditLog
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import ESTIMATES, GROUPS, LINES, body, make_cost_code, make_estimate


async def _rows(crew: Crew, estimate_id: Any) -> list[AuditLog]:
    stmt = (
        select(AuditLog)
        .where(AuditLog.entity_id == estimate_id, AuditLog.action == "estimate.sheet_changed")
        .order_by(AuditLog.created_at, AuditLog.id)
    )
    return list((await crew.db.execute(stmt)).scalars())


async def test_each_op_writes_one_row(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx)
    seen = 0
    async with await crew.client("project_manager") as c:

        async def step(method: str, url: str, payload: Any, op: str) -> AuditLog:
            nonlocal seen
            r = await c.request(method, url, json=payload)
            assert r.status_code == 200, (op, r.text)
            rows = await _rows(crew, estimate_id)
            assert len(rows) == seen + 1, op
            seen += 1
            row = rows[-1]
            assert row.metadata_["op"] == op
            assert row.actor_user_id == crew.users["project_manager"].id
            assert row.organization_id == crew.org_id
            assert row.entity_type == "estimate"
            assert len(row.metadata_["grand_total"]) == 2
            return row

        row = await step("POST", f"{ESTIMATES}/{estimate_id}/groups", {"name": "G1"}, "group.add")
        group_id = row.metadata_["group_id"]
        assert row.metadata_["grand_total"] == ["0.00", "0.00"]
        await step("POST", f"{ESTIMATES}/{estimate_id}/groups", {"name": "G2"}, "group.add")
        row = await step(
            "POST",
            f"{ESTIMATES}/{estimate_id}/lines",
            body(code, group_id=group_id, quantity="2", unit_cost="50.00", markup_pct="10"),
            "line.add",
        )
        line_id = row.metadata_["line_id"]
        assert row.metadata_["grand_total"] == ["0.00", "110.00"]
        assert row.metadata_["unit_cost"] == "50.00"
        row = await step(
            "PATCH", f"{LINES}/{line_id}", {"quantity": "3", "unit": "m"}, "line.update"
        )
        assert row.metadata_["changes"] == {
            "quantity": ["2.000", "3.000"],
            "unit": ["ea", "m"],
        }
        assert row.metadata_["grand_total"] == ["110.00", "165.00"]
        row = await step("POST", f"{LINES}/{line_id}/duplicate", {}, "line.duplicate")
        assert row.metadata_["grand_total"] == ["165.00", "330.00"]
        await step(
            "POST",
            f"{LINES}/{line_id}/move",
            {"group_id": (await _group_ids(c, estimate_id))[1], "position": 0},
            "line.move",
        )
        await step("PATCH", f"{GROUPS}/{group_id}", {"name": "Renamed"}, "group.update")
        ids = await _group_ids(c, estimate_id)
        await step(
            "POST",
            f"{ESTIMATES}/{estimate_id}/groups/reorder",
            {"group_ids": list(reversed(ids))},
            "group.reorder",
        )
        await step("DELETE", f"{LINES}/{line_id}", None, "line.delete")
        row = await step("DELETE", f"{GROUPS}/{ids[0]}", None, "group.delete")
        assert row.metadata_["lines_removed"] == 1
        assert row.metadata_["grand_total"] == ["165.00", "0.00"]


async def _group_ids(c: Any, estimate_id: Any) -> list[str]:
    out = (await c.get(f"{ESTIMATES}/{estimate_id}/sheet")).json()
    return [g["id"] for g in out["groups"]]


async def test_failed_edit_writes_no_audit_row(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await make_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        r = await c.post(
            f"{ESTIMATES}/{estimate_id}/lines", json=body("00000000-0000-0000-0000-000000000000")
        )
        assert r.status_code == 404
    assert await _rows(crew, estimate_id) == []
