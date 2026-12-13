"""Specialty trade starter pack (S2-011): trade-neutral, for roofing, decks, painting, flooring."""

from decimal import Decimal

from app.modules.estimates.enums import LineType

from ._library import E, L, M, O, S, allowance, code, item, line
from .schema import PackGroup, PackId, PackTemplate, StarterPack

_CODES = (
    code("LAB", "Labor"),
    code("LAB-100", "Lead installer labor"),
    code("LAB-200", "Helper labor"),
    code("LAB-300", "Travel and mobilization"),
    code("MAT", "Materials"),
    code("MAT-100", "Roofing materials"),
    code("MAT-200", "Lumber and decking"),
    code("MAT-300", "Paint and coatings"),
    code("MAT-400", "Flooring materials"),
    code("MAT-500", "Fasteners and supplies"),
    code("SUB", "Subcontractors"),
    code("SUB-100", "Electrical subcontractor"),
    code("SUB-200", "Plumbing subcontractor"),
    code("SUB-300", "Other specialty subcontractors"),
    code("EQP", "Equipment"),
    code("EQP-100", "Equipment rental"),
    code("EQP-200", "Dumpsters and hauling"),
    code("EQP-300", "Lifts and scaffolding"),
    code("PRM", "Permits and fees"),
    code("PRM-100", "Permits"),
    code("PRM-200", "Inspections and fees"),
    code("OVH", "Overhead"),
    code("OVH-100", "Insurance"),
    code("OVH-200", "Vehicles and fuel"),
    code("OVH-300", "Warranty reserve"),
    code("RFG", "Roofing"),
    code("RFG-100", "Shingle roofing"),
    code("RFG-200", "Flat and metal roofing"),
    code("DCK", "Decks and railings"),
    code("DCK-100", "Deck framing"),
    code("DCK-200", "Deck surface and rails"),
    code("PNT", "Painting and coatings"),
    code("PNT-100", "Interior painting"),
    code("PNT-200", "Exterior painting"),
    code("FLR", "Flooring"),
    code("FLR-100", "Floor prep"),
    code("FLR-200", "Floor installation"),
    code("TOR", "Tear-off and disposal"),
    code("TOR-100", "Tear-off"),
    code("TOR-200", "Disposal"),
    code("GEN", "General conditions"),
    code("GEN-100", "Project management"),
    code("GEN-200", "Cleanup"),
)

_ITEM_LIST = (
    item("trade-lead-installer-hr", "Lead installer labor", "LAB-100", L, "hr", "75.00", "25.00"),
    item("trade-helper-hr", "Helper labor", "LAB-200", L, "hr", "45.00", "25.00"),
    item("trade-mobilization-ea", "Crew mobilization", "LAB-300", O, "ea", "350.00", "15.00"),
    item("trade-asphalt-shingles-sqft", "Asphalt shingles", "MAT-100", M, "sq ft", "1.85", "20.00"),
    item(
        "trade-roof-underlayment-sqft",
        "Roofing underlayment",
        "MAT-100",
        M,
        "sq ft",
        "0.45",
        "20.00",
    ),
    item(
        "trade-ice-water-membrane-sqft",
        "Ice and water membrane",
        "MAT-100",
        M,
        "sq ft",
        "1.10",
        "20.00",
    ),
    item("trade-ridge-vent-lf", "Ridge vent", "MAT-100", M, "LF", "6.50", "20.00"),
    item(
        "trade-drip-edge-flashing-lf", "Drip edge and flashing", "MAT-100", M, "LF", "4.25", "20.00"
    ),
    item(
        "trade-treated-decking-sqft",
        "Pressure-treated decking",
        "MAT-200",
        M,
        "sq ft",
        "5.50",
        "20.00",
    ),
    item("trade-deck-framing-sqft", "Deck framing lumber", "MAT-200", M, "sq ft", "4.25", "20.00"),
    item("trade-deck-railing-lf", "Deck railing", "MAT-200", M, "LF", "48.00", "20.00"),
    item(
        "trade-paint-primer-sqft",
        "Primer and paint, interior",
        "MAT-300",
        M,
        "sq ft",
        "0.55",
        "20.00",
    ),
    item(
        "trade-exterior-paint-sqft",
        "Exterior paint and primer",
        "MAT-300",
        M,
        "sq ft",
        "0.70",
        "20.00",
    ),
    item("trade-flooring-planks-sqft", "Flooring planks", "MAT-400", M, "sq ft", "4.50", "20.00"),
    item(
        "trade-flooring-underlayment-sqft",
        "Flooring underlayment",
        "MAT-400",
        M,
        "sq ft",
        "0.60",
        "20.00",
    ),
    item(
        "trade-fasteners-sealants-ea",
        "Fasteners and sealants",
        "MAT-500",
        M,
        "ea",
        "120.00",
        "20.00",
    ),
    item("trade-electrician-hr", "Electrician", "SUB-100", S, "hr", "95.00", "20.00"),
    item("trade-plumber-hr", "Plumber", "SUB-200", S, "hr", "95.00", "20.00"),
    item(
        "trade-specialty-sub-ea",
        "Specialty subcontractor, per job",
        "SUB-300",
        S,
        "ea",
        "1500.00",
        "20.00",
    ),
    item("trade-equipment-rental-day", "Equipment rental", "EQP-100", E, "day", "275.00", "15.00"),
    item("trade-dumpster-ea", "Dumpster, 20 yard", "EQP-200", E, "ea", "550.00", "15.00"),
    item(
        "trade-lift-rental-day", "Lift or scaffold rental", "EQP-300", E, "day", "220.00", "15.00"
    ),
    item("trade-permit-ea", "Permit", "PRM-100", O, "ea", "600.00"),
    item("trade-inspection-fee-ea", "Inspection fee", "PRM-200", O, "ea", "150.00"),
    item("trade-insurance-ea", "Insurance allocation", "OVH-100", O, "ea", "300.00"),
    item("trade-vehicle-fuel-day", "Vehicle and fuel", "OVH-200", O, "day", "85.00"),
    item("trade-warranty-reserve-ea", "Warranty reserve", "OVH-300", O, "ea", "250.00"),
    item("trade-tear-off-sqft", "Roof tear-off", "TOR-100", L, "sq ft", "1.25", "25.00"),
    item(
        "trade-shingle-install-sqft",
        "Shingle installation labor",
        "RFG-100",
        L,
        "sq ft",
        "2.40",
        "25.00",
    ),
    item("trade-site-cleanup-hr", "Site cleanup labor", "GEN-200", L, "hr", "45.00", "25.00"),
)
_I = {i.key.removeprefix("item:"): i for i in _ITEM_LIST}

ROOF_REPLACEMENT = PackTemplate(
    key="template:roof-replacement",
    name="Roof replacement",
    description="Tear off and replace an asphalt shingle roof of about 2,400 sq ft.",
    global_markup_pct=Decimal("20.00"),
    tax_rate_pct=Decimal("0.00"),
    groups=(
        PackGroup(
            "Tear-off and disposal",
            (
                line(_I["trade-tear-off-sqft"], "2400"),
                line(_I["trade-dumpster-ea"], "1"),
                allowance("Roof deck repair allowance", "RFG-100", "1200.00"),
            ),
        ),
        PackGroup(
            "Roofing materials",
            (
                line(_I["trade-roof-underlayment-sqft"], "2400"),
                line(_I["trade-ice-water-membrane-sqft"], "400"),
                line(_I["trade-asphalt-shingles-sqft"], "2640"),
                line(_I["trade-ridge-vent-lf"], "60"),
                line(_I["trade-drip-edge-flashing-lf"], "180"),
                line(_I["trade-fasteners-sealants-ea"], "2"),
            ),
        ),
        PackGroup(
            "Installation",
            (
                line(_I["trade-shingle-install-sqft"], "2400"),
                line(_I["trade-mobilization-ea"], "1"),
                line(
                    _I["trade-lift-rental-day"],
                    "2",
                    description="Lift rental for steep sections (optional)",
                    line_type=LineType.OPTIONAL,
                ),
            ),
        ),
        PackGroup(
            "Permits and cleanup",
            (
                line(_I["trade-permit-ea"], "1"),
                line(_I["trade-inspection-fee-ea"], "1"),
                line(_I["trade-site-cleanup-hr"], "8"),
            ),
        ),
    ),
)

PACK = StarterPack(
    id=PackId.SPECIALTY,
    version=1,
    name="Specialty trade",
    description=(
        "A trade-neutral set of cost codes and items for roofing, decks, painting, flooring and "
        "similar trades. A starting point you can edit."
    ),
    cost_codes=_CODES,
    items=_ITEM_LIST,
    templates=(ROOF_REPLACEMENT,),
)
