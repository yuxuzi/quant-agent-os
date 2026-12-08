"""Data engineer at Netherby Small Cap: a tradable universe with delistings and history screens.

Quirks: a name that lists at bar 20 (no returns before), a name that delists after bar 35 (returns
stop), a name with only 3 months of history, and a missing return in the middle of a name's life
(a price gap that is bridged when returns resume). Every name and number is generated.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from _harness import Outcome
from numpy.typing import NDArray

from quant_toolbox.research import (
    DELISTING_RETURN,
    cap_weights,
    has_history,
    market_returns,
    prices_from_returns,
    screen,
    top_n_universe,
)

FloatArray = NDArray[np.float64]
BARS, NAMES, TOP, HISTORY = 60, 30, 12, 12


def np_prices(returns: FloatArray) -> FloatArray:
    """Wealth index from 1 at the close before each name's first return; a missing return is a
    missing price; the level carries on when returns resume; nothing after the last return."""
    bars, names = returns.shape
    out = np.full((bars + 1, names), np.nan)
    for a in range(names):
        finite = np.isfinite(returns[:, a])
        if not finite.any():
            continue
        first = int(np.argmax(finite))
        last = int(bars - 1 - np.argmax(finite[::-1]))
        level = 1.0
        out[first, a] = level
        for j in range(first, last + 1):
            if finite[j]:
                level *= 1.0 + returns[j, a]
                out[j + 1, a] = level
    return out


def np_market(prices: FloatArray, delisting: float) -> FloatArray:
    """Row t: equal weight over names priced at row t - 1; a name that stops earns the delisting."""
    out = np.full(prices.shape[0], np.nan)
    for t in range(1, prices.shape[0]):
        held = np.isfinite(prices[t - 1])
        if not held.any():
            continue
        after = prices[t, held]
        ret = np.where(np.isfinite(after), after / prices[t - 1, held] - 1.0, delisting)
        out[t] = float(ret.mean())
    return out


def np_top_n(values: FloatArray, n: int) -> NDArray[np.bool_]:
    """The n largest finite values per bar, earlier column first on ties."""
    out = np.zeros(values.shape, dtype=bool)
    for t, row in enumerate(values):
        valid = np.flatnonzero(np.isfinite(row))
        order = valid[np.argsort(-row[valid], kind="stable")]
        out[t, order[:n]] = True
    return out


def np_history(prices: FloatArray, bars: int) -> NDArray[np.bool_]:
    """True at (t, a) when each of the last ``bars`` prices, ending at t, is finite."""
    out = np.zeros(prices.shape, dtype=bool)
    for t in range(bars - 1, prices.shape[0]):
        out[t] = np.isfinite(prices[t - bars + 1 : t + 1]).all(axis=0)
    return out


def same_array(o: Outcome, name: str, got: FloatArray, want: FloatArray) -> None:
    """NaN in the same places, and the same values to 1e-12."""
    o.true(f"{name}: NaN in the same places", np.array_equal(np.isnan(got), np.isnan(want)))
    both = np.isfinite(got) & np.isfinite(want)
    o.close(f"{name}: max abs error", float(np.max(np.abs(got[both] - want[both]))), 0.0)


def run(out: Path) -> Outcome:
    """A tradable universe from returns with a delisting, a late listing, and a short history."""
    rng = np.random.default_rng(14)  # seed = scenario number
    o = Outcome()

    returns = rng.normal(0.005, 0.04, (BARS, NAMES))
    returns[:20, 0] = np.nan  # lists at bar 20
    returns[36:, 1] = np.nan  # delists after bar 35
    returns[:57, 2] = np.nan  # three months of history
    returns[25, 3] = np.nan  # a missing return, bridged when returns resume
    clean = returns.copy()
    clean[25, 3] = 0.0  # the market check needs no gap, which it reads as a delisting

    o.close("DELISTING_RETURN", DELISTING_RETURN, -0.3)
    prices = prices_from_returns(returns)
    same_array(o, "prices_from_returns (listing, delisting, gap)", prices, np_prices(returns))
    prices_clean = prices_from_returns(clean)
    same_array(
        o,
        "market_returns, default delisting (bars 1 on)",
        market_returns(prices_clean)[1:],
        np_market(prices_clean, -0.3)[1:],
    )
    same_array(
        o,
        "market_returns, delisting -0.5 (bars 1 on)",
        market_returns(prices_clean, -0.5)[1:],
        np_market(prices_clean, -0.5)[1:],
    )
    o.close(
        "market_returns row 0 is 0 (documented: no previous close)",
        float(market_returns(prices_clean)[0]),
        0.0,
    )
    stop = int(np.flatnonzero(np.isfinite(prices_clean[:, 1]))[-1]) + 1  # first row with no price
    with_exit = market_returns(prices_clean)[stop]
    o.close(
        "delisting return enters the market at the row the price stops",
        float(with_exit),
        float(np_market(prices_clean, -0.3)[stop]),
    )

    rng2 = np.random.default_rng(140)
    shares = rng2.lognormal(15.0, 0.6, NAMES)
    mcap = prices * shares  # market cap known at each close
    top = top_n_universe(mcap, TOP)
    same_array(o, "top_n_universe (as float)", top.astype(float), np_top_n(mcap, TOP).astype(float))
    history = has_history(prices, HISTORY)
    same_array(
        o,
        "has_history 12 bars (as float)",
        history.astype(float),
        np_history(prices, HISTORY).astype(float),
    )
    three = has_history(prices, 3)
    o.true(
        "three-month name is tradable on the last two closes only",
        np.flatnonzero(three[:, 2]).tolist() == [BARS - 1, BARS],
        str(np.flatnonzero(three[:, 2]).tolist()),
    )
    universe = top & history
    o.true("delisted name leaves the universe", not universe[BARS - 3 :, 1].any())

    screened = screen(mcap, universe)
    same_array(o, "screen to universe", screened, np.where(universe, mcap, np.nan))

    raw = np.where(universe, mcap, 0.0)
    total = raw.sum(axis=1, keepdims=True)
    weights = np.divide(raw, total, out=np.zeros_like(raw), where=total > 0)  # no names, no weights
    traded = total[:, 0] > 0
    o.true(
        "cap weights sum to 1 per date with a universe",
        np.allclose(weights[traded].sum(axis=1), 1.0),
    )
    o.close(
        "bars with an empty universe", float((~traded).sum()), float(np.sum(~universe.any(axis=1)))
    )
    o.true("uncapped weights are unchanged", np.array_equal(cap_weights(weights, 1.0), weights))
    capped = cap_weights(weights, 0.09)
    same_array(o, "cap_weights at 9%", capped, np.clip(weights, -0.09, 0.09))
    o.close(
        "capped gross on the lowest bar with a universe",
        float(np.abs(capped[traded]).sum(axis=1).min()),
        float(np.clip(weights[traded], -0.09, 0.09).sum(axis=1).min()),
    )

    o.refuses(
        "top_n_universe with n=0", lambda: top_n_universe(mcap, 0), (ValueError,), mentions="n"
    )
    return o
