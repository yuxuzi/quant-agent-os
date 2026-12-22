"""The store: every strategy the firm keeps, listed by name in this file.

This file and the strategies in `strategies/` are the firm's. What a store does with them (find a
strategy by name, give its weights at the last bar, walk it forward, check a rebalance code, warn on
missing returns, and summarise) is the `Store` of quant-agent-os's Quant Strategies product
(`quant_strategies`), and serving it is that product's `strategy_store`. Neither is copied into this
project, so a fix to them reaches the firm through an upgrade of quant-agent-os.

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
from quant_strategies import Store

from .strategies import equal_weight, inverse_volatility, minimum_variance, momentum, risk_parity

Builder = Callable[[np.ndarray], Mapping[str, np.ndarray]]  # prices (rows by assets) to panels

# The builder of each strategy's prepared data, by strategy name. Each builder takes a price panel
# (one row per price row) and returns its panels, one row per return row, as `walk_forward` takes.
BUILDERS: Mapping[str, Builder] = {}

STORE = Store(
    (
        equal_weight.STRATEGY,
        inverse_volatility.STRATEGY,
        momentum.STRATEGY,
        minimum_variance.STRATEGY,
        risk_parity.STRATEGY,
    ),
    builders=BUILDERS,
)
