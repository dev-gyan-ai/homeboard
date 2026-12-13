"""AC1: natural sort key."""

import pytest

from app.modules.catalog.cost_codes.sorting import DIGIT_WIDTH, natural_sort_key


def test_numbers_compare_as_numbers() -> None:
    assert natural_sort_key("03-100") < natural_sort_key("03-1000")
    assert natural_sort_key("2") < natural_sort_key("10")


def test_case_insensitive() -> None:
    assert natural_sort_key("ABC-1") == natural_sort_key("abc-1")


def test_key_shape_and_length_bound() -> None:
    assert natural_sort_key("03-100") == f"{'3'.zfill(DIGIT_WIDTH)}-{'100'.zfill(DIGIT_WIDTH)}"
    worst = "1a" * 10  # 20 characters, ten digit runs
    assert len(natural_sort_key(worst)) <= 240


@pytest.mark.parametrize(("a", "b"), [("1", "01"), ("99999999999", "100000000000"), ("A", "B")])
def test_total_order_is_stable(a: str, b: str) -> None:
    assert natural_sort_key(a) <= natural_sort_key(b)
