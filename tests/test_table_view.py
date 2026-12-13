"""Test table sorting with formatted and missing values."""

import pytest

from garmin_workouts.table_view import _sorted_rows


def test_rows_keep_load_order_until_a_column_is_sorted():
    rows = [
        ("Tempo Run", "2026-12-10", "15.00"),
        ("Easy Run", "2026-12-11", "5.00"),
        ("TEMPO RIDE", "2026-12-11", "10.00"),
    ]

    expected_order = [rows[1], rows[2], rows[0]]
    original_order = rows.copy()
    assert _sorted_rows(rows, (2, "number", False)) == expected_order
    assert _sorted_rows(rows, None) == original_order


@pytest.mark.parametrize(
    ("kind", "first", "second"),
    [
        ("text", "2026-12-02 07:10", "2026-12-11 06:00"),
        ("text", "alpha", "Bravo"),
        ("number", "9.50", "120.00"),
        ("duration", "09:59", "100:00"),
        ("duration_pair", "09:59/05:00", "100:00/01:00"),
        ("number_pair", "9.50/250", "120.00/--"),
    ],
)
def test_column_sort_uses_formatted_value_types_and_keeps_missing_values_last(
    kind, first, second
):
    rows = [("Not available",), (second,), ("--",), (first,)]

    assert _sorted_rows(rows, (0, kind, False)) == [
        rows[3],
        rows[1],
        rows[0],
        rows[2],
    ]
    assert _sorted_rows(rows, (0, kind, True)) == [
        rows[1],
        rows[3],
        rows[0],
        rows[2],
    ]


def test_pair_sort_compares_maximums_and_keeps_partial_pairs_visible():
    rows = [("120/--",), ("--/180",), ("120/161",), ("120/99",), ("--",)]

    assert _sorted_rows(rows, (0, "number_pair", False)) == [
        rows[3],
        rows[2],
        rows[0],
        rows[1],
        rows[4],
    ]
    assert _sorted_rows(rows, (0, "number_pair", True)) == [
        rows[2],
        rows[3],
        rows[0],
        rows[1],
        rows[4],
    ]
