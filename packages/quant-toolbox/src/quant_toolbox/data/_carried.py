"""Facts about returns that suggest carried-forward prices: exact zero runs, and closed weekdays.

These are facts, not warnings: the caller words them. The figures are never changed by a check.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from quant_toolbox._zeros import SCATTERED_SHARE, closure_rows, rounding_zeros

RUN = 3  # this many exact zero returns in a row suggest a carried-forward price
SHARE = 0.05  # or more than this share of a window, if there are at least two of them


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


def _runs(values: Sequence[float], shut: Sequence[bool]) -> tuple[int, int, int]:
    """The count of exact zero returns not on a closure, the longest run of exact zeros in a row
    that includes at least one of them (a run wholly on closures is a market's holiday), and the
    count of every exact zero."""
    count, longest, every = 0, 0, 0
    run, counted = 0, False
    for value, closed in zip(values, shut, strict=True):
        if value == 0.0:
            run += 1
            every += 1
            if not closed:
                count += 1
                counted = True
            continue
        if counted:
            longest = max(longest, run)
        run, counted = 0, False
    if counted:
        longest = max(longest, run)
    return count, longest, every


def _closed_dates(columns: Sequence[Sequence[float]]) -> list[bool]:
    """Per date, whether its exact zeros are a market closure (`_zeros.closure_rows`).

    Empty unless the columns share one length, since a row is then the same date in each.
    """
    if not columns or any(len(values) != len(columns[0]) for values in columns):
        return []
    zero = np.array([[value == 0.0 for value in values] for values in columns], dtype=bool).T
    return [bool(flag) for flag in closure_rows(zero)]


def carried_forward(
    assets: Mapping[str, Sequence[float]], dates: Sequence[dt.date] | None = None
) -> CarriedForward:
    """The carried-forward facts in ``assets``' returns, one list per asset.

    An asset is flagged when it has a run of `RUN` exact zero returns, or at least two exact zero
    returns that are more than `SHARE` of its window, or more than `SCATTERED_SHARE` and well beyond
    what rounding gives. Zeros on a market closure (`_zeros.closure_rows`) are true: a run or a
    share made only of them is not flagged, and the scattered count leaves them out, since a
    computed return is almost never exactly zero and scattered zeros are usually missing values
    written as 0. A flagged asset's count leaves out its closure zeros, which are true. A weekday
    on which every asset's return is exactly zero is a closed day; it is checked only when
    ``dates`` (one per return) are given.
    """
    flagged: list[ZeroRuns] = []
    columns = list(assets.values())
    shut = _closed_dates(columns)
    for asset, values in assets.items():
        flags = shut or [False] * len(values)
        count, longest, every = _runs(values, flags)
        # A large share of zeros counts the closures too, once one zero falls on an open day (a
        # price carried over a holiday and beyond); scattered zeros count open days only, since a
        # market's holidays are true zeros.
        common = count >= 1 and every >= 2 and every > SHARE * len(values)
        scattered = count >= 2 and (
            count > SCATTERED_SHARE * len(values) and count > 3.0 * rounding_zeros(values) + 2.0
        )
        if values and (longest >= RUN or common or scattered):
            flagged.append(ZeroRuns(asset, count, len(values), longest))
    closed: list[dt.date] = []
    if dates is not None and columns and all(len(values) == len(dates) for values in columns):
        closed = [
            day
            for index, day in enumerate(dates)
            if day.weekday() < 5 and all(values[index] == 0.0 for values in columns)
        ]
    return CarriedForward(assets=flagged, closed_days=closed)
