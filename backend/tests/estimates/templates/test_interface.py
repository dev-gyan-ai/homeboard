"""S2-010 AC6: the service interface seeding and Sprint 3 use, without touching the tables."""

from dataclasses import fields
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.core.errors import BusinessRuleError, ConflictError, NotFoundError, PermissionDeniedError
from app.core.seed_origin import SeedOrigin
from app.modules.audit.models import AuditLog
from app.modules.catalog.enums import CostType
from app.modules.estimates.enums import LineType
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.lines.fields import LINE_VALUE_FIELDS
from app.modules.estimates.templates import service
from app.modules.estimates.templates.models import (
    EstimateTemplate,
    EstimateTemplateGroup,
    EstimateTemplateLine,
)
from app.modules.estimates.templates.schemas import (
    TemplateData,
    TemplateGroupData,
    TemplateLineData,
)
from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import make_cost_code
from tests.estimates.templates.kit import archive_code


def test_template_line_data_has_exactly_the_line_value_fields() -> None:
    assert {f.name for f in fields(TemplateLineData)} == set(LINE_VALUE_FIELDS)


def _data(code: object, name: str = "Seeded kitchen") -> TemplateData:
    return TemplateData(
        name=name,
        description="From a starter set",
        global_markup_pct=Decimal("12.50"),
        tax_rate_pct=Decimal("6.00"),
        groups=[
            TemplateGroupData(
                name="Cabinets",
                cost_code_id=code,  # type: ignore[arg-type]
                lines=[
                    TemplateLineData(
                        description="Base cabinets",
                        cost_code_id=code,  # type: ignore[arg-type]
                        quantity=Decimal("12.000"),
                        unit="lf",
                        unit_cost=Decimal("185.00"),
                        cost_type=CostType.MATERIAL,
                        catalog_item_id=uuid4(),
                    ),
                    TemplateLineData(
                        description="Install",
                        quantity=Decimal("1"),
                        unit="ls",
                        unit_cost=Decimal("1500.00"),
                        markup_pct=Decimal("20.00"),
                        cost_type=CostType.LABOR,
                        line_type=LineType.ALLOWANCE,
                    ),
                ],
            ),
            TemplateGroupData(name="Empty group"),
        ],
    )


async def test_create_from_data_and_start(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    origin = SeedOrigin(pack_id="remodeler", pack_version=3)
    out = await service.create_template_from_data(
        crew.db, ctx, _data(code), seed_key="remodeler.kitchen", origin=origin
    )
    assert out.name == "Seeded kitchen"
    assert out.line_count == 2
    assert out.global_markup_pct == Decimal("12.50")
    # 12 x 185.00 = 2220.00 at 12.50% = 2497.50; 1500.00 at 20% = 1800.00; tax 6% on taxable
    # (material taxable: 2497.50; labor not) -> 149.85
    assert out.grand_total == Decimal("4447.35")
    row = await crew.db.get(EstimateTemplate, out.id)
    assert row is not None
    assert row.seed_key == "remodeler.kitchen"
    assert row.source_estimate_id is None
    audit = (
        await crew.db.execute(
            select(AuditLog).where(
                AuditLog.action == "estimate_template.created", AuditLog.entity_id == out.id
            )
        )
    ).scalar_one()
    assert audit.metadata_["source"] == "starter_pack"
    assert audit.metadata_["pack_id"] == "remodeler"
    assert audit.metadata_["pack_version"] == 3

    lead_id = await crew.lead()
    estimate = await service.start_estimate_from_template(
        crew.db, ctx, out.id, lead_id=lead_id, name="Kitchen for Pat"
    )
    assert estimate.name == "Kitchen for Pat"
    assert estimate.version == 1
    assert estimate.status.value == "draft"
    assert estimate.grand_total == out.grand_total
    assert estimate.source_template_id == out.id
    sheet = await service.get_template_sheet(crew.db, ctx, out.id)
    assert [g.name for g in sheet.groups] == ["Cabinets", "Empty group"]
    assert [x.cost_type for x in sheet.lines] == [CostType.MATERIAL, CostType.LABOR]
    assert sheet.lines[1].is_taxable is False  # labor defaults to not taxable


async def test_duplicate_name_raises_clean_error_no_rows(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    await service.create_template_from_data(crew.db, ctx, _data(code), seed_key="a")
    templates = await crew.db.scalar(select(func.count()).select_from(EstimateTemplate))
    lines = await crew.db.scalar(select(func.count()).select_from(EstimateTemplateLine))
    groups = await crew.db.scalar(select(func.count()).select_from(EstimateTemplateGroup))
    audits = await crew.db.scalar(
        select(func.count()).select_from(AuditLog).where(AuditLog.organization_id == crew.org_id)
    )
    with pytest.raises(service.TemplateNameTakenError) as err:
        await service.create_template_from_data(
            crew.db, ctx, _data(code, "SEEDED KITCHEN"), seed_key="b"
        )
    assert err.value.status_code == 422
    assert err.value.code == "template_name_taken"
    assert err.value.details is not None
    assert err.value.details[0].field == "body.name"
    assert await service.is_template_name_available(crew.db, ctx, "seeded kitchen") is False
    assert await service.is_template_name_available(crew.db, ctx, "Something else") is True
    assert templates == await crew.db.scalar(select(func.count()).select_from(EstimateTemplate))
    assert lines == await crew.db.scalar(select(func.count()).select_from(EstimateTemplateLine))
    assert groups == await crew.db.scalar(select(func.count()).select_from(EstimateTemplateGroup))
    assert audits == await crew.db.scalar(
        select(func.count()).select_from(AuditLog).where(AuditLog.organization_id == crew.org_id)
    )
    # a taken seed key under a new name is a conflict, also without any row written
    with pytest.raises(ConflictError) as conflict:
        await service.create_template_from_data(crew.db, ctx, _data(code, "Other"), seed_key="a")
    assert conflict.value.code == "template_seed_key_taken"
    assert templates == await crew.db.scalar(select(func.count()).select_from(EstimateTemplate))


async def test_find_by_seed_keys(crew: Crew, other_crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    one = await service.create_template_from_data(crew.db, ctx, _data(code, "One"), seed_key="k1")
    two = await service.create_template_from_data(crew.db, ctx, _data(code, "Two"), seed_key="k2")
    await service.create_template_from_data(crew.db, ctx, _data(code, "Plain"))
    await service.archive_template(crew.db, ctx, two.id)  # archived ones are still found
    foreign_ctx = await other_crew.ctx("owner")
    foreign_code = await make_cost_code(other_crew.db, foreign_ctx)
    await service.create_template_from_data(
        other_crew.db, foreign_ctx, _data(foreign_code, "Theirs"), seed_key="k3"
    )
    found = await service.find_templates_by_seed_keys(crew.db, ctx, ["k1", "k2", "k3", "nope"])
    assert found == {"k1": one.id, "k2": two.id}
    assert await service.find_templates_by_seed_keys(crew.db, ctx, []) == {}
    # the same seed key is fine in another organization
    again = await service.create_template_from_data(
        other_crew.db, foreign_ctx, _data(foreign_code, "Theirs 2"), seed_key="k1"
    )
    assert again.id != one.id
    # an archived template frees its name but keeps its seed key
    reused = await service.create_template_from_data(crew.db, ctx, _data(code, "Two"))
    assert reused.id != two.id


async def test_commit_false(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    lead_id = await crew.lead()
    out = await service.create_template_from_data(
        crew.db, ctx, _data(code, "Pending"), commit=False
    )
    assert out.name == "Pending"
    started = await service.start_estimate_from_template(
        crew.db, ctx, out.id, lead_id=lead_id, commit=False
    )
    # a duplicate name in the same open transaction does not abort it
    with pytest.raises(service.TemplateNameTakenError):
        await service.create_template_from_data(crew.db, ctx, _data(code, "pending"), commit=False)
    assert await crew.db.get(Estimate, started.id) is not None
    await crew.db.rollback()
    assert (
        await crew.db.scalar(
            select(func.count())
            .select_from(EstimateTemplate)
            .where(EstimateTemplate.name == "Pending")
        )
        == 0
    )
    assert await crew.db.get(Estimate, started.id) is None


async def test_invalid_data_is_422_or_404_with_no_rows(crew: Crew, other_crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    code = await make_cost_code(crew.db, ctx)
    foreign = await make_cost_code(other_crew.db, await other_crew.ctx("owner"))

    def line(**over: object) -> TemplateLineData:
        values: dict[str, object] = {
            "description": "L",
            "quantity": Decimal("1"),
            "unit": "ea",
            "unit_cost": Decimal("1.00"),
        }
        values.update(over)
        return TemplateLineData(**values)  # type: ignore[arg-type]

    def one(*lines: TemplateLineData, name: str = "Bad", **over: object) -> TemplateData:
        return TemplateData(
            name=name,
            groups=[TemplateGroupData(name="G", lines=list(lines))],
            **over,  # type: ignore[arg-type]
        )

    bad: list[TemplateData] = [
        TemplateData(name=""),
        TemplateData(name="x" * 121),
        TemplateData(name="a\x00b"),
        TemplateData(name="ok", description="d" * 501),
        TemplateData(name="ok", global_markup_pct=Decimal("1000")),
        TemplateData(name="ok", tax_rate_pct=Decimal("-1")),
        TemplateData(name="ok", global_markup_pct=Decimal("1.234")),
        TemplateData(name="ok", groups=[TemplateGroupData(name="")]),
        one(line(description="")),
        one(line(unit="u" * 21)),
        one(line(quantity=Decimal("-1"))),
        one(line(quantity=Decimal("1000000000"))),
        one(line(quantity=Decimal("NaN"))),
        one(line(unit_cost=Decimal("Infinity"))),
        one(line(unit_cost=Decimal("0.001"))),
        one(line(markup_pct=Decimal("1000"))),
        one(line(line_type="bogus")),  # type: ignore[arg-type]
        one(line(cost_code_id=code, description="ok"), line(description="\x00")),
    ]
    for data in bad:
        with pytest.raises(BusinessRuleError):
            await service.create_template_from_data(crew.db, ctx, data)
    with pytest.raises(NotFoundError):
        await service.create_template_from_data(crew.db, ctx, one(line(cost_code_id=foreign)))
    with pytest.raises(NotFoundError):
        await service.create_template_from_data(
            crew.db,
            ctx,
            TemplateData(name="ok", groups=[TemplateGroupData(name="G", cost_code_id=foreign)]),
        )
    # archived codes are allowed so seeding never fails on them
    await archive_code(crew.db, ctx, code)
    ok = await service.create_template_from_data(
        crew.db, ctx, one(line(cost_code_id=code), name="Archived ok")
    )
    assert ok.line_count == 1
    assert (
        await crew.db.scalar(
            select(func.count())
            .select_from(EstimateTemplate)
            .where(EstimateTemplate.organization_id == crew.org_id)
        )
        == 1
    )


async def test_interface_permissions(crew: Crew) -> None:
    owner = await crew.ctx("owner")
    code = await make_cost_code(crew.db, owner)
    lead_id = await crew.lead()
    out = await service.create_template_from_data(crew.db, owner, _data(code))
    office = await crew.ctx("office")
    assert (await service.list_templates(crew.db, office)).items[0].editable is False
    for role in ("field", "client", "sub"):
        ctx = await crew.ctx(role)
        with pytest.raises(PermissionDeniedError):
            await service.list_templates(crew.db, ctx)
        with pytest.raises(PermissionDeniedError):
            await service.find_templates_by_seed_keys(crew.db, ctx, ["x"])
    for ctx in (office, await crew.ctx("field")):
        with pytest.raises(PermissionDeniedError):
            await service.create_template_from_data(crew.db, ctx, _data(code, "Nope"))
        with pytest.raises(PermissionDeniedError):
            await service.start_estimate_from_template(crew.db, ctx, out.id, lead_id=lead_id)
        with pytest.raises(PermissionDeniedError):
            await service.archive_template(crew.db, ctx, out.id)
