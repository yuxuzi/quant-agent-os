"""Signal building blocks for trend, carry, positioning, and hedged strategies, with conventions
stated.

Every function here is numpy only, typed, and known at the close of its bar: row t uses rows at or
before t. Arrays are bars by assets, rows oldest first.

- Exponential weights: `ewm_kernel` and `ewm_mean`, a finite window with a stated e-folding length;
  `crossover_signal`, the fast minus the slow mean of a log-return level in analytic standard errors
  (not a crossover on raw prices); and `ewm_zscore`, the standardised value of each bar.
- Bounded responses: `bounded_response`, an odd response that peaks at one, and `stochastic`, each
  value's place in its trailing range.
- Persistent states: `hysteresis`, entry and exit bands, and `hold_state`, a long/short/flat machine
  with a minimum hold and a block that stops entries, never exits.
- Drift: `drift_weights`, one bar of buy-and-hold drift of a book's weights.
"""

from quant_toolbox.signals._ewm import crossover_signal, ewm_kernel, ewm_mean, ewm_zscore
from quant_toolbox.signals._rules import bounded_response, drift_weights, stochastic
from quant_toolbox.signals._states import hold_state, hysteresis

__all__ = [
    "bounded_response",
    "crossover_signal",
    "drift_weights",
    "ewm_kernel",
    "ewm_mean",
    "ewm_zscore",
    "hold_state",
    "hysteresis",
    "stochastic",
]
