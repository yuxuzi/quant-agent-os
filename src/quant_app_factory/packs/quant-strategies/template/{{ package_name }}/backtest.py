"""Target weights and walk-forward backtests of the store's strategies, for the CLI and the server.

Results are research: the weights a rule gives today, and how a rule would have done. They are
not orders, and nothing here reads positions or sends anything.

Missing returns are passed as NaN, never as zero: a gap in a returns file is unknown, not a flat
bar. The warnings of every result say how many values were missing and which assets they are in.
"""

from __future__ import annotations

import csv
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from quant_toolbox.research import prices_from_returns
from quant_toolbox.strategies import Strategy, StrategyResult, target_weights, walk_forward

from .store import BUILDERS, STORE, names

REBALANCE_CODES = ("D", "W", "M", "Q")
# A rebalance code's length in days, and its name in a warning.
_CODE_DAYS = {"D": 1.0, "W": 7.0, "M": 31.0, "Q": 92.0}
_CODE_NAMES = {"D": "days", "W": "week ends", "M": "month ends", "Q": "quarter ends"}


class UnknownStrategyError(ValueError):
    """A name the store does not hold; the message lists the names it does."""


class RebalanceCodeError(ValueError):
    """A rebalance code that is not D, W, M, or Q."""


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


def find(name: str) -> Strategy:
    """The store's strategy called ``name``; refuses an unknown name with the names it holds."""
    for strategy in STORE:
        if strategy.name == name:
            return strategy
    raise UnknownStrategyError(
        f"No strategy {name!r} in the store. It holds: {', '.join(names())}."
    )


def read_returns(path: Path) -> pd.DataFrame:
    """Read a returns file: dates in the first column, one numeric column per asset.

    A header that repeats an asset's name is refused, naming it: pandas would rename the repeat
    (``NAME.1``) and hold it as a further asset with its own weight.
    """
    with path.open(newline="", encoding="utf-8") as handle:
        header = next(csv.reader(handle), [])
    counts = Counter(header[1:])
    repeated = [name for name in header[1:] if counts[name] > 1]
    if repeated:
        raise ValueError(
            f"{path} repeats the column {repeated[0]!r}: each asset needs one column, and a repeat "
            "would be read as a further asset. Remove the repeat or rename it."
        )
    frame = pd.read_csv(path, index_col=0, parse_dates=True)
    numeric = frame.apply(pd.to_numeric, errors="coerce")
    if numeric.isna().all(axis=None) or len(numeric.columns) == 0:
        raise ValueError(f"{path} has no numeric columns of returns.")
    return numeric


def rebalance_flags(index: pd.Index, rebalance: str) -> NDArray[np.bool_]:
    """One flag per bar: True on the last bar of each ``rebalance`` period (D, W, M, or Q)."""
    if rebalance not in REBALANCE_CODES:
        codes = ", ".join(REBALANCE_CODES)
        raise RebalanceCodeError(f"rebalance must be one of {codes}; got {rebalance!r}.")
    dates = pd.DatetimeIndex(pd.to_datetime(index))
    periods = dates.to_period(rebalance)
    return np.append(periods[1:] != periods[:-1], True)


def _prepared(
    strategy: Strategy, returns: NDArray[np.float64]
) -> dict[str, NDArray[np.float64]] | None:
    """The panels of the store's builder for ``strategy``, on the prices of ``returns``; or None.

    The prices are a wealth index from 1.0 that compounds the returns (`prices_from_returns`): a
    missing return leaves its price missing (NaN) on that bar, and the next return compounds from
    the last price before the gap. Nothing is priced across a gap as if it were zero.
    """
    builder = BUILDERS.get(strategy.name)
    if builder is None:
        return None
    return {
        name: np.asarray(panel, dtype=np.float64)
        for name, panel in builder(prices_from_returns(returns)).items()
    }


def _spacing_code(index: pd.Index) -> str:
    """The rebalance code closest to the file's typical gap between bars: D, W, M, or Q."""
    dates = pd.DatetimeIndex(pd.to_datetime(index))
    if len(dates) < 2:
        return "D"
    gap_days = float(np.median(np.diff(dates.asi8)) / 86_400e9)
    for code, days in (("D", 2.0), ("W", 10.0), ("M", 45.0)):
        if gap_days <= days:
            return code
    return "Q"


def _calendar_warning(index: pd.Index, rebalance: str, decisions: int) -> list[str]:
    """A warning when the rebalance code is at least twice as coarse as the file's bar spacing."""
    finest = _spacing_code(index)
    if _CODE_DAYS[rebalance] < 2.0 * _CODE_DAYS[finest]:
        return []
    bars = len(index)
    return [
        f"rebalance {rebalance!r}: decided on {decisions} {_CODE_NAMES[rebalance]} of {bars} bars; "
        f"pass rebalance={finest!r} to decide every bar"
    ]


def weights_of(name: str, returns: pd.DataFrame) -> WeightsSummary:
    """The weights ``name`` gives at the last bar of ``returns``, checked against its limits."""
    strategy = find(name)
    values = returns.to_numpy(dtype=np.float64)
    weights = target_weights(
        strategy,
        values,
        assets=[str(column) for column in returns.columns],
        extra=_prepared(strategy, values),
    )
    return WeightsSummary(
        strategy=strategy.name,
        version=strategy.version,
        spec_hash=strategy.spec_hash,
        weights=weights,
        conventions={"strategy": strategy.convention},
        warnings=_missing_warnings(returns),
    )


def run_of(
    name: str, returns: pd.DataFrame, *, cost_bps: float = 5.0, rebalance: str = "M"
) -> StrategyResult:
    """Walk ``name`` forward over ``returns``, rebalancing on each ``rebalance`` period's close.

    The result keeps the series and the bar dates, so a server can note it for a study; its
    warnings include the store's own, on the calendar and on missing returns.
    """
    strategy = find(name)
    flags = rebalance_flags(returns.index, rebalance)
    values = returns.to_numpy(dtype=np.float64)
    result = walk_forward(
        strategy,
        values,
        dates=[day.date() for day in pd.DatetimeIndex(returns.index)],
        assets=[str(column) for column in returns.columns],
        rebalance=flags,
        cost_bps=cost_bps,
        extra=_prepared(strategy, values),
    )
    warnings = [
        *_calendar_warning(returns.index, rebalance, len(result.decisions)),
        *_missing_warnings(returns),
        *result.warnings,
    ]
    return replace(result, warnings=warnings)


def backtest_of(
    name: str, returns: pd.DataFrame, *, cost_bps: float = 5.0, rebalance: str = "M"
) -> BacktestSummary:
    """`run_of`'s totals: what the command line prints."""
    result = run_of(name, returns, cost_bps=cost_bps, rebalance=rebalance)
    net = np.nan_to_num(result.backtest.net, nan=0.0)
    turnover = result.backtest.turnover
    return BacktestSummary(
        strategy=result.name,
        version=result.version,
        spec_hash=result.spec_hash,
        bars=int(returns.shape[0]),
        decisions=len(result.decisions),
        rebalance=rebalance,
        cost_bps=float(cost_bps),
        total_return=float(np.prod(1.0 + net) - 1.0),
        mean_turnover=float(np.nanmean(turnover)) if turnover.size else 0.0,
        total_costs=float(np.nansum(result.backtest.costs)),
        conventions=result.conventions,
        warnings=result.warnings,
    )


def _missing_warnings(returns: pd.DataFrame) -> list[str]:
    """A warning naming the assets with missing returns, which are passed as NaN, never as zero."""
    missing = returns.isna()
    cells = int(missing.to_numpy().sum())
    if not cells:
        return []
    columns = [str(column) for column in returns.columns[missing.any(axis=0)]]
    shown = ", ".join(columns[:5]) + (", ..." if len(columns) > 5 else "")
    return [
        f"returns: {len(columns)} of {returns.shape[1]} columns have missing values "
        f"({cells} cells), passed as NaN, never as zero: {shown}"
    ]
