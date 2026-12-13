"""The numpy core of comparing two sources, shared by `source_mismatch` and `quality.frame.compare`.

A cell is equal when both sides are blank, or when ``abs(right - left) <= atol + rtol * abs(left)``
(numpy's `isclose` rule, without its treatment of infinities, so an infinite value never matches).
A blank on one side only is a missing cell. `cell_kinds` classifies the cells of two aligned
matrices by that rule, and `neighbours` gives the other side's values one date later and earlier,
which the lag cause reads. The cause tests themselves are in `quality._causes`. Nothing here reads
a frame: callers pass arrays.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence

import numpy as np

from quant_toolbox._types import FloatArray

EQUAL = "equal"
DIFFER = "differ"
MISSING_LEFT = "missing_left"
MISSING_RIGHT = "missing_right"
KINDS = (EQUAL, DIFFER, MISSING_LEFT, MISSING_RIGHT)


def close(left: FloatArray, right: FloatArray, atol: float, rtol: float) -> np.ndarray:
    """Whether each right value is equal to its left, by ``abs(right - left) <= atol + rtol *
    abs(left)`` on finite values. NaN, and an infinity on either side, is never equal: the same
    infinity is not a match, and ``rtol`` times an infinity would otherwise let it pass."""
    with np.errstate(invalid="ignore", over="ignore"):
        within = np.abs(right - left) <= atol + rtol * np.abs(left)
    finite = np.isfinite(left) & np.isfinite(right)
    return np.asarray(finite & within, dtype=bool)


def cell_kinds(left: FloatArray, right: FloatArray, atol: float, rtol: float) -> np.ndarray:
    """Each cell's kind (one of ``KINDS``) for two aligned arrays of the same shape.

    Two blanks are equal; a blank on one side only is a missing cell on that side; otherwise the
    cell is equal when `close` says so, and differs when it does not.
    """
    left_blank = np.isnan(left)
    right_blank = np.isnan(right)
    equal = close(left, right, atol, rtol)
    return np.select(
        [left_blank & right_blank, left_blank, right_blank, equal],
        [EQUAL, MISSING_LEFT, MISSING_RIGHT, EQUAL],
        default=DIFFER,
    ).astype(object)


def neighbours(
    dates: Sequence[dt.date], values: FloatArray, overlap: Sequence[dt.date]
) -> tuple[FloatArray, FloatArray]:
    """The values one date later and one date earlier in their own dates, for each date of
    ``overlap``: rows by columns, NaN where there is no such date.

    ``dates`` may be unsorted; a repeated date reads its last row, as `source_mismatch` does. Each
    date of ``overlap`` must be one of ``dates``.
    """
    unique = sorted(set(dates))
    last = {day: index for index, day in enumerate(dates)}
    ordered = values[[last[day] for day in unique]]
    position = {day: index for index, day in enumerate(unique)}
    later = np.full((len(overlap), values.shape[1]), np.nan)
    earlier = np.full((len(overlap), values.shape[1]), np.nan)
    for row, day in enumerate(overlap):
        index = position[day]
        if index + 1 < len(unique):
            later[row] = ordered[index + 1]
        if index > 0:
            earlier[row] = ordered[index - 1]
    return later, earlier
