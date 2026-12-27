"""An example trend rule: an EWM crossover, a bounded response, and volatility targeting.

The chain is the one most trend books use, from Quant Toolbox: the crossover of a fast and a slow
exponentially weighted mean of the log-price level, in standard errors (`signals.crossover_signal`);
a response that is largest at sqrt(2) standard errors and fades for extreme ones
(`signals.bounded_response`); then one scale for the whole book that moves its trailing volatility
to the target (`risk.vol_target_scale`). It is written for any number of instruments, since the
contract runs it on generated data of its own width.
"""

from __future__ import annotations

import numpy as np
from quant_strategies import History, Limits, Strategy
from quant_toolbox import risk, signals

LENGTH = 126  # rows of the EWM kernel
VOL_WINDOW = 63  # rows of book returns behind the volatility scale
WARMUP = LENGTH + VOL_WINDOW - 1  # the first bar with a weight: the contract checks it is exact


def trend_rule(
    history: History, *, fast: float, slow: float, clip: float, vol_target: float
) -> np.ndarray:
    """Weights at the last bar of ``history``: signal per instrument, then one volatility scale."""
    tail = np.nan_to_num(history.returns[-(LENGTH + VOL_WINDOW) :])  # closed or unlisted: no move
    level = np.cumsum(np.log1p(tail), axis=0)
    z = signals.crossover_signal(level, fast, slow, length=LENGTH, vol=vol_target)
    raw = signals.bounded_response(np.nan_to_num(z), clip=clip) / tail.shape[1]
    scale = risk.vol_target_scale(raw, tail, vol_target, window=VOL_WINDOW, lag=1)[-1]
    weights: np.ndarray = raw[-1] * (scale if np.isfinite(scale) else 0.0)
    if history.listed is not None:
        weights = np.where(history.listed[-1], weights, 0.0)  # never hold what is not listed
    return weights


STRATEGY = Strategy(
    name="trend.example",
    version="1.0.0",
    rule=trend_rule,
    params={"fast": 8.0, "slow": 32.0, "clip": 2.75, "vol_target": 0.10},
    limits=Limits(long_only=False, gross=4.0, max_weight=1.0),
    convention=(
        "Daily close to close, decided at the close, traded one bar later. EWM crossover "
        f"({LENGTH}-row kernel) in standard errors, bounded response clipped at 2.75, book scaled "
        f"to 10% trailing volatility over {VOL_WINDOW} bars."
    ),
    warmup=WARMUP,
    cost_bps=2.0,
)
