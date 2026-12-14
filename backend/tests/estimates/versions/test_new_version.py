"""S2-009 AC3 (new version copies everything), AC4 (accepting), AC12 (edge cases)."""

from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.modules.catalog.enums import CostType
from app.modules.estimates import totals
from app.modules.estimates.enums import LineType
from app.modules.estimates.header import service as header
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.lines import service as sheet
from app.modules.estimates.lines.fields import GROUP_VALUE_FIELDS, LINE_VALUE_FIELDS
from app.modules.estimates.lines.models import EstimateGroup, EstimateLine
from app.modules.estimates.lines.schemas import GroupCreate
from app.modules.estimates.versions import service as versions
from tests.estimates.header.kit import Crew, insert_estimate
from tests.estimates.lines.kit import make_cost_code
from tests.estimates.versions.kit import (
    BASE,
    accepted_estimate,
    audit_rows,
    draft_with_lines,
    sent_estimate,
    status_rows,
)

TOTAL_FIELDS = (
    "cost_total",
    "markup_total",
    "price_subtotal",
    "tax_total",
    "grand_total",
    "line_count",
    "global_markup_pct",
    "tax_rate_pct",
)


async def _rows(
    crew: Crew, estimate_id: UUID
) -> tuple[list[EstimateGroup], dict[UUID, list[EstimateLine]]]:
    groups = list(
        (
            await crew.db.execute(
                select(EstimateGroup)
                .where(EstimateGroup.estimate_id == estimate_id)
                .order_by(EstimateGroup.position)
                .execution_options(populate_existing=True)
            )
        ).scalars()
    )
    lines = list(
        (
            await crew.db.execute(
                select(EstimateLine)
                .where(EstimateLine.estimate_id == estimate_id)
                .order_by(EstimateLine.position)
                .execution_options(populate_existing=True)
            )
        ).scalars()
    )
    by_group: dict[UUID, list[EstimateLine]] = {g.id: [] for g in groups}
    for line in lines:
        by_group[line.group_id].append(line)
    return groups, by_group


async def _load_row(crew: Crew, estimate_id: UUID) -> Estimate:
    row = await crew.db.get(Estimate, estimate_id, populate_existing=True)
    assert row is not None
    return row


async def test_copies_header_groups_order_and_every_line_field(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code_a, code_b = await make_cost_code(crew.db, ctx), await make_cost_code(crew.db, ctx)
    estimate_id = await draft_with_lines(
        crew.db, ctx, unit_costs=(), global_markup="12.5", tax_rate="7.75", name="Bath"
    )
    await sheet.add_group(crew.db, ctx, estimate_id, header_group("Rough-in", cost_code_id=code_a))
    await sheet.add_group(crew.db, ctx, estimate_id, header_group("Finish"))
    groups = (await sheet.get_estimate_sheet(crew.db, ctx, estimate_id)).groups
    assert [g.name for g in groups] == ["Rough-in", "Finish"]
    # one line per distinct value set; every LINE_VALUE_FIELD is set to a non-default value
    distinct: dict[str, object] = {
        "description": "Copper pipe",
        "cost_code_id": code_b,
        "quantity": Decimal("3.250"),
        "unit": "lf",
        "unit_cost": Decimal("12.34"),
        "markup_pct": Decimal("33.33"),
        "line_type": LineType.ALTERNATE.value,
        "is_included": True,
        "is_taxable": False,
        "alternate_to": "Plastic pipe",
        "cost_type": CostType.EQUIPMENT.value,
        "catalog_item_id": uuid4(),
    }
    assert set(distinct) == set(LINE_VALUE_FIELDS), "add a non-default value for the new field"
    for i, group in enumerate(groups):
        for j in range(2):
            crew.db.add(
                EstimateLine(
                    organization_id=crew.org_id,
                    estimate_id=estimate_id,
                    group_id=group.id,
                    position=j,
                    **{**distinct, "description": f"Line {i}-{j}"},  # type: ignore[arg-type]
                )
            )
    await crew.db.flush()
    await totals.refresh_totals(crew.db, organization_id=crew.org_id, estimate_id=estimate_id)
    await crew.db.commit()
    await versions.mark_sent(crew.db, ctx, estimate_id)

    new = await versions.create_new_version(crew.db, ctx, estimate_id)
    src_groups, src_lines = await _rows(crew, estimate_id)
    new_groups, new_lines = await _rows(crew, new.id)
    assert [g.id for g in new_groups] != [g.id for g in src_groups]  # new rows, not moved
    assert len(new_groups) == len(src_groups) == 2
    for s, n in zip(src_groups, new_groups, strict=True):
        assert n.estimate_id == new.id
        assert n.position == s.position
        for field in GROUP_VALUE_FIELDS:
            assert getattr(n, field) == getattr(s, field), field
        assert [ln.position for ln in new_lines[n.id]] == [ln.position for ln in src_lines[s.id]]
        assert len(new_lines[n.id]) == 2
        for sl, nl in zip(src_lines[s.id], new_lines[n.id], strict=True):
            assert nl.id != sl.id
            assert nl.estimate_id == new.id
            for field in LINE_VALUE_FIELDS:
                assert getattr(nl, field) == getattr(sl, field), field
    src = await _load_row(crew, estimate_id)
    nrow = await _load_row(crew, new.id)
    for field in (*TOTAL_FIELDS, "name", "lead_id", "project_id", "chain_id", "source_template_id"):
        assert getattr(nrow, field) == getattr(src, field), field
    assert (new.version, new.status.value, new.is_latest) == (2, "draft", True)
    assert new.editable is True
    assert new.created_by is not None


def header_group(name: str, **kw: object) -> "GroupCreate":
    return GroupCreate.model_validate({"name": name, **kw})


async def test_snapshot_totals_equal_live_totals(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await sent_estimate(
        crew.db, ctx, unit_costs=("33.33", "0.01", "1234.56"), global_markup="7.5", tax_rate="8.75"
    )
    src = await _load_row(crew, estimate_id)
    new = await versions.create_new_version(crew.db, ctx, estimate_id)
    for field in TOTAL_FIELDS:
        assert getattr(new, field) == getattr(src, field), field
    assert new.grand_total == (await header.get_estimate(crew.db, ctx, estimate_id)).grand_total


async def test_source_superseded_same_transaction(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await sent_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        r = await c.post(f"{BASE}/{estimate_id}/new-version", json={})
    assert r.status_code == 201
    body = r.json()
    src = await _load_row(crew, estimate_id)
    assert (src.status, src.is_latest, src.superseded_at is not None) == (
        "superseded",
        False,
        True,
    )
    assert body["version"] == 2
    assert body["status"] == "draft"
    assert body["is_latest"] is True
    assert body["chain_id"] == str(src.chain_id)
    assert body["id"] != str(estimate_id)
    new_id = UUID(body["id"])
    assert [(r.from_status, r.to_status) for r in await status_rows(crew.db, new_id)] == [
        (None, "draft")
    ]
    assert [(r.from_status, r.to_status) for r in await status_rows(crew.db, estimate_id)][-1] == (
        "sent",
        "superseded",
    )
    created = await audit_rows(crew.db, new_id, "estimate.version_created")
    assert len(created) == 1
    meta = created[0].metadata_
    assert meta["from_estimate_id"] == str(estimate_id)
    assert meta["version"] == 2
    assert meta["grand_total"] == f"{body['grand_total']}"


async def test_not_from_draft_or_accepted(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    draft = await draft_with_lines(crew.db, ctx)
    accepted = await accepted_estimate(crew.db, ctx)
    async with await crew.client("owner") as c:
        for estimate_id in (draft, accepted):
            r = await c.post(f"{BASE}/{estimate_id}/new-version", json={})
            assert r.status_code == 409
            assert r.json()["error"]["code"] == "invalid_transition"
    count = await crew.db.scalar(
        select(Estimate.version).where(Estimate.chain_id == draft, Estimate.version == 2)
    )
    assert count is None


async def test_new_version_from_superseded_is_409(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    v1 = await sent_estimate(crew.db, ctx)
    await versions.create_new_version(crew.db, ctx, v1)
    async with await crew.client("owner") as c:
        r = await c.post(f"{BASE}/{v1}/new-version", json={})
    assert r.status_code == 409


async def test_new_version_from_empty_estimate(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await sent_estimate(crew.db, ctx, unit_costs=())
    new = await versions.create_new_version(crew.db, ctx, estimate_id)
    assert new.version == 2
    assert new.line_count == 0
    assert new.grand_total == Decimal("0.00")


async def test_version_limit_is_409(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await sent_estimate(crew.db, ctx, unit_costs=())
    row = await _load_row(crew, estimate_id)
    row.version = 999
    await crew.db.commit()
    with pytest.raises(versions.InvalidTransitionError):
        await versions.create_new_version(crew.db, ctx, estimate_id)


async def test_transition_on_archived_404(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await draft_with_lines(crew.db, ctx)
    async with await crew.client("owner") as c:
        assert (await c.delete(f"{BASE}/{estimate_id}")).status_code == 204
        for action in ("mark-sent", "mark-accepted", "reopen", "new-version"):
            r = await c.post(f"{BASE}/{estimate_id}/{action}", json={})
            assert r.status_code == 404, action
        assert (await c.get(f"{BASE}/{estimate_id}/versions")).status_code == 404
    assert (await _load_row(crew, estimate_id)).status == "draft"


# --- AC4 -----------------------------------------------------------------------------------------


async def test_accept_supersedes_others_in_chain(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    v1 = await sent_estimate(crew.db, ctx)
    v2 = (await versions.create_new_version(crew.db, ctx, v1)).id
    await versions.mark_sent(crew.db, ctx, v2)
    await versions.mark_accepted(crew.db, ctx, v2)
    assert (await _load_row(crew, v1)).status == "superseded"
    assert (await _load_row(crew, v2)).status == "accepted"
    chain = (await _load_row(crew, v1)).chain_id
    accepted = (
        await crew.db.execute(
            select(Estimate.id).where(Estimate.chain_id == chain, Estimate.status == "accepted")
        )
    ).all()
    assert len(accepted) == 1


async def test_accept_supersedes_stray_draft_and_sent_rows(crew: Crew) -> None:
    """Defensive path: a Draft or Sent row of the chain that isn't the accepted one."""
    ctx = await crew.ctx("owner")
    v1 = await sent_estimate(crew.db, ctx)
    v1_row = await _load_row(crew, v1)
    lead_id = v1_row.lead_id
    chain_id = v1_row.chain_id
    stray = await insert_estimate(
        crew.db,
        crew.org_id,
        lead_id=lead_id,
        chain_id=chain_id,
        version=2,
        is_latest=False,
        status="draft",
    )
    stray_id = stray.id
    await versions.mark_accepted(crew.db, ctx, v1)
    stray_row = await _load_row(crew, stray_id)
    assert stray_row.status == "superseded"
    assert stray_row.superseded_at is not None
    assert [r.to_status for r in await status_rows(crew.db, stray_id)] == ["superseded"]
    assert (await _load_row(crew, v1)).status == "accepted"


async def test_second_separate_estimate_can_be_accepted(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    lead_id = await crew.lead()
    one = await accepted_estimate(crew.db, ctx, lead_id=lead_id, name="Kitchen")
    two = await accepted_estimate(crew.db, ctx, lead_id=lead_id, name="Bath")
    assert (await _load_row(crew, one)).status == "accepted"
    assert (await _load_row(crew, two)).status == "accepted"


async def test_get_accepted_estimates_returns_both(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    lead_id = await crew.lead()
    one = await accepted_estimate(crew.db, ctx, lead_id=lead_id, name="Kitchen")
    two = await accepted_estimate(crew.db, ctx, lead_id=lead_id, name="Bath")
    await sent_estimate(crew.db, ctx, lead_id=lead_id, name="Deck")  # not accepted
    revised = await sent_estimate(crew.db, ctx, lead_id=lead_id, name="Porch")
    await versions.create_new_version(crew.db, ctx, revised)  # superseded + draft: not accepted
    found = await header.get_accepted_estimates(crew.db, ctx, lead_id=lead_id)
    assert {e.id for e in found} == {one, two}
    assert all(e.status.value == "accepted" for e in found)
    assert await header.get_accepted_estimates(crew.db, ctx, lead_id=await crew.lead()) == []


async def test_new_version_follows_the_owner_after_lead_to_project_conversion(crew: Crew) -> None:
    """The new version copies the owner re-read under the row lock, so a converted estimate's
    next version lands on the project, never back on the lead."""
    ctx = await crew.ctx("owner")
    lead_id = await crew.lead()
    estimate_id = await sent_estimate(crew.db, ctx, lead_id=lead_id)
    project_id = await crew.project("Converted")
    await header.attach_lead_estimates_to_project(
        crew.db, ctx, lead_id=lead_id, project_id=project_id
    )
    new = await versions.create_new_version(crew.db, ctx, estimate_id)
    row = await _load_row(crew, new.id)
    assert (row.lead_id, row.project_id) == (None, project_id)


async def test_attach_moves_a_version_committed_while_it_waited(crew: Crew) -> None:
    """A v2 that appears on the lead after attach's first (locking) select is still re-pointed:
    the sweep by chain_id catches it, so no chain is split across owners."""
    ctx = await crew.ctx("owner")
    lead_id = await crew.lead()
    v1 = await sent_estimate(crew.db, ctx, lead_id=lead_id)
    v1_row = await _load_row(crew, v1)
    chain_id, org_id = v1_row.chain_id, v1_row.organization_id
    project_id = await crew.project("Converted")
    db = crew.db
    real_flush = db.flush
    stray_id = uuid4()

    async def flush_after_first_select(*args: object, **kw: object) -> None:
        db.flush = real_flush  # type: ignore[method-assign]
        db.add(
            Estimate(
                id=stray_id,
                organization_id=org_id,
                chain_id=chain_id,
                version=2,
                is_latest=False,
                name="Estimate",
                lead_id=lead_id,
                status="superseded",
            )
        )
        await real_flush()

    db.flush = flush_after_first_select  # type: ignore[method-assign]
    await header.attach_lead_estimates_to_project(db, ctx, lead_id=lead_id, project_id=project_id)
    for estimate_id in (v1, stray_id):
        row = await _load_row(crew, estimate_id)
        assert (row.lead_id, row.project_id, row.origin_lead_id) == (None, project_id, lead_id)
