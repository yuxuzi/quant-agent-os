"""`Successor` and `join_successors`: an asset's old id joins its new id, chains join, and a
conflict or a name that is not a column is refused."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pytest

from quant_toolbox.data import Successor, Table, TableError, join_successors

DAYS = [dt.date(2024, 1, d) for d in (2, 3, 4, 5, 8)]


def table(columns: list[str], rows: list[list[float]]) -> Table:
    return Table(DAYS, columns, np.array(rows, dtype=np.float64))


def succ(old: str, new: str) -> Successor:
    return Successor(old, new, dt.date(2024, 1, 4))


def test_the_old_values_move_into_the_new_column_and_the_old_column_goes() -> None:
    nan = np.nan
    before = table(
        ["OLD", "KEEP", "NEW"], [[1, 9, nan], [2, 9, nan], [nan, 9, 3], [nan, 9, 4], [nan, 9, 5]]
    )
    joined = join_successors(before, [succ("OLD", "NEW")])
    assert joined.columns == ["KEEP", "NEW"]
    assert joined.dates == DAYS
    np.testing.assert_array_equal(joined.column("NEW"), [1, 2, 3, 4, 5])
    np.testing.assert_array_equal(joined.column("KEEP"), [9, 9, 9, 9, 9])


def test_the_new_id_keeps_its_position_and_the_old_column_is_removed() -> None:
    nan = np.nan
    before = table(["A", "OLD", "B", "NEW"], [[1, 1, 7, nan]] * 2 + [[2, nan, 7, 3]] * 3)
    joined = join_successors(before, [succ("OLD", "NEW")])
    assert joined.columns == ["A", "B", "NEW"]


def test_a_chain_joins_into_its_last_id() -> None:
    nan = np.nan
    before = table(
        ["A", "B", "C"],
        [[1, nan, nan], [2, nan, nan], [nan, 3, nan], [nan, 4, nan], [nan, nan, 5]],
    )
    joined = join_successors(before, [succ("A", "B"), succ("B", "C")])
    assert joined.columns == ["C"]
    np.testing.assert_array_equal(joined.column("C"), [1, 2, 3, 4, 5])


def test_equal_values_where_both_ids_have_one_are_joined_without_complaint() -> None:
    nan = np.nan
    before = table(["OLD", "NEW"], [[1, 1], [2, 2], [3, 3], [nan, 4], [nan, 5]])
    joined = join_successors(before, [succ("OLD", "NEW")])
    np.testing.assert_array_equal(joined.column("NEW"), [1, 2, 3, 4, 5])


def test_values_that_differ_on_a_shared_date_are_refused_naming_the_date_and_both_ids() -> None:
    nan = np.nan
    before = table(["OLD", "NEW"], [[1, nan], [2, 2], [3, 3.5], [nan, 4], [nan, 5]])
    with pytest.raises(TableError) as refused:
        join_successors(before, [succ("OLD", "NEW")])
    message = str(refused.value)
    assert "2024-01-04" in message and "OLD" in message and "NEW" in message
    assert "2024-01-02" not in message  # the first date that differs, not the first shared one


def test_a_successor_naming_a_missing_column_is_refused() -> None:
    before = table(["OLD", "NEW"], [[1, 1]] * 5)
    with pytest.raises(TableError, match="'GONE', which is not a column"):
        join_successors(before, [succ("GONE", "NEW")])
    with pytest.raises(TableError, match="'MISSING', which is not a column"):
        join_successors(before, [succ("OLD", "MISSING")])


def test_a_loop_of_successors_is_refused() -> None:
    before = table(["A", "B"], [[1, 1]] * 5)
    with pytest.raises(TableError, match="loop"):
        join_successors(before, [succ("A", "B"), succ("B", "A")])


def test_an_id_with_two_successors_is_refused() -> None:
    before = table(["A", "B", "C"], [[1, 1, 1]] * 5)
    with pytest.raises(TableError, match="two successors"):
        join_successors(before, [succ("A", "B"), succ("A", "C")])


def test_a_successor_must_name_two_different_ids() -> None:
    with pytest.raises(TableError, match="two different ids"):
        Successor("A", "A", dt.date(2024, 1, 4))


def test_no_successors_leaves_the_table_as_it_was() -> None:
    before = table(["A", "B"], [[1, 2]] * 5)
    joined = join_successors(before, [])
    assert joined.columns == ["A", "B"]
    np.testing.assert_array_equal(joined.values, before.values)
