"""Carried-forward facts: exact zero runs, the share of zeros, and weekdays every asset is zero."""

from __future__ import annotations

import datetime as dt
import math

from quant_toolbox.data import carried_forward


def test_a_run_of_three_exact_zeros_flags_the_asset() -> None:
    # Day 4 is not a closure: B is not zero there, so A's zero on it is a run, not a closure.
    found = carried_forward(
        {"A": [0.01, 0.0, 0.0, 0.0, 0.02], "B": [0.01, -0.02, 0.03, 0.001, 0.01]}
    )

    assert [
        (item.asset, item.zero_returns, item.window, item.longest_run) for item in found.assets
    ] == [("A", 3, 5, 3)]
    assert found.closed_days == []


def test_two_zeros_that_are_over_five_percent_of_the_window_flag_the_asset() -> None:
    values = [0.01] * 30 + [0.0, 0.01, 0.0]  # two zeros in 33 is over 5%, and never in a row

    found = carried_forward({"A": values})

    assert [(item.zero_returns, item.window, item.longest_run) for item in found.assets] == [
        (2, 33, 1)
    ]


def test_a_single_zero_flags_nothing() -> None:
    assert carried_forward({"A": [0.01, 0.0, 0.02, 0.03]}).assets == []


def test_an_empty_window_flags_nothing() -> None:
    assert carried_forward({"A": []}).assets == []


def test_a_weekday_with_zero_for_every_asset_is_a_closed_day() -> None:
    dates = [dt.date(2024, 12, 2), dt.date(2024, 12, 3), dt.date(2024, 12, 4)]  # Mon, Tue, Wed

    found = carried_forward({"A": [0.01, 0.0, 0.02], "B": [0.0, 0.0, 0.03]}, dates)

    assert found.closed_days == [dt.date(2024, 12, 3)]


def test_a_weekend_zero_is_not_a_closed_day_and_mismatched_dates_are_not_checked() -> None:
    weekend = [dt.date(2024, 12, 7)]  # a Saturday
    assert carried_forward({"A": [0.0]}, weekend).closed_days == []
    assert carried_forward({"A": [0.0, 0.0]}, weekend).closed_days == []


def test_scattered_zeros_in_unrounded_returns_flag_the_asset() -> None:
    """Census round 1.1c: 2% of returns written as 0 for a missing value, never in a row."""
    values = [0.01 * ((i * 7919) % 200 - 100) / 100 + 0.000123 for i in range(300)]
    for at in range(10, 300, 50):
        values[at] = 0.0  # 6 of 300

    assert [
        (item.zero_returns, item.longest_run) for item in carried_forward({"A": values}).assets
    ] == [(6, 1)]


def test_zeros_that_rounding_to_four_decimals_gives_flag_nothing() -> None:
    """Returns rounded to 0.01% land on zero by rounding alone: 5 of 252 here (2%)."""
    values = [
        round(0.0004 + 0.01 * math.sin(2 * 1.7 + day * 0.9) * math.cos(day * 0.13 + 2), 4)
        for day in range(252)
    ]
    assert sum(value == 0.0 for value in values) == 5

    assert carried_forward({"A": values}).assets == []
