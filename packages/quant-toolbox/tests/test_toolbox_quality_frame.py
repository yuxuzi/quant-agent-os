"""`quality.frame.explore`: a DataFrame's profile, as pandas objects a notebook can slice."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pytest

pd = pytest.importorskip("pandas")

from quant_toolbox.quality import frame as qf  # noqa: E402


def returns() -> object:
    """Ten business days of three assets, one value missing, one date repeated, one text column."""
    index = pd.bdate_range("2024-01-01", periods=10)
    data = pd.DataFrame(
        np.random.default_rng(7).normal(0.0, 0.01, (10, 3)), index=index, columns=["A", "B", "C"]
    )
    data.iloc[3, 1] = np.nan
    data = pd.concat([data, data.iloc[[5]]]).sort_index()
    data["sector"] = "tech"
    return data


def test_the_summary_has_one_row_per_column_with_counts_dates_and_describe() -> None:
    profile = qf.explore(returns(), name="book")

    summary = profile.summary
    assert list(summary.index) == ["A", "B", "C", "sector"]
    assert summary.loc["B", "values"] == 10
    assert summary.loc["B", "missing"] == 1
    assert summary.loc["B", "missing_share"] == pytest.approx(1 / 11)
    assert summary.loc["A", "first"] == pd.Timestamp("2024-01-01")
    assert summary.loc["A", "last"] == pd.Timestamp("2024-01-12")
    assert summary.loc["A", "mean"] == pytest.approx(returns()["A"].mean())
    assert summary.loc["sector", "top"] == "tech"
    assert (profile.rows, profile.columns) == (11, 4)


def test_missing_cells_repeated_dates_and_frequency_are_named() -> None:
    profile = qf.explore(returns(), name="book")

    assert profile.missing_by_date.to_dict() == {pd.Timestamp("2024-01-04"): 1}
    assert list(profile.duplicates) == [pd.Timestamp("2024-01-08")]
    assert profile.frequency == "daily"
    assert profile.dates_sorted
    assert "11 entries" in profile.info


def test_the_headline_and_displays_say_what_was_found() -> None:
    profile = qf.explore(returns(), name="book")

    assert profile.headline() == (
        "book: 11 rows x 4 columns, daily dates, sorted, 1 repeated date(s), 1 missing value(s)"
    )
    text = str(profile)
    assert "Repeated dates:\n2024-01-08" in text
    assert "00:00:00" not in text.split("Repeated dates:")[1]
    page = profile._repr_html_()
    assert page.startswith("<p><strong>book: 11 rows")
    assert "<table" in page and "Repeated dates: 2024-01-08" in page


def test_explore_never_changes_its_input() -> None:
    data = returns()
    before = data.copy()

    qf.explore(data)

    pd.testing.assert_frame_equal(data, before)


def test_dates_as_python_dates_unsorted_and_without_a_date_index() -> None:
    days = [dt.date(2024, 1, 3), dt.date(2024, 1, 1), dt.date(2024, 1, 2)]
    unsorted = qf.explore(pd.DataFrame({"a": [1.0, 2.0, 3.0]}, index=days))
    assert not unsorted.dates_sorted
    assert unsorted.frequency == "daily"
    assert unsorted.summary.loc["a", "first"] == dt.date(2024, 1, 3)

    plain = qf.explore(pd.DataFrame({"a": [1.0, None]}))
    assert plain.frequency == ""
    assert "first" not in plain.summary.columns


def test_a_series_and_an_empty_frame_are_profiled() -> None:
    series = qf.explore(pd.Series([1.0, 2.0, None], name="x"))
    assert list(series.summary.index) == ["x"]
    assert series.summary.loc["x", "missing"] == 1

    empty = qf.explore(pd.DataFrame())
    assert empty.headline() == "data: 0 rows x 0 columns, sorted, no repeats, nothing missing"
    assert empty._repr_html_().startswith("<p>")


def test_anything_but_pandas_is_refused() -> None:
    with pytest.raises(TypeError, match="pandas DataFrame or Series, not list"):
        qf.explore([1, 2, 3])
