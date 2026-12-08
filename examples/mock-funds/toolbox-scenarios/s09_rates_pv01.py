"""Rates analyst at Ilford Fixed Income: present value and PV01 of three bonds on a zero curve.

Quirks: the zero curve has a negative rate at the short end; one bond's semi-annual coupon is NaN
in the feed; another bond has a cash flow at t=0 (already paid); curve tenors come in unsorted.
Every name and number is generated.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from _harness import Outcome

from quant_toolbox.risk import (
    BASIS_POINT,
    COMPOUNDING,
    FLAT,
    discount_factors,
    present_value,
    pv01,
)

# Tenors are unsorted on purpose, as a feed might deliver them.
TENORS = np.array([2.0, 0.5, 5.0, 1.0, 10.0, 30.0])
RATES = np.array([0.031, -0.002, 0.036, 0.012, 0.042, 0.047])


def _bond_flows() -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Cash flows as (times in years, amounts) for three bonds, built by hand."""
    two_year_times = np.array([0.0, 1.0, 2.0])
    two_year_flows = np.array([1.0, 4.0, 104.0])  # the 1.0 at t=0 is already paid
    semi_times = np.arange(1, 11) * 0.5
    semi_flows = np.full(10, 1.25)
    semi_flows[5] = np.nan  # the 3.0-year coupon is missing from the feed
    semi_flows[-1] += 100.0
    zero_times = np.array([10.0])
    zero_flows = np.array([100.0])
    return {
        "2y 4% annual": (two_year_times, two_year_flows),
        "5y 2.5% semi": (semi_times, semi_flows),
        "10y zero": (zero_times, zero_flows),
    }


def _hand_factors(times: np.ndarray, shift: float, compounding: str) -> np.ndarray:
    """Discount factors by hand: linear interpolation of the sorted curve, then closed form."""
    order = np.argsort(TENORS)
    rate = np.interp(times, TENORS[order], RATES[order]) + shift
    if compounding == "continuous":
        return np.asarray(np.exp(-rate * times), dtype=np.float64)
    return np.asarray((1.0 + rate) ** (-times), dtype=np.float64)


def _hand_pv(times: np.ndarray, flows: np.ndarray, shift: float, compounding: str) -> float:
    keep = (times > 0.0) & np.isfinite(flows)
    return float(np.sum(flows[keep] * _hand_factors(times[keep], shift, compounding)))


def run(out: Path) -> Outcome:
    """Present value and PV01 by closed form and bump-and-reprice, for each compounding."""
    del out  # no files are written
    o = Outcome()
    bonds = _bond_flows()
    o.true(
        "the constants are the documented ones",
        FLAT == 1e-6 and BASIS_POINT == 1e-4 and COMPOUNDING == ("continuous", "annual"),
    )

    for compounding in COMPOUNDING:
        for label, (times, flows) in bonds.items():
            want_pv = _hand_pv(times, flows, 0.0, compounding)
            got_pv = present_value(times, flows, TENORS, RATES, compounding=compounding)
            o.close(f"PV {label} {compounding}", got_pv, want_pv)
            want_bump = _hand_pv(times, flows, BASIS_POINT, compounding) - want_pv
            got_bump = pv01(times, flows, TENORS, RATES, compounding=compounding)
            o.close(f"PV01 {label} {compounding} by bump", got_bump, want_bump)
            o.true(f"PV01 {label} {compounding} is negative", got_bump < 0.0, f"{got_bump:.6f}")
        sample = np.array([0.25, 0.5, 3.0, 7.5, 40.0])
        o.close(
            f"discount factors {compounding} at five times",
            float(
                np.max(
                    np.abs(
                        discount_factors(sample, TENORS, RATES, compounding=compounding)
                        - _hand_factors(sample, 0.0, compounding)
                    )
                )
            ),
            0.0,
            abs_=1e-12,
        )

    times, flows = bonds["5y 2.5% semi"]
    o.close(
        "shift equals a bump",
        present_value(times, flows, TENORS, RATES, shift=-BASIS_POINT),
        _hand_pv(times, flows, -BASIS_POINT, "continuous"),
    )
    o.close(
        "NaN flow counts as zero",
        present_value(times, flows, TENORS, RATES),
        _hand_pv(times, np.nan_to_num(flows), 0.0, "continuous"),
    )
    o.close(
        "t=0 flow left out",
        present_value(np.array([0.0]), np.array([50.0]), TENORS, RATES),
        0.0,
        abs_=1e-12,
    )

    o.close(
        "times out of order give the sorted present value (a sum does not depend on order)",
        present_value(np.array([2.0, 1.0]), np.array([100.0, 100.0]), TENORS, RATES),
        present_value(np.array([1.0, 2.0]), np.array([100.0, 100.0]), TENORS, RATES),
    )
    o.refuses(
        "an unknown compounding",
        lambda: present_value(
            np.array([1.0]), np.array([100.0]), TENORS, RATES, compounding="semi"
        ),
        (ValueError,),
        mentions="compounding",
    )

    unsorted = present_value(np.array([2.0, 1.0]), np.array([100.0, 100.0]), TENORS, RATES)
    sorted_pv = present_value(np.array([1.0, 2.0]), np.array([100.0, 100.0]), TENORS, RATES)
    o.finding(
        f"present_value accepts times out of order and returns {unsorted!r}, the same as sorted "
        f"({sorted_pv!r}); no refusal is documented"
    )
    o.finding(
        "discount_factors([-2.0], tenors, rates) returns "
        f"{discount_factors(np.array([-2.0]), TENORS, RATES)[0]:.6f} "
        "(a flow in the past, not refused); present_value drops t<=0 but discount_factors does not"
    )
    o.refuses(
        "an annual rate of -200%",
        lambda: discount_factors(
            np.array([1.0]), np.array([1.0, 2.0]), np.array([-2.0, -2.0]), compounding="annual"
        ),
        (ValueError,),
        mentions="percent",
    )
    o.finding(
        "FLAT is the volatility rounding threshold of risk.decomposition, not a rates constant; "
        "its name reads as 'flat curve'"
    )
    o.finding(
        "a NaN cash flow counts as zero in present_value with no warning (documented in the "
        "docstring): the "
        "missing 3.0-year coupon of 1.25 is worth "
        f"{_hand_pv(np.array([3.0]), np.array([1.25]), 0.0, 'continuous'):.4f} "
        "and the PV silently omits it"
    )
    return o
