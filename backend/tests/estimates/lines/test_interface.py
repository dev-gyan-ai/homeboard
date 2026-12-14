"""S2-006 interfaces for Sprints 3, 5 and 6: proposal snapshot, budget source, copy."""

from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.core.errors import BusinessRuleError, NotFoundError, PermissionDeniedError
from app.modules.estimates.enums import EstimateStatus
from app.modules.estimates.header import service as header
from app.modules.estimates.lines import service
from app.modules.estimates.lines.fields import LINE_VALUE_FIELDS
from app.modules.estimates.lines.models import EstimateLine
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import make_cost_code, make_estimate, new_group, new_line

FORBIDDEN = ("cost", "markup", "margin", "catalog", "unit_cost")


def _all_keys(value: Any) -> set[str]:
    keys: set[str] = set()
    if isinstance(value, dict):
        for k, v in value.items():
            keys.add(k)
            keys |= _all_keys(v)
    elif isinstance(value, list):
        for item in value:
            keys |= _all_keys(item)
    return keys


class Built:
    def __init__(self) -> None:
        self.ids: dict[str, UUID] = {}


@pytest.fixture
async def built(crew: Crew) -> tuple[UUID, dict[str, UUID]]:
    """Estimate with 10% markup, 10% tax: a standard taxable line (100.00 cost), a standard
    non-taxable line, an allowance, an optional (not included), an included optional and an
    alternate."""
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    estimate_id = await make_estimate(crew.db, ctx, global_markup="10.00", tax_rate="10.00")
    group = await new_group(crew.db, ctx, estimate_id, "Kitchen")
    ids: dict[str, UUID] = {}
    specs: list[tuple[str, dict[str, Any]]] = [
        ("std", {"unit_cost": Decimal("100.00")}),
        ("nontax", {"unit_cost": Decimal("20.00"), "is_taxable": False}),
        ("allow", {"unit_cost": Decimal("50.00"), "line_type": "allowance"}),
        ("opt", {"unit_cost": Decimal("30.00"), "line_type": "optional"}),
        ("opt_in", {"unit_cost": Decimal("10.00"), "line_type": "optional", "is_included": True}),
        (
            "alt",
            {"unit_cost": Decimal("40.00"), "line_type": "alternate", "alternate_to": "Tile"},
        ),
    ]
    for name, over in specs:
        before = {
            line.id for line in (await service.get_estimate_sheet(crew.db, ctx, estimate_id)).lines
        }
        out = await new_line(crew.db, ctx, estimate_id, code, group, description=name, **over)
        ids[name] = next(line.id for line in out.lines if line.id not in before)
    return estimate_id, ids


# --- proposal snapshot ------------------------------------------------------------------------


async def test_proposal_snapshot_key_allow_list(crew: Crew, built: Any) -> None:
    estimate_id, _ = built
    ctx = await crew.ctx("owner")
    snap = await service.get_estimate_for_proposal(crew.db, ctx, estimate_id)
    data = snap.model_dump(mode="json")
    keys = _all_keys(data)
    assert not [k for k in keys if any(bad in k for bad in FORBIDDEN)], keys
    assert set(data) == {
        "estimate_id",
        "name",
        "version",
        "status",
        "line_count",
        "tax_rate_pct",
        "groups",
        "lines",
        "totals",
    }
    assert set(data["groups"][0]) == {"id", "name", "price"}
    assert set(data["lines"][0]) == {
        "id",
        "group_id",
        "description",
        "quantity",
        "unit",
        "price",
        "line_type",
        "is_included",
        "selected",
        "is_taxable",
        "alternate_to",
    }
    assert set(data["totals"]) == {
        "price_subtotal",
        "allowance_subtotal",
        "optional_total",
        "alternates_total",
        "taxable_subtotal",
        "tax",
        "grand_total",
    }
    assert data["line_count"] == 6
    assert data["status"] == "draft"
    # the sheet itself is internal and does carry costs
    assert "unit_cost" in _all_keys(
        (await service.get_estimate_sheet(crew.db, ctx, estimate_id)).model_dump()
    )


async def test_proposal_snapshot_stored_flags(crew: Crew, built: Any) -> None:
    estimate_id, ids = built
    ctx = await crew.ctx("owner")
    snap = await service.get_estimate_for_proposal(crew.db, ctx, estimate_id)
    t = snap.totals
    # counted: std 110.00, nontax 22.00, allowance 55.00, included optional 11.00
    assert str(t.price_subtotal) == "198.00"
    assert str(t.allowance_subtotal) == "55.00"
    assert str(t.optional_total) == "33.00"
    assert str(t.alternates_total) == "44.00"
    assert str(t.taxable_subtotal) == "176.00"  # all but the non-taxable line
    assert str(t.tax) == "17.60"
    assert str(t.grand_total) == "215.60"
    selected = {line.id: line.selected for line in snap.lines}
    assert selected[ids["std"]]
    assert selected[ids["opt_in"]]
    assert not selected[ids["opt"]]
    assert not selected[ids["alt"]]
    assert str(snap.groups[0].price) == "198.00"


async def test_include_line_ids_prices_chosen_optional_and_alternate(
    crew: Crew, built: Any
) -> None:
    estimate_id, ids = built
    ctx = await crew.ctx("owner")
    version_before = (await header.get_estimate(crew.db, ctx, estimate_id)).lock_version
    snap = await service.get_estimate_for_proposal(
        crew.db, ctx, estimate_id, include_line_ids={ids["opt"], ids["alt"]}
    )
    t = snap.totals
    # counted: 110 + 22 + 55 + chosen optional 33 + chosen alternate (as standard) 44
    assert str(t.price_subtotal) == "264.00"
    assert str(t.optional_total) == "11.00"  # the stored-included optional was not chosen
    assert str(t.alternates_total) == "0.00"
    assert str(t.taxable_subtotal) == "242.00"
    assert str(t.tax) == "24.20"
    assert str(t.grand_total) == "288.20"
    selected = {line.id for line in snap.lines if line.selected}
    assert selected == {ids["std"], ids["nontax"], ids["allow"], ids["opt"], ids["alt"]}
    # nothing was saved: stored flags and totals are as before
    rows = {
        r.id: r
        for r in (
            await crew.db.execute(
                select(EstimateLine).where(EstimateLine.estimate_id == estimate_id)
            )
        ).scalars()
    }
    assert rows[ids["opt"]].is_included is False
    assert rows[ids["opt_in"]].is_included is True
    assert rows[ids["alt"]].line_type == "alternate"
    after = await header.get_estimate(crew.db, ctx, estimate_id)
    assert after.lock_version == version_before
    assert str(after.grand_total) == "215.60"
    # an empty choice drops every optional line
    none = await service.get_estimate_for_proposal(crew.db, ctx, estimate_id, include_line_ids=[])
    assert str(none.totals.price_subtotal) == "187.00"
    assert str(none.totals.optional_total) == "44.00"
    assert str(none.totals.alternates_total) == "44.00"


async def test_include_line_ids_foreign_or_standard_422(crew: Crew, built: Any) -> None:
    estimate_id, ids = built
    ctx = await crew.ctx("owner")
    for bad in ({ids["std"]}, {uuid4()}, {ids["opt"], ids["allow"]}):
        with pytest.raises(BusinessRuleError) as err:
            await service.get_estimate_for_proposal(crew.db, ctx, estimate_id, include_line_ids=bad)
        assert err.value.code == "invalid_selection"
        assert err.value.details is not None
        assert err.value.details[0].field == "include_line_ids"


async def test_proposal_permissions_and_tenancy(crew: Crew, other_crew: Crew, built: Any) -> None:
    estimate_id, _ = built
    for role in ("field", "client", "sub"):
        with pytest.raises(PermissionDeniedError):
            await service.get_estimate_for_proposal(crew.db, await crew.ctx(role), estimate_id)
    office = await service.get_estimate_for_proposal(crew.db, await crew.ctx("office"), estimate_id)
    assert office.estimate_id == estimate_id
    with pytest.raises(NotFoundError):
        await service.get_estimate_for_proposal(
            other_crew.db, await other_crew.ctx("owner"), estimate_id
        )


# --- budget source ----------------------------------------------------------------------------


async def test_budget_source_counted_lines_only(crew: Crew, built: Any) -> None:
    estimate_id, ids = built
    ctx = await crew.ctx("owner")
    source = await service.get_budget_source_lines(crew.db, ctx, estimate_id)
    assert source.estimate_id == estimate_id
    assert source.status == EstimateStatus.DRAFT
    assert source.lead_id is not None
    assert source.project_id is None
    by_id = {line.line_id: line for line in source.lines}
    assert set(by_id) == {ids["std"], ids["nontax"], ids["allow"], ids["opt_in"]}
    assert [line.price for line in source.lines] == [
        Decimal("110.00"),
        Decimal("22.00"),
        Decimal("55.00"),
        Decimal("11.00"),
    ]
    std = by_id[ids["std"]]
    dumped = std.model_dump(mode="json")
    assert (dumped["cost"], dumped["markup"], dumped["price"]) == ("100.00", "10.00", "110.00")
    assert (dumped["quantity"], dumped["unit_cost"]) == ("1.000", "100.00")
    assert dumped["group_name"] == "Kitchen"
    assert dumped["is_allowance"] is False
    assert by_id[ids["allow"]].is_allowance is True
    assert std.cost_code_id is not None


async def test_system_budget_source_same_output_and_wrong_org_404(
    crew: Crew, other_crew: Crew, built: Any
) -> None:
    estimate_id, _ = built
    ctx = await crew.ctx("owner")
    with_ctx = await service.get_budget_source_lines(crew.db, ctx, estimate_id)
    system = await service.system_get_budget_source_lines(
        crew.db, organization_id=crew.org_id, estimate_id=estimate_id
    )
    assert system == with_ctx
    with pytest.raises(NotFoundError):
        await service.system_get_budget_source_lines(
            crew.db, organization_id=other_crew.org_id, estimate_id=estimate_id
        )
    with pytest.raises(NotFoundError):
        await service.system_get_budget_source_lines(
            crew.db, organization_id=crew.org_id, estimate_id=uuid4()
        )
    with pytest.raises(NotFoundError):
        await service.get_budget_source_lines(
            other_crew.db, await other_crew.ctx("owner"), estimate_id
        )
    with pytest.raises(PermissionDeniedError):
        await service.get_budget_source_lines(crew.db, await crew.ctx("field"), estimate_id)


# --- helpers for versions and templates ---------------------------------------------------------


async def test_copy_estimate_contents_copies_every_value_field(
    crew: Crew, other_crew: Crew, built: Any
) -> None:
    source_id, _ = built
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    item_id = uuid4()
    edit = await service.begin_sheet_edit(crew.db, ctx, source_id, base_version=None)
    group_id = await service.ensure_group(crew.db, ctx, edit, group_id=None, new_group_name="Extra")
    await service.insert_lines(
        crew.db,
        ctx,
        edit,
        group_id,
        [
            {
                "description": "From catalog",
                "cost_code_id": code,
                "quantity": Decimal("2.250"),
                "unit": "sf",
                "unit_cost": Decimal("3.45"),
                "markup_pct": Decimal("7.50"),
                "line_type": "optional",
                "is_included": True,
                "is_taxable": False,
                "cost_type": "labor",
                "catalog_item_id": item_id,
            }
        ],
    )
    await service.finish_sheet_edit(crew.db, ctx, edit, op="test.insert", details={})
    target_id = await make_estimate(crew.db, ctx, global_markup="10.00", tax_rate="10.00")
    await service.copy_estimate_contents(
        crew.db,
        organization_id=crew.org_id,
        source_estimate_id=source_id,
        target_estimate_id=target_id,
        actor_user_id=ctx.user_id,
    )
    await crew.db.commit()

    async def rows(estimate_id: UUID) -> list[EstimateLine]:
        sheet = await service.get_estimate_sheet(crew.db, ctx, estimate_id)
        order = {g.id: g.position for g in sheet.groups}
        found = (
            await crew.db.execute(
                select(EstimateLine).where(EstimateLine.estimate_id == estimate_id)
            )
        ).scalars()
        return sorted(found, key=lambda r: (order[r.group_id], r.position))

    src, dst = await rows(source_id), await rows(target_id)
    assert len(src) == len(dst) == 7
    assert {r.id for r in src}.isdisjoint({r.id for r in dst})
    for a, b in zip(src, dst, strict=True):
        for field in LINE_VALUE_FIELDS:
            assert getattr(a, field) == getattr(b, field), field
        assert (a.position, b.estimate_id) == (b.position, target_id)
    copied = next(r for r in dst if r.catalog_item_id == item_id)
    assert (copied.cost_type, copied.is_taxable, copied.is_included) == ("labor", False, True)
    src_sheet = await service.get_estimate_sheet(crew.db, ctx, source_id)
    dst_sheet = await service.get_estimate_sheet(crew.db, ctx, target_id)
    assert [g.name for g in dst_sheet.groups] == [g.name for g in src_sheet.groups]
    assert dst_sheet.totals == src_sheet.totals
    assert dst_sheet.estimate.grand_total == src_sheet.estimate.grand_total  # refreshed
    assert dst_sheet.estimate.line_count == 7
    # another organization's estimate can't be a source or a target
    other_estimate = await make_estimate(other_crew.db, await other_crew.ctx("owner"))
    for source, target in ((other_estimate, target_id), (source_id, other_estimate)):
        with pytest.raises(NotFoundError):
            await service.copy_estimate_contents(
                crew.db,
                organization_id=crew.org_id,
                source_estimate_id=source,
                target_estimate_id=target,
                actor_user_id=ctx.user_id,
            )


async def test_insert_lines_validation(crew: Crew, other_crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await make_estimate(crew.db, ctx)
    other_code = await make_cost_code(other_crew.db, await other_crew.ctx("owner"))
    edit = await service.begin_sheet_edit(crew.db, ctx, estimate_id, base_version=None)
    group_id = await service.ensure_group(crew.db, ctx, edit, group_id=None, new_group_name="G")
    base = {"description": "x", "quantity": Decimal("1"), "unit": "ea", "unit_cost": Decimal("1")}
    with pytest.raises(NotFoundError):
        await service.insert_lines(
            crew.db, ctx, edit, group_id, [{**base, "cost_code_id": other_code}]
        )
    with pytest.raises(ValueError, match="Unknown"):
        await service.insert_lines(crew.db, ctx, edit, group_id, [{**base, "bogus": 1}])
    with pytest.raises(ValueError, match="Missing"):
        await service.insert_lines(crew.db, ctx, edit, group_id, [{"description": "x"}])
    await crew.db.rollback()
