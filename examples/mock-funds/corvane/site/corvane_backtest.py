"""Corvane's round-5 backtest: a monthly, top-N-universe, capped long-only book, with Quant Toolbox.

Corvane's own code, not the platform's: it builds the prices, the universe, the weights, and the
calendar itself, then hands the prices and weights to `run_backtest`. Every array has one row per
price row: row 0 is the close before the first return (2026-01-02), rows 1.. are the returns' dates.

Conventions, as the book is built here:
- a signal known at the close of bar t is traded ``lag`` bars later (the toolbox default, 1);
- the universe at t is the top ``top_n`` names by ADV known at t, and names with 21 priced bars in
  a row (`has_history`), so a new listing waits a month;
- the book trades on the last session of each month (`rebalance_dates`), and drifts in between;
- costs are 10 bps per unit of one-way turnover, as in the fund's other reports.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from quant_toolbox.research import (
    BacktestResult,
    cap_weights,
    has_history,
    long_only_weights,
    rebalance_dates,
    run_backtest,
    screen,
    top_n_universe,
)

CASH = "CASH_USD"
TOP_N = 100
HISTORY_BARS = 21
COST_BPS = 10.0
LAG = 1


@dataclass(frozen=True)
class Book:
    """The backtest, with the aligned inputs it was run on."""

    dates: list[dt.date]  # one per price row, row 0 first
    prices: np.ndarray  # bars by names, NaN where the name has no price
    weights: np.ndarray  # target weights, bars by names, as built on each row's close
    result: BacktestResult


def prices_from_returns(returns: pd.DataFrame) -> pd.DataFrame:
    """Wealth from simple returns, with a base row of 1.0 one bar before the first return.

    A name has no price before its first return, nor on a bar whose return is missing; the
    toolbox then carries a position through the gap. `wealth` alone would show a missing return as
    no move before a name is listed, so this masks those bars itself.
    """
    base_day = pd.Timestamp(returns.index[0]) - pd.tseries.offsets.BDay(1)
    frame = pd.concat([pd.DataFrame(np.nan, index=[base_day], columns=returns.columns), returns])
    listed = frame.notna().cummax()
    before_listing = (
        listed.shift(-1, fill_value=False) & ~listed
    )  # the bar a listing is priced from
    grown = (1.0 + frame.fillna(0.0)).cumprod()
    return grown.where(frame.notna() | before_listing)


def _align(frame: pd.DataFrame, index: pd.Index, columns: pd.Index) -> pd.DataFrame:
    """The frame on the price rows and names, missing cells left NaN."""
    return frame.reindex(index=index, columns=columns)


def monthly_capped_book(
    returns: pd.DataFrame,
    signal: pd.DataFrame,
    adv: pd.DataFrame,
    *,
    quantiles: int = 5,
    max_weight: float | None = 0.07,
    top_n: int = TOP_N,
    cost_bps: float = COST_BPS,
) -> Book:
    """Run the monthly, top-N, capped long-only book of ``signal`` over ``returns``.

    ``returns`` holds one column per name, without CASH_USD; ``signal`` and ``adv`` are on the
    same names. The signal and ADV for a date are known at that date's close.
    """
    names = [name for name in returns.columns if name != CASH]
    prices = prices_from_returns(returns[names])
    index = prices.index
    sig = _align(signal, index, prices.columns).to_numpy(dtype=float)
    size = _align(adv, index, prices.columns).to_numpy(dtype=float)
    values = prices.to_numpy(dtype=float)
    dates = [pd.Timestamp(day).date() for day in index]
    universe = top_n_universe(size, top_n) & has_history(values, HISTORY_BARS)
    weights = long_only_weights(screen(sig, universe), quantiles)
    if max_weight is not None:
        weights = cap_weights(weights, max_weight)
    flags = rebalance_dates(dates, "M")
    result = run_backtest(values, weights, cost_bps=cost_bps, lag=LAG, rebalance_on=flags)
    return Book(dates=dates, prices=values, weights=weights, result=result)


def fully_invested_cap(weights: np.ndarray, max_weight: float) -> np.ndarray:
    """Clip each row's weights to ``max_weight`` and hand the excess to names still under it.

    The toolbox cap does not redistribute, so a capped equal-weight book can fall below gross 1.
    This repeats clip-then-spread on the names under the cap until none is clipped or every name
    is at the cap. A row whose cap cannot reach gross 1 (``count * max_weight < 1``) is left at
    the cap's total, which is the most a capped long-only book can hold.
    """
    out = np.asarray(weights, dtype=float).copy()
    for row in range(out.shape[0]):
        w = out[row]
        if not np.any(w > 0):
            continue
        for _ in range(out.shape[1] + 1):
            clipped = np.minimum(w, max_weight)
            excess = float(w.sum() - clipped.sum())
            room = (clipped > 0) & (clipped < max_weight)
            if excess <= 1e-15 or not room.any():
                w = clipped
                break
            add = np.where(room, max_weight - clipped, 0.0)
            spread = np.minimum(add, excess * add / add.sum())
            w = clipped + spread
        out[row] = w
    return out


def load_frames(store: Any) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Returns (USD simple returns, quality scores, ADV in USD), each indexed by date.

    ``store`` is a `CorvaneDatasetStore`; the three datasets are read once each.
    """

    def frame(dataset_id: str) -> pd.DataFrame:
        data = store.get(dataset_id)
        return pd.DataFrame(data.columns, index=pd.to_datetime(data.index), dtype=float)

    return frame("px_ret_usd"), frame("scores_quality"), frame("adv_usd")
