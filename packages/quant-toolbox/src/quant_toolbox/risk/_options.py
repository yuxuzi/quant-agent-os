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
- A leg's ``strike_scale`` converts the contract's strike to the spot's units (a strike of 5000 on
  an index future quoted in hundreds has a scale of 0.01). The default 1.0 keeps every payoff.
  `option_payoff` refuses a leg whose scaled strike is more than `STRIKE_SANITY` (20) times
  above or below the spot (the median of the finite spots, for an array): that is nearly always
  a strike in other units, and a payoff of zero or of the whole notional would be silently wrong.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Literal

import numpy as np

from quant_toolbox._types import FloatArray


STRIKE_SANITY = 20.0  # the factor between a leg's scaled strike and the spot that is refused


@dataclass(frozen=True)
class OptionLeg:
    """One option position: its right, strike, expiry, signed quantity, and multiplier.

    ``strike_scale`` times ``strike`` is the strike in the spot's units (default 1.0: the same).
    """

    right: Literal["put", "call"]
    strike: float
    expiry: date
    quantity: float
    multiplier: float = 100.0
    strike_scale: float = 1.0

    def __post_init__(self) -> None:
        if self.right not in ("put", "call"):
            raise ValueError(f"right is 'put' or 'call'; got {self.right!r}.")
        if not (math.isfinite(self.strike) and self.strike > 0.0):
            raise ValueError(f"strike is a positive price; got {self.strike}.")
        if not math.isfinite(self.quantity):
            raise ValueError(f"quantity is a finite signed count; got {self.quantity}.")
        if not (math.isfinite(self.multiplier) and self.multiplier > 0.0):
            raise ValueError(f"multiplier is a positive number of units; got {self.multiplier}.")
        if not (math.isfinite(self.strike_scale) and self.strike_scale > 0.0):
            raise ValueError(f"strike_scale is a positive factor; got {self.strike_scale}.")

    @property
    def scaled_strike(self) -> float:
        """The strike in the spot's units: ``strike * strike_scale``."""
        return self.strike * self.strike_scale


def option_payoff(
    legs: tuple[OptionLeg, ...] | list[OptionLeg], spot: float | FloatArray
) -> FloatArray:
    """The intrinsic payoff at expiry of ``legs`` at each ``spot`` (a number or an array).

    Each leg's strike is read in the spot's units (``strike * strike_scale``). A leg whose scaled
    strike is more than `STRIKE_SANITY` times above or below the spot (the median finite spot,
    for an array) raises `ValueError` naming the leg, as the strike is then probably in other
    units: set the leg's ``strike_scale``.
    """
    prices = np.asarray(spot, dtype=np.float64)
    _check_strikes(legs, prices)
    total: FloatArray = np.zeros(prices.shape, dtype=np.float64)
    for leg in legs:
        units = leg.quantity * leg.multiplier
        if leg.right == "put":
            total = total + units * np.maximum(leg.scaled_strike - prices, 0.0)
        else:
            total = total + units * np.maximum(prices - leg.scaled_strike, 0.0)
    return total


def _check_strikes(legs: tuple[OptionLeg, ...] | list[OptionLeg], prices: FloatArray) -> None:
    finite = prices[np.isfinite(prices) & (prices > 0.0)]
    if finite.size == 0:
        return
    level = float(np.median(finite))
    for at, leg in enumerate(legs, start=1):
        ratio = leg.scaled_strike / level
        if ratio > STRIKE_SANITY or ratio < 1.0 / STRIKE_SANITY:
            raise ValueError(
                f"leg {at} ({leg.right} struck {leg.strike:g}, scale {leg.strike_scale:g}) has "
                f"a strike of {leg.scaled_strike:g} in the spot's units, {ratio:.3g} times the "
                f"spot {level:g}; the limit is a factor of {STRIKE_SANITY:g}. The strike is "
                "probably in other units than the spot: set the leg's strike_scale (for "
                "example 0.01 for a strike quoted in hundredths of the spot's unit)."
            )


def leg_coverage(leg: OptionLeg, spot: float) -> float:
    """The signed notional a leg protects at ``spot``: its strike times its units while in the
    money."""
    if math.isnan(spot):
        return math.nan
    strike = leg.scaled_strike
    in_the_money = spot < strike if leg.right == "put" else spot > strike
    return leg.quantity * leg.multiplier * strike if in_the_money else 0.0
