"""The shape checks: `early_end`, `late_start`, and `duplicate_column`, on numpy and on pandas.

Each check names its column and dates. `qf.check` on the same frame must name the same finding as
`run_checks` on the numpy subject (parity). The pandas tests skip without pandas.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pytest

from quant_toolbox.notify import Severity
from quant_toolbox.quality import Subject, run_checks
from quant_toolbox.quality import frame as qf
from quant_toolbox.quality._model import QualityConfig


def pandas() -> object:
    """pandas, or a skip when the test environment has none."""
    return pytest.importorskip("pandas")


def business_days(rows: int) -> list[dt.date]:
    """Consecutive weekdays from 2024-01-01."""
    days: list[dt.date] = []
    day = dt.date(2024, 1, 1)
    while len(days) < rows:
        if day.weekday() < 5:
            days.append(day)
        day += dt.timedelta(days=1)
    return days


def subject(values: np.ndarray, columns: list[str], kind: str = "returns") -> Subject:
    """A numpy subject over business days, one row per date."""
    dates = business_days(values.shape[0])
    return Subject("fund", dates, columns, values, kind=kind)  # type: ignore[arg-type]


def frame_of(values: np.ndarray, columns: list[str]) -> object:
    """The same data as a DataFrame with dates as its index, named ``fund``."""
    pd = pandas()
    frame = pd.DataFrame(
        values, index=pd.DatetimeIndex(business_days(values.shape[0])), columns=columns
    )
    frame.attrs["name"] = "fund"
    return frame


def only(findings: list, check: str) -> list:  # type: ignore[type-arg]
    """The findings of one check."""
    return [finding for finding in findings if finding.check == check]


def assert_parity(
    values: np.ndarray, columns: list[str], check: str, kind: str = "returns"
) -> None:
    """`qf.check` on the frame names the same findings as `run_checks` on the subject."""
    numpy_side = run_checks(subject(values, columns, kind), checks=[check])
    pandas_side = qf.check(frame_of(values, columns), check, kind=kind).report
    assert [(f.check, f.column, f.dates, f.message) for f in pandas_side.findings] == [
        (f.check, f.column, f.dates, f.message) for f in numpy_side.findings
    ]


def returns_with_noise(rows: int, columns: int, seed: int = 0) -> np.ndarray:
    """Small random returns, no problems."""
    return np.random.default_rng(seed).normal(0.0, 0.01, size=(rows, columns))


# --- early_end --------------------------------------------------------------------------------


def test_early_end_names_the_trailing_blank_dates() -> None:
    values = returns_with_noise(60, 2)
    values[40:, 0] = np.nan  # ABC000 ends 20 periods before the last date
    found = only(
        run_checks(subject(values, ["ABC000", "XYZ000"]), checks=["early_end"]).findings,
        "early_end",
    )
    assert [f.column for f in found] == ["ABC000"]
    assert found[0].count == 20
    assert found[0].dates[0] == business_days(60)[40]  # the first blank after the last value
    assert "ABC000 ends" in found[0].message
    assert "20 periods before the last date" in found[0].message
    assert "an exit, a default, or a delisting?" in found[0].message


def test_early_end_after_a_total_loss_says_delisting() -> None:
    values = returns_with_noise(30, 2)
    values[20, 0] = -1.0  # the last value is a -100% return
    values[21:, 0] = np.nan
    found = only(
        run_checks(subject(values, ["DEL000", "XYZ000"]), checks=["early_end"]).findings,
        "early_end",
    )
    assert len(found) == 1
    assert "after a -100% return (a delisting)" in found[0].message
    assert "the blanks after it are not missing data" in found[0].message


def test_early_end_with_one_blank_asks_whether_it_was_reported_late() -> None:
    values = returns_with_noise(30, 2)
    values[-1, 0] = np.nan  # a stale last row
    found = only(
        run_checks(subject(values, ["LAT000", "XYZ000"]), checks=["early_end"]).findings,
        "early_end",
    )
    assert len(found) == 1
    assert found[0].count == 1
    assert "its last period is blank: reported late?" in found[0].message


def test_early_end_is_silent_when_every_column_ends_together_or_is_all_blank() -> None:
    values = returns_with_noise(30, 3)
    values[:, 2] = np.nan  # all blank: missing_values or constant_column own it
    assert (
        only(
            run_checks(subject(values, ["A", "B", "C"]), checks=["early_end"]).findings, "early_end"
        )
        == []
    )


def test_early_end_is_silent_for_a_column_with_a_declared_end() -> None:
    values = returns_with_noise(30, 2)
    values[20:, 0] = np.nan
    lifetimes = {"A": (None, business_days(30)[19])}
    numpy_subject = Subject("fund", business_days(30), ["A", "B"], values, lifetimes=lifetimes)
    assert only(run_checks(numpy_subject, checks=["early_end"]).findings, "early_end") == []


def test_early_end_parity_with_qf_check() -> None:
    values = returns_with_noise(60, 3)
    values[45:, 1] = np.nan
    assert_parity(values, ["ABC000", "DEF000", "GHI000"], "early_end")


# --- late_start -------------------------------------------------------------------------------


def test_late_start_names_the_leading_blank_dates() -> None:
    values = returns_with_noise(60, 2)
    values[:25, 1] = np.nan  # XYZ000 starts 25 periods after the first date
    found = only(
        run_checks(subject(values, ["ABC000", "XYZ000"]), checks=["late_start"]).findings,
        "late_start",
    )
    assert [f.column for f in found] == ["XYZ000"]
    assert found[0].count == 25
    assert found[0].dates[-1] == business_days(60)[24]
    assert "XYZ000 starts" in found[0].message
    assert "25 periods after the first date" in found[0].message
    assert "a late listing, or an identifier that changed?" in found[0].message


def test_late_start_is_silent_for_an_all_blank_column() -> None:
    values = returns_with_noise(30, 2)
    values[:, 1] = np.nan
    assert (
        only(run_checks(subject(values, ["A", "B"]), checks=["late_start"]).findings, "late_start")
        == []
    )


def test_late_start_parity_with_qf_check() -> None:
    values = returns_with_noise(60, 3)
    values[:12, 2] = np.nan
    assert_parity(values, ["ABC000", "DEF000", "GHI000"], "late_start")


# --- duplicate_column -------------------------------------------------------------------------


def test_duplicate_column_names_the_repeat_of_a_column() -> None:
    values = returns_with_noise(40, 3)
    values[:, 2] = values[:, 0]  # LAN000 filed twice
    found = only(
        run_checks(
            subject(values, ["LAN000", "ABC000", "LAN000.1"]), checks=["duplicate_column"]
        ).findings,
        "duplicate_column",
    )
    assert [(f.column, f.message) for f in found] == [
        ("LAN000.1", "LAN000.1 repeats LAN000 cell for cell: a column filed twice")
    ]
    assert found[0].severity is Severity.ERROR


def test_duplicate_column_with_ten_shared_cells_is_named_without_the_suffix() -> None:
    values = returns_with_noise(30, 3)
    values[:, 2] = values[:, 1]
    found = only(
        run_checks(subject(values, ["AAA", "BBB", "CCC"]), checks=["duplicate_column"]).findings,
        "duplicate_column",
    )
    assert [f.column for f in found] == ["CCC"]
    assert "CCC repeats BBB cell for cell" in found[0].message


def test_duplicate_column_needs_the_same_blanks() -> None:
    values = returns_with_noise(30, 2)
    values[:, 1] = values[:, 0]
    values[5, 1] = np.nan  # same values where both are finite, but a different blank
    assert (
        only(
            run_checks(subject(values, ["AAA", "BBB"]), checks=["duplicate_column"]).findings,
            "duplicate_column",
        )
        == []
    )


def test_duplicate_column_is_silent_for_two_all_blank_columns() -> None:
    values = returns_with_noise(30, 3)
    values[:, 1] = np.nan
    values[:, 2] = np.nan
    assert (
        only(
            run_checks(
                subject(values, ["AAA", "BBB", "CCC"]), checks=["duplicate_column"]
            ).findings,
            "duplicate_column",
        )
        == []
    )


def test_duplicate_column_with_too_few_shared_cells_and_no_suffix_is_silent() -> None:
    values = returns_with_noise(30, 2)
    values[:, 1] = np.nan
    values[:5, 1] = values[:5, 0]  # five shared cells, below the minimum, and no X.1 name
    assert (
        only(
            run_checks(subject(values, ["AAA", "BBB"]), checks=["duplicate_column"]).findings,
            "duplicate_column",
        )
        == []
    )


def test_duplicate_column_parity_with_qf_check() -> None:
    values = returns_with_noise(40, 3)
    values[:, 2] = values[:, 0]
    assert_parity(values, ["LAN000", "ABC000", "LAN000.1"], "duplicate_column")


# --- the same checks through pandas, as a notebook sees them ----------------------------------


def test_qf_check_names_the_same_shape_findings_on_a_frame() -> None:
    values = returns_with_noise(60, 4)
    values[50:, 0] = np.nan
    values[:8, 1] = np.nan
    values[:, 3] = values[:, 2]
    names = ["ABC000", "XYZ000", "QRS000", "QRS000.1"]
    report = qf.check(frame_of(values, names), "early_end", "late_start", "duplicate_column")
    found = {(f.check, f.column) for f in report.report.findings}
    assert found == {
        ("early_end", "ABC000"),
        ("late_start", "XYZ000"),
        ("duplicate_column", "QRS000.1"),
    }
    assert report.findings["check"].tolist() == [f.check for f in report.report.findings]


def test_the_shape_checks_have_no_threshold_to_configure() -> None:
    """Their thresholds are fixed by design, so a config change does not move them."""
    values = returns_with_noise(30, 2)
    values[20:, 0] = np.nan
    loose = run_checks(
        subject(values, ["A", "B"]), checks=["early_end"], config=QualityConfig(outlier_mads=1.0)
    )
    strict = run_checks(
        subject(values, ["A", "B"]), checks=["early_end"], config=QualityConfig(outlier_mads=99.0)
    )
    assert loose.findings == strict.findings


# --- a panel whose columns have their own lives ------------------------------------------------


def test_staggered_starts_and_ends_across_a_panel_are_its_shape_not_findings() -> None:
    values = returns_with_noise(60, 6)
    for column in range(1, 4):  # three of six contracts list late and expire early, in turn
        values[: 10 * column, column] = np.nan
        values[60 - 5 * column :, column] = np.nan
    names = [f"C{column}" for column in range(6)]
    found = run_checks(subject(values, names), checks=["early_end", "late_start"]).findings

    assert not found


def test_two_late_columns_in_six_are_still_named() -> None:
    values = returns_with_noise(60, 6)
    values[:20, 4] = np.nan
    values[:30, 5] = np.nan
    names = [f"C{column}" for column in range(6)]
    found = run_checks(subject(values, names), checks=["late_start"]).findings

    assert [finding.column for finding in found] == ["C4", "C5"]
