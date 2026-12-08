"""Portfolio weights from a signal: dollar-neutral, beta-neutral, and long-only; market returns.

Every function is known at the close of its bar, so weights built from it never look ahead.
"""

from __future__ import annotations

import math

import numpy as np

from quant_toolbox._types import FloatArray
from quant_toolbox.performance import bar_returns
from quant_toolbox.research._evaluation import DELISTING_RETURN


def dollar_neutral_weights(signal: FloatArray) -> FloatArray:
    """Dollar-neutral weights from cross-sectional signal ranks, with gross exposure 1.

    Each bar's valid signals are ranked 0 to n - 1 (ties in column order), centred, and scaled
    so absolute weights sum to 1; a bar with fewer than two valid signals holds nothing.
    """
    values = np.asarray(signal, dtype=np.float64)
    valid = np.isfinite(values)
    count = valid.sum(axis=1)
    order = _ordinal(np.where(valid, values, np.inf))
    centred = np.where(valid, order - (count[:, None] - 1) / 2.0, 0.0)
    gross = np.abs(centred).sum(axis=1)
    held = (count >= 2) & (gross > 0.0)
    weights: FloatArray = np.zeros(values.shape)
    weights[held] = centred[held] / gross[held, None]
    return weights


def _ordinal(values: FloatArray) -> FloatArray:
    """Each row's 0-based ordinal ranks, ties broken by column order (a stable sort)."""
    order = np.argsort(values, axis=1, kind="mergesort")
    ranks = np.empty(values.shape)
    np.put_along_axis(ranks, order, np.broadcast_to(np.arange(values.shape[1]), values.shape), 1)
    return ranks


def market_returns(prices: FloatArray, delisting_return: float = DELISTING_RETURN) -> FloatArray:
    """Equal-weight market return per bar: the mean over assets priced at the previous close.

    Row 0 has no previous close and is 0, as in `quant_toolbox.performance.bar_returns`.
    """
    returns, _ = bar_returns(prices, delisting_return)
    market: FloatArray = np.zeros(prices.shape[0])
    held = np.isfinite(prices[:-1])
    count = held.sum(axis=1)
    total = np.where(held, returns[1:], 0.0).sum(axis=1)
    market[1:] = np.divide(total, count, out=np.zeros(count.shape), where=count > 0)
    return market


def rolling_betas(prices: FloatArray, window: int, market: FloatArray | None = None) -> FloatArray:
    """Each asset's beta to the market over the ``window`` bars ending at t (NaN before then).

    Known at the close of bar t, so weights built from it never look ahead.
    """
    returns, _ = bar_returns(prices)
    market = market_returns(prices) if market is None else np.asarray(market, dtype=np.float64)
    bars = prices.shape[0]
    betas: FloatArray = np.full(prices.shape, np.nan)
    if window < 1 or bars <= window:
        return betas
    windows = np.lib.stride_tricks.sliding_window_view(market[1:], window)  # ends at bars 1..
    centred = windows - windows.mean(axis=1, keepdims=True)
    spread = np.einsum("ij,ij->i", centred, centred)
    covariance = np.zeros((windows.shape[0], prices.shape[1]))
    total = np.zeros(covariance.shape)
    for k in range(window):  # sum over each window's bars of centred market times returns
        covariance += centred[:, k, None] * returns[1 + k : 1 + k + windows.shape[0]]
        total += returns[1 + k : 1 + k + windows.shape[0]]
    covariance -= centred.sum(axis=1)[:, None] * total / window  # centring the returns too
    ends = np.arange(window, window + windows.shape[0])  # bar t of window ending at t
    keep = (spread > 0.0) & (ends < bars)
    betas[ends[keep]] = covariance[keep] / spread[keep, None]
    return betas


def beta_neutral_weights(signal: FloatArray, betas: FloatArray) -> FloatArray:
    """Rank weights with zero net dollars and zero beta, scaled to gross exposure 1."""
    ranked = dollar_neutral_weights(np.where(np.isfinite(betas), signal, np.nan))
    weights = np.zeros(signal.shape)
    for bar in range(signal.shape[0]):
        valid = (ranked[bar] != 0.0) & np.isfinite(betas[bar])
        if int(valid.sum()) < 3:
            continue
        exposures = np.column_stack([np.ones(int(valid.sum())), betas[bar, valid]])
        fit, *_ = np.linalg.lstsq(exposures, ranked[bar, valid], rcond=None)
        neutral = ranked[bar, valid] - exposures @ fit
        gross = float(np.abs(neutral).sum())
        if gross > 1e-12:
            weights[bar, valid] = neutral / gross
    return weights


def long_only_weights(signal: FloatArray, quantiles: int = 5) -> FloatArray:
    """Equal weights on the top 1 / ``quantiles`` of assets by signal, summing to 1."""
    weights = np.zeros(signal.shape)
    for bar in range(signal.shape[0]):
        valid = np.flatnonzero(np.isfinite(signal[bar]))
        if valid.size == 0:
            continue
        count = max(1, valid.size // quantiles)
        top = valid[np.argsort(signal[bar, valid], kind="mergesort")[-count:]]
        weights[bar, top] = 1.0 / count
    return weights


def long_short_weights(signal: FloatArray, quantiles: int = 5) -> FloatArray:
    """Long the top and short the bottom 1 / ``quantiles`` of assets by signal: gross 1, net 0.

    Each bar takes ``count = max(1, valid // quantiles)`` of its finite signals per leg, each long
    leg name at +0.5 / count and each short at -0.5 / count. A bar too small for two separate legs
    (``2 * count > valid``) holds nothing. Ties are broken by column order, as in
    `long_only_weights`.
    """
    if quantiles < 2:
        raise ValueError(f"quantiles must be at least 2; got {quantiles}.")
    weights = np.zeros(signal.shape)
    for bar in range(signal.shape[0]):
        valid = np.flatnonzero(np.isfinite(signal[bar]))
        count = max(1, valid.size // quantiles)
        if 2 * count > valid.size:
            continue
        ordered = valid[np.argsort(signal[bar, valid], kind="mergesort")]
        weights[bar, ordered[-count:]] = 0.5 / count
        weights[bar, ordered[:count]] = -0.5 / count
    return weights


def cap_weights(weights: FloatArray, max_weight: float) -> FloatArray:
    """Clip each absolute weight to ``max_weight``, keeping its sign.

    Nothing is redistributed, so gross exposure may fall (a capped book can end below its gross).
    Cap after `scale_gross`, not before it, so the cap is the last word on each name. The cap is
    on target weights: between rebalances, held weights drift with prices and can exceed it.
    """
    if not (math.isfinite(max_weight) and max_weight > 0.0):
        raise ValueError(f"max_weight must be positive and finite; got {max_weight}.")
    values = _finite(weights)
    capped: FloatArray = np.clip(values, -max_weight, max_weight)
    return capped


def scale_gross(weights: FloatArray, gross: float = 1.0) -> FloatArray:
    """Rescale each bar with nonzero gross exposure so its absolute weights sum to ``gross``.

    A bar with no position stays zero. Net exposure scales by the same factor, so a dollar-neutral
    book stays dollar-neutral and a long-only book of net 1 scaled to gross 2 has net 2.
    """
    if not (math.isfinite(gross) and gross > 0.0):
        raise ValueError(f"gross must be positive and finite; got {gross}.")
    values = _finite(weights)
    total = np.abs(values).sum(axis=1, keepdims=True)
    scaled: FloatArray = np.zeros(values.shape)
    np.divide(values * gross, total, out=scaled, where=total > 0.0)
    return scaled


def _finite(weights: FloatArray) -> FloatArray:
    """The weights as floats, refusing missing or infinite values rather than passing them on."""
    values = np.asarray(weights, dtype=np.float64)
    if not np.isfinite(values).all():
        raise ValueError("weights hold missing or infinite values: give 0 for no position.")
    return values


def rolling_volatility(returns: FloatArray, periods_per_year: int, window: int) -> FloatArray:
    """Annualised volatility over the ``window`` returns ending at each bar.

    The sample standard deviation (n - 1) times ``sqrt(periods_per_year)``, per column. NaN before a
    full window and where a window holds a missing return. Known at the close of its bar.
    """
    if window < 2 or periods_per_year < 1:
        raise ValueError("window must be at least 2, and periods_per_year at least 1.")
    values = np.asarray(returns, dtype=np.float64)
    flat = values.ndim == 1
    columns = values[:, None] if flat else values
    vol: FloatArray = np.full(columns.shape, np.nan)
    if columns.shape[0] >= window:
        windows = np.lib.stride_tricks.sliding_window_view(columns, window, axis=0)
        vol[window - 1 :] = windows.std(axis=-1, ddof=1) * np.sqrt(periods_per_year)
    return vol[:, 0] if flat else vol


def volatility_scale(
    returns: FloatArray,
    target: float,
    periods_per_year: int,
    window: int,
    *,
    cap: float = 2.0,
) -> FloatArray:
    """The multiplier ``min(cap, target / vol)`` that sizes each column to ``target`` volatility.

    ``vol`` is `rolling_volatility`. Each column is sized alone: correlations are ignored, so a book
    of several scaled columns is not at ``target``. NaN before a full window, where a window holds a
    missing return, or where vol is 0. Known at the close of bar t, so it never looks ahead: as a
    weight at bar t in `run_backtest`, it is held over bar t + 1 + ``lag``. ``returns`` may be
    simple or log returns; the scale follows whichever the caller passes.
    """
    if target <= 0.0 or cap <= 0.0:
        raise ValueError("target and cap must be positive.")
    vol = rolling_volatility(returns, periods_per_year, window)
    with np.errstate(divide="ignore", invalid="ignore"):
        scale: FloatArray = np.where(vol > 0.0, np.minimum(cap, target / vol), np.nan)
    return scale
