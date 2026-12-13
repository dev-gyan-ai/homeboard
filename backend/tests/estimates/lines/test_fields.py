"""S2-006 contract: every `estimate_lines` / `estimate_groups` column is classified for copies."""

import pytest

from app.modules.catalog.enums import CostType
from app.modules.estimates.lines.fields import (
    GROUP_STRUCTURAL_FIELDS,
    GROUP_VALUE_FIELDS,
    LINE_STRUCTURAL_FIELDS,
    LINE_VALUE_FIELDS,
    default_taxable,
)
from app.modules.estimates.lines.models import EstimateGroup, EstimateLine


def test_every_line_column_is_classified() -> None:
    assert set(EstimateLine.__table__.c.keys()) == set(LINE_VALUE_FIELDS) | LINE_STRUCTURAL_FIELDS
    assert not set(LINE_VALUE_FIELDS) & LINE_STRUCTURAL_FIELDS


def test_every_group_column_is_classified() -> None:
    assert (
        set(EstimateGroup.__table__.c.keys()) == set(GROUP_VALUE_FIELDS) | GROUP_STRUCTURAL_FIELDS
    )


@pytest.mark.parametrize(
    ("cost_type", "taxable"),
    [
        (CostType.LABOR, False),
        (CostType.SUBCONTRACTOR, False),
        (CostType.MATERIAL, True),
        (CostType.EQUIPMENT, True),
        (CostType.OTHER, True),
        (None, True),
    ],
)
def test_default_taxable(cost_type: CostType | None, taxable: bool) -> None:
    assert default_taxable(cost_type) is taxable
