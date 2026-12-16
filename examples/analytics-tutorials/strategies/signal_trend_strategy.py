"""A trend strategy that reads a signal panel built from the prices: tutorial 8's strategy.

The signal is each asset's trailing return over LOOKBACK bars, known at the close of each bar. The
rule holds the assets whose signal is positive, equally. A signal that reads a later close would be
refused by the contract, so `signals` takes the whole price panel and uses rows up to b + 1 for
bar b.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from quant_toolbox.strategies import History, Limits, Strategy

LOOKBACK = 20


def signals(prices: NDArray[np.float64]) -> dict[str, NDArray[np.float64]]:
    """The trailing return at each bar's close: row b uses prices up to row b + 1, no later."""
    panel = np.full((prices.shape[0] - 1, prices.shape[1]), np.nan)
    panel[LOOKBACK - 1 :] = prices[LOOKBACK:] / prices[: prices.shape[0] - LOOKBACK] - 1.0
    return {"trend": panel}


def rule(history: History) -> NDArray[np.float64]:
    """Equal weight on the assets whose trailing return is positive; cash when none is."""
    trend = history.extra["trend"][-1]
    up = np.isfinite(trend) & (trend > 0.0)
    weights: NDArray[np.float64] = np.zeros(up.shape)
    count = int(up.sum())
    if count:
        weights[up] = 1.0 / count
    return weights


STRATEGY = Strategy(
    name="signal_trend",
    version="1.0.0",
    rule=rule,
    params={},
    limits=Limits(long_only=True, gross=1.0),
    convention=(
        f"Equal weight on assets with a positive {LOOKBACK}-bar trailing return; cash otherwise."
    ),
    warmup=LOOKBACK,
)

__all__ = ["STRATEGY", "signals"]
