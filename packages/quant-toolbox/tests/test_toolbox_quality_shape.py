"""`quality.frame.shape` and `to_wide`: the layout read from dtypes and repetition, the pivot back
to the wide source, the duplicate rule, and the refusals that name the columns.

The tests that need pandas skip without it, as the other frame tests do.
"""

from __future__ import annotations

import math

import pytest

from quant_toolbox.quality import QualityError
from quant_toolbox.quality import frame as qf


def pandas() -> object:
    """pandas, or a skip when the test environment has none."""
    return pytest.importorskip("pandas")


def wide_frame(pd: object, rows: int = 4) -> object:
    """Business days by two assets, dates as the index."""
    index = pd.bdate_range("2026-01-05", periods=rows)  # type: ignore[attr-defined]
    return pd.DataFrame(  # type: ignore[attr-defined]
        {"A": [0.01 * (i + 1) for i in range(rows)], "B": [-0.02 * (i + 1) for i in range(rows)]},
        index=index,
    )


def long_of(pd: object, wide: object, date: str = "date", id: str = "ticker") -> object:
    """The wide frame melted to long rows: date, ticker, price, in the order a vendor writes."""
    frame = wide.reset_index().rename(columns={"index": date})  # type: ignore[attr-defined]
    melted = frame.melt(id_vars=[date], var_name=id, value_name="price")  # type: ignore[attr-defined]
    return melted.sort_values([date, id]).reset_index(drop=True)  # type: ignore[attr-defined]


def test_wide_frame_with_dates_as_index_is_wide() -> None:
    pd = pandas()
    reading = qf.shape(wide_frame(pd))
    assert reading.kind == "wide"
    assert reading.date == "index"
    assert reading.values == ("A", "B")
    assert reading.headline().startswith("wide:")


def test_dates_as_first_text_column_are_wide() -> None:
    pd = pandas()
    frame = wide_frame(pd).reset_index().rename(columns={"index": "date"})  # type: ignore[attr-defined]
    frame["date"] = frame["date"].dt.strftime("%Y-%m-%d")
    reading = qf.shape(frame)
    assert (reading.kind, reading.date, reading.values) == ("wide", "date", ("A", "B"))


def test_long_frame_names_its_date_id_and_values() -> None:
    pd = pandas()
    reading = qf.shape(long_of(pd, wide_frame(pd)))
    assert reading.kind == "long"
    assert (reading.date, reading.id, reading.values) == ("date", "ticker", ("price",))


def test_long_frame_with_several_fields_lists_each_value_column() -> None:
    pd = pandas()
    frame = long_of(pd, wide_frame(pd))
    frame["volume"] = frame["price"] * 100
    reading = qf.shape(frame)
    assert reading.kind == "long"
    assert reading.values == ("price", "volume")


def test_cross_section_has_one_row_per_asset_and_no_date() -> None:
    pd = pandas()
    holdings = pd.DataFrame(  # type: ignore[attr-defined]
        {"asset": ["A", "B", "C"], "sector": ["tech", "tech", "energy"], "weight": [0.5, 0.3, 0.2]}
    )
    reading = qf.shape(holdings)
    assert (reading.kind, reading.date, reading.id, reading.values) == (
        "cross_section",
        None,
        "asset",
        ("weight",),
    )


def test_override_names_the_date_and_id_columns() -> None:
    pd = pandas()
    frame = long_of(pd, wide_frame(pd), date="asof", id="symbol")
    reading = qf.shape(frame, date="asof", id="symbol")
    assert (reading.kind, reading.date, reading.id) == ("long", "asof", "symbol")


def test_two_text_columns_are_refused_by_name() -> None:
    pd = pandas()
    frame = long_of(pd, wide_frame(pd))
    frame["sector"] = "tech"
    with pytest.raises(QualityError, match="'ticker'") as refusal:
        qf.shape(frame)
    assert "'sector'" in str(refusal.value)
    assert qf.shape(frame, id="ticker").kind == "long"


def test_two_unique_text_columns_without_a_date_are_refused() -> None:
    pd = pandas()
    frame = pd.DataFrame(  # type: ignore[attr-defined]
        {"asset": ["A", "B"], "name": ["Alpha", "Beta"], "weight": [0.6, 0.4]}
    )
    with pytest.raises(QualityError, match="'asset', 'name'"):
        qf.shape(frame)


def test_two_date_columns_are_refused_by_name() -> None:
    pd = pandas()
    frame = long_of(pd, wide_frame(pd))
    frame["asof"] = frame["date"]
    with pytest.raises(QualityError, match="Two columns hold dates"):
        qf.shape(frame)


def test_numbers_as_percent_text_stay_wide() -> None:
    pd = pandas()
    frame = wide_frame(pd).map(lambda value: f"{value * 100:.4f}%")  # type: ignore[attr-defined]
    reading = qf.shape(frame)
    assert reading.kind == "wide"
    assert "percent text" in reading.reason


def test_excel_serial_dates_stay_wide_with_the_conversion_named() -> None:
    pd = pandas()
    frame = wide_frame(pd).reset_index()  # type: ignore[attr-defined]
    frame = frame.rename(columns={"index": "date"})
    frame["date"] = [46000 + i for i in range(len(frame))]
    reading = qf.shape(frame)
    assert reading.kind == "wide"
    assert "Excel serial" in reading.reason


def test_a_frame_with_no_reading_is_unknown_with_the_reason() -> None:
    pd = pandas()
    frame = pd.DataFrame({"x": [1.0, 2.0]})  # type: ignore[attr-defined]
    reading = qf.shape(frame)
    assert reading.kind == "unknown"
    assert "no date" in reading.reason


def test_a_name_that_is_not_a_column_is_refused() -> None:
    pd = pandas()
    with pytest.raises(QualityError, match="No column or index named 'asof'"):
        qf.shape(wide_frame(pd), date="asof")


def test_shape_refuses_what_is_not_a_frame() -> None:
    pandas()
    with pytest.raises(TypeError, match="pandas DataFrame"):
        qf.shape([1, 2, 3])


def test_long_pivots_back_to_its_wide_source() -> None:
    pd = pandas()
    wide = wide_frame(pd, rows=6)
    pivoted = qf.to_wide(long_of(pd, wide), value="price")
    assert list(pivoted.columns) == ["A", "B"]  # type: ignore[attr-defined]
    assert pivoted.attrs["source_shape"] == "long"  # type: ignore[attr-defined]
    assert pivoted.index.equals(wide.index)  # type: ignore[attr-defined]
    for name in ("A", "B"):
        assert pivoted[name].tolist() == pytest.approx(wide[name].tolist())  # type: ignore[index]


def test_one_value_column_needs_no_value_argument() -> None:
    pd = pandas()
    pivoted = qf.to_wide(long_of(pd, wide_frame(pd)))
    assert list(pivoted.columns) == ["A", "B"]  # type: ignore[attr-defined]


def test_several_fields_return_one_frame_each_or_the_one_named() -> None:
    pd = pandas()
    wide = wide_frame(pd)
    frame = long_of(pd, wide)
    frame["volume"] = frame["price"] * 10
    fields = qf.to_wide(frame)
    assert set(fields) == {"price", "volume"}  # type: ignore[arg-type]
    assert fields["volume"]["A"].tolist() == pytest.approx(  # type: ignore[index]
        (wide["A"] * 10).tolist()  # type: ignore[index]
    )
    assert list(qf.to_wide(frame, value="volume").columns) == ["A", "B"]  # type: ignore[attr-defined]


def test_unknown_value_column_is_refused_by_name() -> None:
    pd = pandas()
    frame = long_of(pd, wide_frame(pd))
    with pytest.raises(QualityError, match="No numeric value column 'close'"):
        qf.to_wide(frame, value="close")


def test_a_repeated_date_and_id_is_refused_naming_the_first_three() -> None:
    pd = pandas()
    frame = long_of(pd, wide_frame(pd, rows=6))
    repeated = pd.concat([frame, frame.head(9)], ignore_index=True)  # type: ignore[attr-defined]
    with pytest.raises(QualityError) as refusal:
        qf.to_wide(repeated, value="price")
    message = str(refusal.value)
    assert message.count("(2026-") == 3  # three pairs named, as (date, id)
    assert "and 6 more" in message
    assert "duplicates='last'" in message


def test_a_sparse_long_frame_pivots_when_its_date_and_id_are_named() -> None:
    # BA-17 of the first customer round: one revision per instrument has no repeated id, and the
    # named columns made to_wide refuse it ("the id column has no repeated value").
    pd = pandas()
    frame = pd.DataFrame(  # type: ignore[attr-defined]
        {
            "date": ["2025-01-02", "2025-01-03", "2025-01-02"],
            "instrument": ["AAA", "BBB", "CCC"],
            "price": [1.0, 2.0, 3.0],
        }
    )
    wide = qf.to_wide(frame, date="date", id="instrument", value="price")
    assert list(wide.columns) == ["AAA", "BBB", "CCC"]  # type: ignore[attr-defined]
    assert wide.loc["2025-01-02", "AAA"] == pytest.approx(1.0)  # type: ignore[attr-defined]
    assert wide.loc["2025-01-02", "CCC"] == pytest.approx(3.0)  # type: ignore[attr-defined]
    assert wide.loc["2025-01-03", "BBB"] == pytest.approx(2.0)  # type: ignore[attr-defined]


def test_a_restatement_names_the_ids_whose_first_posting_was_dropped() -> None:
    # BA-13 of the first customer round: the count of restated ids did not say which were lost.
    pd = pandas()
    frame = long_of(pd, wide_frame(pd, rows=3))
    restated = frame.iloc[[0]].copy()  # type: ignore[attr-defined]
    restated["price"] = 9.5
    frame = pd.concat([frame, restated], ignore_index=True)  # type: ignore[attr-defined]
    kept_last = qf.to_wide(frame, value="price", duplicates="last")
    assert [item["names"] for item in kept_last.attrs["restated"]] == [["A"]]  # type: ignore[attr-defined]


def test_duplicates_last_keeps_the_restatement() -> None:
    pd = pandas()
    frame = long_of(pd, wide_frame(pd, rows=3))
    restated = frame.iloc[[0]].copy()  # type: ignore[attr-defined]
    restated["price"] = 9.5
    frame = pd.concat([frame, restated], ignore_index=True)  # type: ignore[attr-defined]
    kept_last = qf.to_wide(frame, value="price", duplicates="last")
    kept_first = qf.to_wide(frame, value="price", duplicates="first")
    first_day = kept_last.index[0]  # type: ignore[attr-defined]
    assert kept_last.loc[first_day, "A"] == pytest.approx(9.5)  # type: ignore[attr-defined]
    assert kept_first.loc[first_day, "A"] == pytest.approx(0.01)  # type: ignore[attr-defined]


def test_percent_text_values_pivot_as_fractions() -> None:
    pd = pandas()
    frame = long_of(pd, wide_frame(pd, rows=3))
    frame["price"] = frame["price"].map(lambda value: f"{value * 100:.4f}%")
    pivoted = qf.to_wide(frame, value="price")
    assert pivoted.loc[pivoted.index[0], "A"] == pytest.approx(0.01)  # type: ignore[attr-defined]


def test_a_wide_frame_is_copied_and_marked() -> None:
    pd = pandas()
    wide = wide_frame(pd)
    copied = qf.to_wide(wide)
    assert copied.attrs["source_shape"] == "wide"  # type: ignore[attr-defined]
    assert copied is not wide
    with pytest.raises(QualityError, match="already wide"):
        qf.to_wide(wide, value="A")


def test_a_cross_section_is_refused_by_name() -> None:
    pd = pandas()
    holdings = pd.DataFrame({"asset": ["A", "B"], "weight": [0.6, 0.4]})  # type: ignore[attr-defined]
    with pytest.raises(QualityError, match=r"to_wide needs a long frame.*cross_section"):
        qf.to_wide(holdings)


def test_an_unknown_duplicates_rule_is_refused() -> None:
    pd = pandas()
    with pytest.raises(QualityError, match="duplicates must be one of"):
        qf.to_wide(long_of(pd, wide_frame(pd)), duplicates="sum")


def test_missing_values_stay_missing_in_the_pivot() -> None:
    pd = pandas()
    frame = long_of(pd, wide_frame(pd, rows=3))
    frame.loc[frame["ticker"] == "B", "price"] = None
    pivoted = qf.to_wide(frame, value="price")
    assert math.isnan(pivoted.loc[pivoted.index[0], "B"])  # type: ignore[attr-defined]
