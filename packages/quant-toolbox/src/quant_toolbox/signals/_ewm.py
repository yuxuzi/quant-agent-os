"""Exponentially weighted means, and a crossover signal and z-score built from them.

Conventions:
- Arrays are bars by assets, rows oldest first. Row t uses rows at or before t only: no look-ahead.
- ``decay`` is the e-folding length in bars: a row k bars old has weight ``(1 - 1/decay) ** k``,
  before
  normalising. ``decay`` must be above 1.
- `ewm_mean` applies the normalised kernel over a finite window of ``length`` rows. A row with a
  missing value in its window is NaN; rows before the first full window are NaN.
- `crossover_signal` is not a crossover on raw prices. Its input is a cumulative log-return level
  (the caller builds it), and it is the difference of two such means divided by its analytic
  standard error for a random walk with per-bar volatility ``vol / sqrt(periods_per_year)``. The
  error is ``sigma * ||reverse cumsum of (kernel_fast - kernel_slow)||_2``, where index 0 is today.
- `ewm_zscore` uses the statistics up to and including the bar: its mean and variance are the
  exponentially weighted ones at row t, and z = (x_t - mean_t) / std_t. A missing value is NaN with
  no update; a bar whose standard deviation is zero is NaN.
"""

from __future__ import annotations

import math

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from quant_toolbox._numeric import check_periods
from quant_toolbox._types import FloatArray


def ewm_kernel(decay: float, length: int) -> FloatArray:
    """Weights ``(1 - 1/decay) ** k`` for k = 0 to ``length - 1``, normalised to sum to one.

    Index 0 is today, the newest row. ``decay`` must be above 1 and ``length`` at least 1.
    """
    _check_decay(decay)
    _check_length(length)
    weights = (1.0 - 1.0 / decay) ** np.arange(length, dtype=np.float64)
    result: FloatArray = weights / weights.sum()
    return result


def ewm_mean(values: FloatArray, decay: float, length: int) -> FloatArray:
    """The exponentially weighted mean of each asset over a window of ``length`` rows.

    Row t is ``sum_k kernel[k] * values[t - k]`` for k below ``length``. The first ``length - 1``
    rows are NaN, and so is any row whose window holds a missing value.
    """
    panel = _panel(values)
    kernel = ewm_kernel(decay, length)
    result: FloatArray = np.full(panel.shape, np.nan)
    if panel.shape[0] >= length:
        windows = sliding_window_view(panel, length, axis=0)  # bars x assets x length
        result[length - 1 :] = windows[..., ::-1] @ kernel  # index 0 of the kernel is today
    return result


def crossover_signal(
    series: FloatArray,
    fast: float,
    slow: float,
    *,
    length: int = 504,
    vol: float = 0.10,
    periods_per_year: float = 252,
) -> FloatArray:
    """The fast minus the slow exponentially weighted mean of a level, in standard errors.

    ``series`` is a cumulative log-return level (bars by assets). This is not a crossover on raw
    prices. The standard error is the analytic one for a random walk with annual volatility
    ``vol``: ``vol / sqrt(periods_per_year) * ||reverse cumsum(kernel_fast - kernel_slow)||_2``. A
    value is NaN where either mean is.
    """
    check_periods(periods_per_year)
    if not (math.isfinite(vol) and vol > 0.0):
        raise ValueError(f"vol is a positive annual volatility, such as 0.10; got {vol}.")
    difference = ewm_kernel(fast, length) - ewm_kernel(slow, length)
    spread = np.cumsum(difference[::-1])[::-1]
    error = vol / math.sqrt(periods_per_year) * float(np.linalg.norm(spread))
    result: FloatArray = (ewm_mean(series, fast, length) - ewm_mean(series, slow, length)) / error
    return result


def ewm_zscore(values: FloatArray, halflife: float, *, min_periods: int = 1) -> FloatArray:
    """Each value less the exponentially weighted mean, over the weighted standard deviation.

    ``halflife`` is in bars and sets ``alpha = 1 - 0.5 ** (1 / halflife)``. The mean and variance
    at row t include row t, and a missing value leaves the statistics unchanged and is NaN. A row
    is NaN until ``min_periods`` values have been seen, and where the deviation is zero.
    """
    if not (math.isfinite(halflife) and halflife > 0.0):
        raise ValueError(f"halflife is a positive number of bars; got {halflife}.")
    if isinstance(min_periods, bool) or min_periods < 1:
        raise ValueError(f"min_periods is a count of at least 1; got {min_periods}.")
    panel = _panel(values)
    alpha = 1.0 - 0.5 ** (1.0 / halflife)
    result: FloatArray = np.full(panel.shape, np.nan)
    for asset in range(panel.shape[1]):
        mean = 0.0
        variance = 0.0
        seen = 0
        for row in range(panel.shape[0]):
            x = panel[row, asset]
            if not math.isfinite(x):
                continue
            if seen == 0:
                mean = x
            else:
                delta = x - mean
                mean += alpha * delta
                variance = (1.0 - alpha) * (variance + alpha * delta * delta)
            seen += 1
            deviation = math.sqrt(variance)
            if seen >= min_periods and deviation > 0.0:
                result[row, asset] = (x - mean) / deviation
    return result


def _panel(values: FloatArray) -> FloatArray:
    """A bars by assets float array; a one-dimensional series is one asset."""
    panel = np.asarray(values, dtype=np.float64)
    if panel.ndim == 1:
        panel = panel[:, None]
    if panel.ndim != 2:
        raise ValueError(f"values need bars by assets; got shape {panel.shape}.")
    return panel


def _check_decay(decay: float) -> None:
    if not (math.isfinite(decay) and decay > 1.0):
        raise ValueError(f"decay is the e-folding length in bars, above 1; got {decay}.")


def _check_length(length: int) -> None:
    if isinstance(length, bool) or not isinstance(length, int) or length < 1:
        raise ValueError(f"length is a count of rows, at least 1; got {length!r}.")
