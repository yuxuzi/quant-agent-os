"""Small numeric helpers every subpackage uses: finite values, and whether a series varies."""

from __future__ import annotations

import numbers

import numpy as np

from quant_toolbox._types import FloatArray

FLAT = 1e-12  # relative deviation below which a series counts as constant


def finite(values: object) -> FloatArray:
    """The finite values of ``values``, flattened."""
    data = np.asarray(values, dtype=np.float64).ravel()
    result: FloatArray = data[np.isfinite(data)]
    return result


def varies(values: FloatArray) -> bool:
    """Whether ``values`` vary by more than floating-point noise."""
    if values.size < 2:
        return False
    deviation = float(np.std(values, ddof=1))
    return deviation > FLAT * max(1.0, abs(float(np.mean(values))))


def check_periods(periods_per_year: float) -> None:
    """Refuse a ``periods_per_year`` that is not positive: annualising by it would mislead."""
    if isinstance(periods_per_year, bool) or not isinstance(periods_per_year, numbers.Real):
        raise TypeError(
            f"periods_per_year must be a count of bars a year, such as 252 or 12; "
            f"got {periods_per_year!r}."
        )
    if not periods_per_year > 0:
        raise ValueError(
            f"periods_per_year must be a positive count of bars a year; got {periods_per_year}."
        )


def check_cutoff(cutoff: float) -> None:
    """Refuse a tail ``cutoff`` outside 0 to 1, such as 5 for 5%: it is a fraction of bars."""
    if not 0.0 < cutoff < 1.0:
        raise ValueError(f"cutoff must be between 0 and 1, such as 0.05; got {cutoff}.")
