"""Minimum variance under long-only box bounds, a budget of 1, and optional group caps.

The rule minimises ``w' C w`` for the sample covariance ``C`` (ddof 1) of the last ``lookback``
returns, with ``0 <= w <= max_weight``, ``sum(w) = 1``, and, if given, ``sum of w over a group <=
group_max[group]``. It uses ``scipy.optimize.minimize`` with method SLSQP. When the solver does not
converge, or the answer breaks a bound, the rule raises `StrategyError` naming the bar: it never
returns weights that did not converge. An asset with a missing return in the window gets 0.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
from numpy.typing import NDArray
from quant_toolbox.strategies import History, Limits, Strategy, StrategyError
from scipy.optimize import minimize  # type: ignore[import-untyped,unused-ignore]

from ._covariance import usable_window

FloatArray = NDArray[np.float64]

NAME = "minimum_variance"
_SLACK = 1e-9


def minimum_variance(
    history: History,
    *,
    lookback: int = 126,
    max_weight: float = 0.4,
    groups: Mapping[str, str] | None = None,
    group_max: Mapping[str, float] | None = None,
) -> FloatArray:
    """Long-only minimum-variance weights, summing to 1, each at most ``max_weight``.

    ``groups`` maps an asset to its group and ``group_max`` caps each group's total weight.
    Raises `StrategyError` when the bounds cannot hold (too few assets for ``max_weight``), or
    the solver fails.
    """
    covariance, usable, bar = usable_window(history, lookback, NAME)
    count = int(usable.sum())
    if count * max_weight < 1.0 - _SLACK:
        raise StrategyError(
            f"{NAME} bar {bar}: {count} usable assets cannot sum to 1 with max_weight "
            f"{max_weight:g}."
        )
    scale = float(np.mean(np.diag(covariance)))
    if not scale > 0.0:
        raise StrategyError(f"{NAME} bar {bar}: the window has no variance.")
    matrix: FloatArray = covariance / scale
    names = [name for name, keep in zip(history.assets, usable, strict=True) if keep]

    constraints: list[dict[str, object]] = [
        {"type": "eq", "fun": lambda w: float(np.sum(w) - 1.0), "jac": lambda w: np.ones_like(w)}
    ]
    for group, cap in (group_max or {}).items():
        members: FloatArray = np.array(
            [1.0 if (groups or {}).get(name) == group else 0.0 for name in names]
        )
        constraints.append(
            {
                "type": "ineq",
                "fun": lambda w, m=members, c=cap: float(c - m @ w),
                "jac": lambda w, m=members: -m,
            }
        )
    start: FloatArray = np.full(count, 1.0 / count)
    outcome = minimize(
        lambda w: float(w @ matrix @ w),
        start,
        jac=lambda w: 2.0 * matrix @ w,
        bounds=[(0.0, max_weight)] * count,
        constraints=constraints,
        method="SLSQP",
        options={"ftol": 1e-14, "maxiter": 500},
    )
    if not outcome.success:
        raise StrategyError(f"{NAME} bar {bar}: the solver did not converge: {outcome.message}")
    solved: FloatArray = np.clip(np.asarray(outcome.x, dtype=np.float64), 0.0, max_weight)
    solved = solved / solved.sum()
    if solved.max() > max_weight + _SLACK:
        raise StrategyError(f"{NAME} bar {bar}: the solution breaks max_weight {max_weight:g}.")
    for group, cap in (group_max or {}).items():
        total = sum(
            w for w, name in zip(solved, names, strict=True) if (groups or {}).get(name) == group
        )
        if total > cap + _SLACK:
            raise StrategyError(
                f"{NAME} bar {bar}: the solution puts {total:.6g} in group {group!r}, above "
                f"its cap {cap:g}; the caps may be infeasible."
            )
    weights: FloatArray = np.zeros(len(usable))
    weights[usable] = solved
    return weights


def _strategy() -> Strategy:
    return Strategy(
        name=NAME,
        version="1.0.0",
        rule=minimum_variance,
        params={"lookback": 126, "max_weight": 0.4},
        limits=Limits(long_only=True, max_weight=0.4, net=1.0),
        convention=(
            "Minimum variance of the sample covariance (ddof 1) of simple returns over 126 bars; "
            "long only, each weight at most 0.4, fully invested; SLSQP; traded one bar after "
            "the close."
        ),
        warmup=126,
    )


STRATEGY = _strategy()
