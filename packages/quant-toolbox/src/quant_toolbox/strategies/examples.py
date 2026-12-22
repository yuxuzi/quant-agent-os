"""Three example strategies, each a rule and a ready `Strategy` object, with stated conventions.

Each rule takes a `History` and returns one weight per asset, long only and summing to at most 1.
An asset with no usable data on the bar (a missing latest return, or a volatility or momentum that
cannot be computed) gets weight 0. Each `Strategy` object below uses the rule's default parameters.

Deprecated in 1.1.0: import it from quant_strategies (Quant Strategies); removed in 2.0.
"""

from __future__ import annotations

import numpy as np

from quant_toolbox._types import FloatArray
from quant_toolbox.research import cap_weights, long_only_weights
from quant_toolbox.strategies._protocol import History, Limits, Strategy

__all__ = [
    "EQUAL_WEIGHT",
    "INVERSE_VOLATILITY",
    "MOMENTUM",
    "equal_weight",
    "inverse_volatility",
    "momentum",
]


def equal_weight(history: History) -> FloatArray:
    """One over n for each of the n assets with a finite return on the last bar; 0 for the rest.

    Warmup 0: it needs one bar of returns. It is the baseline a comparison needs.
    """
    finite = np.isfinite(history.returns[-1])
    weights: FloatArray = np.zeros(finite.shape)
    count = int(finite.sum())
    if count:
        weights[finite] = 1.0 / count
    return weights


def inverse_volatility(history: History, *, lookback: int = 63) -> FloatArray:
    """Weights proportional to 1 / volatility over the last ``lookback`` returns.

    Volatility is the sample standard deviation (ddof 1) of simple returns. An asset with zero
    volatility, or with a missing return in the window, gets 0. The rest are renormalised to sum
    to 1; if none is usable, every weight is 0.
    """
    if lookback < 2:
        raise ValueError(
            f"lookback must be at least 2 bars for a sample volatility; got {lookback}."
        )
    window = history.returns[-lookback:]
    if window.shape[0] < 2:
        raise ValueError(
            f"inverse_volatility needs at least 2 bars of returns; got {window.shape[0]}."
        )
    volatility = np.std(window, axis=0, ddof=1)
    usable = np.isfinite(volatility) & (volatility > 0.0)
    inverse: FloatArray = np.zeros(volatility.shape)
    inverse[usable] = 1.0 / volatility[usable]
    total = float(inverse.sum())
    normalised: FloatArray = inverse / total if total > 0.0 else inverse
    return normalised


def momentum(
    history: History, *, lookback: int = 63, quantiles: int = 5, max_weight: float | None = None
) -> FloatArray:
    """Equal weights on the top 1 / ``quantiles`` of assets by trailing return, summing to 1.

    The signal is the compounded return over the last ``lookback`` bars, so an asset with a
    missing return in that window is not ranked. The top ``max(1, n // quantiles)`` assets share
    the book equally, through `research.long_only_weights`. ``max_weight``, if given, then caps
    each weight through `research.cap_weights`, which leaves gross exposure below 1 if it binds.
    """
    if lookback < 1:
        raise ValueError(f"lookback must be at least 1 bar; got {lookback}.")
    if quantiles < 1:
        raise ValueError(f"quantiles must be at least 1; got {quantiles}.")
    if history.returns.shape[0] < lookback:
        raise ValueError(
            f"momentum needs {lookback} bars of returns; got {history.returns.shape[0]}."
        )
    window = history.returns[-lookback:]
    signal = np.prod(1.0 + window, axis=0) - 1.0
    weights: FloatArray = long_only_weights(signal[None, :], quantiles=quantiles)[0]
    if max_weight is not None:
        weights = cap_weights(weights[None, :], max_weight)[0]
    return weights


EQUAL_WEIGHT = Strategy(
    name="equal_weight",
    version="1.0.0",
    rule=equal_weight,
    params={},
    limits=Limits(long_only=True, gross=1.0),
    convention=(
        "One over n for each asset with a finite last return; fully invested; traded one bar "
        "after the close."
    ),
    warmup=0,
)

INVERSE_VOLATILITY = Strategy(
    name="inverse_volatility",
    version="1.0.0",
    rule=inverse_volatility,
    params={"lookback": 63},
    limits=Limits(long_only=True, gross=1.0),
    convention=(
        "Weights proportional to 1 over the sample (ddof 1) volatility of simple returns over 63 "
        "bars; fully invested; traded one bar after the close."
    ),
    warmup=63,
)

MOMENTUM = Strategy(
    name="momentum",
    version="1.0.0",
    rule=momentum,
    params={"lookback": 63, "quantiles": 5},
    limits=Limits(long_only=True, gross=1.0),
    convention=(
        "Equal weight on the top fifth by compounded return over 63 bars; no cap; traded one bar "
        "after the close."
    ),
    warmup=63,
)
