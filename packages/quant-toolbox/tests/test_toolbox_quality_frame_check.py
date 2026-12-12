"""`quality.frame.check`: the numpy checks' findings, the mask and style, and the refusals.

Parity holds on every planted scenario: each scenario's `run_checks` is routed through `check` on
the same data, and the findings must match. The tests that need pandas skip without it; the import
test runs with pandas blocked.
"""

from __future__ import annotations

import datetime as dt
import subprocess
import sys

import numpy as np
import pytest

from quant_toolbox.quality import QualityConfig, QualityError, scenarios
from quant_toolbox.quality import frame as qf
from quant_toolbox.quality.scenarios import SCENARIOS


def pandas() -> object:
    """pandas, or a skip when the test environment has none."""
    return pytest.importorskip("pandas")


def prices(rows: int = 12) -> object:
    """Business-day prices of three assets, one planted jump on ASSET02, one missing value."""
    pd = pandas()
    index = pd.bdate_range("2024-01-01", periods=rows)
    data = pd.DataFrame(
        100.0 + np.arange(rows * 3, dtype=float).reshape(rows, 3) * 0.1,
        index=index,
        columns=["ASSET01", "ASSET02", "ASSET03"],
    )
    data.iloc[5, 1] = data.iloc[5, 1] * 2.0
    data.iloc[3, 2] = np.nan
    data.attrs["name"] = "fund"
    return data


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_check_reports_the_same_findings_as_run_checks_on_every_scenario(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    pd = pandas()
    original = scenarios.run_checks

    def through_check(subject, *, checks=None, config=None, severity=None):  # type: ignore[no-untyped-def]
        frame = pd.DataFrame(
            np.asarray(subject.values), index=list(subject.dates), columns=list(subject.columns)
        )
        frame.attrs["name"] = subject.name
        expected = original(subject, checks=checks, config=config, severity=severity)
        found = qf.check(
            frame,
            *(() if checks is None else tuple(checks)),
            kind=subject.kind,
            config=config,
            severity=severity,
            calendar=subject.calendar,
            as_of=subject.as_of,
            reference=subject.reference,
            prices=subject.prices,
            lifetimes=subject.lifetimes,
            late_periods=subject.late_periods,
            calendars=subject.calendars,
            target_sum=subject.target_sum,
            periods_per_year=subject.periods_per_year,
        ).report
        assert found.findings == expected.findings
        assert found.checked == expected.checked
        assert found.skipped == expected.skipped
        return expected

    monkeypatch.setattr(scenarios, "run_checks", through_check)

    report = SCENARIOS[name].run(QualityConfig())

    assert {(finding.check, finding.column) for finding in report.findings} == SCENARIOS[
        name
    ].expected


def test_a_lambda_flags_its_cells_under_the_id_custom() -> None:
    data = prices()

    result = qf.check(data, lambda df: df.pct_change().abs() > 0.3)

    rows = result.findings.to_dict("records")
    assert len(rows) == 1
    assert rows[0]["check"] == "custom"
    assert rows[0]["column"] == "ASSET02"
    assert rows[0]["severity"] == "warning"
    # The doubled price is a jump on 8 January and a reversal on 9 January: both are flagged.
    assert rows[0]["dates"] == [dt.date(2024, 1, 8), dt.date(2024, 1, 9)]
    assert rows[0]["count"] == 2
    assert rows[0]["message"] == "2 values flagged by custom"
    assert result.report.checked == ("custom",)


def test_a_named_function_is_reported_by_its_name() -> None:
    def big_move(df: object) -> object:
        return df.pct_change().abs() > 0.3  # type: ignore[attr-defined]

    result = qf.check(prices(), big_move)

    assert list(result.findings["check"]) == ["big_move"]
    assert result.report.checked == ("big_move",)


def test_a_pandera_schema_reports_each_failure_with_its_date() -> None:
    pa = pytest.importorskip("pandera.pandas")
    schema = pa.DataFrameSchema({"ASSET01": pa.Column(float, pa.Check.in_range(-1.0, 1000.0))})
    data = prices()
    data.iloc[4, 0] = -5.0

    result = qf.check(data, schema)

    assert list(result.findings["check"]) == ["pandera"]
    row = result.findings.iloc[0]
    assert row["column"] == "ASSET01"
    assert row["dates"] == [dt.date(2024, 1, 5)]
    assert bool(result.mask.loc[data.index[4], "ASSET01"])


def test_an_unknown_keyword_is_refused_and_the_accepted_ones_named() -> None:
    with pytest.raises(QualityError, match="bogus") as caught:
        qf.check(prices(), "missing_values", bogus=3)

    assert "outlier_mads" in str(caught.value)
    assert "periods_per_year" in str(caught.value)


def test_an_unknown_check_id_is_refused() -> None:
    with pytest.raises(QualityError, match="No check 'no_such'"):
        qf.check(prices(), "no_such")


def test_a_callable_must_return_a_frame_of_the_same_shape() -> None:
    with pytest.raises(QualityError, match="shape of the frame"):
        qf.check(prices(), lambda df: df.iloc[:2] > 0)


def test_a_threshold_option_reaches_the_config() -> None:
    data = prices()

    by_option = qf.check(data, "outliers", outlier_mads=0.5).report.findings
    by_config = qf.check(data, "outliers", config=QualityConfig(outlier_mads=0.5)).report.findings

    assert by_option == by_config
    assert by_option  # the planted jump is an outlier at half a median absolute deviation


def test_late_periods_is_a_subject_option_when_a_mapping_and_a_config_field_when_a_number() -> None:
    data = prices()

    # Without an as_of the late check is skipped, so the number reached the config without error.
    assert qf.check(data, "late", late_periods=3).report.skipped == ("late",)
    with pytest.raises(QualityError, match="name columns it does not have"):
        qf.check(data, "late", late_periods={"NOPE": 1})


def test_the_mask_marks_the_flagged_cells_and_only_them() -> None:
    data = prices()

    result = qf.check(data, "missing_values")

    mask = result.mask
    assert mask.shape == data.shape
    assert list(mask.index) == list(data.index)
    assert list(mask.columns) == list(data.columns)
    assert int(mask.to_numpy().sum()) == 1
    assert bool(mask.loc[data.index[3], "ASSET03"])


def test_a_repeated_date_marks_every_row_with_it() -> None:
    pd = pandas()
    days = [dt.date(2024, 1, 1), dt.date(2024, 1, 2), dt.date(2024, 1, 2), dt.date(2024, 1, 3)]
    data = pd.DataFrame({"A": [0.01, 0.02, 0.03, 0.04], "B": [0.0, 0.0, 0.0, 0.0]}, index=days)

    result = qf.check(data, "duplicate_dates")

    assert result.mask.to_numpy().tolist() == [
        [False, False],
        [True, True],
        [True, True],
        [False, False],
    ]


def test_style_returns_a_styler_and_refuses_a_different_frame() -> None:
    styler_module = pytest.importorskip("pandas.io.formats.style")
    data = prices()
    result = qf.check(data, "missing_values")

    styled = result.style(data)

    assert isinstance(styled, styler_module.Styler)
    with pytest.raises(QualityError, match="checked frame"):
        result.style(data.iloc[:4])


def test_the_html_names_the_check_and_gives_a_headline() -> None:
    page = qf.check(prices(), "missing_values")._repr_html_()

    assert "missing_values" in page
    assert "fund: 1 finding(s) from" in page


def test_the_report_shows_the_data_first_and_last_rows_with_an_overview() -> None:
    data = prices(30)
    report = qf.check(data, "missing_values", "price_jumps", kind="prices")
    text = str(report)

    assert report.overview.startswith("30 rows x 3 columns, 2024-01-01 to 2024-02-09")
    assert "1.1% of cells blank" in report.overview
    assert list(report.data.index) == list(data.index[:5]) + list(data.index[-5:])
    assert "2024-01-01" in text and "2024-02-09" in text and "2024-01-15" not in text
    assert "\n...\n" in text
    assert text.index("ASSET01") < text.index("missing_values")


def test_a_short_frame_is_shown_whole_and_the_input_is_not_shared() -> None:
    data = prices(8)
    report = qf.check(data, "missing_values")

    assert len(report.data) == len(data)
    assert "\n...\n" not in str(report)
    report.data.iloc[0, 0] = -1.0
    assert data.iloc[0, 0] == 100.0


def test_long_date_lists_are_shortened_for_display_but_kept_in_findings() -> None:
    pd = pandas()
    data = prices(40)
    data.iloc[10:, 2] = np.nan  # ASSET03 ends early: 30 trailing blanks
    report = qf.check(data, "early_end", kind="prices")
    row = report.findings.iloc[0]

    assert len(row["dates"]) == 30
    assert f"{row['dates'][0]} ... {row['dates'][-1]}" in str(report)
    assert isinstance(report.findings, pd.DataFrame)


def test_the_html_shows_the_data_with_flagged_cells_coloured() -> None:
    pytest.importorskip("jinja2")
    page = qf.check(prices(30), "price_jumps", kind="prices")._repr_html_()

    assert "First and last 5 of 30 rows" in page
    assert "#f8d7da" in page
    assert page.index("ASSET02") < page.index("price_jumps")


def test_the_input_frame_is_unchanged() -> None:
    pd = pandas()
    data = prices()
    before = data.copy()

    qf.check(data, "missing_values", lambda df: df > 110)

    pd.testing.assert_frame_equal(data, before)


def test_a_non_frame_is_refused() -> None:
    pandas()
    with pytest.raises(TypeError, match="pandas DataFrame, not list"):
        qf.check([1.0, 2.0])


def test_frame_check_imports_with_pandas_blocked_and_refuses_when_called() -> None:
    code = r"""
import importlib.abc, sys

BLOCKED = {"pandas", "pandera"}

class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ImportError(f"blocked: {name}")
        return None

sys.meta_path.insert(0, Block())
from quant_toolbox.quality import frame as qf
assert {"FrameReport", "check"} <= set(qf.__all__)
try:
    qf.check(object())
except ImportError as problem:
    print(type(problem).__name__)
"""
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=False
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "MissingExtraError"


def test_percent_text_is_named_with_how_to_convert_it() -> None:
    """Census round 1.1c, T-8: "0.53%" text was refused with advice that left no column."""
    pd = pandas()
    frame = pd.DataFrame(
        {"fund": ["1.4183%", "-0.9087%"], "benchmark": ["1.2755%", "-1.0966%"]},
        index=pd.Index(["2024-01-31", "2024-02-29"], name="date"),
    )
    with pytest.raises(QualityError, match=r"percent text such as '1\.4183%'") as refused:
        qf.check(frame)
    assert ".str.rstrip('%').astype(float) / 100" in str(refused.value)
    assert "select_dtypes" not in str(refused.value)


def test_no_numeric_column_is_said_plainly() -> None:
    pd = pandas()
    frame = pd.DataFrame({"a": ["x", "y"]}, index=pd.Index(["2024-01-31", "2024-02-29"]))
    with pytest.raises(QualityError, match="no column is numeric"):
        qf.check(frame)


def test_a_summary_row_is_named_with_how_to_drop_it() -> None:
    """Census round 1.1c, T-9: an Excel "Total" row ends the file."""
    pd = pandas()
    frame = pd.DataFrame(
        {"fund": [0.01, -0.02, -0.01], "benchmark": [0.0, 0.01, 0.01]},
        index=pd.Index(["2024-01-31", "2024-02-29", "Total"], name="date"),
    )
    with pytest.raises(QualityError, match=r"frame.drop\(index=\['Total'\]\)"):
        qf.check(frame)


def test_an_outlier_the_size_of_a_split_says_so() -> None:
    """Census round 1.1c, T-3: an unadjusted 2-for-1 split reads as a -50% return."""
    pd = pandas()
    rng = np.random.default_rng(7)
    index = pd.bdate_range("2024-01-01", periods=120)
    frame = pd.DataFrame(rng.normal(0.0, 0.01, (120, 2)), index=index, columns=["A", "B"])
    frame.iloc[60, 1] = -0.5112
    (finding,) = [item for item in qf.check(frame, "outliers").report.findings]
    assert finding.column == "B" and "the size of a split" in finding.message
    assert "(-51.1%)" in finding.message
