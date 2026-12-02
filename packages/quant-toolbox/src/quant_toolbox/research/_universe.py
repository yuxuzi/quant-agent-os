"""Universe masks: the largest names by a size measure, a history requirement, and a screen.

Every mask is known at the close of its bar, so a mask built from it never looks ahead. Combine
masks with ``&``, as Pipeline does, then `screen` a signal with the result, so every weight builder
skips the names outside it:

    universe = top_n_universe(dollar_volume, 500) & has_history(prices, 252) & (prices >= 5)
    weights = long_short_weights(screen(signal, universe))
"""

from __future__ import annotations

import numpy as np

from quant_toolbox._types import BoolArray, FloatArray
from quant_toolbox.research._weights import _ordinal


def top_n_universe(values: FloatArray, n: int) -> BoolArray:
    """True for the ``n`` assets with the largest finite ``values`` on each bar.

    ``values`` is a size measure such as dollar volume or market cap, known at the close of its
    bar. A bar with fewer than ``n`` valid values keeps all of them; ties go to the earlier column
    (a stable sort).
    """
    if n < 1:
        raise ValueError(f"n must be at least 1; got {n}.")
    data = np.asarray(values, dtype=np.float64)
    valid = np.isfinite(data)
    ranks = _ordinal(np.where(valid, -data, np.inf))
    return valid & (ranks < n)


def has_history(prices: FloatArray, bars: int) -> BoolArray:
    """True at (t, a) when asset a has a finite price on each of the ``bars`` bars ending at t.

    A new listing is out until it has ``bars`` priced bars in a row, and a gap keeps an asset out
    for as long as it lies in the window. False before the first full window.
    """
    if bars < 1:
        raise ValueError(f"bars must be at least 1; got {bars}.")
    priced = np.isfinite(np.asarray(prices, dtype=np.float64))
    found: BoolArray = np.zeros(priced.shape, dtype=bool)
    if priced.shape[0] >= bars:
        windows = np.lib.stride_tricks.sliding_window_view(priced, bars, axis=0)
        found[bars - 1 :] = windows.all(axis=-1)
    return found


def screen(signal: FloatArray, universe: BoolArray) -> FloatArray:
    """The ``signal`` with NaN outside ``universe``, so every weight builder skips those assets.

    Both must have one row per bar and one column per asset; the shapes must match.
    """
    values = np.asarray(signal, dtype=np.float64)
    mask = np.asarray(universe, dtype=bool)
    if values.shape != mask.shape:
        raise ValueError(
            f"signal and universe must have the same shape; got {values.shape} and {mask.shape}."
        )
    screened: FloatArray = np.where(mask, values, np.nan)
    return screened
