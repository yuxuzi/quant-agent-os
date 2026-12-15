"""The firm's strategy store: every strategy the project serves, listed here by hand.

There is no discovery: a strategy joins the store by its module in ``strategies/`` and one line
below. Names must be unique; the store refuses to import otherwise.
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
    raise ValueError(f"Strategy names in STORE must be unique; got {_names}.")
