"""Bounded responses, stochastic positions in a range, and one bar of drift.

Conventions:
- `bounded_response` maps a standardised score to a response that peaks at 1 when the score is
  sqrt(2), and is odd. A score is first clipped to ``±clip``, so beyond the clip the response stays
  at
  its clipped value (it does not fall back to zero): it bounds how much an extreme score can add.
  A NaN score stays NaN.
- `stochastic` places each value in its own trailing range: 0 at the window's lowest row, 1 at its
  highest. The window includes the row itself, and ``eps`` keeps a flat window at 0 rather than NaN.
  Rows before the first full window are NaN, and so is any row whose window holds a NaN.
- `drift_weights` is one bar of buy-and-hold drift: ``w * (1 + r) / (1 + sum(w * r))``, row by row.
  A NaN return counts as 0 for that bar. A row whose denominator is zero is NaN.
"""

from __future__ import annotations

import math

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from quant_toolbox._types import FloatArray
from quant_toolbox.signals._ewm import _panel


def bounded_response(z: FloatArray, clip: float = 2.75) -> FloatArray:
    """``z * exp(-z**2 / 4) / (sqrt(2) * exp(-0.5))`` after clipping ``z`` to ``±clip``.

    The response is 1 at ``z = sqrt(2)``, its maximum, and it is an odd function.
    """
    if not (math.isfinite(clip) and clip > 0.0):
        raise ValueError(f"clip is a positive number of standard deviations; got {clip}.")
    scores = np.clip(np.asarray(z, dtype=np.float64), -clip, clip)
    result: FloatArray = scores * np.exp(-(scores**2) / 4.0) / (math.sqrt(2.0) * math.exp(-0.5))
    return result


def stochastic(values: FloatArray, window: int, eps: float = 1e-9) -> FloatArray:
    """Each value's place in the range of its trailing ``window`` rows, from 0 (lowest) to 1
    (highest).

    ``(x - rolling min) / (rolling max - rolling min + eps)``, with the window including the row.
    """
    if isinstance(window, bool) or not isinstance(window, int) or window < 1:
        raise ValueError(f"window is a count of rows, at least 1; got {window!r}.")
    if not eps >= 0.0:
        raise ValueError(f"eps is a non-negative number; got {eps}.")
    panel = _panel(values)
    result: FloatArray = np.full(panel.shape, np.nan)
    if panel.shape[0] >= window:
        windows = sliding_window_view(panel, window, axis=0)  # bars x assets x window
        low = windows.min(axis=-1)
        high = windows.max(axis=-1)
        result[window - 1 :] = (panel[window - 1 :] - low) / (high - low + eps)
    return result


def drift_weights(weights: FloatArray, returns: FloatArray) -> FloatArray:
    """The weights after one bar of drift: ``w * (1 + r) / (1 + sum(w * r))``, row by row.

    ``weights`` and ``returns`` are bars by assets of the same shape. A NaN return counts as 0 for
    its bar. The weights of a row are the book's share of its value at the bar's close.
    """
    held = np.asarray(weights, dtype=np.float64)
    move = np.asarray(returns, dtype=np.float64)
    if held.shape != move.shape or held.ndim != 2:
        raise ValueError(
            f"weights and returns need the same bars by assets shape; got {held.shape} and "
            f"{move.shape}."
        )
    move = np.where(np.isfinite(move), move, 0.0)
    growth = 1.0 + (held * move).sum(axis=1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        result: FloatArray = np.where(growth != 0.0, held * (1.0 + move) / growth, np.nan)
    return result
