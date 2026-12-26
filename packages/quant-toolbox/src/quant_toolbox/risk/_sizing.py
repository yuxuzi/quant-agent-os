"""Sizing and risk caps: inverse-volatility weights, volatility targeting, and scaling down to
limits.

Conventions:
- Covariances are annualised, as `sample_covariance` and `ewma_covariance` give them.
- `inverse_vol_weights` weights each asset by ``1 / sqrt(variance)``, normalised to sum to one. An
  asset with zero or NaN variance gets weight 0; a covariance with no positive variance gives all
  zeros.
- `vol_target_scale` returns one scale per bar, ``target / vol``, not scaled weights. The book's
  return at bar t is ``sum_i w[t - lag, i] * r[t, i]``, its annualised standard deviation over the
  ``window`` rows ending at t is ``vol``. The estimator lag is separate from any trading lag:
  ``lag``
  is how many bars the weights a bar is sized with were set before the bar's return, and the scale
  at
  t is known at the close of t. A window with a missing book return, a zero volatility, or fewer
  than
  ``window + lag - 1`` rows, is NaN.
- `ex_ante_vol` is ``sqrt(w' Σ w)``. `cap_ex_ante_vol` scales weights down only, by
  ``min(1, cap / vol)``, and leaves them when the volatility is zero.
- `historical_var` is the one-day historical value at risk of a fixed book from its trailing
  ``window`` returns: the ``1 - level`` quantile of ``returns @ weights``, linear interpolation, a
  negative number for a loss. A missing return in the window is an error, not a zero.
- `cap_var` scales weights down only, by ``limit / VaR``, so the book's VaR is no worse than
  ``limit``
  (a negative number, such as -0.0625). The VaR scales linearly with the weights, so the scale is
  exact.
- `cap_var_by_group` applies `cap_var` to each group's own sub-book (the other groups' weights set
  to
  zero), for per-asset-class limits. It bounds each group's VaR, not the whole book's; a group with
  no
  limit is not capped.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Literal

import numpy as np

from quant_toolbox._numeric import check_periods
from quant_toolbox._types import FloatArray


def inverse_vol_weights(
    covariance: FloatArray, *, missing: Literal["zero", "nan"] = "zero"
) -> FloatArray:
    """Each asset's ``1 / sqrt(variance)``, normalised to sum to one; zero or NaN variance is weight
    0.

    ``missing`` says what an unknown (NaN) variance means. ``"zero"`` (the default) gives that
    asset weight 0 and weights the rest. ``"nan"`` leaves every weight NaN when any variance is
    NaN, so a book that cannot be sized is not sized by the assets that happen to be known. A zero
    or negative variance is weight 0 either way. Another value raises `ValueError`.
    """
    if missing not in ("zero", "nan"):
        raise ValueError(f"missing is 'zero' or 'nan'; got {missing!r}.")
    matrix = _square(covariance, "covariance")
    variance = np.diag(matrix)
    if missing == "nan" and np.isnan(variance).any():
        return np.full(variance.shape, np.nan, dtype=np.float64)
    usable = np.isfinite(variance) & (variance > 0.0)
    raw = np.zeros(variance.shape, dtype=np.float64)
    raw[usable] = 1.0 / np.sqrt(variance[usable])
    total = raw.sum()
    result: FloatArray = raw / total if total > 0.0 else raw
    return result


def vol_target_scale(
    weights: FloatArray,
    returns: FloatArray,
    target: float,
    *,
    window: int = 252,
    periods_per_year: float = 252,
    lag: int = 1,
) -> FloatArray:
    """The scale per bar that moves the book's trailing volatility to ``target``: ``target / vol``.

    ``weights`` are bars by assets, the weights set at each bar, and ``returns`` are bars by assets.
    The book's return at bar t is ``sum(weights[t - lag] * returns[t])``; the scale at t uses the
    ``window`` book returns ending at t. The estimator lag is separate from any trading lag (see the
    module docstring). A NaN scale means there is no estimate yet, or the trailing volatility is
    zero.
    """
    check_periods(periods_per_year)
    if not (math.isfinite(target) and target > 0.0):
        raise ValueError(f"target is a positive annual volatility, such as 0.10; got {target}.")
    if isinstance(window, bool) or not isinstance(window, int) or window < 2:
        raise ValueError(f"window is a count of at least 2 bars; got {window!r}.")
    if isinstance(lag, bool) or not isinstance(lag, int) or lag < 0:
        raise ValueError(f"lag is a count of bars, at least 0; got {lag!r}.")
    held = np.asarray(weights, dtype=np.float64)
    move = np.asarray(returns, dtype=np.float64)
    if held.shape != move.shape or move.ndim != 2:
        raise ValueError(
            f"weights and returns need the same bars by assets shape; got {held.shape} and "
            f"{move.shape}."
        )
    bars = move.shape[0]
    book = np.full(bars, np.nan)
    if lag < bars:
        book[lag:] = (held[: bars - lag] * move[lag:]).sum(axis=1)
    result: FloatArray = np.full(bars, np.nan)
    for row in range(window - 1, bars):
        span = book[row - window + 1 : row + 1]
        if not np.isfinite(span).all():
            continue
        vol = float(np.std(span, ddof=1)) * math.sqrt(periods_per_year)
        if vol > 0.0:
            result[row] = target / vol
    return result


def ex_ante_vol(weights: FloatArray, covariance: FloatArray) -> float:
    """The annualised volatility of a book with ``weights`` (one per asset): ``sqrt(w' Σ w)``."""
    matrix = _square(covariance, "covariance")
    held = _vector(weights, matrix.shape[0])
    return float(math.sqrt(max(float(held @ matrix @ held), 0.0)))


def cap_ex_ante_vol(weights: FloatArray, covariance: FloatArray, cap: float) -> FloatArray:
    """The weights scaled down by ``min(1, cap / vol)`` so the ex-ante volatility is at most
    ``cap``."""
    if not (math.isfinite(cap) and cap > 0.0):
        raise ValueError(f"cap is a positive annual volatility, such as 0.10; got {cap}.")
    held = _vector(weights, _square(covariance, "covariance").shape[0])
    vol = ex_ante_vol(held, covariance)
    scale = 1.0 if vol <= cap or vol == 0.0 else cap / vol
    result: FloatArray = held * scale
    return result


def historical_var(
    weights: FloatArray,
    returns: FloatArray,
    *,
    level: float = 0.95,
    window: int = 252,
) -> float:
    """The one-day historical VaR of a fixed book: the ``1 - level`` quantile of its trailing
    returns.

    Uses the last ``window`` rows of ``returns @ weights`` with linear interpolation. The result is
    negative for a loss. A missing return in the window is refused, not read as zero.
    """
    if not (0.0 < level < 1.0):
        raise ValueError(f"level is a confidence between 0 and 1, such as 0.95; got {level}.")
    if isinstance(window, bool) or not isinstance(window, int) or window < 1:
        raise ValueError(f"window is a count of at least 1 bar; got {window!r}.")
    move = np.asarray(returns, dtype=np.float64)
    if move.ndim != 2:
        raise ValueError(f"returns need bars by assets; got shape {move.shape}.")
    held = _vector(weights, move.shape[1])
    recent = move[-window:]
    if recent.shape[0] == 0:
        raise ValueError("historical VaR needs at least one bar of returns.")
    if not np.isfinite(recent).all():
        raise ValueError(
            "historical VaR refuses a missing or infinite return in its window; fill or drop it."
        )
    book = recent @ held
    return float(np.quantile(book, 1.0 - level))


def cap_var(
    weights: FloatArray,
    returns: FloatArray,
    limit: float,
    *,
    level: float = 0.95,
    window: int = 252,
) -> FloatArray:
    """The weights scaled down only so the book's historical VaR is no worse than ``limit``.

    ``limit`` is negative, such as -0.0625 for a 6.25% one-day loss. A book whose VaR is already
    within the limit keeps its weights. A VaR that cannot be estimated is refused.
    """
    _check_limit(limit)
    held = _vector(weights, np.asarray(returns).shape[1])
    var = historical_var(held, returns, level=level, window=window)
    scale = 1.0 if var >= limit else limit / var
    result: FloatArray = held * scale
    return result


def cap_var_by_group(
    weights: FloatArray,
    returns: FloatArray,
    groups: Sequence[str],
    limits: Mapping[str, float],
    *,
    level: float = 0.95,
    window: int = 252,
) -> FloatArray:
    """The weights with each group's own VaR capped at its limit; groups without a limit are
    unchanged.

    ``groups`` labels each asset. A limit for a label no asset carries is refused, naming it.
    """
    held = _vector(weights, np.asarray(returns).shape[1])
    if len(groups) != held.shape[0]:
        raise ValueError(f"groups needs one label per asset: {len(groups)} for {held.shape[0]}.")
    labels = [str(label) for label in groups]
    unknown = sorted(set(limits) - set(labels))
    if unknown:
        raise ValueError(f"limits name groups no asset carries: {unknown}.")
    for limit in limits.values():
        _check_limit(limit)
    result = held.copy()
    for group, limit in limits.items():
        member = np.array([label == group for label in labels])
        sub_book = np.where(member, held, 0.0)
        var = historical_var(sub_book, returns, level=level, window=window)
        scale = 1.0 if var >= limit else limit / var
        result[member] = held[member] * scale
    return result


def _check_limit(limit: float) -> None:
    if not (math.isfinite(limit) and limit < 0.0):
        raise ValueError(f"a VaR limit is a negative number, such as -0.0625; got {limit}.")


def _square(covariance: FloatArray, name: str) -> FloatArray:
    matrix = np.asarray(covariance, dtype=np.float64)
    if matrix.ndim != 2 or matrix.shape[0] != matrix.shape[1] or matrix.shape[0] < 1:
        raise ValueError(f"{name} needs a square matrix; got shape {matrix.shape}.")
    return matrix


def _vector(weights: FloatArray, assets: int) -> FloatArray:
    held = np.asarray(weights, dtype=np.float64)
    if held.shape != (assets,):
        raise ValueError(f"weights need one value per asset ({assets}); got shape {held.shape}.")
    return held
