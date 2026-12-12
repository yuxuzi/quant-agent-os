"""Census round 1.1d fixes in Quant Toolbox 1.0.7: one small synthetic case per finding.

The census's own funds are measured in ``tests/mock_funds/``; these tests use small data, so they
run offline in the numpy-only environment.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pytest

from quant_toolbox.data import (
    Table,
    TableError,
    carried_forward,
    load_csv,
    percent_like,
    return_notes,
    unusual_returns,
)
from quant_toolbox.data._frequency import infer_frequency

DATES = [dt.date(2024, 1, 1) + dt.timedelta(days=day) for day in range(200)]


def _rng_normal(seed: int = 5, size: int = 200, scale: float = 0.01) -> np.ndarray:
    return np.random.default_rng(seed).normal(0.0, scale, size)


# R-1: levels are not percentages.


def test_a_rising_level_series_is_named_as_levels_not_percentages() -> None:
    rng = np.random.default_rng(11)
    nav = 100.0 + np.cumsum(rng.normal(0.05, 0.4, 200))  # a NAV: all positive, autocorrelated

    (note,) = percent_like("nav.fund", nav)

    assert note.startswith("The values of nav.fund look like levels (a NAV or a price, near ")
    assert "not returns; convert them with pct_change" in note
    assert "percentages" not in note


def test_percent_units_are_still_named_as_percentages() -> None:
    rng = np.random.default_rng(12)
    percent = rng.uniform(0.5, 2.5, 200)  # percent points, not autocorrelated

    (note,) = percent_like("fund", percent)

    assert note.startswith("Returns of fund look like percentages (typical size ")


def test_a_signed_percent_series_is_percentages_not_levels() -> None:
    (note,) = percent_like("fund", np.random.default_rng(13).normal(0.0, 1.5, 200))

    assert "look like percentages" in note


# R-6, P-14: a return the size of a split is named as one, a rise as well as a drop.


def test_a_one_for_ten_reverse_split_is_named_as_a_split_not_a_percent() -> None:
    values = _rng_normal()
    values[120] = 9.0  # +900% in one bar, 1 + r = 10: a 1-for-10 reverse split

    (note,) = unusual_returns("CHE002", values, DATES)

    assert "more than 40 robust standard deviations" in note
    assert f"900.00% on {DATES[120]} is the size of an unadjusted 10-for-1 split" in note
    assert "(or 1-for-10 reverse split): check the corporate actions." in note
    assert "percent among fractions" not in note


def test_a_two_for_one_split_left_unadjusted_is_named_as_a_split() -> None:
    values = _rng_normal()
    values[60] = -0.5  # 1 + r = 0.5: a 2-for-1 split left unadjusted

    (note,) = unusual_returns("A", values, DATES)

    assert f"-50.00% on {DATES[60]} is the size of an unadjusted 2-for-1 split" in note


def test_a_growth_three_percent_off_a_split_ratio_is_not_a_split() -> None:
    values = _rng_normal()
    values[60] = 9.6  # 1 + r = 10.6: 6% above 10, outside the 3% tolerance

    (note,) = unusual_returns("A", values, DATES)

    assert "split" not in note
    assert "percent among fractions" in note


# R-7: a closure's zeros are not carried-forward prices; a stale run still is.


def test_a_short_closure_of_zeros_on_every_asset_is_not_carried_forward() -> None:
    assets = {
        "A": [0.01, 0.0, 0.0, 0.0, 0.02, 0.01],
        "B": [0.02, 0.0, 0.0, 0.0, 0.01, -0.01],
        "C": [0.01, 0.0, 0.0, 0.0, -0.02, 0.005],
    }

    found = carried_forward(assets)

    assert found.assets == []


def test_a_run_of_zeros_as_long_as_a_stale_run_stays_flagged_through_a_closure() -> None:
    stale = [0.01, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.02]  # six zeros in a row on A alone
    assets = {"A": stale, "B": [0.02, 0.0, 0.01, 0.0, 0.01, 0.01, 0.0, -0.01]}

    found = carried_forward(assets)

    assert [(item.asset, item.longest_run) for item in found.assets] == [("A", 6)]


# P-15: one asset under a chain of ids is named once.


def test_a_chain_of_ids_is_named_once_as_one_asset() -> None:
    rng = np.random.default_rng(21)
    dates = [dt.date(2024, 1, 1) + dt.timedelta(days=day) for day in range(60)]
    values = np.full((60, 3), np.nan)
    values[:30, 0] = rng.normal(0, 0.01, 30)  # ZEL039 ends after row 29
    values[30:40, 1] = rng.normal(0, 0.01, 10)  # ZEL039N, rows 30 to 39
    values[40:, 2] = rng.normal(0, 0.01, 20)  # ZEL039NN, to the end
    table = Table(dates, ["ZEL039", "ZEL039N", "ZEL039NN"], values)

    notes = return_notes(table, calendar=None)

    assert "ZEL039 -> ZEL039N -> ZEL039NN: one asset whose identifier changed." in notes
    assert not any(" starts " in note or " ends " in note for note in notes)


# P-5: accounting parentheses for a negative, without a percent sign.


def test_accounting_parentheses_without_a_percent_say_write_it_as_a_negative(
    tmp_path: Path,
) -> None:
    path = tmp_path / "nav.csv"
    path.write_text("date,fund\n2024-01-31,0.1\n2024-02-29,(0.6432)\n", encoding="utf-8")

    with pytest.raises(TableError) as found:
        load_csv(path)

    assert str(found.value).endswith(
        "'(0.6432)' is not a number; accounting parentheses for a negative: write it as -0.6432."
    )


# P-8: a column of Excel serial day numbers is named as such.


def test_excel_serial_dates_are_refused_with_the_iso_fix(tmp_path: Path) -> None:
    path = tmp_path / "nav.csv"
    path.write_text("date,fund\n42704,0.1\n42735,0.2\n", encoding="utf-8")

    with pytest.raises(TableError) as found:
        load_csv(path)

    assert "the dates look like Excel serial numbers (42704 is 2016-11-30)" in str(found.value)
    assert "write them as ISO dates (YYYY-MM-DD)" in str(found.value)
    assert "one row per asset" not in str(found.value)


# P-12: a title above the header, and a footnote below the data, are named.


def test_a_title_above_the_header_is_named_with_the_header_line(tmp_path: Path) -> None:
    path = tmp_path / "nav.csv"
    path.write_text(
        "Grinton Infrastructure Debt\nPerformance report, USD\ndate,fund\n2024-01-31,0.1\n"
        "2024-02-29,0.2\n",
        encoding="utf-8",
    )

    with pytest.raises(TableError) as found:
        load_csv(path)

    assert str(found.value).endswith(
        "line 1, 'Grinton Infrastructure Debt', looks like a title above the header on line 3; "
        "remove the lines above the header."
    )


def test_a_footnote_below_the_data_is_named(tmp_path: Path) -> None:
    path = tmp_path / "nav.csv"
    path.write_text(
        "date,fund\n2024-01-31,0.1\n2024-02-29,0.2\nSource: fund administrator\n", encoding="utf-8"
    )

    with pytest.raises(TableError) as found:
        load_csv(path)

    assert str(found.value).endswith(
        "the last line, 'Source: fund administrator', looks like a footnote; remove it."
    )


# P-13: a repeated date names both lines and says which row to keep.


def test_a_repeated_date_names_both_lines_and_says_which_to_keep(tmp_path: Path) -> None:
    path = tmp_path / "nav.csv"
    path.write_text(
        "date,fund\n2024-01-31,0.1\n2024-02-29,0.2\n2024-02-29,0.3\n2024-03-31,0.4\n",
        encoding="utf-8",
    )

    with pytest.raises(TableError) as found:
        load_csv(path)

    assert str(found.value).endswith(
        "2024-02-29 appears twice (lines 3 and 4): a restatement? keep the row that is right and "
        "remove the other."
    )


# P-16: the frequency advice names no config key.


def test_a_series_too_short_to_infer_asks_for_the_frequency_not_a_config_key() -> None:
    with pytest.raises(TableError) as found:
        infer_frequency([dt.date(2024, 1, 31)])

    assert "State the frequency (periods per year)." in str(found.value)
    assert "config.toml" not in str(found.value)
