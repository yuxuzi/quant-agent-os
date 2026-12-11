"""Facts about returns that suggest carried-forward prices: exact zero runs, and closed weekdays.

These are facts, not warnings: the caller words them. The figures are never changed by a check.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

RUN = 3  # this many exact zero returns in a row suggest a carried-forward price
SHARE = 0.05  # or more than this share of a window, if there are at least two of them
# Or more than this share and well beyond what rounding gives: missing values written as 0,
# scattered (census round 1.1c).
SCATTERED_SHARE = 0.01
DECIMALS = 8  # returns rounded to this many decimals or fewer can be exactly zero by rounding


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


def _rounding_zeros(values: Sequence[float]) -> float:
    """How many exact zeros rounding alone would give: none for unrounded returns.

    Returns rounded to a step q (0.0001 for four decimals) land on zero about n * q / (sqrt(2 pi) *
    sd) times, the normal density at zero times the step.
    """
    moved = [value for value in values if value == value and value != 0.0]
    if len(moved) < 2:
        return 0.0
    step = next(
        (
            10.0**-places
            for places in range(DECIMALS + 1)
            if all(abs(value * 10**places - round(value * 10**places)) < 1e-6 for value in moved)
        ),
        0.0,
    )
    mean = sum(moved) / len(moved)
    sd = math.sqrt(sum((value - mean) ** 2 for value in moved) / (len(moved) - 1))
    return len(values) * step / (math.sqrt(2.0 * math.pi) * sd) if sd > 0.0 else 0.0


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
    for asset, values in assets.items():
        count, longest = _zero_runs(values)
        scattered = count >= 2 and (
            count > SHARE * len(values)
            or (
                count > SCATTERED_SHARE * len(values)
                and count > 3.0 * _rounding_zeros(values) + 2.0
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
