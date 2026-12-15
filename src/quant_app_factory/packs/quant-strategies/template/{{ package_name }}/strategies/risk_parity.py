"""Equal risk contributions, long only, fully invested.

The rule minimises ``0.5 w' C w - (1/n) sum(log w)`` for the sample covariance ``C`` (ddof 1) of
the last ``lookback`` returns, with ``scipy.optimize.minimize`` (SLSQP), and scales the answer to
sum to 1; at that solution every asset contributes the same share of volatility. A solver that
does not converge raises `StrategyError` naming the bar. An asset with a missing return in the
window gets 0.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from quant_toolbox.strategies import History, Limits, Strategy, StrategyError
from scipy.optimize import minimize  # type: ignore[import-untyped,unused-ignore]

from ._covariance import usable_window

FloatArray = NDArray[np.float64]

NAME = "risk_parity"


def risk_parity(history: History, *, lookback: int = 126) -> FloatArray:
    """Long-only weights, summing to 1, with equal risk contributions on the window."""
    covariance, usable, bar = usable_window(history, lookback, NAME)
    count = int(usable.sum())
    scale = float(np.mean(np.diag(covariance)))
    if not scale > 0.0:
        raise StrategyError(f"{NAME} bar {bar}: the window has no variance.")
    matrix: FloatArray = covariance / scale

    def objective(x: FloatArray) -> float:
        return float(0.5 * x @ matrix @ x - np.log(x).sum() / count)

    def gradient(x: FloatArray) -> FloatArray:
        grad: FloatArray = matrix @ x - 1.0 / (count * x)
        return grad

    start: FloatArray = np.full(count, 1.0 / np.sqrt(count))
    outcome = minimize(
        objective,
        start,
        jac=gradient,
        bounds=[(1e-10, None)] * count,
        method="SLSQP",
        options={"ftol": 1e-16, "maxiter": 1000},
    )
    if not outcome.success:
        raise StrategyError(f"{NAME} bar {bar}: the solver did not converge: {outcome.message}")
    solved: FloatArray = np.asarray(outcome.x, dtype=np.float64)
    solved = solved / solved.sum()
    weights: FloatArray = np.zeros(len(usable))
    weights[usable] = solved
    return weights


STRATEGY = Strategy(
    name=NAME,
    version="1.0.0",
    rule=risk_parity,
    params={"lookback": 126},
    limits=Limits(long_only=True, net=1.0),
    convention=(
        "Equal risk contributions on the sample covariance (ddof 1) of simple returns over 126 "
        "bars; long only, fully invested; SLSQP; traded one bar after the close."
    ),
    warmup=126,
)
