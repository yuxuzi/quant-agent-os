"""CRO at Harcourt Balanced (multi-asset): board stress pack with named windows and custom shocks.

Quirks: four assets (equity, long bonds, high yield, gold) on business days 2007 to 2024; gold has
no history before 2010 and no custom shock in the board's table; a second, short history starts in
2015, so most named windows are not covered. Every name and number is generated.
"""

from __future__ import annotations

import datetime as dt
import math
from itertools import pairwise
from pathlib import Path

import numpy as np
from _harness import Outcome

from quant_toolbox.risk import (
    SCENARIOS,
    historical_stress,
    scenario_shocks,
    simulated_returns,
    stress_return,
)

WEIGHTS = np.array([0.45, 0.30, 0.15, 0.10])  # equity, long bonds, high yield, gold
BOARD_SHOCK = np.array([-0.25, 0.04, -0.12, 0.05])  # the board's custom shock per asset
GOLD_FROM = dt.date(2010, 1, 4)
MAX_GAP = 5  # calendar days between bars inside a covered window, as the toolbox documents


def _business_days(first: dt.date, last: dt.date) -> list[dt.date]:
    stop = (last + dt.timedelta(days=1)).isoformat()
    days = np.arange(first.isoformat(), stop, dtype="datetime64[D]")
    weekdays = days[(days.astype(int) + 4) % 7 < 5]
    return [day.astype(object) for day in weekdays]


def _window_rows(days: list[dt.date], start: dt.date, end: dt.date) -> list[int] | None:
    """Rows dated after start up to end; None when the dates do not cover it (documented rule)."""
    if days[0] > start or days[-1] < end:
        return None
    before = [i for i, day in enumerate(days) if day <= start][-1]
    after = next(i for i, day in enumerate(days) if day >= end)
    span = days[before : after + 1]
    if any((b - a).days > MAX_GAP for a, b in pairwise(span)):
        return None
    return [i for i, day in enumerate(days) if start < day <= end]


def run(out: Path) -> Outcome:
    """Board stress pack: custom shock, named windows by hand, a short history, and refusals."""
    rng = np.random.default_rng(8)
    o = Outcome()
    days = _business_days(dt.date(2007, 1, 1), dt.date(2024, 12, 31))
    vols = np.array([0.010, 0.005, 0.006, 0.010])
    returns = rng.normal(0.0002, 1.0, (len(days), 4)) * vols
    returns[np.array([day < GOLD_FROM for day in days]), 3] = np.nan

    o.close(
        "custom shock stress = sum(w * shock)",
        stress_return(WEIGHTS, BOARD_SHOCK),
        float(WEIGHTS @ BOARD_SHOCK),
    )

    got_all = historical_stress(WEIGHTS, days, returns)
    wants: dict[str, float] = {}
    for name, window in SCENARIOS.items():
        rows = _window_rows(days, *window)
        got = got_all[name]
        if rows is None:
            o.true(f"{name} is not covered", got is None, repr(got))
            continue
        block = np.nan_to_num(returns[rows])
        wants[name] = float(WEIGHTS @ (np.prod(1.0 + block, axis=0) - 1.0))
        o.close(f"{name} book return", got if got is not None else math.nan, wants[name])
    worst = min(wants, key=lambda k: wants[k])
    worst_got = min((v, k) for k, v in got_all.items() if v is not None)
    o.true(
        "worst window by hand is the toolbox's worst",
        worst_got[1] == worst,
        f"{worst_got[1]} vs {worst}",
    )
    o.close("worst historical window", worst_got[0], wants[worst])

    lehman = SCENARIOS["Lehman (Sep-Oct 2008)"]
    shocks = scenario_shocks(days, returns, *lehman)
    rows = _window_rows(days, *lehman)
    assert shocks is not None and rows is not None
    lehman_shocks = np.prod(1.0 + np.nan_to_num(returns[rows]), axis=0) - 1.0
    o.close(
        "Lehman per-asset shocks equal the hand window",
        float(np.max(np.abs(shocks - lehman_shocks))),
        0.0,
        abs_=1e-12,
    )
    o.true(
        "gold's Lehman shock is 0 (no data, counted as no move)",
        shocks[3] == 0.0,
        repr(float(shocks[3])),
    )

    short_days = [day for day in days if day >= dt.date(2015, 1, 1)]
    short_returns = returns[len(days) - len(short_days) :]
    short = historical_stress(WEIGHTS, short_days, short_returns)
    pre_2015 = [name for name, (start, _) in SCENARIOS.items() if start < dt.date(2015, 1, 1)]
    o.true(
        "pre-2015 windows are None, not shortened", all(short[name] is None for name in pre_2015)
    )
    o.true("the COVID window is covered on 2015 data", short["COVID crash (2020)"] is not None)

    sim = simulated_returns(WEIGHTS, short_returns)
    o.close(
        "simulated returns = returns @ weights",
        float(np.max(np.abs(sim - short_returns @ WEIGHTS))),
        0.0,
        abs_=1e-12,
    )

    o.refuses(
        "a shock for an asset not in the book",
        lambda: stress_return(WEIGHTS, BOARD_SHOCK[:3]),
        (ValueError,),
        mentions="shock",
    )
    o.refuses(
        "a window that ends before it starts",
        lambda: historical_stress(
            WEIGHTS, days, returns, {"Typo": (dt.date(2008, 10, 10), dt.date(2008, 9, 12))}
        ),
        (ValueError,),
        mentions="ends after it starts",
    )

    o.finding(
        "gold has no data before 2010; the Lehman book return counts its missing returns as 0 with "
        f"no warning, giving {got_all['Lehman (Sep-Oct 2008)']:.6f}; documented as 'counts as 0', "
        "but a board pack cannot tell a zero move from a missing asset"
    )
    o.finding(
        "historical_stress on the 2015 history returns None for "
        f"{sum(v is None for v in short.values())} of "
        f"{len(short)} named windows, with no reason given"
    )
    return o
