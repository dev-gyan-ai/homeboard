"""Shared building blocks for the starter packs (S2-011).

The home builder and remodeler packs draw their cost codes and items from this one library, so the
same thing in two packs has the same stable key and identical content. Keys never change once
released (`released_keys.json`).
"""

from decimal import Decimal

from app.modules.catalog.enums import CostType
from app.modules.estimates.enums import LineType

from .schema import PackCostCode, PackItem, PackLine, default_taxable

L, M, S, E, O = (  # noqa: E741 (short aliases keep the item tables readable)
    CostType.LABOR,
    CostType.MATERIAL,
    CostType.SUBCONTRACTOR,
    CostType.EQUIPMENT,
    CostType.OTHER,
)


def code(value: str, name: str) -> PackCostCode:
    """A cost code; `03-100` is a child of `03`."""
    parent = f"code:{value.split('-')[0]}" if "-" in value else None
    return PackCostCode(key=f"code:{value}", code=value, name=name, parent_key=parent)


def item(
    slug: str,
    name: str,
    code_value: str,
    cost_type: CostType,
    unit: str,
    unit_cost: str,
    markup: str | None = None,
) -> PackItem:
    return PackItem(
        key=f"item:{slug}",
        name=name,
        cost_code_key=f"code:{code_value}",
        cost_type=cost_type,
        unit=unit,
        unit_cost=Decimal(unit_cost),
        default_markup_pct=None if markup is None else Decimal(markup),
    )


def line(
    source: PackItem,
    quantity: str,
    *,
    description: str | None = None,
    unit_cost: str | None = None,
    markup: str | None = None,
    line_type: LineType = LineType.STANDARD,
    is_included: bool = False,
) -> PackLine:
    """A template line built from a catalog item (price and quantity can be overridden)."""
    return PackLine(
        description=description or source.name,
        cost_code_key=source.cost_code_key,
        quantity=Decimal(quantity),
        unit=source.unit,
        unit_cost=source.unit_cost if unit_cost is None else Decimal(unit_cost),
        markup_pct=None if markup is None else Decimal(markup),
        line_type=line_type,
        is_included=is_included,
        is_taxable=default_taxable(source.cost_type),
        item_key=source.key,
        cost_type=source.cost_type,
    )


def allowance(description: str, code_value: str, amount: str, cost_type: CostType = M) -> PackLine:
    """A lump-sum allowance line (no catalog item)."""
    return PackLine(
        description=description,
        cost_code_key=f"code:{code_value}",
        quantity=Decimal("1"),
        unit="ea",
        unit_cost=Decimal(amount),
        line_type=LineType.ALLOWANCE,
        is_taxable=default_taxable(cost_type),
        cost_type=cost_type,
    )


# --- Cost codes (home builder and remodeler) ---------------------------------------------------

CODES: tuple[PackCostCode, ...] = (
    code("01", "General requirements"),
    code("01-100", "Supervision and administration"),
    code("01-200", "Temporary facilities"),
    code("01-300", "Cleanup and closeout"),
    code("01-400", "Permits and fees"),
    code("02", "Site work and demolition"),
    code("02-100", "Clearing and grading"),
    code("02-200", "Excavation and backfill"),
    code("02-300", "Erosion control"),
    code("02-400", "Selective demolition"),
    code("02-500", "Debris removal"),
    code("03", "Concrete"),
    code("03-100", "Footings"),
    code("03-200", "Foundation walls"),
    code("03-300", "Slabs and flatwork"),
    code("04", "Masonry"),
    code("04-100", "Brick and stone veneer"),
    code("04-200", "Block and chimneys"),
    code("05", "Metals"),
    code("05-100", "Structural steel"),
    code("05-200", "Railings and ironwork"),
    code("06", "Carpentry"),
    code("06-100", "Rough framing"),
    code("06-200", "Sheathing"),
    code("06-300", "Trim and finish carpentry"),
    code("07", "Thermal and moisture protection"),
    code("07-100", "Insulation"),
    code("07-200", "Roofing"),
    code("07-300", "Siding"),
    code("07-400", "Waterproofing"),
    code("08", "Openings"),
    code("08-100", "Exterior doors"),
    code("08-200", "Windows"),
    code("08-300", "Interior doors"),
    code("09", "Finishes"),
    code("09-100", "Drywall"),
    code("09-200", "Painting"),
    code("09-300", "Flooring"),
    code("09-400", "Tile"),
    code("10", "Specialties"),
    code("10-100", "Bath accessories"),
    code("10-200", "Fireplaces"),
    code("11", "Appliances and equipment"),
    code("11-100", "Appliances"),
    code("11-200", "Garage doors"),
    code("12", "Cabinets and countertops"),
    code("12-100", "Cabinets"),
    code("12-200", "Countertops"),
    code("22", "Plumbing"),
    code("22-100", "Rough plumbing"),
    code("22-200", "Plumbing fixtures"),
    code("23", "Heating and cooling"),
    code("23-100", "Heating and cooling equipment"),
    code("23-200", "Ductwork"),
    code("26", "Electrical"),
    code("26-100", "Rough electrical"),
    code("26-200", "Electrical fixtures and devices"),
    code("32", "Exterior improvements"),
    code("32-100", "Driveways and walks"),
    code("32-200", "Landscaping"),
    code("33", "Utilities"),
    code("33-100", "Water and sewer"),
    code("33-200", "Gas and electric service"),
)

HOME_BUILDER_ONLY_CODES = frozenset({"32", "32-100", "32-200", "33", "33-100", "33-200"})
REMODELER_ONLY_CODES = frozenset({"02-400", "02-500"})

# --- Catalog items (home builder and remodeler) ------------------------------------------------

ITEMS: dict[str, PackItem] = {
    i.key.removeprefix("item:"): i
    for i in (
        # Labor (hourly)
        item("project-supervision-hr", "Project supervision", "01-100", L, "hr", "85.00", "25.00"),
        item("demolition-labor-hr", "Demolition labor", "02-400", L, "hr", "55.00", "25.00"),
        item("framing-labor-hr", "Framing labor", "06-100", L, "hr", "70.00", "25.00"),
        item(
            "finish-carpentry-labor-hr",
            "Finish carpentry labor",
            "06-300",
            L,
            "hr",
            "75.00",
            "25.00",
        ),
        item("tile-setting-labor-hr", "Tile setting labor", "09-400", L, "hr", "70.00", "25.00"),
        item("painting-labor-hr", "Painting labor", "09-200", L, "hr", "55.00", "25.00"),
        item(
            "subfloor-prep-sqft",
            "Subfloor prep and leveling",
            "09-300",
            L,
            "sq ft",
            "2.50",
            "25.00",
        ),
        item(
            "cabinet-install-labor-hr",
            "Cabinet installation labor",
            "12-100",
            L,
            "hr",
            "75.00",
            "25.00",
        ),
        item(
            "appliance-install-labor-hr",
            "Appliance installation labor",
            "11-100",
            L,
            "hr",
            "70.00",
            "25.00",
        ),
        item("plumbing-labor-hr", "Plumbing labor", "22-100", L, "hr", "90.00", "20.00"),
        item("electrical-labor-hr", "Electrical labor", "26-100", L, "hr", "95.00", "20.00"),
        item("final-cleaning-labor-hr", "Final cleaning labor", "01-300", L, "hr", "45.00"),
        # Materials
        item(
            "framing-lumber-sqft",
            "Framing lumber and hardware, per sq ft of floor",
            "06-100",
            M,
            "sq ft",
            "14.50",
            "15.00",
        ),
        item(
            "framing-lumber-small-job-ea",
            "Framing lumber and hardware, small job",
            "06-100",
            M,
            "ea",
            "4800.00",
            "15.00",
        ),
        item("sheathing-sqft", "Roof and wall sheathing", "06-200", M, "sq ft", "2.10", "15.00"),
        item("baseboard-casing-lf", "Baseboard and casing", "06-300", M, "LF", "9.00", "20.00"),
        item("crown-molding-lf", "Crown molding", "06-300", M, "LF", "14.00", "20.00"),
        item(
            "insulation-batt-sqft", "Wall insulation, batts", "07-100", M, "sq ft", "1.40", "15.00"
        ),
        item(
            "window-double-hung-ea",
            "Window, double hung, installed",
            "08-200",
            M,
            "ea",
            "1350.00",
            "15.00",
        ),
        item("exterior-door-ea", "Exterior door, installed", "08-100", M, "ea", "1850.00", "15.00"),
        item("interior-door-ea", "Interior door, prehung", "08-300", M, "ea", "320.00", "15.00"),
        item(
            "hardwood-floor-sqft",
            "Hardwood flooring, installed",
            "09-300",
            M,
            "sq ft",
            "14.50",
            "20.00",
        ),
        item(
            "vinyl-plank-floor-sqft",
            "Vinyl plank flooring, installed",
            "09-300",
            M,
            "sq ft",
            "6.25",
            "20.00",
        ),
        item("carpet-sqft", "Carpet and pad, installed", "09-300", M, "sq ft", "5.00", "20.00"),
        item(
            "heated-floor-mat-sqft",
            "Heated floor mat, installed",
            "09-300",
            M,
            "sq ft",
            "12.00",
            "20.00",
        ),
        item("floor-tile-sqft", "Floor tile, installed", "09-400", M, "sq ft", "18.00", "20.00"),
        item(
            "tile-backsplash-sqft",
            "Tile backsplash, installed",
            "09-400",
            M,
            "sq ft",
            "38.00",
            "20.00",
        ),
        item(
            "kitchen-cabinets-lf", "Kitchen cabinets, per LF", "12-100", M, "LF", "450.00", "15.00"
        ),
        item(
            "countertop-quartz-sqft",
            "Quartz countertop, installed",
            "12-200",
            M,
            "sq ft",
            "85.00",
            "15.00",
        ),
        item(
            "countertop-laminate-sqft",
            "Laminate countertop, installed",
            "12-200",
            M,
            "sq ft",
            "28.00",
            "15.00",
        ),
        item("range-ea", "Range, standard", "11-100", M, "ea", "1800.00", "10.00"),
        item("refrigerator-ea", "Refrigerator, standard", "11-100", M, "ea", "2400.00", "10.00"),
        item("dishwasher-ea", "Dishwasher", "11-100", M, "ea", "950.00", "10.00"),
        item("garage-door-ea", "Garage door, installed", "11-200", M, "ea", "1600.00", "15.00"),
        item("kitchen-sink-ea", "Kitchen sink", "22-200", M, "ea", "1400.00", "15.00"),
        item("kitchen-faucet-ea", "Kitchen faucet", "22-200", M, "ea", "650.00", "15.00"),
        item("disposal-ea", "Garbage disposal", "22-200", M, "ea", "350.00", "15.00"),
        item("pot-filler-ea", "Pot filler faucet", "22-200", M, "ea", "600.00", "15.00"),
        item("toilet-ea", "Toilet", "22-200", M, "ea", "420.00", "15.00"),
        item("water-heater-ea", "Water heater, tank", "22-200", M, "ea", "1650.00", "15.00"),
        item(
            "heating-cooling-system-ea",
            "Furnace and air conditioner",
            "23-100",
            M,
            "ea",
            "11500.00",
            "15.00",
        ),
        item("recessed-light-ea", "Recessed light, installed", "26-200", M, "ea", "95.00", "20.00"),
        item(
            "undercabinet-light-lf", "Under-cabinet lighting", "26-200", M, "LF", "38.00", "20.00"
        ),
        item(
            "outlet-switch-ea", "Outlet or switch, installed", "26-200", M, "ea", "65.00", "20.00"
        ),
        item("footing-concrete-cy", "Footing concrete", "03-100", M, "CY", "185.00", "15.00"),
        item("gas-fireplace-ea", "Gas fireplace, installed", "10-200", M, "ea", "4800.00", "15.00"),
        item("interior-railing-lf", "Interior stair railing", "05-200", M, "LF", "85.00", "20.00"),
        item("silt-fence-lf", "Silt fence", "02-300", M, "LF", "4.50"),
        # Subcontractors
        item("steel-beam-ea", "Steel beam, installed", "05-100", S, "ea", "9500.00", "20.00"),
        item(
            "insulation-spray-sqft", "Spray foam insulation", "07-100", S, "sq ft", "3.10", "20.00"
        ),
        item(
            "roofing-shingle-sqft",
            "Asphalt shingle roofing, installed",
            "07-200",
            S,
            "sq ft",
            "6.50",
            "20.00",
        ),
        item(
            "siding-fiber-cement-sqft",
            "Fiber cement siding, installed",
            "07-300",
            S,
            "sq ft",
            "9.50",
            "20.00",
        ),
        item(
            "waterproofing-sqft", "Foundation waterproofing", "07-400", S, "sq ft", "2.20", "20.00"
        ),
        item(
            "brick-veneer-sqft", "Brick veneer, installed", "04-100", S, "sq ft", "18.00", "20.00"
        ),
        item(
            "drywall-hang-finish-sqft",
            "Drywall hang and finish",
            "09-100",
            S,
            "sq ft",
            "3.75",
            "20.00",
        ),
        item(
            "paint-interior-sqft",
            "Interior paint, walls and ceilings",
            "09-200",
            S,
            "sq ft",
            "2.10",
            "20.00",
        ),
        item("foundation-wall-lf", "Foundation wall, poured", "03-200", S, "LF", "95.00", "20.00"),
        item("concrete-slab-sqft", "Concrete slab, 4 in.", "03-300", S, "sq ft", "6.75", "20.00"),
        item("clearing-grading-ea", "Clearing and grading", "02-100", S, "ea", "7500.00", "20.00"),
        item(
            "rough-plumbing-kitchen-ea",
            "Rough plumbing, kitchen",
            "22-100",
            S,
            "ea",
            "6500.00",
            "20.00",
        ),
        item(
            "rough-plumbing-house-ea",
            "Rough plumbing, whole house",
            "22-100",
            S,
            "ea",
            "18500.00",
            "20.00",
        ),
        item(
            "ductwork-sqft", "Ductwork, per sq ft of floor", "23-200", S, "sq ft", "4.25", "20.00"
        ),
        item(
            "rough-electrical-kitchen-ea",
            "Rough electrical, kitchen rewire",
            "26-100",
            S,
            "ea",
            "11800.00",
            "20.00",
        ),
        item(
            "rough-electrical-sqft",
            "Rough electrical, per sq ft of floor",
            "26-100",
            S,
            "sq ft",
            "4.50",
            "20.00",
        ),
        item("driveway-concrete-sqft", "Concrete driveway", "32-100", S, "sq ft", "8.50", "20.00"),
        item(
            "landscaping-basic-ea",
            "Basic landscaping and sod",
            "32-200",
            S,
            "ea",
            "6500.00",
            "20.00",
        ),
        item(
            "water-sewer-connection-ea",
            "Water and sewer connection",
            "33-100",
            S,
            "ea",
            "12000.00",
            "20.00",
        ),
        item(
            "gas-electric-service-ea",
            "Gas and electric service hookup",
            "33-200",
            S,
            "ea",
            "4500.00",
            "20.00",
        ),
        # Equipment
        item("excavator-day", "Excavator with operator", "02-200", E, "day", "1200.00", "20.00"),
        item("dumpster-ea", "Dumpster, 30 yard", "01-200", E, "ea", "650.00", "15.00"),
        item("scaffold-rental-day", "Scaffold rental", "01-200", E, "day", "120.00", "15.00"),
        # Other
        item("building-permit-ea", "Building permit", "01-400", O, "ea", "3500.00"),
        item("inspection-fees-ea", "Plan review and inspection fees", "01-400", O, "ea", "850.00"),
        item("project-insurance-ea", "Project insurance", "01-100", O, "ea", "2400.00", "10.00"),
        item(
            "portable-toilet-ea",
            "Portable toilet rental, per month",
            "01-200",
            O,
            "ea",
            "120.00",
            "15.00",
        ),
        item("debris-haul-away-ea", "Debris haul-away", "02-500", O, "ea", "450.00", "15.00"),
        item("final-cleaning-supplies-ea", "Final cleaning supplies", "01-300", O, "ea", "150.00"),
    )
}
