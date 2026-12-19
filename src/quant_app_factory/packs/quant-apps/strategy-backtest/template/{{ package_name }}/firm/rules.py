"""Your firm's own portfolio rules. This file is yours to change.

A rule turns signal scores into target weights (bars by assets, as fractions of NAV). Weights at
bar t may use prices and scores up to bar t only. The backtest lags, drifts, and costs them. A
firm's optimizer can also write a weights file instead: set ``weights_file`` in ``config.toml``.
For example::

    import numpy as np

    from quant_toolbox.data import FloatArray
    from ..parameters import Parameters


    def top_ten_equal(prices: FloatArray, signal: FloatArray, parameters: Parameters) -> FloatArray:
        \"\"\"Equal weights on the ten highest scores.\"\"\"
        weights = np.zeros(signal.shape)
        for bar in range(signal.shape[0]):
            valid = np.flatnonzero(np.isfinite(signal[bar]))
            top = valid[np.argsort(signal[bar, valid])[-10:]]
            if top.size:
                weights[bar, top] = 1.0 / top.size
        return weights


    RULES = {"top_ten_equal": top_ten_equal}

Then set ``exposure = "top_ten_equal"`` in ``config.toml``.

A rule can also be a Quant Toolbox ``Strategy`` (decision 0043): a rule from the history up to
a bar to that bar's weights, with its name, version, parameters, and limits. Put it in
``STRATEGIES`` and set ``exposure`` to its name; the backtest runs it with ``walk_forward`` at this
application's rebalance schedule, lag, and costs, and the results carry its ``spec_hash``, the
identity a study counts::

    from quant_toolbox.strategies.examples import INVERSE_VOLATILITY

    STRATEGIES = {INVERSE_VOLATILITY.name: INVERSE_VOLATILITY}
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from quant_toolbox.data import FloatArray
from quant_toolbox.strategies import Strategy

RULES: dict[str, Callable[[FloatArray, FloatArray, Any], FloatArray]] = {}
STRATEGIES: dict[str, Strategy] = {}
