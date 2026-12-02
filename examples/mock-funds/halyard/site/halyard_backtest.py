"""Halyard's round-5 weekly book: contract-level trend, volatility-sized, with Quant Toolbox.

Halyard's own code. Each listed futures contract is its own instrument, so a contract that is not
yet listed, or has expired, has no price and no weight. The book trades on the last session of each
week (`rebalance_dates`), and in between holds with drift.

Conventions, as the book is built here:
- trend: the sign of a contract's 63-bar price return, known at its close;
- size: `volatility_scale` at 10% annual vol, cap 2.0, 60-bar window, each contract alone;
- universe: a contract needs 61 priced bars in a row (`has_history`), so the 60 returns its
  volatility window needs are all finite, and no contract is traded before then;
- a signal is traded one bar later (`lag` 1); costs are 2 bps per unit of one-way turnover.

Arrays have one row per date. `volatility_scale` on returns gives a value for each return, so its
row i is the scale at price row i + 1; `scale_on_prices` pads it to the price rows.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from quant_toolbox.research import (
    BacktestResult,
    has_history,
    rebalance_dates,
    run_backtest,
    volatility_scale,
)

TARGET_VOL = 0.10
CAP = 2.0
WINDOW = 60
MOMENTUM_BARS = 63
TRADING_DAYS = 252
COST_BPS = 2.0
LAG = 1


def contract_prices(store: Any) -> pd.DataFrame:
    """Each listed contract's settlement price by date: NaN before listing and after expiry."""
    data = store.get("px_contract")
    return pd.DataFrame(data.columns, index=pd.to_datetime(data.index), dtype=float)


def scale_on_prices(prices: pd.DataFrame) -> np.ndarray:
    """`volatility_scale` on the contracts' log returns (as Halyard's served tool), padded so row t
    is the scale at close t."""
    returns = np.log(prices).diff().to_numpy(dtype=float)[1:]
    sized = volatility_scale(returns, TARGET_VOL, TRADING_DAYS, WINDOW, cap=CAP)
    return np.vstack([np.full((1, sized.shape[1]), np.nan), sized])


def expiry_guard(prices: pd.DataFrame, expiries: pd.Series, days: int = 7) -> np.ndarray:
    """True where a contract's expiry is more than ``days`` calendar days after the row's date.

    A weekly book that holds a contract into its expiry is forced out at -30% (the toolbox's
    delisting return; R5-H1). Keeping a contract out once it expires within the coming week closes
    it at a weekly close, while it still has a price.
    """
    expiry = pd.to_datetime(
        expiries.reindex(prices.columns).astype("Int64").astype(str), format="%Y%m%d"
    )
    left = (expiry.to_numpy()[None, :] - prices.index.to_numpy()[:, None]) / np.timedelta64(1, "D")
    return np.asarray(left > days, dtype=bool)


def weekly_book(
    prices: pd.DataFrame, expiries: pd.Series | None = None
) -> tuple[BacktestResult, np.ndarray, np.ndarray]:
    """Run the weekly contract book; return the backtest, its weights, and the weekly flags.

    ``expiries``, when given, keeps each contract out in the week before its expiry
    (`expiry_guard`).
    """
    values = prices.to_numpy(dtype=float)
    trend = np.sign(prices / prices.shift(MOMENTUM_BARS) - 1.0).to_numpy(dtype=float)
    scale = scale_on_prices(prices)
    tradable = has_history(values, WINDOW + 1) & np.isfinite(scale)
    if expiries is not None:
        tradable &= expiry_guard(prices, expiries)
    weights = np.where(tradable, np.nan_to_num(trend) * np.nan_to_num(scale), 0.0)
    flags = rebalance_dates([d.date() for d in prices.index], "W")
    result = run_backtest(values, weights, cost_bps=COST_BPS, lag=LAG, rebalance_on=flags)
    return result, weights, flags
