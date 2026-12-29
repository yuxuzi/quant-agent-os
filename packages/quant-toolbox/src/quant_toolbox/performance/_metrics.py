"""Performance metrics with explicit conventions, from either backend.

Conventions used by every function here:
- Returns are simple per-bar returns, ``r_t = p_t / p_{t-1} - 1``, as fractions (0.01 is 1%).
  Missing values (NaN) are dropped, one series at a time; a benchmark comparison uses the bars
  where both are present.
- Annualisation uses ``periods_per_year`` bars: 252 daily, 52 weekly, 12 monthly, or any count.
- Annualised return is geometric: ``prod(1 + r) ** (periods_per_year / n) - 1``.
- Volatility is the sample standard deviation (``ddof=1``) times ``sqrt(periods_per_year)``.
- Sharpe is the mean excess return over its sample standard deviation, times
  ``sqrt(periods_per_year)``. The annual risk-free rate becomes a per-bar rate by simple
  division. Sortino divides by downside deviation instead, ``sqrt(mean(min(r - required, 0) ** 2))``
  annualised, against a per-bar required return.
- Maximum drawdown is the most negative peak-to-trough change of compounded wealth, as a
  negative fraction (-0.25 is a 25% drawdown). Calmar is annualised return over its size.
- Omega is probability-weighted gains over losses around a threshold (zero by default); the tail
  ratio is the 95th percentile over the absolute 5th; stability is the R squared of a linear fit
  to cumulative log returns.
- Value at risk is historical: the ``cutoff`` percentile of per-bar returns, with linear
  interpolation, so a negative return (-0.02 is a 2% loss).
- Beta is the OLS slope on the benchmark; alpha is the per-bar intercept of excess returns,
  compounded: ``(1 + alpha) ** periods_per_year - 1``. Active return is the annualised arithmetic
  mean of returns minus benchmark, tracking error its annualised volatility, and the information
  ratio the first over the second.
- An undefined metric is NaN: a ratio of a series that does not vary, Sortino with no downside,
  Calmar with no drawdown, or too few values.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

from quant_toolbox._numeric import check_cutoff, check_periods
from quant_toolbox._types import BoolArray, FloatArray
from quant_toolbox.performance import _numpy
from quant_toolbox.performance._backend import implementation

Series = FloatArray | Sequence[float]
METRIC_NAMES = (
    "annualized_return",
    "annualized_volatility",
    "sharpe_ratio",
    "sortino_ratio",
    "calmar_ratio",
    "omega_ratio",
    "max_drawdown",
    "tail_ratio",
    "stability",
    "value_at_risk",
    "hit_rate",
)


def simple_returns(prices: FloatArray) -> FloatArray:
    """Return per-bar simple returns along the first axis (one row fewer than ``prices``)."""
    values = np.asarray(prices, dtype=np.float64)
    result: FloatArray = values[1:] / values[:-1] - 1.0
    return result


def bar_returns(
    prices: FloatArray,
    delisting_return: float | FloatArray = 0.0,
    *,
    delisted: BoolArray | None = None,
    listed: BoolArray | None = None,
) -> tuple[FloatArray, BoolArray]:
    """Return ``(returns, exits)``, both bars by assets, with no NaN in ``returns``.

    Asset returns never look through a missing price: ``returns[t]`` is the return over bar t
    (row 0 is 0); inside a gap it is 0, and on the bar prices resume it is the price over the
    last known price, minus 1. An asset whose prices stop before the panel's last two bars is
    delisted: ``exits[t]`` is True on its first missing bar, where ``returns[t]`` is
    ``delisting_return``, and later bars return 0, as do the bars after a price of 0 (a total
    loss). A price missing only on the last bar is a late report, not a delisting: that bar
    returns 0 and nothing exits, since no later bar can tell the two apart. ``delisting_return``
    is one return, or one per asset (column), such as 0 for a future that expires at its last
    settlement and a deal's premium for a cash merger. ``delisted``, one flag per asset, marks the
    assets the firm declared delisted (an instrument master's last date). ``listed``, one flag per
    price row and asset, identifies the first unlisted bar as an exit even on the final row. The
    two masks are mutually exclusive. A price after delisting is refused, while pre-listing
    reference prices are allowed. Without either mask, the final-bar late-report heuristic is
    unchanged.
    """
    values = np.asarray(prices, dtype=np.float64)
    exit_returns = _per_asset(delisting_return, values.shape[-1])
    valid = np.isfinite(values)
    exits = np.zeros(values.shape, dtype=bool)
    listed_mask: BoolArray | None = None
    prior_exit: BoolArray | None = None
    if listed is not None:
        if delisted is not None:
            raise ValueError("give listed or delisted, not both.")
        listed_mask = np.asarray(listed, dtype=bool)
        if listed_mask.shape != values.shape:
            raise ValueError(
                f"listed needs one flag per price row and asset {values.shape}, got shape "
                f"{listed_mask.shape}."
            )
        exits[1:] = listed_mask[:-1] & ~listed_mask[1:]
        prior_exit = np.vstack(
            (
                np.zeros((1, values.shape[1]), dtype=bool),
                np.maximum.accumulate(exits[:-1], axis=0),
            )
        )
        outside = np.argwhere(valid & ~listed_mask & prior_exit)
        if outside.size:
            row, asset = (int(at) for at in outside[0])
            raise ValueError(
                f"price for asset column {asset} at row {row} is finite after delisting, but "
                "listed is false. A price after an instrument's delisting is inconsistent."
            )
    rows = np.arange(values.shape[0])[:, None]
    last_seen = np.maximum.accumulate(np.where(valid, rows, -1), axis=0)
    returns = np.zeros(values.shape)
    if values.shape[0] < 2:
        return returns, exits
    previous = last_seen[:-1]
    priced = valid[1:] & (previous >= 0)
    known = np.take_along_axis(values, np.maximum(previous, 0), axis=0)
    priced &= known != 0.0  # after a total loss there is nothing left to gain or lose: 0
    returns[1:][priced] = values[1:][priced] / known[priced] - 1.0
    if listed_mask is not None:
        assert prior_exit is not None
        relisted = listed_mask & prior_exit
        if relisted.any():
            row, asset = (int(at) for at in np.argwhere(relisted)[0])
            raise ValueError(
                f"asset column {asset} is listed again at row {row} after a delisting; "
                "use a new asset column for a new listing."
            )
        for asset_index in np.flatnonzero(exits.any(axis=0)):
            exit_row = int(np.flatnonzero(exits[:, asset_index])[0])
            returns[exit_row, asset_index] = exit_returns[asset_index]
        return returns, exits
    final = last_seen[-1]
    # A blank last bar is a late report, not a delisting, unless the asset is declared delisted.
    delisted_now = (final >= 0) & (final < values.shape[0] - 2)
    if delisted is not None:
        declared = np.asarray(delisted, dtype=bool)
        if declared.shape != (values.shape[-1],):
            raise ValueError(
                f"delisted needs one flag per asset ({values.shape[-1]}), got {declared.shape}."
            )
        delisted_now |= declared & (final >= 0) & (final < values.shape[0] - 1)
    for asset_index in np.nonzero(delisted_now)[0]:
        returns[final[asset_index] + 1, asset_index] = exit_returns[asset_index]
        exits[final[asset_index] + 1, asset_index] = True
    return returns, exits


def _per_asset(delisting_return: float | FloatArray, assets: int) -> FloatArray:
    """The delisting return of each asset, from one return or one per asset, all finite."""
    rates = np.asarray(delisting_return, dtype=np.float64)
    if rates.ndim not in (0, 1) or (rates.ndim == 1 and rates.size != assets):
        raise ValueError(
            f"delisting_return must be one return, or one per asset ({assets}); got shape "
            f"{rates.shape}."
        )
    if not np.isfinite(rates).all():
        raise ValueError("delisting_return must be finite.")
    return np.broadcast_to(rates, (assets,))


def annualized_return(
    returns: Series, periods_per_year: int, *, backend: str | None = None
) -> float:
    """Geometric annualised return; NaN when wealth goes below zero (a loss beyond everything)."""
    check_periods(periods_per_year)
    values = _numpy.finite(returns)
    if values.size and float(np.prod(1.0 + values)) < 0.0:
        return math.nan  # no real annual rate; empyrical alone would answer a large number
    return float(implementation(backend).annualized_return(values, periods_per_year))


def annualized_volatility(
    returns: Series, periods_per_year: int, *, backend: str | None = None
) -> float:
    """Sample standard deviation of returns, annualised."""
    check_periods(periods_per_year)
    values = _numpy.finite(returns)
    return float(implementation(backend).annualized_volatility(values, periods_per_year))


def sharpe_ratio(
    returns: Series, periods_per_year: int, risk_free: float = 0.0, *, backend: str | None = None
) -> float:
    """Annualised Sharpe ratio; ``risk_free`` is an annual rate. NaN when returns do not vary."""
    check_periods(periods_per_year)
    values = _numpy.finite(returns)
    if not _numpy.varies(values - risk_free / periods_per_year):
        return math.nan
    return float(implementation(backend).sharpe_ratio(values, periods_per_year, risk_free))


def sortino_ratio(
    returns: Series, periods_per_year: int, required: float = 0.0, *, backend: str | None = None
) -> float:
    """Annualised Sortino ratio against a per-bar ``required`` return; NaN with no downside."""
    check_periods(periods_per_year)
    values = _numpy.finite(returns)
    return float(implementation(backend).sortino_ratio(values, periods_per_year, required))


def calmar_ratio(returns: Series, periods_per_year: int, *, backend: str | None = None) -> float:
    """Annualised return over the size of the maximum drawdown; NaN with no drawdown."""
    check_periods(periods_per_year)
    return float(implementation(backend).calmar_ratio(_numpy.finite(returns), periods_per_year))


def omega_ratio(
    returns: Series,
    periods_per_year: int,
    risk_free: float = 0.0,
    required: float = 0.0,
    *,
    backend: str | None = None,
) -> float:
    """Gains over losses around a threshold: ``required`` is annual, ``risk_free`` per bar."""
    check_periods(periods_per_year)
    values = _numpy.finite(returns)
    return float(implementation(backend).omega_ratio(values, periods_per_year, risk_free, required))


def max_drawdown(returns: Series, *, backend: str | None = None) -> float:
    """Most negative peak-to-trough change of compounded wealth (0.0 if it never falls)."""
    return float(implementation(backend).max_drawdown(_numpy.finite(returns)))


def tail_ratio(returns: Series, *, backend: str | None = None) -> float:
    """The 95th percentile return over the absolute 5th percentile return."""
    return float(implementation(backend).tail_ratio(_numpy.finite(returns)))


def stability(returns: Series, *, backend: str | None = None) -> float:
    """R squared of a linear fit to cumulative log returns."""
    return float(implementation(backend).stability(_numpy.finite(returns)))


def value_at_risk(returns: Series, cutoff: float = 0.05, *, backend: str | None = None) -> float:
    """Historical value at risk per bar: the ``cutoff`` percentile of returns; NaN without data."""
    check_cutoff(cutoff)
    return float(implementation(backend).value_at_risk(_numpy.finite(returns), cutoff))


def expected_shortfall(returns: Series, cutoff: float = 0.05) -> float:
    """Mean return at or below `value_at_risk`; NaN without data."""
    check_cutoff(cutoff)
    values = _numpy.finite(returns)
    if values.size == 0:
        return math.nan
    threshold = _numpy.value_at_risk(values, cutoff)
    return float(np.mean(values[values <= threshold]))


def hit_rate(returns: Series) -> float:
    """Share of bars with a positive return."""
    values = _numpy.finite(returns)
    return float(np.mean(values > 0.0)) if values.size else math.nan


def turnover(weights: FloatArray) -> float:
    """Average one-way turnover per bar of a weights matrix (bars by assets).

    One-way turnover is half the sum of absolute weight changes in a bar.
    """
    values = np.nan_to_num(np.asarray(weights, dtype=np.float64))
    if values.shape[0] < 2:
        return 0.0
    changes = np.abs(np.diff(values, axis=0)).sum(axis=1) / 2.0
    return float(np.mean(changes))


def beta(returns: Series, market: Series, *, backend: str | None = None) -> float:
    """OLS slope of ``returns`` on ``market`` over bars where both are finite."""
    y, x = _pairs(returns, market)
    if not _numpy.varies(x):
        return math.nan
    return float(implementation(backend).beta(y, x))


def alpha(
    returns: Series,
    market: Series,
    periods_per_year: int,
    risk_free: float = 0.0,
    *,
    backend: str | None = None,
) -> float:
    """Per-bar intercept of excess returns on excess market returns, compounded over a year."""
    check_periods(periods_per_year)
    y, x = _pairs(returns, market)
    if not _numpy.varies(x):
        return math.nan
    return float(implementation(backend).alpha(y, x, periods_per_year, risk_free))


def active_metrics(
    returns: Series, benchmark: Series, periods_per_year: int, *, backend: str | None = None
) -> dict[str, float]:
    """Annualised active return, tracking error, and information ratio against a benchmark."""
    check_periods(periods_per_year)
    left, right = _pairs(returns, benchmark)
    active = left - right
    if active.size < 2:
        return dict.fromkeys(("active_return", "tracking_error", "information_ratio"), math.nan)
    mean = float(np.mean(active)) * periods_per_year
    error = annualized_volatility(active, periods_per_year, backend=backend)
    ratio = mean / error if _numpy.varies(active) else math.nan
    return {"active_return": mean, "tracking_error": error, "information_ratio": ratio}


def capture_ratios(returns: Series, benchmark: Series) -> dict[str, float]:
    """Up and down capture, up and down beta, and correlation against a benchmark.

    Up capture is the mean return on bars where the benchmark rose over the benchmark's mean on
    those bars (arithmetic, per bar); down capture the same on bars where it fell. Up and down
    beta are the OLS slopes on those bars alone. NaN where a side has no bars, or its benchmark
    returns do not vary.
    """
    y, x = _pairs(returns, benchmark)
    result = {"correlation": _correlation(y, x)}
    for side, chosen in (("up", x > 0.0), ("down", x < 0.0)):
        ys, xs = y[chosen], x[chosen]
        mean = float(xs.mean()) if xs.size else 0.0
        result[f"{side}_capture"] = float(ys.mean()) / mean if mean != 0.0 else math.nan
        result[f"{side}_beta"] = _numpy.beta(ys, xs) if _numpy.varies(xs) else math.nan
    return {
        key: result[key]
        for key in ("up_capture", "down_capture", "up_beta", "down_beta", "correlation")
    }


def _correlation(y: FloatArray, x: FloatArray) -> float:
    if not (_numpy.varies(x) and _numpy.varies(y)):
        return math.nan
    return max(-1.0, min(1.0, float(np.corrcoef(y, x)[0, 1])))


def benchmark_metrics(
    returns: Series,
    benchmark: Series,
    periods_per_year: int,
    risk_free: float = 0.0,
    *,
    backend: str | None = None,
) -> dict[str, float]:
    """Alpha, beta, active return, tracking error, and information ratio against a benchmark."""
    check_periods(periods_per_year)
    return {
        "alpha": alpha(returns, benchmark, periods_per_year, risk_free, backend=backend),
        "beta": beta(returns, benchmark, backend=backend),
        **active_metrics(returns, benchmark, periods_per_year, backend=backend),
    }


def summarize(
    returns: Series, periods_per_year: int, *, backend: str | None = None
) -> dict[str, float]:
    """The headline metrics of a return series."""
    check_periods(periods_per_year)
    return {
        "annualized_return": annualized_return(returns, periods_per_year, backend=backend),
        "annualized_volatility": annualized_volatility(returns, periods_per_year, backend=backend),
        "sharpe_ratio": sharpe_ratio(returns, periods_per_year, backend=backend),
        "max_drawdown": max_drawdown(returns, backend=backend),
        "hit_rate": hit_rate(returns),
    }


def all_metrics(
    returns: Series,
    periods_per_year: int,
    risk_free: float = 0.0,
    *,
    backend: str | None = None,
) -> dict[str, float]:
    """Every metric in `METRIC_NAMES`, with the risk-free rate in Sharpe."""
    check_periods(periods_per_year)
    return {
        "annualized_return": annualized_return(returns, periods_per_year, backend=backend),
        "annualized_volatility": annualized_volatility(returns, periods_per_year, backend=backend),
        "sharpe_ratio": sharpe_ratio(returns, periods_per_year, risk_free, backend=backend),
        "sortino_ratio": sortino_ratio(returns, periods_per_year, backend=backend),
        "calmar_ratio": calmar_ratio(returns, periods_per_year, backend=backend),
        "omega_ratio": omega_ratio(returns, periods_per_year, backend=backend),
        "max_drawdown": max_drawdown(returns, backend=backend),
        "tail_ratio": tail_ratio(returns, backend=backend),
        "stability": stability(returns, backend=backend),
        "value_at_risk": value_at_risk(returns, backend=backend),
        "hit_rate": hit_rate(returns),
    }


def _pairs(left: Series, right: Series) -> tuple[FloatArray, FloatArray]:
    x = np.asarray(left, dtype=np.float64).ravel()
    y = np.asarray(right, dtype=np.float64).ravel()
    if x.shape != y.shape:
        raise ValueError(f"The two series need one value per bar each; got {x.size} and {y.size}.")
    both = np.isfinite(x) & np.isfinite(y)
    return x[both], y[both]
