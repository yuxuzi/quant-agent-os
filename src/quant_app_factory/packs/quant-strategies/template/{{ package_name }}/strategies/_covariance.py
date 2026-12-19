"""Shared by the optimising strategies: the usable assets of a window and their covariance."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from quant_toolbox.strategies import History, StrategyError

FloatArray = NDArray[np.float64]


def usable_window(
    history: History, lookback: int, name: str
) -> tuple[FloatArray, NDArray[np.bool_], int]:
    """The covariance of the last ``lookback`` returns of the assets that have all of them.

    Returns ``(covariance, usable, bar)``: the sample covariance (ddof 1) of the usable assets,
    a boolean mask over all assets, and the bar index. An asset with a missing return in the
    window is not usable and gets weight 0. Raises `StrategyError` on too little history.
    """
    bar = history.returns.shape[0] - 1
    if lookback < 3:
        raise StrategyError(f"{name} bar {bar}: lookback must be at least 3; got {lookback}.")
    if history.returns.shape[0] < lookback:
        raise StrategyError(
            f"{name} bar {bar}: needs {lookback} bars of returns, has {history.returns.shape[0]}."
        )
    window = history.returns[-lookback:]
    usable: NDArray[np.bool_] = np.asarray(np.isfinite(window).all(axis=0), dtype=np.bool_)
    if not usable.any():
        raise StrategyError(f"{name} bar {bar}: no asset has a full window of {lookback} returns.")
    covariance: FloatArray = np.atleast_2d(np.cov(window[:, usable], rowvar=False, ddof=1))
    return covariance, usable, bar
