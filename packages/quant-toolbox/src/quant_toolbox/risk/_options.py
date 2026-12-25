"""Option payoffs at expiry, and the notional a leg covers, for hedged books.

Conventions:
- A leg is a put or a call, with a strike, an expiry date, a signed quantity (positive long,
  negative
  short), and a multiplier (the units per contract). Right and direction are kept distinct: a short
  put is not a call, and a long put is not a short one.
- `option_payoff` is the intrinsic value at expiry, ``sum(quantity * multiplier * max(K - S, 0))``
  for
  puts and ``sum(quantity * multiplier * max(S - K, 0))`` for calls. It ignores the premium and the
  time to expiry, so a leg's ``expiry`` is carried for the caller and not used here.
- `leg_coverage` is the notional a leg protects at a spot: ``quantity * multiplier * strike`` while
  the
  leg is in the money (a put with ``S < K``, a call with ``S > K``), and 0 otherwise. It is
  delta-free:
  it does not scale with the option's sensitivity, and a short leg covers with a negative sign.
- Spots and payoffs are in the same currency as the strike; NaN spot gives a NaN payoff.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Literal

import numpy as np

from quant_toolbox._types import FloatArray


@dataclass(frozen=True)
class OptionLeg:
    """One option position: its right, strike, expiry, signed quantity, and multiplier."""

    right: Literal["put", "call"]
    strike: float
    expiry: date
    quantity: float
    multiplier: float = 100.0

    def __post_init__(self) -> None:
        if self.right not in ("put", "call"):
            raise ValueError(f"right is 'put' or 'call'; got {self.right!r}.")
        if not (math.isfinite(self.strike) and self.strike > 0.0):
            raise ValueError(f"strike is a positive price; got {self.strike}.")
        if not math.isfinite(self.quantity):
            raise ValueError(f"quantity is a finite signed count; got {self.quantity}.")
        if not (math.isfinite(self.multiplier) and self.multiplier > 0.0):
            raise ValueError(f"multiplier is a positive number of units; got {self.multiplier}.")


def option_payoff(
    legs: tuple[OptionLeg, ...] | list[OptionLeg], spot: float | FloatArray
) -> FloatArray:
    """The intrinsic payoff at expiry of ``legs`` at each ``spot`` (a number or an array)."""
    prices = np.asarray(spot, dtype=np.float64)
    total: FloatArray = np.zeros(prices.shape, dtype=np.float64)
    for leg in legs:
        units = leg.quantity * leg.multiplier
        if leg.right == "put":
            total = total + units * np.maximum(leg.strike - prices, 0.0)
        else:
            total = total + units * np.maximum(prices - leg.strike, 0.0)
    return total


def leg_coverage(leg: OptionLeg, spot: float) -> float:
    """The signed notional a leg protects at ``spot``: its strike times its units while in the
    money."""
    if math.isnan(spot):
        return math.nan
    in_the_money = spot < leg.strike if leg.right == "put" else spot > leg.strike
    return leg.quantity * leg.multiplier * leg.strike if in_the_money else 0.0
