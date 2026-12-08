"""Cash flows valued on a zero curve: present value and PV01.

Conventions:
- A zero curve is rates at tenors in years, linearly interpolated between them and held flat
  beyond the first and last tenor.
- Discounting is continuous, ``exp(-r t)``, or annual, ``(1 + r) ** -t``; ``t`` is in years from the
  valuation date, and a flow at ``t <= 0`` is already paid and left out.
- PV01 is the change in present value for a parallel rise of one basis point in every zero rate:
  ``PV(r + 0.0001) - PV(r)``. It is negative for positive flows. An inflation-linked flow's IE01 is
  the same calculation on a real curve with ``bump=-0.0001``, since higher breakeven inflation
  means a lower real rate for a given nominal one.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from quant_toolbox._types import FloatArray

BASIS_POINT = 0.0001
COMPOUNDING = ("continuous", "annual")


def _curve(
    tenors: Sequence[float] | FloatArray, rates: Sequence[float] | FloatArray
) -> tuple[FloatArray, FloatArray]:
    points = np.asarray(tenors, dtype=np.float64)
    values = np.asarray(rates, dtype=np.float64)
    if points.ndim != 1 or points.shape != values.shape or points.size == 0:
        raise ValueError("A zero curve needs one rate per tenor, and at least one tenor.")
    if not (np.all(np.isfinite(points)) and np.all(np.isfinite(values))):
        raise ValueError("A zero curve's tenors and rates must be finite numbers.")
    order = np.argsort(points)
    if np.any(np.diff(points[order]) == 0.0):
        raise ValueError("A zero curve's tenors must be distinct.")
    return points[order], values[order]


def discount_factors(
    times: Sequence[float] | FloatArray,
    tenors: Sequence[float] | FloatArray,
    rates: Sequence[float] | FloatArray,
    *,
    shift: float = 0.0,
    compounding: str = "continuous",
) -> FloatArray:
    """The discount factor at each time in years, on the curve shifted by ``shift``."""
    if compounding not in COMPOUNDING:
        choices = ", ".join(COMPOUNDING)
        raise ValueError(f"compounding must be one of {choices}, not {compounding!r}.")
    points, values = _curve(tenors, rates)
    when = np.asarray(times, dtype=np.float64)
    rate = np.interp(when, points, values) + shift
    if compounding == "continuous":
        result: FloatArray = np.exp(-rate * when)
    else:
        if np.any(rate <= -1.0):
            raise ValueError(
                "An annual rate of -100% or below has no discount factor; the curve's lowest "
                f"rate is {float(np.min(rate)):.4g}. Are the rates in percent?"
            )
        result = (1.0 + rate) ** -when
    return result


def present_value(
    times: Sequence[float] | FloatArray,
    flows: Sequence[float] | FloatArray,
    tenors: Sequence[float] | FloatArray,
    rates: Sequence[float] | FloatArray,
    *,
    shift: float = 0.0,
    compounding: str = "continuous",
) -> float:
    """The present value of ``flows`` paid at ``times`` in years, on the zero curve; NaN is 0."""
    when = np.asarray(times, dtype=np.float64)
    amounts = np.nan_to_num(np.asarray(flows, dtype=np.float64))
    if when.shape != amounts.shape:
        raise ValueError("Give one time per cash flow.")
    later = when > 0.0
    factors = discount_factors(when[later], tenors, rates, shift=shift, compounding=compounding)
    return float(np.sum(amounts[later] * factors))


def pv01(
    times: Sequence[float] | FloatArray,
    flows: Sequence[float] | FloatArray,
    tenors: Sequence[float] | FloatArray,
    rates: Sequence[float] | FloatArray,
    *,
    bump: float = BASIS_POINT,
    compounding: str = "continuous",
) -> float:
    """``PV(r + bump) - PV(r)``: the value change for a parallel shift, by default 1bp up.

    Pass ``bump=-BASIS_POINT`` for a fall, such as IE01 on a real curve when breakeven inflation
    rises by one basis point.
    """
    base = present_value(times, flows, tenors, rates, compounding=compounding)
    bumped = present_value(times, flows, tenors, rates, shift=bump, compounding=compounding)
    return bumped - base
