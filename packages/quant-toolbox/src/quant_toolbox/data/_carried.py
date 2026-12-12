"""Facts about returns that suggest carried-forward prices: exact zero runs, and closed weekdays.

These are facts, not warnings: the caller words them. The figures are never changed by a check.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from quant_toolbox._zeros import SCATTERED_SHARE, rounding_zeros

RUN = 3  # this many exact zero returns in a row suggest a carried-forward price
SHARE = 0.05  # or more than this share of a window, if there are at least two of them
# A date on which this share of the assets (and at least two) are exactly zero together is a market
# closure, not carried-forward prices: it is left out of the counts and runs (census R-7). The same
# share `quality`'s zeros-for-missing check uses.
CLOSURE_SHARE = 0.25
# A run of exact zeros this long is stale whatever the other assets do, as `quality`'s stale_run
# is: a closure's zeros are left out only when they are shorter than this (census 1.1d, R-7).
STALE_RUN = 5


@dataclass(frozen=True)
class ZeroRuns:
    """An asset whose exact zero returns suggest carried-forward prices."""

    asset: str
    zero_returns: int  # exact zero returns in the window
    window: int  # returns in the window
    longest_run: int  # the most exact zero returns in a row


@dataclass(frozen=True)
class CarriedForward:
    """What the returns show: the assets flagged, and the weekdays on which every asset is zero."""

    assets: list[ZeroRuns] = field(default_factory=list)
    closed_days: list[dt.date] = field(default_factory=list)


def _zero_runs(values: Sequence[float]) -> tuple[int, int]:
    """The count of exact zero returns, and the longest run of them in a row."""
    count, longest, run = 0, 0, 0
    for value in values:
        if value == 0.0:
            count += 1
            run += 1
            longest = max(longest, run)
        else:
            run = 0
    return count, longest


def _closures(columns: Sequence[Sequence[float]]) -> list[bool]:
    """Per row, whether at least `CLOSURE_SHARE` of the columns (and two) are exactly zero together.

    Empty unless the columns share one length, since a row is then the same date in each.
    """
    if not columns or any(len(values) != len(columns[0]) for values in columns):
        return []
    need = max(2, math.ceil(CLOSURE_SHARE * len(columns)))
    return [
        sum(1 for values in columns if values[row] == 0.0) >= need for row in range(len(columns[0]))
    ]


def _closure_zeros(values: Sequence[float], shut: Sequence[bool]) -> list[float]:
    """``values`` with the exact zeros on closure rows blanked, except in a stale run of zeros."""
    long_run = [False] * len(values)
    start = 0
    for end in range(len(values) + 1):
        if end == len(values) or values[end] != 0.0:
            if end - start >= STALE_RUN:
                long_run[start:end] = [True] * (end - start)
            start = end + 1
    return [
        math.nan if closed and value == 0.0 and not kept else value
        for value, closed, kept in zip(values, shut, long_run, strict=True)
    ]


def carried_forward(
    assets: Mapping[str, Sequence[float]], dates: Sequence[dt.date] | None = None
) -> CarriedForward:
    """The carried-forward facts in ``assets``' returns, one list per asset.

    An asset is flagged when it has a run of `RUN` exact zero returns, or at least two exact zero
    returns that are more than `SHARE` of its window, or more than `SCATTERED_SHARE` and well beyond
    what rounding gives: a computed return is almost never exactly zero, so scattered zeros are
    usually missing values written as 0. A weekday on which every
    asset's return is exactly zero is a closed day; it is checked only when ``dates`` (one per
    return) are given.
    """
    flagged: list[ZeroRuns] = []
    closures = _closures(list(assets.values()))
    for asset, values in assets.items():
        shut = closures or [False] * len(values)
        count, longest = _zero_runs(_closure_zeros(values, shut))
        scattered = count >= 2 and (
            count > SHARE * len(values)
            or (
                count > SCATTERED_SHARE * len(values) and count > 3.0 * rounding_zeros(values) + 2.0
            )
        )
        if values and (longest >= RUN or scattered):
            flagged.append(ZeroRuns(asset, count, len(values), longest))
    columns = list(assets.values())
    closed: list[dt.date] = []
    if dates is not None and columns and all(len(values) == len(dates) for values in columns):
        closed = [
            day
            for index, day in enumerate(dates)
            if day.weekday() < 5 and all(values[index] == 0.0 for values in columns)
        ]
    return CarriedForward(assets=flagged, closed_days=closed)
