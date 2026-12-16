"""The store: every strategy the firm keeps, listed by name in this file.

To add a strategy, write its module in `strategies/` with a `STRATEGY`, import it here, and add
it to `STORE`. Nothing is discovered: a strategy that is not listed is not in the store, not
checked, not carded, and not served.

A strategy that reads prepared data (a signal panel built from the prices, through `history.extra`)
also needs its builder in `BUILDERS`, by the strategy's name. The contract test and the served
tools pass the builder's panels to the rule, so a builder that reads a later price is refused.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

import numpy as np
from quant_toolbox.strategies import Strategy

from .strategies import equal_weight, inverse_volatility, minimum_variance, momentum, risk_parity

Builder = Callable[[np.ndarray], Mapping[str, np.ndarray]]  # prices (rows by assets) to panels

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

# The builder of each strategy's prepared data, by strategy name. Each builder takes a price panel
# (one row per price row) and returns its panels, one row per return row, as `walk_forward` takes.
BUILDERS: Mapping[str, Builder] = {}

_unbuilt = sorted(set(BUILDERS) - set(_names))
if _unbuilt:
    raise ValueError(f"BUILDERS names strategies that are not in STORE: {_unbuilt}.")


def names() -> list[str]:
    """The names of the strategies in the store, in order."""
    return list(_names)
