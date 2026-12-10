"""`unusual_returns`: total losses, values far outside a series' history, and smoothing."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pytest

from quant_toolbox.data import OUTLIER_MADS, Table, return_notes, unusual_returns

DATES = [dt.date(2024, 1, 1) + dt.timedelta(days=day) for day in range(500)]


def _normal(seed: int = 7, size: int = 500, scale: float = 0.01) -> np.ndarray:
    return np.random.default_rng(seed).normal(0.0, scale, size)


def test_a_plain_series_has_no_note() -> None:
    assert unusual_returns("A", _normal(), DATES) == []


def test_fat_tails_are_not_called_unusual() -> None:
    """Student-t returns with 3 degrees of freedom stay under the threshold, as in the census."""
    tails = np.random.default_rng(3).standard_t(3, 1500) * 0.01

    assert unusual_returns("A", tails) == []


def test_a_value_100_times_too_large_is_named_with_its_date() -> None:
    values = _normal()
    values[250] = 0.012 * 100

    (note,) = unusual_returns("A", values, DATES)

    assert f"more than {OUTLIER_MADS:g} robust standard deviations" in note
    assert "the largest 120.00% on 2024-09-07" in note and "percent among fractions" in note


def test_a_total_loss_is_named_and_not_counted_as_far_outside() -> None:
    values = _normal()
    values[400] = -1.0

    (note,) = unusual_returns("A", values, DATES)

    assert note.startswith("A loses 100% on 2025-02-04, a total loss")


def test_smoothing_is_named_with_its_autocorrelation() -> None:
    raw = _normal(size=60)
    smooth = raw.copy()
    for row in range(1, smooth.size):
        smooth[row] = 0.6 * smooth[row - 1] + 0.4 * raw[row]

    (note,) = unusual_returns("A", smooth)

    assert "first-order autocorrelation of 0." in note and "understate volatility" in note
    assert unusual_returns("A", smooth[:20]) == []  # too few returns to tell


@pytest.mark.parametrize("values", [[], [np.nan, np.nan], [0.0, 0.0, 0.0]])
def test_empty_blank_or_constant_series_have_no_note(values: list[float]) -> None:
    assert unusual_returns("A", values) == []


def test_without_dates_the_row_is_named() -> None:
    values = _normal()
    values[10] = -1.5

    assert "at row 10" in unusual_returns("A", values)[0]


def test_return_notes_carries_them_for_each_column() -> None:
    values = _normal()
    values[250] = 1.2
    table = Table(DATES, ["A", "B"], np.column_stack([values, _normal(seed=9)]))

    notes = return_notes(table)

    assert any(note.startswith("A has 1 return(s) more than") for note in notes)
    assert not any(note.startswith("B ") for note in notes)
