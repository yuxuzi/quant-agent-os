"""`quality.frame.compare`: known answers on planted frames, every cell classified, the alignment
options, the refusals that name what to change, the display, and the time budget for 2,000 dates by
500 ids.

The tests that need pandas skip without it, as the other frame tests do. The timing test asserts a
generous bound (three times the target) so CI noise does not flake it; it prints the measured time.
"""

from __future__ import annotations

import time

import numpy as np
import pytest

from quant_toolbox.quality import QualityError
from quant_toolbox.quality import frame as qf


def pandas() -> object:
    """pandas, or a skip when the test environment has none."""
    return pytest.importorskip("pandas")


def planted(pd: object) -> tuple[object, object]:
    """Two wide frames over five business days (5th to 9th January 2026). Every cell kind appears:
    A has one difference (3.0 against 3.5 on the 7th); B has a blank on the right (5th), a blank on
    the left (7th), and a zero on the left against a blank on the right (9th); C is only on the
    left and D only on the right.
    """
    index = pd.bdate_range("2026-01-05", periods=5)  # type: ignore[attr-defined]
    left = pd.DataFrame(  # type: ignore[attr-defined]
        {"A": [1.0, 2.0, 3.0, 4.0, 5.0], "B": [1.0, 2.0, np.nan, 4.0, 0.0], "C": [1.0] * 5},
        index=index,
    )
    right = pd.DataFrame(  # type: ignore[attr-defined]
        {"A": [1.0, 2.0, 3.5, 4.0, 5.0], "B": [np.nan, 2.0, 4.0, 4.0, np.nan], "D": [1.0] * 5},
        index=index,
    )
    return left, right


def test_every_cell_is_classified_and_counts_add_up() -> None:
    pd = pandas()
    left, right = planted(pd)
    c = qf.compare(left, right)
    assert c.kinds.to_numpy().tolist() == [
        ["equal", "missing_right"],
        ["equal", "equal"],
        ["differ", "missing_left"],
        ["equal", "equal"],
        ["equal", "missing_right"],
    ]
    # Each column's counts add up to its overlap, and the breaks are the non-equal cells.
    assert list(c.columns.index) == ["B", "A"]  # worst first
    for name in ("A", "B"):
        row = c.columns.loc[name]
        total = row["equal"] + row["differ"] + row["missing_left"] + row["missing_right"]
        assert total == row["overlap"] == 5
    assert len(c.breaks) == int(c.mask.to_numpy().sum()) == 4
    assert c.headline() == "6 of 10 cells agree; 4 breaks in 2 columns"


def test_known_answers_for_the_break_values() -> None:
    pd = pandas()
    left, right = planted(pd)
    c = qf.compare(left, right)
    differ = c.breaks[c.breaks["kind"] == "differ"].iloc[0]
    assert differ["column"] == "A"
    assert str(differ["date"])[:10] == "2026-01-07"
    assert differ["left"] == 3.0 and differ["right"] == 3.5
    assert differ["diff"] == pytest.approx(0.5)
    assert differ["rel_diff"] == pytest.approx(0.5 / 3.0)
    assert differ["note"] == ""
    # Differences come first; a blank has no diff.
    assert c.breaks["kind"].tolist()[0] == "differ"
    blank_left = c.breaks[c.breaks["kind"] == "missing_left"].iloc[0]
    assert np.isnan(blank_left["diff"]) and blank_left["right"] == 4.0


def test_zero_against_a_blank_is_named() -> None:
    pd = pandas()
    left, right = planted(pd)
    c = qf.compare(left, right)
    zero = c.breaks[c.breaks["left"] == 0.0].iloc[0]
    assert zero["kind"] == "missing_right"
    assert "a zero against a blank" in zero["note"]
    others = c.breaks[c.breaks["left"] != 0.0]
    assert set(others["note"]) == {""}


def test_structure_names_one_side_only_columns_and_dates() -> None:
    pd = pandas()
    left, right = planted(pd)
    extra_day = pd.DataFrame(
        {"A": [9.0], "B": [9.0], "D": [9.0]}, index=[left.index[-1] + pd.Timedelta(days=1)]
    )  # type: ignore[attr-defined]
    right2 = pd.concat([right, extra_day])  # type: ignore[attr-defined]
    s = qf.compare(left, right2).structure
    assert s.columns_left_only == ("C",)
    assert s.columns_right_only == ("D",)
    assert s.columns_both == ("A", "B")
    assert s.dates_both == 5 and s.dates_left_only == 0 and s.dates_right_only == 1
    assert s.overlap_dates == 5 and s.overlap_columns == 2
    # 10 overlap cells of left's 15 (5 dates by 3 columns).
    assert s.share_left == pytest.approx(10 / 15)
    assert s.left_span == ("2026-01-05", "2026-01-09")
    assert s.frequency[0] == "daily"


def test_dtype_difference_is_listed() -> None:
    pd = pandas()
    left, right = planted(pd)
    right = right.assign(A=right["A"].astype("float32"))
    s = qf.compare(left, right).structure
    assert ("A", "float64", "float32") in s.dtypes


def test_text_columns_compare_as_text() -> None:
    pd = pandas()
    index = pd.bdate_range("2026-01-05", periods=3)  # type: ignore[attr-defined]
    left = pd.DataFrame({"A": [1.0, 2.0, 3.0], "tag": ["x", "y", None]}, index=index)  # type: ignore[attr-defined]
    right = pd.DataFrame({"A": [1.0, 2.0, 3.0], "tag": ["x", "z", None]}, index=index)  # type: ignore[attr-defined]
    c = qf.compare(left, right)
    assert c.kinds["tag"].tolist() == ["equal", "differ", "equal"]
    assert c.kinds["A"].tolist() == ["equal", "equal", "equal"]
    assert np.isnan(c.columns.loc["tag", "max_abs_diff"])


def test_tolerances_follow_isclose_and_can_be_mapped_by_column() -> None:
    pd = pandas()
    index = pd.bdate_range("2026-01-05", periods=2)  # type: ignore[attr-defined]
    left = pd.DataFrame({"A": [100.0, 1.0], "B": [100.0, 1.0]}, index=index)  # type: ignore[attr-defined]
    right = pd.DataFrame({"A": [100.01, 1.0001], "B": [100.01, 1.0001]}, index=index)  # type: ignore[attr-defined]
    loose = qf.compare(left, right, rtol=1e-4)
    assert set(loose.kinds.to_numpy().ravel()) == {"equal"}
    mapped = qf.compare(left, right, rtol={"A": 1e-4})
    assert mapped.kinds["A"].tolist() == ["equal", "equal"]
    assert mapped.kinds["B"].tolist() == ["differ", "differ"]
    tight = qf.compare(left, right, atol=0.0, rtol=0.0)
    assert set(tight.kinds.to_numpy().ravel()) == {"differ"}


def test_only_left_and_only_right_rows_are_counted_out_of_the_overlap() -> None:
    pd = pandas()
    left, right = planted(pd)
    right = right.drop(right.index[0])  # the right has no 5th
    more = pd.DataFrame({"A": [7.0], "B": [7.0], "D": [7.0]}, index=[pd.Timestamp("2026-01-12")])  # type: ignore[attr-defined]
    right = pd.concat([right, more])  # type: ignore[attr-defined]
    c = qf.compare(left, right)
    assert c.structure.dates_left_only == 1 and c.structure.dates_right_only == 1
    assert len(c.left) == 4 and len(c.right) == 4
    assert list(c.left.index) == list(c.right.index)
    assert list(c.left.columns) == list(c.right.columns) == ["A", "B"]


def test_ids_rename_both_sides_before_alignment() -> None:
    pd = pandas()
    left, right = planted(pd)
    left = left.rename(columns={"A": "AAA US Equity", "B": "BBB US Equity"})
    right = right.rename(columns={"A": "AAA.O", "B": "BBB.O"})
    c = qf.compare(
        left,
        right,
        ids=qf.ids.chain(qf.ids.strip_suffix(" US Equity"), qf.ids.strip_suffix(".O")),
    )
    assert c.structure.columns_both == ("AAA", "BBB")
    assert c.headline() == "6 of 10 cells agree; 4 breaks in 2 columns"
    mapping = qf.compare(left, right.rename(columns={"AAA.O": "AAA"}), ids={"AAA US Equity": "AAA"})
    assert "AAA" in mapping.structure.columns_both


def test_ids_that_collide_are_refused() -> None:
    pd = pandas()
    left, right = planted(pd)
    with pytest.raises(QualityError, match="renames two columns"):
        qf.compare(left, right, ids=lambda name: "same")


def test_columns_limit_the_comparison_after_ids() -> None:
    pd = pandas()
    left, right = planted(pd)
    c = qf.compare(left, right, columns=["A"])
    assert list(c.left.columns) == ["A"]
    assert c.headline() == "4 of 5 cells agree; 1 break in 1 column"
    with pytest.raises(QualityError, match="No column 'Z'"):
        qf.compare(left, right, columns=["Z"])


def test_start_and_end_limit_the_dates() -> None:
    pd = pandas()
    left, right = planted(pd)
    c = qf.compare(left, right, start="2026-01-07", end="2026-01-08")
    assert len(c.left) == 2
    assert c.kinds.iloc[0].tolist() == ["differ", "missing_left"]
    assert c.headline() == "2 of 4 cells agree; 2 breaks in 2 columns"


def test_period_matches_month_start_and_month_end() -> None:
    pd = pandas()
    left = pd.DataFrame({"A": [1.0, 2.0]}, index=pd.to_datetime(["2026-01-31", "2026-02-28"]))  # type: ignore[attr-defined]
    right = pd.DataFrame({"A": [1.0, 2.0]}, index=pd.to_datetime(["2026-01-01", "2026-02-01"]))  # type: ignore[attr-defined]
    exact = qf.compare(left, right)
    assert exact.structure.overlap_dates == 0
    by_month = qf.compare(left, right, dates="period")
    assert by_month.structure.overlap_dates == 2
    assert set(by_month.kinds.to_numpy().ravel()) == {"equal"}


def test_period_refuses_two_rows_in_one_period() -> None:
    pd = pandas()
    left = pd.DataFrame({"A": [1.0, 2.0]}, index=pd.to_datetime(["2026-01-01", "2026-01-31"]))  # type: ignore[attr-defined]
    right = pd.DataFrame({"A": [1.0]}, index=pd.to_datetime(["2026-01-15"]))  # type: ignore[attr-defined]
    with pytest.raises(QualityError, match="two rows in the period"):
        qf.compare(left, right, dates="period")


def test_a_repeated_date_on_one_side_is_refused_by_name() -> None:
    pd = pandas()
    left = pd.DataFrame({"A": [1.0, 2.0]}, index=pd.to_datetime(["2026-01-05", "2026-01-05"]))  # type: ignore[attr-defined]
    right = pd.DataFrame({"A": [1.0]}, index=pd.to_datetime(["2026-01-05"]))  # type: ignore[attr-defined]
    with pytest.raises(QualityError, match="more than one row"):
        qf.compare(left, right)


def test_a_time_of_day_is_dropped_and_named() -> None:
    pd = pandas()
    left = pd.DataFrame({"A": [1.0]}, index=pd.to_datetime(["2026-01-05 16:00"]))  # type: ignore[attr-defined]
    right = pd.DataFrame({"A": [1.0]}, index=pd.to_datetime(["2026-01-05"]))  # type: ignore[attr-defined]
    c = qf.compare(left, right)
    assert c.headline() == "1 of 1 cells agree; 0 breaks in 0 columns"
    assert any("times of day" in note for note in c.structure.notes)


def test_long_side_is_pivoted_with_value() -> None:
    pd = pandas()
    left, right = planted(pd)
    long_right = (
        right.reset_index()
        .rename(columns={"index": "date"})
        .melt(id_vars=["date"], var_name="ric", value_name="close")
        .dropna(subset=["close"])
    )
    c = qf.compare(left, long_right, value="close")
    assert c.structure.right_shape == "long"
    assert c.structure.converted == ("right",)
    assert c.structure.columns_right_only == ("D",)


def test_long_side_with_several_values_needs_value() -> None:
    pd = pandas()
    left, right = planted(pd)
    long_right = (
        right.reset_index()
        .rename(columns={"index": "date"})
        .melt(id_vars=["date"], var_name="ric", value_name="close")
    )
    long_right["volume"] = 1.0
    with pytest.raises(QualityError, match="pass value="):
        qf.compare(left, long_right)


def test_a_frame_that_is_neither_wide_nor_long_is_refused() -> None:
    pd = pandas()
    left, _ = planted(pd)
    holdings = pd.DataFrame({"ticker": ["A", "B"], "weight": [0.5, 0.5]})  # type: ignore[attr-defined]
    with pytest.raises(QualityError, match="compare needs a wide or long table"):
        qf.compare(left, holdings)


def test_inputs_are_not_changed() -> None:
    pd = pandas()
    left, right = planted(pd)
    before_left, before_right = left.copy(), right.copy()
    qf.compare(left, right, ids=qf.ids.upper())
    pd.testing.assert_frame_equal(left, before_left)  # type: ignore[attr-defined]
    pd.testing.assert_frame_equal(right, before_right)  # type: ignore[attr-defined]


def test_diff_is_right_minus_left_on_numeric_columns() -> None:
    pd = pandas()
    left, right = planted(pd)
    c = qf.compare(left, right)
    assert c.diff["A"].iloc[2] == pytest.approx(0.5)
    assert np.isnan(c.diff["B"].iloc[0])


def test_style_colours_breaks_and_shows_the_right_value() -> None:
    pd = pandas()
    left, right = planted(pd)
    styler = qf.compare(left, right).style()
    html_text = styler._repr_html_()
    assert "background-color: #f8d7da" in html_text
    assert "3.5" in html_text  # the right value, in the tooltip


def test_display_as_text_and_in_a_notebook() -> None:
    pd = pandas()
    left, right = planted(pd)
    c = qf.compare(left, right)
    text = repr(c)
    assert text.startswith("6 of 10 cells agree; 4 breaks in 2 columns")
    assert "only left 'C'" in text and "only right 'D'" in text
    page = c._repr_html_()
    assert "6 of 10 cells agree" in page and "<table" in page


def test_an_empty_overlap_is_reported_not_raised() -> None:
    pd = pandas()
    left = pd.DataFrame({"A": [1.0]}, index=pd.to_datetime(["2026-01-05"]))  # type: ignore[attr-defined]
    right = pd.DataFrame({"B": [1.0]}, index=pd.to_datetime(["2026-01-05"]))  # type: ignore[attr-defined]
    c = qf.compare(left, right)
    assert c.headline() == (
        "no cells on both sides: nothing to compare; no column on both sides; ids= renames "
        "columns to match"
    )
    assert len(c.breaks) == 0


def test_bad_arguments_are_refused_by_name() -> None:
    pd = pandas()
    left, right = planted(pd)
    with pytest.raises(QualityError, match="dates must be one of"):
        qf.compare(left, right, dates="weekly")
    with pytest.raises(QualityError, match="atol must be zero or more"):
        qf.compare(left, right, atol=-1.0)
    with pytest.raises(QualityError, match="chain needs at least one rule"):
        qf.ids.chain()


def test_2000_dates_by_500_ids_compare_within_the_budget() -> None:
    """Target: under one second. The bound is three times the target, so CI noise does not flake
    it; the measured time is printed for the record."""
    pd = pandas()
    rng = np.random.default_rng(7)
    index = pd.bdate_range("2018-01-01", periods=2000)  # type: ignore[attr-defined]
    names = [f"S{i:03d}" for i in range(500)]
    values = rng.normal(0.0, 0.01, size=(2000, 500))
    left = pd.DataFrame(values, index=index, columns=names)  # type: ignore[attr-defined]
    right = left.copy()
    right.iloc[::97, ::53] += 0.5  # a sprinkling of planted breaks
    right.iloc[10, 5] = np.nan
    started = time.perf_counter()
    c = qf.compare(left, right, atol=1e-6, rtol=1e-4)
    elapsed = time.perf_counter() - started
    print(f"\ncompare 2000 dates x 500 ids: {elapsed:.3f} s")
    assert elapsed < 3.0
    assert c.structure.overlap_dates == 2000 and c.structure.overlap_columns == 500
    assert int(c.mask.to_numpy().sum()) == len(c.breaks)
