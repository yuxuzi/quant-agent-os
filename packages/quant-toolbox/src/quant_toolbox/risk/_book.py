"""A book of positions: exposures, concentration, simulated history, risk shares, and stress.

Conventions:
- Positions are weights: market value over NAV, with shorts negative. Gross is the sum of absolute
  weights, and net is their sum. NaN counts as no position. The Herfindahl index is the sum of
  squared shares of gross, and the effective number of positions its reciprocal.
- Return-based risk is historical simulation: today's weights applied to each past bar's asset
  returns. It describes today's book, not what the fund earned. A missing asset return counts
  as 0 in that bar.
- A risk share is ``w_i * (C w)_i / (w' C w)``, with C the sample covariance of asset returns, so
  shares sum to 1 (Euler). A book with no variance, or only rounding left over from an exact
  hedge (see `FLAT`), has shares of 0.
- A stress is a return per asset applied to today's weights, linearly: no second-order effects.
- Books net by instrument: the firm's weight in a name is the sum of every book's weight in it, so
  one book's long and another's short cancel. The netting offset is the sum of the books' own gross
  less the gross of the netted weights. Net does not change with netting.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from quant_toolbox._types import FloatArray
from quant_toolbox.risk._decomposition import FLAT

UNGROUPED = "Ungrouped"


@dataclass(frozen=True)
class Exposures:
    """The size and concentration of a book."""

    gross: float
    net: float
    long: float
    short: float
    positions: int
    largest: float  # the largest absolute weight
    top_five: float  # the sum of the five largest absolute weights
    effective_positions: float  # 1 / sum of squared shares of gross
    herfindahl: float = 0.0  # sum of squared shares of gross; 1 / effective_positions


def exposures(weights: FloatArray) -> Exposures:
    """Measure one row of weights; NaN counts as no position.

    An empty vector is a valid empty book: every exposure is zero and ``positions`` is 0.
    """
    values = np.nan_to_num(np.asarray(weights, dtype=np.float64))
    sizes = np.sort(np.abs(values))[::-1]
    gross = float(sizes.sum())
    herfindahl = float(np.sum((sizes / gross) ** 2)) if gross > 0.0 else 0.0
    effective = 1.0 / herfindahl if gross > 0.0 else 0.0
    return Exposures(
        gross=gross,
        net=float(values.sum()),
        long=float(values[values > 0.0].sum()),
        short=float(values[values < 0.0].sum()),
        positions=int(np.count_nonzero(values)),
        largest=float(sizes[0]) if sizes.size else 0.0,
        top_five=float(sizes[:5].sum()),
        effective_positions=effective,
        herfindahl=herfindahl,
    )


def group_exposures(
    assets: list[str], weights: FloatArray, groups: dict[str, str]
) -> dict[str, tuple[float, float]]:
    """Return ``{group: (net, gross)}`` for positions held, largest gross first."""
    totals: dict[str, tuple[float, float]] = {}
    for asset, weight in zip(assets, np.nan_to_num(weights), strict=True):
        if weight == 0.0:
            continue
        group = groups.get(asset, UNGROUPED)
        net, gross = totals.get(group, (0.0, 0.0))
        totals[group] = (net + float(weight), gross + abs(float(weight)))
    return dict(sorted(totals.items(), key=lambda item: -item[1][1]))


def simulated_returns(weights: FloatArray, asset_returns: FloatArray) -> FloatArray:
    """Today's ``weights`` applied to each past bar's returns (bars by assets)."""
    result: FloatArray = np.nan_to_num(asset_returns) @ np.nan_to_num(weights)
    return result


def risk_shares(weights: FloatArray, asset_returns: FloatArray) -> FloatArray:
    """Each asset's share of book variance; missing returns count as zero, infinite values refuse.

    Shares sum to 1 for a risky book and are zero for a riskless book.
    """
    raw_held = np.asarray(weights, dtype=np.float64)
    raw_returns = np.asarray(asset_returns, dtype=np.float64)
    if np.isinf(raw_held).any():
        raise ValueError("weights must not contain infinite values.")
    if raw_returns.ndim != 2:
        raise ValueError("asset_returns must be a two-dimensional bars-by-assets array.")
    if raw_returns.shape[1] != raw_held.size:
        raise ValueError(
            f"asset_returns has {raw_returns.shape[1]} assets but weights has {raw_held.size}."
        )
    if np.isinf(raw_returns).any():
        raise ValueError("asset_returns must not contain infinite values.")
    held = np.nan_to_num(raw_held, nan=0.0)
    returns = np.nan_to_num(raw_returns, nan=0.0)
    if returns.ndim != 2 or returns.shape[0] < 2 or not returns.shape[1]:
        return np.zeros(held.shape)
    covariance = np.atleast_2d(np.cov(returns, rowvar=False, ddof=1))
    marginal = covariance @ held
    variance = float(held @ marginal)
    scale = float(np.abs(held) @ np.sqrt(np.clip(np.diag(covariance), 0.0, None)))
    if variance <= 0.0 or np.sqrt(variance) <= FLAT * scale:
        return np.zeros(held.shape)
    shares: FloatArray = held * marginal / variance
    return shares


def stress_return(weights: FloatArray, shocks: FloatArray) -> float:
    """The book's return when each asset moves by its shock: the weights times the shocks."""
    held = np.nan_to_num(np.asarray(weights, dtype=np.float64))
    moves = np.asarray(shocks, dtype=np.float64)
    if held.shape != moves.shape:
        raise ValueError(
            f"A stress needs one shock per weight, in the same order; got {held.size} weights "
            f"and {moves.size} shocks."
        )
    return float(held @ moves)


@dataclass(frozen=True)
class NettedBooks:
    """Several books' weights summed by instrument, and what the netting removed."""

    weights: dict[str, float]  # the firm's weight per instrument, sorted by name
    gross: float  # gross of the netted weights
    gross_of_books: float  # the sum of each book's own gross
    offset: float  # gross_of_books - gross: exposure one book's position cancels in another's
    net: float


def net_books(books: Mapping[str, Mapping[str, float]]) -> NettedBooks:
    """Net several books' weights by instrument; NaN counts as no position.

    ``books`` maps a book (a pod, a sleeve, an account) to its weights by instrument, each as a
    fraction of the same capital, such as the firm's NAV.
    """
    netted: dict[str, float] = {}
    gross_of_books = 0.0
    for weights in books.values():
        for name, weight in weights.items():
            value = float(weight)
            if np.isfinite(value):
                netted[name] = netted.get(name, 0.0) + value
                gross_of_books += abs(value)
    ordered = dict(sorted(netted.items()))
    gross = float(sum(abs(value) for value in ordered.values()))
    return NettedBooks(
        weights=ordered,
        gross=gross,
        gross_of_books=gross_of_books,
        offset=gross_of_books - gross,
        net=float(sum(ordered.values())),
    )
