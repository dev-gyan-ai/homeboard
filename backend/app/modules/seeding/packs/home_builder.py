"""Home builder starter pack (S2-011). A starting point, not a quote."""

from decimal import Decimal

from ._library import CODES, ITEMS, REMODELER_ONLY_CODES, allowance, line
from .schema import PackGroup, PackId, PackTemplate, StarterPack

_CODES = tuple(c for c in CODES if c.code not in REMODELER_ONLY_CODES)
_CODE_KEYS = {c.key for c in _CODES}
_ITEMS = tuple(i for i in ITEMS.values() if i.cost_code_key in _CODE_KEYS)
_I = ITEMS

NEW_HOME = PackTemplate(
    key="template:new-home-single-family",
    name="New home, single family",
    description="A 2,400 sq ft single-family home. Change quantities to fit your plan.",
    global_markup_pct=Decimal("20.00"),
    tax_rate_pct=Decimal("0.00"),
    groups=(
        PackGroup(
            "General requirements and permits",
            (
                line(_I["building-permit-ea"], "1"),
                line(_I["inspection-fees-ea"], "1"),
                line(_I["project-supervision-hr"], "900"),
                line(_I["project-insurance-ea"], "1"),
                line(_I["dumpster-ea"], "6"),
                line(_I["portable-toilet-ea"], "8"),
            ),
        ),
        PackGroup(
            "Site work",
            (
                line(_I["clearing-grading-ea"], "1"),
                line(_I["excavator-day"], "4"),
                line(_I["silt-fence-lf"], "300"),
                line(_I["water-sewer-connection-ea"], "1"),
                line(_I["gas-electric-service-ea"], "1"),
            ),
        ),
        PackGroup(
            "Foundation",
            (
                line(_I["footing-concrete-cy"], "40"),
                line(_I["foundation-wall-lf"], "200"),
                line(_I["concrete-slab-sqft"], "2400"),
                line(_I["waterproofing-sqft"], "1600"),
            ),
        ),
        PackGroup(
            "Framing",
            (
                line(_I["framing-lumber-sqft"], "2400"),
                line(_I["framing-labor-hr"], "900"),
                line(_I["sheathing-sqft"], "4200"),
                line(_I["steel-beam-ea"], "1", description="Steel beam, great room, installed"),
            ),
        ),
        PackGroup(
            "Roofing and exterior",
            (
                line(_I["roofing-shingle-sqft"], "3000"),
                line(_I["siding-fiber-cement-sqft"], "3200"),
                line(_I["brick-veneer-sqft"], "400"),
            ),
        ),
        PackGroup(
            "Windows and doors",
            (
                line(_I["window-double-hung-ea"], "16", unit_cost="900.00"),
                line(_I["exterior-door-ea"], "3"),
                line(_I["garage-door-ea"], "1"),
                line(_I["interior-door-ea"], "14"),
            ),
        ),
        PackGroup(
            "Plumbing",
            (
                line(_I["rough-plumbing-house-ea"], "1"),
                line(_I["water-heater-ea"], "1"),
                line(_I["toilet-ea"], "3"),
                allowance("Plumbing fixture allowance (tubs, sinks, faucets)", "22-200", "6500.00"),
            ),
        ),
        PackGroup(
            "Heating and cooling",
            (
                line(_I["heating-cooling-system-ea"], "1"),
                line(_I["ductwork-sqft"], "2400"),
            ),
        ),
        PackGroup(
            "Electrical",
            (
                line(_I["rough-electrical-sqft"], "2400"),
                line(_I["recessed-light-ea"], "30"),
                line(_I["outlet-switch-ea"], "90"),
                allowance("Lighting fixture allowance", "26-200", "5000.00"),
            ),
        ),
        PackGroup(
            "Insulation and drywall",
            (
                line(_I["insulation-spray-sqft"], "3600"),
                line(_I["drywall-hang-finish-sqft"], "9000"),
            ),
        ),
        PackGroup(
            "Cabinets, counters and appliances",
            (
                allowance("Cabinet allowance", "12-100", "30000.00"),
                allowance("Countertop allowance", "12-200", "12000.00"),
                allowance("Appliance allowance", "11-100", "9000.00"),
                line(_I["cabinet-install-labor-hr"], "80"),
                line(_I["gas-fireplace-ea"], "1"),
            ),
        ),
        PackGroup(
            "Flooring, tile and paint",
            (
                line(_I["hardwood-floor-sqft"], "1200"),
                line(_I["carpet-sqft"], "700"),
                line(_I["floor-tile-sqft"], "500"),
                line(_I["paint-interior-sqft"], "9000"),
                line(_I["baseboard-casing-lf"], "1100"),
                line(_I["interior-railing-lf"], "30"),
            ),
        ),
        PackGroup(
            "Exterior improvements and closeout",
            (
                line(_I["driveway-concrete-sqft"], "900"),
                line(_I["landscaping-basic-ea"], "1"),
                line(_I["final-cleaning-labor-hr"], "40"),
            ),
        ),
    ),
)

PACK = StarterPack(
    id=PackId.HOME_BUILDER,
    version=1,
    name="Home builder",
    description=(
        "Cost codes, catalog items and a single-family new home estimate, from site work "
        "through closeout. A starting point you can edit."
    ),
    cost_codes=_CODES,
    items=_ITEMS,
    templates=(NEW_HOME,),
)
