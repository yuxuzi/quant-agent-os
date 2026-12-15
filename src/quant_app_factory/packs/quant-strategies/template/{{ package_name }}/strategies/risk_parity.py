"""Equal risk contributions, long only and fully invested, by scipy's SLSQP.

The risk contribution of asset i is w_i (C w)_i. The solver minimises the squared gaps between
the shares of total variance, and a result that is not within 1e-7 of equal is refused by name.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
from numpy.typing import NDArray
from quant_toolbox.strategies import History, Limits, Strategy, StrategyError
from scipy.optimize import minimize

Matrix = NDArray[np.float64]
Vector = NDArray[np.float64]

__all__ = ["STRATEGY", "risk_parity", "risk_parity_weights"]

_EQUAL = 1e-7  # each asset's share of variance must be this close to 1 / n, or it is refused


def risk_parity_weights(cov: Matrix, *, bar: int = -1) -> Vector:
    """Long-only weights summing to 1 whose variance shares are all 1 / n, from covariance ``cov``."""
    n = cov.shape[0]

    def gaps(w: Vector) -> Vector:
        contribution = w * (cov @ w)
        total = float(w @ cov @ w)
        return np.asarray(contribution / total - 1.0 / n, dtype=np.float64)

    def objective(w: Vector) -> float:
        return float(np.sum(gaps(w) ** 2))

    result = minimize(
        objective,
        np.full(n, 1.0 / n),
        method="SLSQP",
        bounds=[(0.0, 1.0)] * n,
        constraints=[{"type": "eq", "fun": lambda w: float(w.sum() - 1.0)}],
        options={"ftol": 1e-16, "maxiter": 1000},
    )
    weights: Vector = np.asarray(result.x, dtype=np.float64)
    if not np.isfinite(weights).all() or float(np.abs(gaps(weights)).max()) > _EQUAL:
        raise StrategyError(
            f"bar {bar}: the risk parity solver did not reach equal risk contributions "
            f"({result.message}); no weights returned."
        )
    return weights


def risk_parity(history: History, *, lookback: int = 126) -> Vector:
    """Risk parity weights from the sample covariance of the last ``lookback`` returns."""
    bar = history.returns.shape[0] - 1
    window = history.returns[-lookback:]
    if window.shape[0] < lookback:
        raise StrategyError(f"bar {bar}: needs {lookback} bars of returns; got {window.shape[0]}.")
    if not np.isfinite(window).all():
        raise StrategyError(f"bar {bar}: the window has a missing return; no weights returned.")
    cov = np.atleast_2d(np.cov(window, rowvar=False, ddof=1))
    return risk_parity_weights(cov, bar=bar)


STRATEGY = Strategy(
    name="risk_parity",
    version="1.0.0",
    rule=risk_parity,
    params={"lookback": 126},
    limits=Limits(long_only=True, gross=1.0, net=1.0),
    convention=(
        "Equal risk contributions on the sample covariance (ddof 1) of 126 bars of simple "
        "returns; long only, fully invested; traded one bar after the close."
    ),
    warmup=126,
)
