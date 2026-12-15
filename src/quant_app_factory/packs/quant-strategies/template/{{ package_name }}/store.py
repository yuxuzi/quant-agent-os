"""The store: every strategy the firm keeps, listed by name in this file.

To add a strategy, write its module in `strategies/` with a `STRATEGY`, import it here, and add
it to `STORE`. Nothing is discovered: a strategy that is not listed is not in the store, not
checked, not carded, and not served.
"""

from __future__ import annotations

from quant_toolbox.strategies import Strategy

from .strategies import equal_weight, inverse_volatility, minimum_variance, momentum, risk_parity

STORE: tuple[Strategy, ...] = (
    equal_weight.STRATEGY,
    inverse_volatility.STRATEGY,
    momentum.STRATEGY,
    minimum_variance.STRATEGY,
    risk_parity.STRATEGY,
)

_names = [strategy.name for strategy in STORE]
if len(set(_names)) != len(_names):
    raise ValueError(f"strategy names in STORE must be unique; got {_names}.")


def names() -> list[str]:
    """The names of the strategies in the store, in order."""
    return list(_names)


def get(name: str) -> Strategy:
    """The strategy called ``name``; a `ValueError` listing the names when there is none."""
    for strategy in STORE:
        if strategy.name == name:
            return strategy
    raise ValueError(f"no strategy {name!r} in the store; the store has {', '.join(_names)}.")
