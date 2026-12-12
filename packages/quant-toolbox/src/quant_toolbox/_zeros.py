"""Exact zero returns that rounding explains, shared by `data` and `quality`.

A private module of the package root, so both layers use one rule without making it public.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

# Exact zero returns above this share of a column, and well beyond what rounding gives, are
# missing values written as 0, scattered (census round 1.1c).
SCATTERED_SHARE = 0.01
DECIMALS = 8  # returns rounded to this many decimals or fewer can be exactly zero by rounding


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
