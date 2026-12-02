"""Merrow's round-5 pod book: a long-short book at the pod's gross target, with Quant Toolbox.

Merrow's own code. A pod's book is long-short: the top and bottom fifth of its names by a
reversal signal, equally weighted within each leg, then scaled so the absolute weights sum to the
pod's gross target. Arrays have one row per price row: row 0 is the close before the first return.

Conventions, as the book is built here:
- signal: the negative of the trailing 5-day return of each name, known at the close (reversal);
- a signal is traded one bar later (`lag` 1), and the book rebalances every 5 bars;
- costs are 10 bps per unit of one-way turnover;
- the pod's universe is the names it ever holds in `w_pod_NN`; a name needs 20 priced bars.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from quant_toolbox import research
from quant_toolbox.research import (
    BacktestResult,
    has_history,
    long_short_weights,
    run_backtest,
    scale_gross,
    screen,
)

POD_GROSS_TARGET = 2.0  # the pod's gross limit (README: gross 2.0)
QUANTILES = 5
LAG = 1
REBALANCE_EVERY = 5
COST_BPS = 10.0
HISTORY_BARS = 20


def frame(store: Any, dataset_id: str) -> pd.DataFrame:
    """A dataset as a float frame indexed by date."""
    data = store.get(dataset_id)
    return pd.DataFrame(data.columns, index=pd.to_datetime(data.index), dtype=float)


def pod_universe(store: Any, pod: str, columns: pd.Index) -> pd.Series:
    """The names the pod ever holds (any nonzero weight), as a boolean series over ``columns``."""
    weights = frame(store, f"w_{pod}")
    held = (weights != 0.0).any(axis=0)
    return held.reindex(columns, fill_value=False)


def prices_from_returns(returns: pd.DataFrame) -> pd.DataFrame:
    """Quant Toolbox's prices of the returns, with a base row one business day before the first."""
    base_day = pd.Timestamp(returns.index[0]) - pd.tseries.offsets.BDay(1)
    values = research.prices_from_returns(returns.to_numpy(dtype=float))
    return pd.DataFrame(values, index=[base_day, *returns.index], columns=returns.columns)


def reversal_signal(returns: pd.DataFrame, window: int = 5) -> pd.DataFrame:
    """The negative of the trailing ``window``-bar return, known at each close."""
    return -returns.rolling(window).sum()


def pod_book(
    returns: pd.DataFrame,
    signal: pd.DataFrame,
    universe: pd.Series,
    *,
    gross: float = POD_GROSS_TARGET,
) -> tuple[BacktestResult, np.ndarray, pd.DatetimeIndex]:
    """Run one pod's long-short book; return the backtest, its weights, and the price-row dates.

    ``returns`` and ``signal`` are on the same dates and names; ``universe`` marks the pod's names.
    """
    prices = prices_from_returns(returns)
    index = prices.index
    sig = signal.reindex(index=index, columns=prices.columns).to_numpy(dtype=float)
    mask = np.broadcast_to(universe.reindex(prices.columns, fill_value=False).to_numpy(), sig.shape)
    tradable = mask & has_history(prices.to_numpy(dtype=float), HISTORY_BARS)
    weights = scale_gross(long_short_weights(screen(sig, tradable), QUANTILES), gross)
    result = run_backtest(
        prices.to_numpy(dtype=float),
        weights,
        cost_bps=COST_BPS,
        lag=LAG,
        rebalance_every=REBALANCE_EVERY,
    )
    return result, weights, pd.DatetimeIndex(index)
