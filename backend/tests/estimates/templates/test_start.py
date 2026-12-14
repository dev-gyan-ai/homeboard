"""S2-010 AC3, AC4, AC11: start an estimate from a template."""

import time
from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select, update

from app.modules.audit.models import AuditLog
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.lines.fields import GROUP_VALUE_FIELDS, LINE_VALUE_FIELDS
from app.modules.estimates.lines.models import EstimateGroup, EstimateLine
from app.modules.estimates.templates.models import (
    EstimateTemplate,
    EstimateTemplateGroup,
    EstimateTemplateLine,
)
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import ESTIMATES, make_cost_code, make_estimate
from tests.estimates.templates.kit import (
    TEMPLATES,
    archive_code,
    save_template,
    seeded_template,
)


async def _sheet(c: Any, estimate_id: str) -> dict[str, Any]:
    r = await c.get(f"{ESTIMATES}/{estimate_id}/sheet")
    assert r.status_code == 200, r.text
    out: dict[str, Any] = r.json()
    return out


async def test_start_creates_v1_draft_exact_copy(crew: Crew) -> None:
    template, _ = await seeded_template(crew, "Kitchen")
    lead_id = await crew.lead("Smith kitchen")
    async with await crew.client("project_manager") as c:
        r = await c.post(f"{TEMPLATES}/{template['id']}/start", json={"lead_id": str(lead_id)})
        assert r.status_code == 201, r.text
        est = r.json()
        assert est["name"] == "Kitchen"  # named after the template by default
        assert est["version"] == 1
        assert est["status"] == "draft"
        assert est["is_latest"] is True
        assert est["owner"]["type"] == "lead"
        assert est["owner"]["id"] == str(lead_id)
        assert est["source_template_id"] == template["id"]
        assert est["global_markup_pct"] == template["global_markup_pct"]
        assert est["tax_rate_pct"] == template["tax_rate_pct"]
        assert est["grand_total"] == template["grand_total"]
        assert est["line_count"] == template["line_count"] == 4
        assert est["editable"] is True
        renamed = await c.post(
            f"{TEMPLATES}/{template['id']}/start",
            json={"lead_id": str(lead_id), "name": "  Smith kitchen v1 "},
        )
        assert renamed.status_code == 201
        assert renamed.json()["name"] == "Smith kitchen v1"
        sheet = await _sheet(c, est["id"])
        assert sheet["totals"]["grand_total"] == template["grand_total"]

    t_groups = (
        (
            await crew.db.execute(
                select(EstimateTemplateGroup)
                .where(EstimateTemplateGroup.template_id == template["id"])
                .order_by(EstimateTemplateGroup.position)
            )
        )
        .scalars()
        .all()
    )
    e_groups = (
        (
            await crew.db.execute(
                select(EstimateGroup)
                .where(EstimateGroup.estimate_id == est["id"])
                .order_by(EstimateGroup.position)
            )
        )
        .scalars()
        .all()
    )
    assert [g.name for g in e_groups] == [g.name for g in t_groups] == ["Demolition", "Framing"]
    ids = {}
    for t, e in zip(t_groups, e_groups, strict=True):
        ids[t.id] = e.id
        assert e.position == t.position
        for field in GROUP_VALUE_FIELDS:
            assert getattr(e, field) == getattr(t, field), field
    t_lines = (
        (
            await crew.db.execute(
                select(EstimateTemplateLine).where(
                    EstimateTemplateLine.template_id == template["id"]
                )
            )
        )
        .scalars()
        .all()
    )
    e_lines = (
        (await crew.db.execute(select(EstimateLine).where(EstimateLine.estimate_id == est["id"])))
        .scalars()
        .all()
    )
    assert len(t_lines) == len(e_lines) == 4
    by_place = {(r.group_id, r.position): r for r in e_lines}
    for t in t_lines:
        e = by_place[(ids[t.group_id], t.position)]
        # Every field of the line schema must be copied: this fails if one is left out.
        for field in LINE_VALUE_FIELDS:
            assert getattr(e, field) == getattr(t, field), field
    # The template is unchanged.
    row = await crew.db.get(EstimateTemplate, template["id"], populate_existing=True)
    assert row is not None
    assert row.lock_version == 1
    assert row.line_count == 4
    assert f"{row.grand_total:.2f}" == template["grand_total"]


async def test_on_project_and_on_lead(crew: Crew) -> None:
    template, _ = await seeded_template(crew, "Bath")
    project_id = await crew.project("Smith bath")
    lead_id = await crew.lead("Jones bath")
    async with await crew.client("owner") as c:
        on_project = await c.post(
            f"{TEMPLATES}/{template['id']}/start", json={"project_id": str(project_id)}
        )
        assert on_project.status_code == 201, on_project.text
        assert on_project.json()["owner"]["type"] == "project"
        on_lead = await c.post(
            f"{TEMPLATES}/{template['id']}/start", json={"lead_id": str(lead_id)}
        )
        assert on_lead.status_code == 201
        listed = (await c.get(f"/api/v1/projects/{project_id}/estimates")).json()
        assert [e["id"] for e in listed] == [on_project.json()["id"]]
        listed = (await c.get(f"/api/v1/leads/{lead_id}/estimates")).json()
        assert [e["id"] for e in listed] == [on_lead.json()["id"]]


async def test_start_owner_rules(crew: Crew, other_crew: Crew) -> None:
    template, _ = await seeded_template(crew, "Rules")
    lead_id = await crew.lead()
    project_id = await crew.project()
    foreign_lead = await other_crew.lead()
    foreign_project = await other_crew.project()
    async with await crew.client("owner") as c:
        url = f"{TEMPLATES}/{template['id']}/start"
        r = await c.post(url, json={})
        assert r.status_code == 422
        assert r.json()["error"]["details"][0]["code"] == "owner_required"
        r = await c.post(url, json={"lead_id": str(lead_id), "project_id": str(project_id)})
        assert r.status_code == 422
        assert (await c.post(url, json={"lead_id": str(foreign_lead)})).status_code == 404
        assert (await c.post(url, json={"project_id": str(foreign_project)})).status_code == 404
        assert (await c.post(url, json={"lead_id": str(uuid4())})).status_code == 404
        for bad in ({"name": ""}, {"name": "x" * 121}, {"name": "a\x00b"}, {"name": 4}):
            r = await c.post(url, json={"lead_id": str(lead_id), **bad})
            assert r.status_code == 422, bad
    count = await crew.db.scalar(
        select(func.count()).select_from(Estimate).where(Estimate.organization_id == crew.org_id)
    )
    assert count == 1  # only the estimate the template was made from; nothing half-created


async def test_start_foreign_template_or_owner_404(crew: Crew, other_crew: Crew) -> None:
    mine, _ = await seeded_template(crew, "Mine")
    theirs, _ = await seeded_template(other_crew, "Theirs")
    my_lead = await crew.lead()
    their_lead = await other_crew.lead()
    async with await crew.client("owner") as c:
        r = await c.post(f"{TEMPLATES}/{theirs['id']}/start", json={"lead_id": str(my_lead)})
        assert r.status_code == 404
        r = await c.post(f"{TEMPLATES}/{theirs['id']}/start", json={"lead_id": str(their_lead)})
        assert r.status_code == 404
        r = await c.post(f"{TEMPLATES}/{mine['id']}/start", json={"lead_id": str(their_lead)})
        assert r.status_code == 404
        assert (
            await c.post(f"{TEMPLATES}/{uuid4()}/start", json={"lead_id": str(my_lead)})
        ).status_code == 404
    for org_id in (crew.org_id, other_crew.org_id):
        started = await crew.db.scalar(
            select(func.count())
            .select_from(Estimate)
            .where(Estimate.organization_id == org_id, Estimate.source_template_id.is_not(None))
        )
        assert started == 0


async def test_start_archived_template_404(crew: Crew) -> None:
    template, _ = await seeded_template(crew, "Old")
    lead_id = await crew.lead()
    async with await crew.client("owner") as c:
        assert (await c.delete(f"{TEMPLATES}/{template['id']}")).status_code == 204
        r = await c.post(f"{TEMPLATES}/{template['id']}/start", json={"lead_id": str(lead_id)})
        assert r.status_code == 404


async def test_archived_cost_code_kept_and_flagged(crew: Crew) -> None:
    template, code = await seeded_template(crew, "Archived code")
    lead_id = await crew.lead()
    await archive_code(crew.db, await crew.ctx("owner"), code)
    async with await crew.client("owner") as c:
        r = await c.post(f"{TEMPLATES}/{template['id']}/start", json={"lead_id": str(lead_id)})
        assert r.status_code == 201, r.text
        sheet = await _sheet(c, r.json()["id"])
        assert len(sheet["lines"]) == 4
        for line in sheet["lines"]:
            assert line["cost_code"]["id"] == str(code)
            assert line["cost_code"]["archived"] is True  # the UI flags "cost code archived"
        template_sheet = (await c.get(f"{TEMPLATES}/{template['id']}/sheet")).json()
        assert all(line["cost_code"]["archived"] for line in template_sheet["lines"])


async def test_unresolvable_code_becomes_null(crew: Crew, other_crew: Crew) -> None:
    """A template line whose code is not this organization's (it can only get there through bad
    data) never carries that code into an estimate, and starting does not fail."""
    template, code = await seeded_template(crew, "Foreign code")
    foreign = await make_cost_code(other_crew.db, await other_crew.ctx("owner"))
    await crew.db.execute(
        update(EstimateTemplateLine)
        .where(EstimateTemplateLine.template_id == template["id"])
        .values(cost_code_id=foreign)
    )
    await crew.db.execute(
        update(EstimateTemplateGroup)
        .where(EstimateTemplateGroup.template_id == template["id"])
        .values(cost_code_id=foreign)
    )
    await crew.db.commit()
    lead_id = await crew.lead()
    async with await crew.client("owner") as c:
        r = await c.post(f"{TEMPLATES}/{template['id']}/start", json={"lead_id": str(lead_id)})
        assert r.status_code == 201, r.text
        sheet = await _sheet(c, r.json()["id"])
    assert len(sheet["lines"]) == 4
    assert all(line["cost_code"] is None for line in sheet["lines"])
    assert all(g["cost_code_id"] is None for g in sheet["groups"])
    assert r.json()["grand_total"] == template["grand_total"]
    assert code  # the organization's own code was not what the lines pointed at


async def test_start_300_lines_under_3s(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx, global_markup="12.50", tax_rate="6.00")
    lead_id = await crew.lead()
    async with await crew.client("owner") as c:
        group = (await c.post(f"{ESTIMATES}/{estimate_id}/groups", json={"name": "Big"})).json()[
            "groups"
        ][0]["id"]
    from app.modules.estimates.lines.models import EstimateLine as Line

    rows = [
        {
            "organization_id": crew.org_id,
            "estimate_id": estimate_id,
            "group_id": group,
            "position": i,
            "description": f"Line {i}",
            "cost_code_id": code,
            "quantity": Decimal("1.500"),
            "unit": "ea",
            "unit_cost": Decimal("10.01"),
        }
        for i in range(300)
    ]
    await crew.db.execute(Line.__table__.insert(), rows)
    await crew.db.commit()
    template = await save_template(crew, estimate_id, "Three hundred")
    assert template["line_count"] == 300
    async with await crew.client("owner") as c:
        started = time.perf_counter()
        r = await c.post(f"{TEMPLATES}/{template['id']}/start", json={"lead_id": str(lead_id)})
        elapsed = time.perf_counter() - started
        assert r.status_code == 201, r.text
        assert elapsed < 3, elapsed
        assert r.json()["line_count"] == 300
        assert r.json()["grand_total"] == template["grand_total"]


async def test_start_writes_audit_rows(crew: Crew) -> None:
    template, _ = await seeded_template(crew, "Audited")
    lead_id = await crew.lead()
    async with await crew.client("owner") as c:
        r = await c.post(f"{TEMPLATES}/{template['id']}/start", json={"lead_id": str(lead_id)})
    estimate_id = r.json()["id"]
    started = (
        (
            await crew.db.execute(
                select(AuditLog).where(
                    AuditLog.action == "estimate_template.started",
                    AuditLog.organization_id == crew.org_id,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(started) == 1
    assert started[0].metadata_["estimate_id"] == estimate_id
    assert started[0].metadata_["template_id"] == template["id"]
    created = (
        (
            await crew.db.execute(
                select(AuditLog).where(
                    AuditLog.action == "estimate.created", AuditLog.entity_id == estimate_id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(created) == 1
    assert created[0].metadata_["source_template_id"] == template["id"]


async def test_start_and_save_lock_their_source(crew: Crew) -> None:
    """Start and save read groups and lines under a lock, so an edit can't split the copy."""
    import inspect

    from app.modules.estimates.templates import service

    start_src = inspect.getsource(service.start_estimate_from_template)
    save_src = inspect.getsource(service.save_estimate_as_template)
    assert "lock=True" in start_src
    assert "with_for_update(read=True)" in save_src
    template, _ = await seeded_template(crew, "Locked")
    lead_id = await crew.lead()
    async with await crew.client("owner") as c:
        assert (
            await c.post(f"{TEMPLATES}/{template['id']}/start", json={"lead_id": str(lead_id)})
        ).status_code == 201
