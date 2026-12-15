"""Minimum variance under long-only box bounds, a budget of 1, and optional group caps.

The covariance is the sample covariance (ddof 1) of the last ``lookback`` returns. The solver is
scipy's SLSQP. A solver that does not converge, or a cap set too tight to hold a full book, raises
`StrategyError` naming the bar: it never returns unconverged weights.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
from numpy.typing import NDArray
from quant_toolbox.strategies import History, Limits, Strategy, StrategyError
from scipy.optimize import minimize

Matrix = NDArray[np.float64]
Vector = NDArray[np.float64]

__all__ = ["STRATEGY", "min_variance_weights", "minimum_variance"]

_CONVERGED = 1e-9  # the budget and cap constraints must hold to this, or the answer is refused


def min_variance_weights(
    cov: Matrix,
    *,
    max_weight: float,
    labels: Sequence[str] | None = None,
    group_max: Mapping[str, float] | None = None,
    bar: int = -1,
) -> Vector:
    """Weights that minimise ``w' cov w`` with 0 <= w <= max_weight, sum(w) = 1, and, with
    ``labels`` (one group per asset) and ``group_max``, each group's sum at most its cap.
    """
    n = cov.shape[0]
    if max_weight * n < 1.0 - _CONVERGED:
        raise StrategyError(
            f"bar {bar}: max_weight {max_weight:g} over {n} assets cannot hold a full book; "
            "raise max_weight or add assets."
        )
    constraints: list[dict[str, object]] = [
        {"type": "eq", "fun": lambda w: float(w.sum() - 1.0), "jac": lambda w: np.ones(n)}
    ]
    if labels is not None and group_max:
        for group, cap in sorted(group_max.items()):
            member = np.array([label == group for label in labels], dtype=np.float64)
            constraints.append(
                {
                    "type": "ineq",
                    "fun": lambda w, m=member, c=cap: float(c - m @ w),
                    "jac": lambda w, m=member: -m,
                }
            )
    start: Vector = np.full(n, 1.0 / n)
    result = minimize(
        lambda w: float(w @ cov @ w),
        start,
        jac=lambda w: 2.0 * (cov @ w),
        method="SLSQP",
        bounds=[(0.0, max_weight)] * n,
        constraints=constraints,
        options={"ftol": 1e-12, "maxiter": 500},
    )
    weights: Vector = np.asarray(result.x, dtype=np.float64)
    if not (result.success and np.isfinite(weights).all()):
        raise StrategyError(
            f"bar {bar}: the minimum variance solver did not converge ({result.message}); "
            "no weights are returned."
        )
    if abs(float(weights.sum()) - 1.0) > _CONVERGED:
        raise StrategyError(f"bar {bar}: the solver's weights do not sum to 1; no weights returned.")
    if labels is not None and group_max:
        for group, cap in group_max.items():
            member = np.array([label == group for label in labels])
            if float(weights[member].sum()) > cap + _CONVERGED:
                raise StrategyError(
                    f"bar {bar}: the solver's weights break the cap of group {group!r}; "
                    "no weights returned."
                )
    return weights


def minimum_variance(
    history: History,
    *,
    lookback: int = 126,
    max_weight: float = 0.25,
    groups: Mapping[str, str] | None = None,
    group_max: Mapping[str, float] | None = None,
) -> Vector:
    """Minimum variance weights from the sample covariance of the last ``lookback`` returns."""
    bar = history.returns.shape[0] - 1
    window = history.returns[-lookback:]
    if window.shape[0] < lookback:
        raise StrategyError(f"bar {bar}: needs {lookback} bars of returns; got {window.shape[0]}.")
    if not np.isfinite(window).all():
        raise StrategyError(f"bar {bar}: the window has a missing return; no weights returned.")
    labels: list[str] | None = None
    if group_max:
        if groups is None:
            raise StrategyError("group_max needs groups: name the group of each asset.")
        missing = [name for name in history.assets if name not in groups]
        if missing:
            raise StrategyError(f"bar {bar}: asset {missing[0]!r} has no group.")
        labels = [groups[name] for name in history.assets]
    cov = np.atleast_2d(np.cov(window, rowvar=False, ddof=1))
    return min_variance_weights(
        cov, max_weight=max_weight, labels=labels, group_max=group_max, bar=bar
    )


STRATEGY = Strategy(
    name="minimum_variance",
    version="1.0.0",
    rule=minimum_variance,
    params={"lookback": 126, "max_weight": 0.25, "groups": None, "group_max": None},
    limits=Limits(long_only=True, max_weight=0.25, net=1.0),
    convention=(
        "Minimum variance on the sample covariance (ddof 1) of 126 bars of simple returns; "
        "long only, each weight at most 0.25, fully invested; traded one bar after the close."
    ),
    warmup=126,
)
