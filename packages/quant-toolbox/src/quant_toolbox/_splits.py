"""The split ratios a one-period growth factor is tested against, shared by `data` and `quality`.

A private module of the package root, so both layers use one classifier without making it public
(as `_zeros.py` does for exact zeros). `data` cannot import `quality`, which reads `data`.
"""

from __future__ import annotations

RETURN_SPLITS = (2, 3, 4, 5, 10)  # the split ratios a return's growth, 1 + r, is tested against


def split_factor(growth: float, tolerance: float) -> tuple[int, bool] | None:
    """The split that a one-period growth factor (1 + r) is the size of, or None.

    (k, False) is a k-for-1 split left unadjusted, whose growth is 1/k; (k, True) is a 1-for-k
    reverse split, whose growth is k. Each is within ``tolerance`` of the ratio, relatively.
    """
    for ratio in RETURN_SPLITS:
        if abs(growth - 1.0 / ratio) <= tolerance / ratio:
            return ratio, False
        if abs(growth - ratio) <= tolerance * ratio:
            return ratio, True
    return None
