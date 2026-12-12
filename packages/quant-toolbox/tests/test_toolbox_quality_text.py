"""Summary rows and percent text: `load_csv(percent_text=True)`, and the structural fixes
`drop_summary_rows` and `percent_text`, which read the frame as text before any cell is a number.
`qf.run` applies the leading text fixes before its check, since the check would refuse the frame.

The tests that need pandas skip without it.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from quant_toolbox.data import TableError, load_csv, percent_value
from quant_toolbox.quality import QualityError
from quant_toolbox.quality import frame as qf


def pandas() -> object:
    """pandas, or a skip when the test environment has none."""
    return pytest.importorskip("pandas")


def text_nav(labels: list[str], cells: list[list[str]]) -> object:
    pd = pandas()
    data = pd.DataFrame(cells, index=labels, columns=["fund", "bench"], dtype=object)
    data.attrs["name"] = "nav"
    return data


DATES = ["2024-01-02", "2024-01-03", "2024-01-04"]
BODY = [["0.53%", "1.0"], ["(0.53%)", "2.0"], ["1.2%", "3.0"]]
NUMBERS = [["0.0053", "1.0"], ["-0.0053", "2.0"], ["0.012", "3.0"]]


# --- load_csv(percent_text=True) --------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "value"),
    [("0.53%", 0.0053), ("(0.53%)", -0.0053), ("-0.53%", -0.0053), ("1.2454%", 0.012454)],
)
def test_percent_value_reads_percent_text_as_a_fraction(text: str, value: float) -> None:
    assert percent_value(text) == pytest.approx(value)


@pytest.mark.parametrize("text", ["0.53", "(0.53)", "53 percent", "0.5%%", "(0.53%", "abc"])
def test_percent_value_is_none_for_anything_else(text: str) -> None:
    assert percent_value(text) is None


def test_load_csv_reads_percent_text_with_the_option(tmp_path: Path) -> None:
    path = tmp_path / "nav.csv"
    path.write_text("date,A,B\n2024-01-02,0.53%,(0.53%)\n2024-01-03,1.2%,-0.4\n", encoding="utf-8")
    table = load_csv(path, percent_text=True)
    np.testing.assert_allclose(table.values, [[0.0053, -0.0053], [0.012, -0.4]])


def test_load_csv_refuses_percent_text_and_says_to_pass_the_option(tmp_path: Path) -> None:
    path = tmp_path / "nav.csv"
    path.write_text("date,A\n2024-01-02,(0.53%)\n", encoding="utf-8")
    hint = r"it is percent text: .* load_csv\(path, percent_text=True\)"
    with pytest.raises(TableError, match=hint):
        load_csv(path)


def test_load_csv_still_refuses_text_that_is_no_percent(tmp_path: Path) -> None:
    path = tmp_path / "nav.csv"
    path.write_text("date,A\n2024-01-02,n/a\n", encoding="utf-8")
    with pytest.raises(TableError, match="'n/a' is not a number") as refused:
        load_csv(path, percent_text=True)
    assert "percent_text" not in str(refused.value)


# --- drop_summary_rows ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "label", ["Total", "TOTAL", " Sum ", "Average", "mean", "Subtotal", "Grand Total"]
)
def test_drop_summary_rows_drops_each_summary_label_whatever_its_case(label: str) -> None:
    frame = text_nav([*DATES, label], [*NUMBERS, ["5.0", "6.0"]])
    fixed = qf.fix(frame, "drop_summary_rows")
    assert label not in list(fixed.frame.index)
    assert fixed.dropped == 1


def test_a_label_that_is_not_a_summary_word_stays_and_is_still_refused() -> None:
    frame = text_nav([*DATES, "YTD"], [*NUMBERS, ["5.0", "6.0"]])
    fixed = qf.fix(frame, "drop_summary_rows")
    assert "YTD" in list(fixed.frame.index)
    with pytest.raises(QualityError, match="'YTD' is not one"):
        qf.check(fixed.frame)


def test_drop_summary_rows_first_lets_the_frame_be_checked_afterwards() -> None:
    frame = text_nav(
        [*DATES, "Total"], [["0.5", "1.0"], ["0.6", "2.0"], ["0.7", "3.0"], ["1.8", "6.0"]]
    )
    with pytest.raises(QualityError, match="'Total' is not one"):
        qf.check(frame)
    fixed = qf.fix(frame, "drop_summary_rows", "percent_to_decimal", allow=("semantic",))
    assert "Total" not in list(fixed.frame.index)


def test_the_summary_row_is_refused_by_check_until_it_is_dropped() -> None:
    frame = text_nav(
        [*DATES, "Total"], [["0.5", "1.0"], ["0.6", "2.0"], ["0.7", "3.0"], ["1.8", "6.0"]]
    )
    with pytest.raises(QualityError, match=r"'Total' is not one.*frame\.drop\(index=\['Total'\]\)"):
        qf.check(frame)


# --- percent_text ---------------------------------------------------------------------------


def test_percent_text_reads_each_cell_and_logs_each_change() -> None:
    frame = text_nav(DATES, BODY)
    fixed = qf.fix(frame, "percent_text")
    np.testing.assert_allclose(
        fixed.frame.to_numpy(float), [[0.0053, 1.0], [-0.0053, 2.0], [0.012, 3.0]]
    )
    assert list(fixed.changes["fix"]) == ["percent_text"] * 3
    assert list(fixed.changes["before"]) == ["0.53%", "(0.53%)", "1.2%"]
    assert frame.iloc[0, 0] == "0.53%"  # the input is unchanged


def test_percent_text_leaves_other_text_refused_as_before() -> None:
    frame = text_nav(DATES, [["0.53%", "n/a"], ["0.1%", "2.0"], ["0.2%", "3.0"]])
    with pytest.raises(QualityError, match="is not numeric"):
        qf.fix(frame, "percent_text")


def test_a_text_fix_after_a_numeric_fix_is_refused_naming_the_order() -> None:
    frame = text_nav(DATES, [["0.5", "1.0"], ["0.6", "2.0"], ["0.7", "3.0"]])
    with pytest.raises(QualityError, match="must come before the fixes that read numbers"):
        qf.fix(frame, "flip_sign", "percent_text", allow=("semantic",))


def test_both_text_fixes_run_in_the_order_given() -> None:
    frame = text_nav([*DATES, "Total"], [*BODY, ["2.0%", "6.0"]])
    fixed = qf.fix(frame, "drop_summary_rows", "percent_text")
    assert list(fixed.frame.index) == DATES
    assert fixed.applied == ("drop_summary_rows", "percent_text")
    assert fixed.dropped == 1


# --- Rules and run ----------------------------------------------------------------------------


def test_rules_round_trip_with_the_text_fixes(tmp_path: Path) -> None:
    rules = qf.Rules().fix("drop_summary_rows").fix("percent_text").check("outliers")
    path = tmp_path / "rules.toml"
    rules.to_toml(path)
    assert qf.Rules.from_toml(path) == rules


def test_run_applies_the_leading_text_fixes_before_its_check(tmp_path: Path) -> None:
    rules = qf.Rules().fix("drop_summary_rows").fix("percent_text").check("outliers")
    path = tmp_path / "rules.toml"
    rules.to_toml(path)
    applied = qf.run(
        text_nav([*DATES, "Total"], [*BODY, ["2.0%", "6.0"]]), qf.Rules.from_toml(path)
    )
    assert "outliers" in applied.report.report.checked
    assert list(applied.fixed.frame.index) == DATES  # type: ignore[union-attr]
    assert applied.fixed.applied == ("drop_summary_rows", "percent_text")  # type: ignore[union-attr]
    assert set(applied.fixed.changes["fix"]) == {"drop_summary_rows", "percent_text"}  # type: ignore[union-attr]
