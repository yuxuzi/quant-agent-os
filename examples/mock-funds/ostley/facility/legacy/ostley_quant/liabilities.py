# Liability valuation for the risk pack. Fixed flows use the nominal curve; linked flows are real
# and use the real curve, which equals indexing by breakeven and discounting nominally.
import math

from . import curves


def present_value(flows, tenors, nominal, real, n_shift=0.0, r_shift=0.0):
    # flows: list of (years_from_valuation, leg, amount); shifts are decimals (1 bp = 0.0001)
    total = 0.0
    for t, leg, amount in flows:
        if leg == "fixed":
            r = curves.zero_rate(tenors, [x + n_shift for x in nominal], t)
        else:
            r = curves.zero_rate(tenors, [x + r_shift for x in real], t)
        total += amount * math.exp(-r * t)
    return total


def pv01(flows, tenors, nominal, real):
    # both curves up one basis point, in parallel
    base = present_value(flows, tenors, nominal, real)
    return present_value(flows, tenors, nominal, real, 0.0001, 0.0001) - base


def ie01(flows, tenors, nominal, real):
    # breakeven up one basis point: real down one basis point, nominal fixed
    base = present_value(flows, tenors, nominal, real)
    return present_value(flows, tenors, nominal, real, 0.0, -0.0001) - base
