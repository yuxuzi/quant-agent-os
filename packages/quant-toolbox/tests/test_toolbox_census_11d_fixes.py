"""Census round 1.1d, group T: the fixes to `qf` and to the checks they call (T-3 to T-27).

Each test is a small synthetic frame. The pandas tests skip without pandas.
"""

from __future__ import annotations

import datetime as dt
import warnings
from pathlib import Path

import numpy as np
import pytest

from quant_toolbox._zeros import closure_rows, is_closure
from quant_toolbox.data import carried_forward
from quant_toolbox.quality import QualityError
from quant_toolbox.quality import frame as qf
from quant_toolbox.quality._checks import id_change_message, id_change_pair


def pandas() -> object:
    """pandas, or a skip when the test environment has none."""
    return pytest.importorskip("pandas")


def bdays(count: int, start: str = "2024-01-01") -> object:
    pd = pandas()
    return pd.bdate_range(start, periods=count)


def noisy(count: int, scale: float = 0.01, seed: int = 3) -> np.ndarray:
    return np.random.default_rng(seed).normal(0.0, scale, count)


def messages(result: object, check: str) -> list[str]:
    rows = result.findings.to_dict("records")  # type: ignore[attr-defined]
    return [row["message"] for row in rows if row["check"] == check]


# --- T-11: a return below -100% is a mistyped value -------------------------------------------


def test_a_return_below_minus_one_is_a_mistyped_value_not_a_total_loss() -> None:
    pd = pandas()
    values = noisy(60)
    values[30] = -1.5364  # a value 100 times too large, like POL010's
    frame = pd.DataFrame({"POL010": values}, index=bdays(60))

    found = messages(qf.check(frame, "outliers"), "outliers")

    assert any("cannot lose more than 100%" in m and "typo" in m for m in found), found
    assert not any("total loss" in m for m in found), found


def test_a_return_of_exactly_minus_one_hundred_is_a_total_loss() -> None:
    pd = pandas()
    values = noisy(60)
    values[30] = -1.0  # a delisting: the blanks after it are not missing data
    frame = pd.DataFrame({"RAV001": values}, index=bdays(60))

    found = messages(qf.check(frame, "outliers"), "outliers")

    assert any("loses 100%" in m and "total loss" in m for m in found), found
    assert not any("cannot lose more than 100%" in m for m in found), found


# --- T-13 and T-14: percent units, levels, and signals ----------------------------------------


def test_a_nav_of_levels_is_named_as_levels_with_pct_change_not_as_percent_units() -> None:
    pd = pandas()
    nav = 100.0 + np.cumsum(noisy(120, 0.2))  # near 100, smooth: a NAV
    frame = pd.DataFrame({"NAV001": nav}, index=bdays(120))

    found = messages(qf.check(frame, "percent_units"), "percent_units")

    assert len(found) == 1, found
    assert "looks like levels" in found[0]
    assert "frame.pct_change()" in found[0]
    assert "percentages" not in found[0]


def test_signal_scores_named_as_percent_units_say_how_to_leave_the_check_out() -> None:
    pd = pandas()
    scores = np.random.default_rng(5).uniform(-0.5, 0.5, 120)  # median size 0.25, both signs
    frame = pd.DataFrame({"SIG001": scores}, index=bdays(120))

    found = messages(qf.check(frame, "percent_units"), "percent_units")

    assert len(found) == 1, found
    assert "leave percent_units out" in found[0]
    assert "qf.check(frame, ...)" in found[0]


# --- T-15: Excel serial dates ----------------------------------------------------------------


def test_an_index_of_excel_serial_numbers_is_refused_with_the_conversion() -> None:
    pd = pandas()
    serials = [42704 + day for day in range(30)]  # 2016-11-30 onwards
    frame = pd.DataFrame({"NUN001": noisy(30)}, index=serials)

    with pytest.raises(QualityError) as found:
        qf.check(frame, "outliers")

    message = str(found.value)
    assert "Excel serial" in message
    assert "pd.to_datetime(frame.index, unit='D', origin='1899-12-30')" in message


def test_an_index_of_excel_serials_is_refused_by_fix_as_well() -> None:
    pd = pandas()
    frame = pd.DataFrame({"NUN001": noisy(30)}, index=[42704 + day for day in range(30)])

    with pytest.raises(QualityError, match="Excel serial"):
        qf.fix(frame, "sort_dates")


def test_an_ordinary_integer_index_is_not_read_as_serials() -> None:
    pd = pandas()
    frame = pd.DataFrame({"A": noisy(30)}, index=range(30))  # row numbers, not 20000 to 80000

    assert qf.check(frame, "outliers").findings is not None


# --- T-17: percent text in parentheses --------------------------------------------------------


def test_parenthesised_percent_text_is_named_and_points_to_the_percent_text_fix() -> None:
    pd = pandas()
    frame = pd.DataFrame(
        {"NAV001": ["(0.7406%)", "0.5%", "(0.2%)"], "NAV002": [1.0, 2.0, 3.0]},
        index=bdays(3),
    )

    with pytest.raises(QualityError) as found:
        qf.check(frame, "outliers")

    message = str(found.value)
    assert "percent text in parentheses" in message
    assert "'(0.7406%)'" in message
    assert "qf.fix(frame, 'percent_text')" in message


# --- T-20: a restated row keeps the last row -------------------------------------------------


def test_keep_last_repeat_keeps_the_restatement_and_lists_the_dropped_row() -> None:
    pd = pandas()
    index = pd.DatetimeIndex(["2024-06-28", "2024-06-30", "2024-06-30", "2024-07-01"])
    frame = pd.DataFrame({"NAV001": [1.0, 2.0, 2.5, 3.0]}, index=index)

    fixed = qf.fix(frame, "keep_last_repeat")

    assert list(fixed.frame["NAV001"]) == [1.0, 2.5, 3.0]
    assert len(fixed.frame.index) == 3
    dropped = fixed.changes[fixed.changes["dropped"].astype(bool)]
    assert list(dropped["before"]) == [2.0]
    assert fixed.dropped == 1


def test_duplicate_dates_advice_names_keep_last_repeat() -> None:
    pd = pandas()
    index = pd.DatetimeIndex(["2024-06-30", "2024-06-30", "2024-07-01"])
    frame = pd.DataFrame({"NAV001": [1.0, 1.5, 2.0]}, index=index)

    [advice] = messages(qf.check(frame, "duplicate_dates"), "duplicate_dates")

    assert "keep_last_repeat" in advice
    assert "drop_repeated_rows drops exact repeats only" in advice


def test_drop_repeated_rows_keeps_its_meaning_for_exact_repeats() -> None:
    pd = pandas()
    index = pd.DatetimeIndex(["2024-06-30", "2024-06-30", "2024-07-01"])
    frame = pd.DataFrame({"NAV001": [1.0, 1.5, 2.0]}, index=index)

    fixed = qf.fix(frame, "drop_repeated_rows")

    assert fixed.dropped == 0  # the repeat differs in value, so it is not dropped


# --- T-3: the id_change advice reads back as its fix call -------------------------------------


def test_the_id_change_advice_is_the_call_that_works_and_reads_back() -> None:
    message = id_change_message("ALD039", "ALD039N", dt.date(2024, 8, 14), dt.date(2024, 8, 15))

    assert 'qf.fix(frame, "join_ids", on=report, allow=("semantic",))' in message
    assert id_change_pair(message) == ("ALD039", "ALD039N")


# --- T-4: a signal's warm-up is not a gap ----------------------------------------------------


def test_a_signal_ticker_change_after_a_shared_warm_up_joins() -> None:
    pd = pandas()
    count, warm, switch = 200, 20, 120
    rng = np.random.default_rng(11)
    old = np.full(count, np.nan)
    old[warm:switch] = rng.normal(0.0, 0.05, switch - warm)  # the old id, to its last value
    new = np.full(count, np.nan)
    new[switch + warm :] = rng.normal(0.0, 0.05, count - switch - warm)  # new id, after warm-up
    other = np.full(count, np.nan)
    other[warm:] = rng.normal(0.0, 0.05, count - warm)  # every column is blank over the warm-up
    frame = pd.DataFrame({"KER044": old, "KER044N": new, "KER045": other}, index=bdays(count))

    found = messages(qf.check(frame, "id_change"), "id_change")

    assert any(m.startswith("KER044 ends") and "KER044N starts" in m for m in found), found


# --- T-8: one closure rule ------------------------------------------------------------------


def test_the_closure_rule_is_every_asset_or_three_and_a_quarter() -> None:
    assert is_closure(2, 2)  # both zero
    assert not is_closure(1, 2)
    assert not is_closure(1, 1)  # one asset has no closure: its zeros are its own
    assert not is_closure(2, 3)  # two of three is below three zeros
    assert is_closure(3, 3)
    assert is_closure(3, 4)  # three zeros and at least a quarter
    assert not is_closure(2, 8)  # below a quarter
    assert list(closure_rows(np.array([[True, True, False], [True, False, False]]))) == [
        False,
        False,
    ]


def test_a_run_of_closure_zeros_alone_is_not_carried_forward() -> None:
    """Census kersey and chedworth: whole runs of holiday zeros are not named."""
    assets = {
        "A": [0.01, 0.0, 0.0, 0.0, 0.02],
        "B": [0.01, 0.0, 0.0, 0.0, -0.01],
        "C": [0.02, 0.0, 0.0, 0.0, 0.01],
    }

    assert carried_forward(assets).assets == []


# --- T-27: a warning from `run` points at the caller ---------------------------------------


def test_a_warning_from_run_points_at_the_callers_line() -> None:
    pd = pandas()
    frame = pd.DataFrame({"A": noisy(30), "B": noisy(30, seed=4)}, index=bdays(30))
    rules = qf.Rules(kind="returns").check("outliers").fix("zeros_to_missing").allow("lossy")

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        qf.run(frame, rules)

    flagged = [w for w in caught if "zeros_to_missing acts on" in str(w.message)]
    assert flagged, [str(w.message) for w in caught]
    assert Path(flagged[0].filename) == Path(__file__)


# --- T-24: explicit join_ids successors can be saved ----------------------------------------


def test_explicit_successors_are_saved_as_an_inline_table_and_read_back_equal(
    tmp_path: Path,
) -> None:
    rules = (
        qf.Rules(kind="returns")
        .fix("join_ids", successors={"WEN041": "WEN041N", "ALD039": "ALD039N"})
        .allow("semantic")
    )
    path = tmp_path / "rules.toml"

    rules.to_toml(path)

    text = path.read_text(encoding="utf-8")
    assert '{ "ALD039" = "ALD039N", "WEN041" = "WEN041N" }' in text  # sorted pairs
    assert qf.Rules.from_toml(path) == rules


def test_other_successor_mappings_are_refused_when_saved() -> None:
    with pytest.raises(QualityError, match="successors is a dict of old id to new id"):
        qf.Rules(kind="returns").fix("join_ids", successors={"A": 1})
    with pytest.raises(QualityError, match="successors is a dict"):
        qf.Rules(kind="returns").fix("join_ids", successors=[("A", "B")])


def test_a_saved_successor_run_joins_the_columns_it_names() -> None:
    pd = pandas()
    frame = pd.DataFrame(
        {"OLD001": [0.01, 0.02, np.nan, np.nan], "OLD001N": [np.nan, np.nan, 0.03, 0.04]},
        index=bdays(4),
    )
    rules = (
        qf.Rules(kind="returns").fix("join_ids", successors={"OLD001": "OLD001N"}).allow("semantic")
    )

    result = qf.run(frame, rules)

    assert list(result.frame.columns) == ["OLD001N"]
    assert list(result.frame["OLD001N"]) == [0.01, 0.02, 0.03, 0.04]
