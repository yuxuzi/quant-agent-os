"""Exact zero returns that rounding explains, shared by `data` and `quality`.

A private module of the package root, so both layers use one rule without making it public.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

# Exact zero returns above this share of a column, and well beyond what rounding gives, are
# missing values written as 0, scattered (census round 1.1c).
SCATTERED_SHARE = 0.01
DECIMALS = 8  # returns rounded to this many decimals or fewer can be exactly zero by rounding
# One closure rule (census 1.1d, T-8 and R-7), shared by `data.carried_forward`, `quality`'s
# zeros check, and `stale_to_missing`: a date is a market closure when every asset is exactly zero
# on it, or when at least `CLOSURE_MIN_ZEROS` assets and at least `CLOSURE_SHARE` of them are.
# One asset alone has no closure: its zeros are its own.
CLOSURE_SHARE = 0.25
CLOSURE_MIN_ZEROS = 3


def rounding_zeros(values: Sequence[float]) -> float:
    """How many exact zeros rounding alone would give: none for unrounded returns.

    Returns rounded to a step q (0.0001 for four decimals) land on zero about n * q / (sqrt(2 pi) *
    sd) times, the normal density at zero times the step.
    """
    moved = [value for value in values if value == value and value != 0.0]
    if len(moved) < 2:
        return 0.0
    step = next(
        (
            10.0**-places
            for places in range(DECIMALS + 1)
            if all(abs(value * 10**places - round(value * 10**places)) < 1e-6 for value in moved)
        ),
        0.0,
    )
    mean = sum(moved) / len(moved)
    sd = math.sqrt(sum((value - mean) ** 2 for value in moved) / (len(moved) - 1))
    return len(values) * step / (math.sqrt(2.0 * math.pi) * sd) if sd > 0.0 else 0.0


def is_closure(zeros: int, columns: int) -> bool:
    """Whether ``zeros`` of ``columns`` exact zero returns on one date make it a market closure."""
    if columns < 2:
        return False
    if zeros == columns:
        return True
    return zeros >= CLOSURE_MIN_ZEROS and zeros >= CLOSURE_SHARE * columns


def closure_rows(zero: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """Per date (row), whether its exact zeros make a closure, given ``zero`` (dates by assets)."""
    if zero.ndim != 2 or zero.shape[1] == 0:
        return np.zeros(zero.shape[0], dtype=bool)
    counts = np.count_nonzero(zero, axis=1)
    return np.array([is_closure(int(count), zero.shape[1]) for count in counts], dtype=bool)
