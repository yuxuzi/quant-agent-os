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


def test_a_constant_series_is_not_called_smooth() -> None:
    # A steady carry (a tail hedge with no payoff) has no autocorrelation; numpy's std of it rounds
    # to about 1e-19, which once read as 1.00 (census scenario short_history, quarrington).
    steady = np.full(40, -0.25 / 252)

    assert not [note for note in unusual_returns("A", steady, DATES[:40]) if "autocorr" in note]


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


# The five census seeds (deverell, 2026-12-25 round) whose unadjusted 2-for-1 bar was 39 to 40
# robust standard deviations out, so the 40-deviation outlier check missed it, with the bar's
# return and the asset's robust standard deviation as measured there.
CENSUS_SPLIT_BARS = [(-0.4942, 0.01246), (-0.4989, 0.01264), (-0.4959, 0.01274),
                     (-0.4853, 0.01215), (-0.4883, 0.01254)]  # fmt: skip


@pytest.mark.parametrize(("move", "spread"), CENSUS_SPLIT_BARS)
def test_a_split_bar_under_the_outlier_bar_is_still_named(move: float, spread: float) -> None:
    values = np.random.default_rng(11).normal(0.0, 1.0, 1500)
    values *= spread / (1.4826 * np.median(np.abs(values - np.median(values))))
    values[750] = move
    assert abs(move - np.median(values)) / (
        1.4826 * np.median(np.abs(values - np.median(values)))
    ) < (OUTLIER_MADS + 3)

    (note,) = unusual_returns("A", values, DATES * 3)

    assert "an unadjusted 2-for-1 split" in note and f"{move:.2%}" in note


def test_a_large_real_move_that_is_not_a_split_size_is_not_named() -> None:
    values = _normal(scale=0.0125)
    values[250] = -0.38  # a 30-deviation fall, growth 0.62: nowhere near 1/2 within the noise

    assert unusual_returns("A", values, DATES) == []


def test_a_reverse_split_at_the_lower_bar_is_named() -> None:
    values = _normal(scale=0.0125)
    values[250] = 10.0 * 1.02 - 1.0  # a 1-for-10 reverse split on a bar that rose 2%

    (note,) = unusual_returns("A", values, DATES)

    assert "1-for-10 reverse split" in note
