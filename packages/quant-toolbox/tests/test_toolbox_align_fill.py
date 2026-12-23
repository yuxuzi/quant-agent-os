"""Known answers for `align_to_calendar`'s per-column fill, ``fill="each"`` (1.1 plan, B5).

"previous" fills only a session the table lacks; "each" also fills a missing cell from its own
column's previous session, so one market's holiday is carried over on another market's session.
"""

import datetime as dt

import numpy as np
import pytest

from quant_toolbox.data import Table, TableError, align_to_calendar

NAN = np.nan
MON = dt.date(2024, 4, 1)


def _table() -> Table:
    """Mon to Fri, with A closed on Tuesday (its holiday), a Wednesday row missing, and B's Thursday
    close missing; a Monday NaN for A leads the series."""
    days = [MON, dt.date(2024, 4, 2), dt.date(2024, 4, 4), dt.date(2024, 4, 5)]
    values = np.array([[NAN, 10.0], [NAN, 11.0], [4.0, NAN], [5.0, 13.0]])
    return Table(days, ["A", "B"], values)


def test_previous_fills_only_a_missing_session() -> None:
    aligned = align_to_calendar(_table(), fill="previous")

    assert len(aligned.dates) == 5
    np.testing.assert_array_equal(aligned.values[:, 0], [NAN, NAN, NAN, 4.0, 5.0])
    np.testing.assert_array_equal(aligned.values[:, 1], [10.0, 11.0, 11.0, NAN, 13.0])


def test_each_also_fills_a_column_gap_from_that_columns_previous_session() -> None:
    # A starts on the Monday here: "each" has no earlier value to carry over for a first session.
    started = _table()
    started.values[0, 0] = 3.0
    aligned = align_to_calendar(started, fill="each")

    np.testing.assert_array_equal(aligned.values[:, 0], [3.0, 3.0, 3.0, 4.0, 5.0])
    np.testing.assert_array_equal(aligned.values[:, 1], [10.0, 11.0, 11.0, 11.0, 13.0])


def test_each_refuses_a_first_session_with_no_value_to_carry_over() -> None:
    # BA-24 of the first customer round: a NaN in the first session stayed NaN with no message.
    # The legacy model and qh_core refuse a series with no first value, so this one does too.
    with pytest.raises(TableError, match="first session"):
        align_to_calendar(_table(), fill="each")


def test_each_fills_a_holiday_on_another_markets_session() -> None:
    # A's Tuesday is NaN on a date the table does have, a holiday for A on a day B traded:
    # "each" carries A's Monday close over it, and "previous" leaves it missing.
    days = [MON, dt.date(2024, 4, 2)]
    table = Table(days, ["A", "B"], np.array([[7.0, 1.0], [NAN, 2.0]]))

    assert np.isnan(align_to_calendar(table, fill="previous").values[1, 0])
    assert align_to_calendar(table, fill="each").values[1, 0] == 7.0


def test_none_is_still_the_default_and_leaves_every_gap() -> None:
    aligned = align_to_calendar(_table())

    assert np.isnan(aligned.values[2, 0])
    assert np.isnan(aligned.values[2, 1])


def test_a_fill_is_a_named_choice_and_off_session_rows_still_raise() -> None:
    weekend = Table([dt.date(2024, 4, 6)], ["A"], np.array([[1.0]]))  # a Saturday

    with pytest.raises(TableError, match="has no session"):
        align_to_calendar(weekend, fill="each")
