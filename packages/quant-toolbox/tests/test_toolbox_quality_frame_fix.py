"""`quality.frame.fix`: each fix's changes and values, the change list's completeness, the class
gates, the `on=` limit, and the refusals.

The tests that need pandas skip without it, as the `check` tests do.
"""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest

from quant_toolbox.quality import QualityError
from quant_toolbox.quality import frame as qf


def pandas() -> object:
    """pandas, or a skip when the test environment has none."""
    return pytest.importorskip("pandas")


def dates(pd: object, count: int) -> object:
    """Business days from 2024-01-01."""
    return pd.bdate_range("2024-01-01", periods=count)  # type: ignore[attr-defined]


def frame_of(pd: object, rows: list[list[float]], columns: list[str] | None = None) -> object:
    """A frame with business-day dates as its index and the given rows."""
    columns = columns or ["A", "B"]
    data = pd.DataFrame(rows, index=dates(pd, len(rows)), columns=columns)  # type: ignore[attr-defined]
    data.attrs["name"] = "fund"
    return data


def changed_cells(before: object, after: object) -> set[tuple[object, str]]:
    """(date, column) of every cell that differs between two same-shape frames, NaN-aware."""
    old = before.to_numpy(dtype=float)  # type: ignore[attr-defined]
    new = after.to_numpy(dtype=float)  # type: ignore[attr-defined]
    differ = ~((old == new) | (np.isnan(old) & np.isnan(new)))
    return {
        (before.index[row], before.columns[column])  # type: ignore[attr-defined]
        for row, column in zip(*np.nonzero(differ), strict=True)
    }


def logged_cells(changes: object) -> set[tuple[object, str]]:
    """(date, column) of the change rows that are cell changes, not dropped rows."""
    kept = changes[~changes["dropped"]]  # type: ignore[index]
    return {(row["date"], row["column"]) for _, row in kept.iterrows()}


def test_sort_dates_orders_rows_stably_and_counts_the_moved_rows() -> None:
    pd = pandas()
    data = frame_of(pd, [[3.0, 30.0], [1.0, 10.0], [2.0, 20.0]])
    data = data.iloc[::-1]  # dates now run backwards: 2024-01-03 first
    result = qf.fix(data, "sort_dates")
    assert list(result.frame.index) == sorted(data.index)
    assert result.frame["A"].tolist() == [3.0, 1.0, 2.0]  # the values in date order
    assert result.changes.empty
    assert result.moved == 2
    assert result.dropped == 0


def test_drop_repeated_rows_drops_an_identical_repeat_and_keeps_a_different_one() -> None:
    pd = pandas()
    repeat = frame_of(pd, [[1.0, 2.0], [1.0, 2.0], [3.0, 4.0]])
    repeat.index = [repeat.index[0], repeat.index[0], repeat.index[2]]
    result = qf.fix(repeat, "drop_repeated_rows")
    assert result.frame.shape == (2, 2)
    assert result.dropped == 1
    assert result.changes["fix"].tolist() == ["drop_repeated_rows"] * 2
    assert result.changes["before"].tolist() == [1.0, 2.0]
    assert result.changes["after"].isna().all()
    assert result.changes["dropped"].tolist() == [True, True]

    different = frame_of(pd, [[1.0, 2.0], [1.0, 9.0]])
    different.index = [different.index[0], different.index[0]]
    kept = qf.fix(different, "drop_repeated_rows")
    assert kept.frame.shape == (2, 2)
    assert kept.changes.empty
    assert kept.dropped == 0


def test_percent_to_decimal_divides_every_value_by_100() -> None:
    pd = pandas()
    data = frame_of(pd, [[50.0, np.nan], [25.0, 10.0]])
    result = qf.fix(data, "percent_to_decimal", allow=("semantic",))
    assert result.frame["A"].tolist()[0] == 0.5
    assert math.isnan(result.frame["B"].tolist()[0])
    assert result.changes["before"].tolist() == [50.0, 25.0, 10.0]
    assert result.changes["after"].tolist() == [0.5, 0.25, 0.1]
    assert result.changes["column"].tolist() == ["A", "A", "B"]


def test_flip_sign_multiplies_by_minus_one() -> None:
    pd = pandas()
    data = frame_of(pd, [[1.0, -2.0]])
    result = qf.fix(data, "flip_sign", allow=("semantic",))
    assert result.frame.iloc[0].tolist() == [-1.0, 2.0]
    assert result.changes["after"].tolist() == [-1.0, 2.0]


def test_scale_multiplies_by_the_factor() -> None:
    pd = pandas()
    data = frame_of(pd, [[1.0, 3.0]])
    result = qf.fix(data, "scale", allow=("semantic",), factor=2)
    assert result.frame.iloc[0].tolist() == [2.0, 6.0]
    assert result.changes["before"].tolist() == [1.0, 3.0]


def test_ffill_fills_one_cell_by_default_and_up_to_the_limit() -> None:
    pd = pandas()
    data = frame_of(pd, [[1.0, 5.0], [np.nan, 5.0], [np.nan, 5.0], [4.0, 5.0]])
    one = qf.fix(data, "ffill", allow=("lossy",))
    assert one.frame["A"].tolist()[1] == 1.0
    assert math.isnan(one.frame["A"].tolist()[2])
    assert one.changes.shape[0] == 1
    assert math.isnan(one.changes["before"].tolist()[0])
    assert one.changes["after"].tolist() == [1.0]

    two = qf.fix(data, "ffill", allow=("lossy",), limit=2)
    assert two.frame["A"].tolist() == [1.0, 1.0, 1.0, 4.0]
    assert two.changes.shape[0] == 2


def test_clip_limits_values_to_the_bounds_and_keeps_missing_values() -> None:
    pd = pandas()
    data = frame_of(pd, [[-5.0, 5.0], [20.0, np.nan]])
    result = qf.fix(data, "clip", allow=("lossy",), lower=0.0, upper=10.0)
    assert result.frame["A"].tolist() == [0.0, 10.0]
    assert result.frame["B"].tolist()[0] == 5.0
    assert math.isnan(result.frame["B"].tolist()[1])
    assert result.changes["before"].tolist() == [-5.0, 20.0]
    assert result.changes["after"].tolist() == [0.0, 10.0]


def test_drop_flagged_rows_drops_each_row_with_any_flag() -> None:
    pd = pandas()
    data = frame_of(pd, [[1.0, 2.0], [100.0, 2.0], [3.0, 4.0]])
    report = qf.check(data, lambda df: df > 50)
    result = qf.fix(data, "drop_flagged_rows", on=report, allow=("lossy",))
    assert result.frame.shape == (2, 2)
    assert result.dropped == 1
    assert result.changes["dropped"].tolist() == [True, True]
    assert result.changes["before"].tolist() == [100.0, 2.0]


@pytest.mark.parametrize(
    "case",
    [
        ("percent_to_decimal", {}, ("semantic",)),
        ("flip_sign", {}, ("semantic",)),
        ("scale", {"factor": 3}, ("semantic",)),
        ("ffill", {"limit": 2}, ("lossy",)),
        ("clip", {"lower": 0.0, "upper": 4.0}, ("lossy",)),
    ],
)
def test_the_change_list_holds_every_changed_cell_and_no_other(
    case: tuple[str, dict[str, object], tuple[str, ...]],
) -> None:
    pd = pandas()
    name, options, allow = case
    data = frame_of(pd, [[1.0, np.nan], [np.nan, 3.0], [5.0, -2.0], [np.nan, 7.0]])
    result = qf.fix(data, name, allow=allow, **options)
    differing = changed_cells(data, result.frame)
    assert differing  # the case really changes something
    assert logged_cells(result.changes) == differing
    for _, row in result.changes.iterrows():
        assert row["fix"] == name


def test_on_limits_clip_to_the_cells_the_outlier_check_flags() -> None:
    pd = pandas()
    rng = np.random.default_rng(0)
    rows = rng.normal(0.0, 0.01, size=(60, 2))
    rows[30, 0] = 0.5  # a planted outlier in A
    data = frame_of(pd, rows.tolist())
    report = qf.check(data, "outliers")
    flagged = report.mask.to_numpy(dtype=bool)
    assert flagged[30, 0]

    result = qf.fix(data, "clip", on=report, allow=("lossy",), upper=0.02)
    differing = changed_cells(data, result.frame)
    assert differing == logged_cells(result.changes)
    assert differing == {(data.index[30], "A")}
    assert result.frame.iloc[30, 0] == 0.02
    unflagged_high = (data.to_numpy() > 0.02) & ~flagged
    assert unflagged_high.any()  # without `on`, these would have been clipped too
    assert (result.frame.to_numpy()[unflagged_high] == data.to_numpy()[unflagged_high]).all()


def test_a_semantic_or_lossy_fix_is_refused_without_allow() -> None:
    pd = pandas()
    data = frame_of(pd, [[1.0, 2.0]])
    with pytest.raises(QualityError, match=r"semantic fix.*allow=\('semantic',\)"):
        qf.fix(data, "flip_sign")
    with pytest.raises(QualityError, match=r"lossy fix.*allow=\('lossy',\)"):
        qf.fix(data, "clip", upper=1.0)
    with pytest.raises(QualityError, match="lossy"):
        qf.fix(data, "ffill", allow=("semantic",))


def test_allow_is_checked_and_an_allowed_class_runs() -> None:
    pd = pandas()
    data = frame_of(pd, [[1.0, 2.0]])
    with pytest.raises(QualityError, match=r"bogus.*structural, semantic, lossy"):
        qf.fix(data, "sort_dates", allow=("bogus",))
    with pytest.raises(QualityError, match="not a fix class"):
        qf.fix(data, "sort_dates", allow=("flip_sign",))
    assert qf.fix(data, "flip_sign", allow=("semantic",)).frame.iloc[0].tolist() == [-1.0, -2.0]


def test_unknown_fix_ids_and_unused_options_are_refused() -> None:
    pd = pandas()
    data = frame_of(pd, [[1.0, 2.0]])
    with pytest.raises(QualityError, match="unknown fix 'nope'"):
        qf.fix(data, "nope")
    with pytest.raises(QualityError, match="not used by the given fixes"):
        qf.fix(data, "sort_dates", limit=2)
    with pytest.raises(QualityError, match="scale needs factor="):
        qf.fix(data, "scale", allow=("semantic",))
    with pytest.raises(QualityError, match="clip needs lower="):
        qf.fix(data, "clip", allow=("lossy",))


def test_drop_flagged_rows_without_on_is_refused() -> None:
    pd = pandas()
    data = frame_of(pd, [[1.0, 2.0]])
    with pytest.raises(QualityError, match="drop_flagged_rows needs on="):
        qf.fix(data, "drop_flagged_rows", allow=("lossy",))


def test_a_mask_of_the_wrong_shape_is_refused() -> None:
    pd = pandas()
    data = frame_of(pd, [[1.0, 2.0], [3.0, 4.0]])
    report = qf.check(data, lambda df: df > 3)
    wrong = dataclasses.replace(report, mask=pd.DataFrame(np.zeros((1, 2), dtype=bool)))  # type: ignore[attr-defined]
    with pytest.raises(QualityError, match=r"on\.mask must have the frame's shape"):
        qf.fix(data, "clip", on=wrong, allow=("lossy",), upper=0.0)
    relabelled = report.mask.copy()  # type: ignore[attr-defined]
    relabelled.columns = ["X", "Y"]
    with pytest.raises(QualityError, match="index, and columns"):
        qf.fix(
            data,
            "clip",
            on=dataclasses.replace(report, mask=relabelled),
            upper=0.0,
            allow=("lossy",),
        )


def test_the_input_frame_and_its_attrs_are_unchanged() -> None:
    pd = pandas()
    data = frame_of(pd, [[3.0, np.nan], [1.0, 2.0], [1.0, 2.0]])
    data.index = [data.index[2], data.index[0], data.index[0]]
    before = data.copy()
    attrs_before = dict(data.attrs)
    qf.fix(data, "sort_dates", "drop_repeated_rows", "ffill", allow=("lossy",), limit=1)
    assert data.equals(before)
    assert data.attrs == attrs_before


def test_the_result_keeps_the_attrs() -> None:
    pd = pandas()
    data = frame_of(pd, [[1.0, 2.0]])
    result = qf.fix(data, "sort_dates")
    assert result.frame.attrs == {"name": "fund"}


def test_repr_html_contains_the_fix_id() -> None:
    pd = pandas()
    data = frame_of(pd, [[1.0, np.nan], [np.nan, 2.0]])
    result = qf.fix(data, "ffill", allow=("lossy",), limit=2)
    html = result._repr_html_()
    assert "ffill" in html
    assert "1 cell changed by ffill" in html
    empty = qf.fix(data, "sort_dates")
    assert "Nothing changed" in empty._repr_html_()


def test_fix_names_are_exported() -> None:
    assert set(qf.FIXES) == {
        "sort_dates",
        "drop_repeated_rows",
        "keep_last_repeat",
        "percent_to_decimal",
        "flip_sign",
        "scale",
        "ffill",
        "clip",
        "drop_flagged_rows",
        "join_ids",
        "zeros_to_missing",
        "adjust_split",
        "drop_summary_rows",
        "percent_text",
        "stale_to_missing",
    }
    assert qf.FIXES["ffill"] == "lossy"
    assert qf.FIXES["sort_dates"] == "structural"
    assert qf.Fixed.__name__ == "Fixed"
