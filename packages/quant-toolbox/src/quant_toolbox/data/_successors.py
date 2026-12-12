"""Identifier changes: an asset that changed its id is one column once its values are joined.

A table's columns are asset ids. When an asset changes its id, the old and the new column hold the
same asset's values for different dates. `join_successors` moves each old column's values into its
new column, so the asset has one history, and removes the old column.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from quant_toolbox._types import FloatArray
from quant_toolbox.data._tables import Table, TableError

TIE = 1e-12  # two values for one date are the same asset's when they differ by no more than this


@dataclass(frozen=True)
class Successor:
    """Asset ``old`` changed its identifier to ``new`` on ``on``: its values move into ``new``.

    ``on`` is the first date under the new id. The join moves every value either id has, so ``on``
    records when the change took effect; it does not decide which values move.
    """

    old: str
    new: str
    on: dt.date

    def __post_init__(self) -> None:
        if not self.old or not self.new or self.old == self.new:
            raise TableError(
                f"A successor names two different ids, not {self.old!r} and {self.new!r}."
            )


def merge_identifiers(
    names: Sequence[str],
    dates: Sequence[dt.date],
    values: FloatArray,
    pairs: Sequence[tuple[str, str]],
) -> tuple[list[str], FloatArray]:
    """The surviving columns, and their values, after each old id's values move into its new id.

    A chain (A to B, B to C) joins into C: every old id ends in its last new id. Where a
    destination and a moved column both have a value on a date they must agree within `TIE`;
    the first disagreement is refused, naming that date and both ids. A name that is not a column,
    an id with two successors, and a loop are refused too.
    """
    listed = list(names)
    if len(set(listed)) != len(listed):
        raise TableError("Column names must be unique to join identifiers.")
    target: dict[str, str] = {}
    for old, new in pairs:
        for name in (old, new):
            if name not in listed:
                raise TableError(
                    f"A successor names {name!r}, which is not a column; the columns are "
                    f"{', '.join(listed)}."
                )
        if old in target and target[old] != new:
            raise TableError(f"{old!r} has two successors, {target[old]!r} and {new!r}; name one.")
        target[old] = new

    def final(name: str) -> str:
        walked = [name]
        while walked[-1] in target:
            walked.append(target[walked[-1]])
            if walked.count(walked[-1]) > 1:
                raise TableError(f"The successors loop: {' -> '.join(walked)}.")
        return walked[-1]

    position = {name: index for index, name in enumerate(listed)}
    merged = np.array(values, dtype=np.float64, copy=True)
    for old in listed:
        if old not in target:
            continue
        new = final(old)
        moved = values[:, position[old]]
        kept = merged[:, position[new]]
        both = np.isfinite(moved) & np.isfinite(kept)
        clash = both & (np.abs(moved - kept) > TIE)
        if clash.any():
            rows = [int(index) for index in np.flatnonzero(clash)]
            row = min(rows, key=lambda index: dates[index])
            raise TableError(
                f"{old} and {new} both have a value on {dates[row]}, {moved[row]:g} and "
                f"{kept[row]:g}; an asset's values must agree where both ids have one."
            )
        fill = np.isfinite(moved) & ~np.isfinite(kept)
        merged[fill, position[new]] = moved[fill]
    survivors = [name for name in listed if name not in target]
    columns = [position[name] for name in survivors]
    return survivors, merged[:, columns]


def join_successors(table: Table, successors: Sequence[Successor]) -> Table:
    """``table`` with each successor's old column joined into its new column, and removed.

    The new id is kept where it was, and its column takes the old column's values on the dates
    the new column has none. A chain joins into its last id. Refused with a `TableError` when a
    successor names a column the table does not have, when two columns both have a value on a
    date and differ (the first such date and both ids are named), or when ids loop.
    """
    names, values = merge_identifiers(
        table.columns,
        table.dates,
        table.values,
        [(successor.old, successor.new) for successor in successors],
    )
    return Table(table.dates, names, values)
