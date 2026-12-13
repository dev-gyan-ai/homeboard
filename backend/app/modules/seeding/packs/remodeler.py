"""Remodeler starter pack (S2-011). A starting point, not a quote."""

from decimal import Decimal

from app.modules.estimates.enums import LineType

from ._library import CODES, HOME_BUILDER_ONLY_CODES, ITEMS, allowance, line
from .schema import PackGroup, PackId, PackTemplate, StarterPack

_EXCLUDED = HOME_BUILDER_ONLY_CODES | {"02-100", "02-200", "02-300"}
_CODES = tuple(c for c in CODES if c.code not in _EXCLUDED)
_CODE_KEYS = {c.key for c in _CODES}
_ITEMS = tuple(i for i in ITEMS.values() if i.cost_code_key in _CODE_KEYS)
_I = ITEMS

KITCHEN_REMODEL = PackTemplate(
    key="template:kitchen-remodel",
    name="Kitchen remodel",
    description="Full kitchen gut and rebuild: cabinets, counters, appliances, finishes.",
    global_markup_pct=Decimal("20.00"),
    tax_rate_pct=Decimal("0.00"),
    groups=(
        PackGroup(
            "Permits and project setup",
            (
                line(_I["building-permit-ea"], "1"),
                line(_I["project-supervision-hr"], "160"),
                line(_I["dumpster-ea"], "3"),
            ),
        ),
        PackGroup(
            "Demolition",
            (
                line(
                    _I["demolition-labor-hr"],
                    "240",
                    description="Demolish cabinets, floor and soffits",
                ),
                line(_I["debris-haul-away-ea"], "2"),
            ),
        ),
        PackGroup(
            "Framing and structure",
            (
                line(
                    _I["steel-beam-ea"], "1", description="Steel beam for wall removal, installed"
                ),
                line(_I["framing-labor-hr"], "120"),
                line(_I["framing-lumber-small-job-ea"], "1"),
                line(_I["window-double-hung-ea"], "2"),
            ),
        ),
        PackGroup(
            "Plumbing",
            (
                line(_I["rough-plumbing-kitchen-ea"], "1"),
                line(_I["plumbing-labor-hr"], "40"),
                line(_I["kitchen-sink-ea"], "1"),
                line(_I["kitchen-faucet-ea"], "1"),
                line(_I["disposal-ea"], "1"),
                line(
                    _I["pot-filler-ea"],
                    "1",
                    description="Pot filler faucet over the range (optional)",
                    line_type=LineType.OPTIONAL,
                ),
            ),
        ),
        PackGroup(
            "Electrical and lighting",
            (
                line(_I["rough-electrical-kitchen-ea"], "1"),
                line(_I["recessed-light-ea"], "18"),
                line(_I["undercabinet-light-lf"], "40"),
                line(_I["outlet-switch-ea"], "32"),
                allowance(
                    "Lighting fixture allowance (pendants and chandelier)", "26-200", "3500.00"
                ),
            ),
        ),
        PackGroup(
            "Insulation and drywall",
            (
                line(_I["insulation-batt-sqft"], "450"),
                line(_I["drywall-hang-finish-sqft"], "900"),
            ),
        ),
        PackGroup(
            "Flooring",
            (
                line(_I["subfloor-prep-sqft"], "420"),
                line(_I["hardwood-floor-sqft"], "420"),
                line(
                    _I["heated-floor-mat-sqft"],
                    "420",
                    description="Heated floor mat, installed (optional)",
                    line_type=LineType.OPTIONAL,
                ),
            ),
        ),
        PackGroup(
            "Cabinets",
            (
                allowance("Cabinet allowance", "12-100", "48000.00"),
                line(_I["cabinet-install-labor-hr"], "80"),
                line(_I["crown-molding-lf"], "100"),
            ),
        ),
        PackGroup(
            "Countertops and backsplash",
            (
                allowance("Countertop allowance", "12-200", "24000.00"),
                line(_I["tile-backsplash-sqft"], "55"),
            ),
        ),
        PackGroup(
            "Appliances",
            (
                allowance("Appliance allowance", "11-100", "32000.00"),
                line(_I["appliance-install-labor-hr"], "12"),
            ),
        ),
        PackGroup(
            "Paint and trim",
            (
                line(_I["paint-interior-sqft"], "1100"),
                line(_I["baseboard-casing-lf"], "90"),
            ),
        ),
        PackGroup(
            "Cleanup and closeout",
            (line(_I["final-cleaning-labor-hr"], "16"),),
        ),
    ),
)

PACK = StarterPack(
    id=PackId.REMODELER,
    version=1,
    name="Remodeler",
    description=(
        "Cost codes, catalog items and a kitchen remodel estimate for remodeling jobs. "
        "A starting point you can edit."
    ),
    cost_codes=_CODES,
    items=_ITEMS,
    templates=(KITCHEN_REMODEL,),
)
