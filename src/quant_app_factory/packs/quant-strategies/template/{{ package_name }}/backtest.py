"""Target weights and walk-forward backtests of the store's strategies, for the CLI and the server.

Results are research: the weights a rule gives today, and how a rule would have done. They are
not orders, and nothing here reads positions or sends anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from quant_toolbox.strategies import Strategy, target_weights, walk_forward

from .store import STORE

REBALANCE_CODES = ("D", "W", "M", "Q")


class UnknownStrategyError(ValueError):
    """A name the store does not hold; the message lists the names it does."""


@dataclass(frozen=True)
class WeightsSummary:
    """The target weights a strategy gives at the last bar, with what they rest on."""

    strategy: str
    version: str
    spec_hash: str
    weights: dict[str, float]
    conventions: dict[str, str]
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class BacktestSummary:
    """A walk-forward backtest of a strategy over a returns file: totals, not the series."""

    strategy: str
    version: str
    spec_hash: str
    bars: int
    decisions: int
    rebalance: str
    cost_bps: float
    total_return: float
    mean_turnover: float
    total_costs: float
    conventions: dict[str, str]
    warnings: list[str] = field(default_factory=list)


def names() -> tuple[str, ...]:
    """The names of the store's strategies, in order."""
    return tuple(strategy.name for strategy in STORE)


def find(name: str) -> Strategy:
    """The store's strategy called ``name``; refuses an unknown name with the names it holds."""
    for strategy in STORE:
        if strategy.name == name:
            return strategy
    raise UnknownStrategyError(
        f"No strategy {name!r} in the store. It holds: {', '.join(names())}."
    )


def read_returns(path: Path) -> pd.DataFrame:
    """Read a returns file: dates in the first column, one numeric column per asset."""
    frame = pd.read_csv(path, index_col=0, parse_dates=True)
    numeric = frame.apply(pd.to_numeric, errors="coerce")
    if numeric.isna().all(axis=None) or len(numeric.columns) == 0:
        raise ValueError(f"{path} has no numeric columns of returns.")
    return numeric


def rebalance_flags(index: pd.Index, rebalance: str) -> np.ndarray:  # type: ignore[type-arg]
    """One flag per bar: True on the last bar of each ``rebalance`` period (D, W, M, or Q)."""
    if rebalance not in REBALANCE_CODES:
        raise ValueError(f"rebalance must be one of {', '.join(REBALANCE_CODES)}; got {rebalance!r}.")
    dates = pd.DatetimeIndex(pd.to_datetime(index))
    periods = dates.to_period(rebalance)
    return np.append(periods[1:] != periods[:-1], True)


def weights_of(name: str, returns: pd.DataFrame) -> WeightsSummary:
    """The weights ``name`` gives at the last bar of ``returns``, checked against its limits."""
    strategy = find(name)
    weights = target_weights(
        strategy,
        returns.to_numpy(dtype=np.float64),
        assets=[str(column) for column in returns.columns],
    )
    return WeightsSummary(
        strategy=strategy.name,
        version=strategy.version,
        spec_hash=strategy.spec_hash,
        weights=weights,
        conventions={"strategy": strategy.convention},
    )


def backtest_of(
    name: str, returns: pd.DataFrame, *, cost_bps: float = 5.0, rebalance: str = "M"
) -> BacktestSummary:
    """Walk ``name`` forward over ``returns``, rebalancing on each ``rebalance`` period's close."""
    strategy = find(name)
    flags = rebalance_flags(returns.index, rebalance)
    result = walk_forward(
        strategy,
        returns.to_numpy(dtype=np.float64),
        assets=[str(column) for column in returns.columns],
        rebalance=flags,
        cost_bps=cost_bps,
    )
    net = np.nan_to_num(result.backtest.net, nan=0.0)
    turnover = result.backtest.turnover
    return BacktestSummary(
        strategy=strategy.name,
        version=strategy.version,
        spec_hash=result.spec_hash,
        bars=int(returns.shape[0]),
        decisions=len(result.decisions),
        rebalance=rebalance,
        cost_bps=float(cost_bps),
        total_return=float(np.prod(1.0 + net) - 1.0),
        mean_turnover=float(np.nanmean(turnover)) if turnover.size else 0.0,
        total_costs=float(np.nansum(result.backtest.costs)),
        conventions=result.conventions,
        warnings=list(result.warnings),
    )
