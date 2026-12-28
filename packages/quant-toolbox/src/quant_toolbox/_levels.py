"""Whether a series reads as levels (a NAV or a price) rather than returns.

A private module of the package root, so `data` and `quality` share one rule without making it
public (census round 1.1d, T-14, and round R-1 before it).
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

# A positive series whose median is above this, and whose first-order autocorrelation is above
# LEVEL_AUTOCORRELATION, is a level (a NAV or a price) rather than percent units (census R-1).
LEVEL_MEDIAN = 0.5
LEVEL_AUTOCORRELATION = 0.9


def looks_like_levels(values: Sequence[float], typical: float) -> bool:
    """Whether finite ``values``, with median ``typical`` in size, read as levels (a NAV, a price).

    Levels are positive, above `LEVEL_MEDIAN` in size, and smooth: a first-order autocorrelation
    above `LEVEL_AUTOCORRELATION`. Returns of the same size are not smooth in that way.
    """
    ordered = [float(value) for value in values if np.isfinite(value)]
    return (
        bool(ordered)
        and typical > LEVEL_MEDIAN
        and min(ordered) > 0.0
        and _autocorrelation(ordered) > LEVEL_AUTOCORRELATION
    )


def _autocorrelation(values: list[float]) -> float:
    """The first-order autocorrelation of ``values`` in order, or 0 when it cannot be measured."""
    if len(values) < 3:
        return 0.0
    earlier, later = np.asarray(values[:-1]), np.asarray(values[1:])
    if np.ptp(earlier) == 0.0 or np.ptp(later) == 0.0:  # constant, even if std rounds above 0
        return 0.0
    return float(np.corrcoef(earlier, later)[0, 1])
