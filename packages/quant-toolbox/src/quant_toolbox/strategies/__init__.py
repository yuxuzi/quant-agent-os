"""Strategies: a plain rule from the history to target weights, with its limits, run walk-forward.

Deprecated in 1.1.0: import it from quant_strategies (Quant Strategies); removed in 2.0.

A rule sees a `History` cut at the bar it is called on, so it cannot read later data; `walk_forward`
runs it at each rebalance bar and holds its weights until the next, through `research.run_backtest`
with lagged trades and costs. `target_weights` gives the weights a rule says today. `Limits` are
checked on every weight a rule returns, and a breach is refused by name, never clipped. A
`Strategy` is a `quant_toolbox.testing.Strategy`, so the bias checks take it, and
`quant_toolbox.testing.assert_strategy_contract` runs them all in one call.

The examples in `quant_toolbox.strategies.examples` (equal weight, inverse volatility, momentum)
are the protocol in use, each with known answers.
"""

import sys
import warnings

from quant_toolbox.strategies._protocol import (
    History,
    LimitError,
    Limits,
    Strategy,
    StrategyError,
    StrategyResult,
    target_weights,
    walk_forward,
)

# Quant Toolbox's own modules import this copy (testing does), and they do not warn: a user who
# imports it, or a module of another package, does. The importer is the first frame outside the
# import machinery.
_frame = sys._getframe(0).f_back
while _frame is not None and _frame.f_globals.get("__name__", "").startswith("importlib"):
    _frame = _frame.f_back
_importer = _frame.f_globals.get("__name__", "") if _frame is not None else ""
if not (_importer == "quant_toolbox" or _importer.startswith("quant_toolbox.")):
    warnings.warn(
        "quant_toolbox.strategies is deprecated in 1.1.0: import it from quant_strategies "
        "(Quant Strategies); it is removed in 2.0.",
        DeprecationWarning,
        stacklevel=2,
    )

__all__ = [
    "History",
    "LimitError",
    "Limits",
    "Strategy",
    "StrategyError",
    "StrategyResult",
    "target_weights",
    "walk_forward",
]
