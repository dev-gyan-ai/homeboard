"""Starter packs (S2-012): list the packs, apply one to an organization, show what was applied.

Applying is one transaction: cost codes, items and templates are created through the services of
the catalog and estimates modules (never their tables), then one `applied_starter_packs` row and
one audit row are written and the transaction is committed once. Any failure rolls all of it back.
A per-organization advisory lock serialises two applies at the same moment, so the second one
finds everything present and skips it.

The savepoint rule (S2-010 review A2): `create_template_from_data(commit=False)` runs in its own
savepoint, but a failure anywhere else rolls back this whole operation. With `commit=True` that
is the caller's transaction; with `commit=False` the work runs in one savepoint of this function,
so the caller's earlier work survives a failure."""

import logging
from collections.abc import Mapping, Sequence
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, BusinessRuleError, NotFoundError, ServiceUnavailableError
from app.core.permissions import Perm
from app.core.seed_origin import SeedOrigin
from app.core.tenancy import TenantContext
from app.modules.audit import service as audit
from app.modules.catalog.cost_codes import service as cost_codes
from app.modules.catalog.cost_codes.schemas import CostCodeSeedRow
from app.modules.catalog.items import service as items
from app.modules.catalog.items.schemas import ItemSeedRow
from app.modules.estimates.header.schemas import PersonRef
from app.modules.estimates.templates import service as templates
from app.modules.estimates.templates.schemas import (
    TemplateData,
    TemplateGroupData,
    TemplateLineData,
)
from app.modules.orgs import service as orgs
from app.modules.seeding import packs
from app.modules.seeding.models import SKIPPED_STORE_MAX, AppliedStarterPack
from app.modules.seeding.packs import PackId, StarterPack
from app.modules.seeding.schemas import (
    AppliedPackCounts,
    AppliedPackOut,
    KindResult,
    PackApplyResult,
    PackCounts,
    SkippedPackRow,
    StarterPackOut,
)

logger = logging.getLogger(__name__)

FORMER_TEAMMATE = "Former teammate"
MAX_APPLIED_LISTED = 200
FAILED_MESSAGE = "Couldn't load the starter set. Nothing was changed."


class UnknownBusinessTypeError(BusinessRuleError):
    code = "unknown_business_type"
    default_message = "Choose home builder, remodeler or specialty contractor."


def list_starter_packs() -> list[StarterPackOut]:
    """The packs with their counts. Static: no database, no organization data."""
    return [
        StarterPackOut(
            id=pack.id,
            version=pack.version,
            name=pack.name,
            description=pack.description,
            counts=PackCounts(
                cost_codes=len(pack.cost_codes),
                items=len(pack.items),
                templates=len(pack.templates),
            ),
        )
        for pack in packs.PACKS.values()
    ]


def _cost_code_rows(pack: StarterPack) -> list[CostCodeSeedRow]:
    return [
        CostCodeSeedRow(key=c.key, code=c.code, name=c.name, parent_key=c.parent_key)
        for c in pack.cost_codes
    ]


def _item_rows(pack: StarterPack) -> list[ItemSeedRow]:
    return [
        ItemSeedRow(
            key=i.key,
            name=i.name,
            cost_code_key=i.cost_code_key,
            cost_type=i.cost_type,
            unit=i.unit,
            unit_cost=i.unit_cost,
            default_markup_pct=i.default_markup_pct,
        )
        for i in pack.items
    ]


def _template_data(
    template: packs.PackTemplate,
    code_ids: Mapping[str, UUID],
    item_ids: Mapping[str, UUID],
) -> tuple[TemplateData, bool]:
    """Structured data for one template plus whether any code link had to be dropped."""
    dropped = False

    def code(key: str | None) -> UUID | None:
        nonlocal dropped
        if key is None:
            return None
        found = code_ids.get(key)
        if found is None:
            dropped = True
        return found

    groups = [
        TemplateGroupData(
            name=g.name,
            cost_code_id=code(g.cost_code_key),
            lines=[
                TemplateLineData(
                    description=line.description,
                    quantity=line.quantity,
                    unit=line.unit,
                    unit_cost=line.unit_cost,
                    cost_code_id=code(line.cost_code_key),
                    markup_pct=line.markup_pct,
                    line_type=line.line_type,
                    is_included=line.is_included,
                    is_taxable=line.is_taxable,
                    cost_type=line.cost_type,
                    catalog_item_id=item_ids.get(line.item_key) if line.item_key else None,
                )
                for line in g.lines
            ],
        )
        for g in template.groups
    ]
    data = TemplateData(
        name=template.name,
        description=template.description,
        global_markup_pct=template.global_markup_pct,
        tax_rate_pct=template.tax_rate_pct,
        groups=groups,
    )
    return data, dropped


async def _apply_templates(
    db: AsyncSession,
    ctx: TenantContext,
    pack: StarterPack,
    origin: SeedOrigin,
    code_ids: Mapping[str, UUID],
    item_ids: Mapping[str, UUID],
) -> tuple[int, list[SkippedPackRow]]:
    skipped: list[SkippedPackRow] = []
    created = 0
    existing = await templates.find_templates_by_seed_keys(db, ctx, [t.key for t in pack.templates])
    for template in pack.templates:
        if template.key in existing:
            skipped.append(
                SkippedPackRow(kind="estimate_template", key=template.key, reason="exists")
            )
            continue
        if not await templates.is_template_name_available(db, ctx, template.name):
            skipped.append(
                SkippedPackRow(kind="estimate_template", key=template.key, reason="name_taken")
            )
            continue
        data, dropped = _template_data(template, code_ids, item_ids)
        try:  # runs in its own savepoint, so a lost race skips only this template
            await templates.create_template_from_data(
                db, ctx, data, seed_key=template.key, origin=origin, commit=False
            )
        except templates.TemplateNameTakenError:
            skipped.append(
                SkippedPackRow(kind="estimate_template", key=template.key, reason="name_taken")
            )
            continue
        except templates.TemplateSeedKeyTakenError:
            skipped.append(
                SkippedPackRow(kind="estimate_template", key=template.key, reason="exists")
            )
            continue
        created += 1
        if dropped:
            skipped.append(
                SkippedPackRow(
                    kind="estimate_template",
                    key=template.key,
                    reason="line_cost_code_unavailable",
                )
            )
    return created, skipped


async def _apply(db: AsyncSession, ctx: TenantContext, pack: StarterPack) -> PackApplyResult:
    origin = SeedOrigin(pack.id.value, pack.version)
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"starter_pack:{ctx.organization_id}"},
    )
    code_result = await cost_codes.import_cost_codes(
        db, ctx, _cost_code_rows(pack), origin=origin, commit=False
    )
    item_result = await items.import_items(
        db,
        ctx,
        _item_rows(pack),
        cost_code_ids_by_key=code_result.ids_by_key,
        origin=origin,
        commit=False,
    )
    templates_created, template_skips = await _apply_templates(
        db, ctx, pack, origin, code_result.ids_by_key, item_result.ids_by_key
    )
    skipped = [
        *(
            SkippedPackRow(kind="cost_code", key=s.key, reason=s.reason)
            for s in code_result.skipped
        ),
        *(
            SkippedPackRow(kind="catalog_item", key=s.key, reason=s.reason)
            for s in item_result.skipped
        ),
        *template_skips,
    ]
    template_skip_count = sum(1 for s in template_skips if s.reason != "line_cost_code_unavailable")
    counts = AppliedPackCounts(
        cost_codes=KindResult(added=code_result.created, skipped=len(code_result.skipped)),
        items=KindResult(added=item_result.created, skipped=len(item_result.skipped)),
        templates=KindResult(added=templates_created, skipped=template_skip_count),
    )
    row = AppliedStarterPack(
        organization_id=ctx.organization_id,
        pack_id=pack.id.value,
        pack_version=pack.version,
        applied_by_user_id=ctx.user_id,
        counts=counts.model_dump(mode="json"),
        skipped=[s.model_dump(mode="json") for s in skipped[:SKIPPED_STORE_MAX]],
    )
    db.add(row)
    await db.flush()
    await audit.record(
        db,
        action="starter_pack.applied",
        actor_user_id=ctx.user_id,
        organization_id=ctx.organization_id,
        entity_type="applied_starter_pack",
        entity_id=row.id,
        metadata={**origin.audit_metadata(), "counts": counts.model_dump(mode="json")},
    )
    return PackApplyResult(
        applied_pack_id=row.id,
        pack_id=pack.id,
        pack_version=pack.version,
        cost_codes=counts.cost_codes,
        items=counts.items,
        templates=counts.templates,
        skipped=skipped,
    )


async def apply_starter_pack(
    db: AsyncSession, ctx: TenantContext, pack_id: PackId, *, commit: bool = True
) -> PackApplyResult:
    """Add the pack's missing cost codes, items and templates to the organization (Owner only).

    All or nothing; safe to repeat (anything present, edited or archived is skipped and
    reported). `commit=False` leaves the commit to the caller; a failure then rolls back only
    this call's work. One exception: a cost code insert that loses a race against a manual
    create makes the catalog service roll back the whole session (S2-002), which discards the
    caller's uncommitted work too; the per-organization lock makes this very unlikely, so a
    caller with `commit=False` should treat a `cost_code_taken` style 422 as a failed
    transaction."""
    ctx.require(Perm.ORG_MANAGE)
    pack = packs.get_pack(PackId(pack_id))
    if not commit:
        async with db.begin_nested():
            return await _apply(db, ctx, pack)
    try:
        result = await _apply(db, ctx, pack)
        await db.commit()
    except AppError:
        await db.rollback()
        raise
    except Exception as exc:
        await db.rollback()
        logger.exception("starter pack %s failed to apply", pack.id.value)
        raise ServiceUnavailableError(FAILED_MESSAGE) from exc
    return result


async def apply_pack_for_new_organization(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    business_type: PackId | str,
    commit: bool = True,
) -> PackApplyResult:
    """The hook for organization creation and the Sprint 6 onboarding wizard: apply the pack
    for `business_type` with the new Owner's context. An unknown value is 422
    `unknown_business_type` and nothing is applied."""
    ctx.require(Perm.ORG_MANAGE)
    try:
        pack_id = PackId(business_type)
    except ValueError:
        raise UnknownBusinessTypeError from None
    return await apply_starter_pack(db, ctx, pack_id, commit=commit)


def _out(row: AppliedStarterPack, names: Mapping[UUID, str]) -> AppliedPackOut:
    who = row.applied_by_user_id
    return AppliedPackOut(
        id=row.id,
        pack_id=PackId(row.pack_id),
        pack_version=row.pack_version,
        applied_by=(
            PersonRef(id=who, display_name=names.get(who, FORMER_TEAMMATE)) if who else None
        ),
        applied_at=row.applied_at,
        counts=AppliedPackCounts.model_validate(row.counts),
    )


async def _outs(
    db: AsyncSession, ctx: TenantContext, rows: Sequence[AppliedStarterPack]
) -> list[AppliedPackOut]:
    user_ids = {r.applied_by_user_id for r in rows if r.applied_by_user_id is not None}
    names = await orgs.get_display_names(db, ctx, user_ids) if user_ids else {}
    return [_out(r, names) for r in rows]


async def list_applied_packs(db: AsyncSession, ctx: TenantContext) -> list[AppliedPackOut]:
    """Applications in this organization, newest first (at most 200)."""
    ctx.require(Perm.ORG_MANAGE)
    stmt = (
        select(AppliedStarterPack)
        .where(AppliedStarterPack.organization_id == ctx.organization_id)
        .order_by(AppliedStarterPack.applied_at.desc(), AppliedStarterPack.id.desc())
        .limit(MAX_APPLIED_LISTED)
    )
    return await _outs(db, ctx, list((await db.execute(stmt)).scalars()))


async def get_applied_pack(
    db: AsyncSession, ctx: TenantContext, applied_id: UUID
) -> AppliedPackOut:
    """One application; another organization's id is 404."""
    ctx.require(Perm.ORG_MANAGE)
    row = (
        await db.execute(
            select(AppliedStarterPack).where(
                AppliedStarterPack.organization_id == ctx.organization_id,
                AppliedStarterPack.id == applied_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Applied starter set not found.")
    return (await _outs(db, ctx, [row]))[0]
