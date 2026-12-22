"""A strategy is a plain rule from the history up to a bar to target weights, with its limits.

Timing convention: a rule called at returns bar ``t`` sees ``returns[:t + 1]``, and nothing later.
Its weights are known at the close of bar ``t``, and `research.run_backtest` trades them ``lag``
bars later (`TRADE_LAG`, one bar, by default), so they earn the returns of bar ``t + 1 + lag``.
Between rebalances the book is held and drifts with prices.

Row layout: `walk_forward` takes ``returns`` with one row per bar. The weights it hands the
backtest have one more row, because `research.prices_from_returns` does: row ``t + 1`` holds the
decision made at bar ``t``, row 0 holds nothing. `StrategyResult.backtest` therefore has one entry
per price row, and its ``net[b]`` is the return of bar ``b - 1``.

What a rule is given is read-only. Its arrays are copies of the bars up to its own, marked
read-only: a rule cannot write into the caller's data, and ``.base`` of any of them is never the
run, so no later bar is reachable from them. `History.held` is the last target the runner decided,
not the drifted book, and is zeros before the first decision.

Deprecated in 1.1.0: import it from quant_strategies (Quant Strategies); removed in 2.0.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

import numpy as np

from quant_toolbox._types import BoolArray, FloatArray
from quant_toolbox.research import (
    TRADE_LAG,
    BacktestResult,
    prices_from_returns,
    run_backtest,
)

_TOLERANCE = 1e-9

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


class LimitError(ValueError):
    """Weights that break a `Limits` rule; the message names the bar, asset or group, and limit."""


class StrategyError(ValueError):
    """A rule that cannot run, or returns weights it may not: wrong shape, missing
    values, or too little history."""


def _read_only(values: Any, name: str) -> FloatArray:
    """A read-only copy of ``values`` as float64: it owns its data, so it holds no later bar."""
    try:
        array: FloatArray = np.array(values, dtype=np.float64)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must hold numbers: {error}") from error
    array.setflags(write=False)
    return array


@dataclass(frozen=True)
class History:
    """What a rule sees at bar ``t``: the data up to and including that bar, and nothing later.

    ``returns`` and ``prices`` have one row per bar (``prices[j]`` is the close of bar ``j``, so
    ``prices[j] / prices[j - 1] - 1`` is ``returns[j]``), cut at ``t``. ``held`` is the last target
    the runner decided, one weight per asset. ``extra`` holds named panels, each with one row per
    bar and cut at ``t``. Every array is a read-only copy of those bars: it owns its data, so
    ``.base`` of it is None and never the run, and a rule cannot reach a bar after ``t`` from it.
    """

    returns: FloatArray
    prices: FloatArray
    assets: tuple[str, ...]
    held: FloatArray
    dates: tuple[Any, ...] | None = None
    extra: Mapping[str, FloatArray] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        returns = _read_only(self.returns, "returns")
        if returns.ndim != 2:
            raise ValueError(
                f"returns need one row per bar and one column per asset; got {returns.shape}."
            )
        prices = _read_only(self.prices, "prices")
        if prices.shape != returns.shape:
            raise ValueError(
                f"prices and returns need one row per bar; got {prices.shape} and {returns.shape}."
            )
        assets = tuple(str(name) for name in self.assets)
        if len(assets) != returns.shape[1]:
            raise ValueError(f"History names {len(assets)} assets for {returns.shape[1]} columns.")
        held = _read_only(self.held, "held")
        if held.shape != (returns.shape[1],):
            raise ValueError(
                f"held needs one weight per asset ({returns.shape[1]}), got {held.shape}."
            )
        extra = {}
        for name, panel in self.extra.items():
            array = _read_only(panel, f"extra[{name!r}]")
            if array.shape[:1] != returns.shape[:1]:
                raise ValueError(
                    f"extra[{name!r}] needs one row per bar ({returns.shape[0]}), "
                    f"got {array.shape}."
                )
            extra[name] = array
        object.__setattr__(self, "returns", returns)
        object.__setattr__(self, "prices", prices)
        object.__setattr__(self, "assets", assets)
        object.__setattr__(self, "held", held)
        object.__setattr__(self, "dates", None if self.dates is None else tuple(self.dates))
        object.__setattr__(self, "extra", MappingProxyType(extra))


@dataclass(frozen=True)
class Limits:
    """What the weights must satisfy, checked on every weight a rule returns.

    ``long_only``: no negative weight. ``max_weight``: no |weight| above it. ``gross``: sum |w| at
    most it. ``net``: sum w equal to it. ``groups`` maps each asset to a group, and ``group_max``
    caps the gross weight (sum |w|) of each group; with ``group_max`` set, an asset missing from
    ``groups`` is refused. Tolerance is 1e-9. A breach is refused, never clipped.
    """

    long_only: bool = True
    max_weight: float | None = None
    gross: float | None = None
    net: float | None = None
    groups: Mapping[str, str] | None = None
    group_max: Mapping[str, float] | None = None

    def __post_init__(self) -> None:
        if self.max_weight is not None and not (
            math.isfinite(self.max_weight) and self.max_weight > 0.0
        ):
            raise ValueError(f"max_weight must be positive and finite; got {self.max_weight}.")
        if self.gross is not None and not (math.isfinite(self.gross) and self.gross > 0.0):
            raise ValueError(f"gross must be positive and finite; got {self.gross}.")
        if self.net is not None and not math.isfinite(self.net):
            raise ValueError(f"net must be finite; got {self.net}.")
        if self.group_max is not None and self.groups is None:
            raise ValueError("group_max needs groups: name the group of each asset in groups.")
        if self.group_max is not None:
            for group, cap in self.group_max.items():
                if not (math.isfinite(cap) and cap > 0.0):
                    raise ValueError(
                        f"group_max[{group!r}] must be positive and finite; got {cap}."
                    )
        object.__setattr__(
            self, "groups", None if self.groups is None else MappingProxyType(dict(self.groups))
        )
        object.__setattr__(
            self,
            "group_max",
            None if self.group_max is None else MappingProxyType(dict(self.group_max)),
        )

    def check(self, weights: FloatArray, assets: Sequence[str], bar: int) -> None:
        """Raise `LimitError` naming ``bar``, the asset or group, and the limit, if one breaks."""
        values = np.asarray(weights, dtype=np.float64)
        if values.shape != (len(assets),):
            raise LimitError(
                f"bar {bar}: weights have shape {values.shape}, one per asset is {len(assets)}."
            )
        if self.long_only:
            for index in np.flatnonzero(values < -_TOLERANCE):
                raise LimitError(
                    f"bar {bar}: asset {assets[int(index)]!r} has weight "
                    f"{values[index]:.6g}, a short, "
                    "but the limit is long_only."
                )
        if self.max_weight is not None:
            for index in np.flatnonzero(np.abs(values) > self.max_weight + _TOLERANCE):
                raise LimitError(
                    f"bar {bar}: asset {assets[int(index)]!r} has weight "
                    f"{values[index]:.6g}, above "
                    f"the limit max_weight {self.max_weight:.6g}."
                )
        if self.gross is not None:
            total = float(np.abs(values).sum())
            if total > self.gross + _TOLERANCE:
                raise LimitError(
                    f"bar {bar}: gross exposure {total:.6g} is above the limit gross "
                    f"{self.gross:.6g}."
                )
        if self.net is not None:
            net = float(values.sum())
            if abs(net - self.net) > _TOLERANCE:
                raise LimitError(
                    f"bar {bar}: net exposure {net:.6g} is not the limit net {self.net:.6g}."
                )
        if self.group_max is not None and self.groups is not None:
            unplaced = [name for name in assets if name not in self.groups]
            if unplaced:
                raise LimitError(
                    f"bar {bar}: asset {unplaced[0]!r} has no group, but group_max is set, "
                    "so it is refused."
                )
            for group, cap in sorted(self.group_max.items()):
                members = [index for index, name in enumerate(assets) if self.groups[name] == group]
                exposure = float(np.abs(values[members]).sum())
                if exposure > cap + _TOLERANCE:
                    raise LimitError(
                        f"bar {bar}: group {group!r} has gross weight {exposure:.6g}, above its "
                        f"limit group_max {cap:.6g}."
                    )


@dataclass(frozen=True, kw_only=True)
class Strategy:
    """A named, versioned rule with its parameters, warmup, limits, and convention.

    ``rule`` is called as ``rule(history, **params)`` and returns one weight per asset. ``warmup``
    bars come before the first decision, and hold zero. ``cost_bps`` is the default cost for
    calling the strategy on prices, which makes it a `quant_toolbox.testing.Strategy`. ``params``
    must be JSON values, since `spec_hash` hashes them.
    """

    name: str
    version: str
    rule: Callable[..., FloatArray]
    params: Mapping[str, object]
    limits: Limits
    convention: str
    warmup: int = 0
    cost_bps: float = 5.0

    def __post_init__(self) -> None:
        if not (isinstance(self.name, str) and self.name.strip()):
            raise ValueError(f"a strategy needs a name; got {self.name!r}.")
        if not (isinstance(self.version, str) and self.version.strip()):
            raise ValueError(
                f"strategy {self.name!r} needs a version string; got {self.version!r}."
            )
        if not callable(self.rule):
            raise ValueError(f"strategy {self.name!r} needs a callable rule.")
        if not (isinstance(self.warmup, int) and self.warmup >= 0):
            raise ValueError(
                f"strategy {self.name!r} warmup must be a count of bars, zero or more."
            )
        if not math.isfinite(self.cost_bps):
            raise ValueError(
                f"strategy {self.name!r} cost_bps must be a finite number of basis points."
            )
        object.__setattr__(self, "params", MappingProxyType(dict(self.params)))
        _ = self.spec_hash  # refuses params that are not JSON values, here, not at run time

    @property
    def spec_hash(self) -> str:
        """SHA-256 of the canonical JSON of name, version, and params (sorted keys, no spaces)."""
        try:
            text = json.dumps(
                {"name": self.name, "version": self.version, "params": dict(self.params)},
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError) as error:
            raise ValueError(
                f"strategy {self.name!r} has params that are not JSON values (numbers, strings, "
                f"booleans, None, lists, and dicts with string keys): {error}"
            ) from error
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def __call__(self, prices: FloatArray) -> FloatArray:
        """Net returns per price row at the strategy's ``cost_bps``, from prices of one row per bar.

        Returns are the changes between rows, so the result has as many entries as ``prices`` has
        rows, and entry ``b`` is the return of the bar that closes at row ``b``.
        """
        data = np.asarray(prices, dtype=np.float64)
        if data.ndim != 2 or data.shape[0] < 2:
            raise ValueError(
                f"prices need one row per bar, at least two bars; got shape {data.shape}."
            )
        with np.errstate(divide="ignore", invalid="ignore"):
            returns = data[1:] / data[:-1] - 1.0
        returns[~np.isfinite(returns)] = np.nan  # a zero or missing price is a missing return
        return walk_forward(self, returns).backtest.net


@dataclass(frozen=True)
class StrategyResult:
    """What `walk_forward` returns: the backtest, the decisions, the spec hash, and the conventions.

    ``decisions`` maps each returns bar at which the rule was called to the weights it returned.
    ``warnings`` names anything the run should not pass without a look. ``dates`` are the dates
    given to `walk_forward` (None if none were), one per returns bar: ``backtest`` has one row more,
    the start, so ``dates[j]`` is the date of its row ``j + 1``. ``cost_bps`` is the rate the run
    charged per unit of turnover, so the net return at any other rate can be rebuilt from
    ``backtest.gross`` and ``backtest.turnover``. ``name``, ``version``, and ``lag`` are the
    strategy's name and version and the bars between a decision and its trade, so a ledger can
    name the candidate and check the lag without the strategy itself.
    """

    backtest: BacktestResult
    decisions: dict[int, FloatArray]
    spec_hash: str
    conventions: dict[str, str]
    warnings: list[str]
    dates: tuple[Any, ...] | None
    cost_bps: float
    name: str = ""
    version: str = ""
    lag: int = TRADE_LAG


def _decide(strategy: Strategy, history: History, t: int, *, first: bool) -> FloatArray:
    """Call the rule at bar ``t``; refuse weights of the wrong shape or not finite.

    ``first`` marks the first decision of a run: a refusal there names the warmup, because a warmup
    shorter than the history the rule reads (a volatility over 63 bars after no warmup) fails first
    on that bar.
    """
    decided = np.asarray(strategy.rule(history, **dict(strategy.params)), dtype=np.float64)
    note = (
        f" This is the first bar after the warmup ({strategy.warmup} bars): the warmup may be "
        "shorter than the history the rule needs."
        if first
        else ""
    )
    if decided.shape != (len(history.assets),):
        raise StrategyError(
            f"strategy {strategy.name!r} bar {t}: the rule returned shape {decided.shape}, but "
            f"needs one weight per asset ({len(history.assets)}).{note}"
        )
    if not np.isfinite(decided).all():
        index = int(np.flatnonzero(~np.isfinite(decided))[0])
        raise StrategyError(
            f"strategy {strategy.name!r} bar {t}: the rule returned a missing or infinite weight "
            f"for asset {history.assets[int(index)]!r}; give 0 for no position.{note}"
        )
    strategy.limits.check(decided, history.assets, t)
    return decided.copy()


def _as_returns(returns: Any) -> FloatArray:
    values: FloatArray = np.array(returns, dtype=np.float64)
    if values.ndim != 2 or values.shape[0] < 1 or values.shape[1] < 1:
        raise ValueError(
            f"returns need one row per bar and one column per asset; got shape {values.shape}."
        )
    if np.isinf(values).any():
        raise ValueError("returns hold an infinite value: use NaN for a missing return.")
    return values


def _names(assets: Sequence[object] | None, columns: int) -> tuple[str, ...]:
    if assets is None:
        return tuple(f"asset{column}" for column in range(columns))
    names = tuple(str(name) for name in assets)
    if len(names) != columns:
        raise ValueError(f"assets names {len(names)} assets for {columns} columns of returns.")
    return names


def _cut_extra(extra: Mapping[str, Any] | None, bars: int) -> dict[str, FloatArray]:
    panels: dict[str, FloatArray] = {}
    for name, panel in (extra or {}).items():
        array: FloatArray = np.array(panel, dtype=np.float64)
        if array.shape[:1] != (bars,):
            raise ValueError(
                f"extra[{name!r}] needs one row per bar ({bars}), got shape {array.shape}."
            )
        array.setflags(write=False)
        panels[name] = array
    return panels


def walk_forward(
    strategy: Strategy,
    returns: Any,
    *,
    dates: Sequence[Any] | None = None,
    assets: Sequence[object] | None = None,
    rebalance: BoolArray | None = None,
    cost_bps: float | None = None,
    lag: int = TRADE_LAG,
    extra: Mapping[str, Any] | None = None,
) -> StrategyResult:
    """Call the rule at each rebalance bar, hold its weights until the next, and run the backtest.

    ``returns`` has one row per bar. At each flagged bar ``t`` from the warmup on, the rule sees
    the history cut at ``t`` (never later), and its weights are checked against the limits.
    ``rebalance`` has one flag per bar (None means every bar). ``cost_bps`` defaults to the
    strategy's. ``lag`` is the bars between a decision and the trade.
    """
    values = _as_returns(returns)
    bars, columns = values.shape
    names = _names(assets, columns)
    if dates is not None and len(dates) != bars:
        raise ValueError(f"dates need one per bar ({bars}), got {len(dates)}.")
    flags: BoolArray
    if rebalance is None:
        flags = np.ones(bars, dtype=bool)
    else:
        flags = np.asarray(rebalance, dtype=bool)
        if flags.shape != (bars,):
            raise ValueError(f"rebalance needs one flag per bar ({bars}), got shape {flags.shape}.")
    if lag < 0:
        raise ValueError("lag must be zero or more bars.")
    rate = strategy.cost_bps if cost_bps is None else cost_bps
    frozen = values
    frozen.setflags(write=False)
    panel = prices_from_returns(frozen)  # bars + 1 rows; the decision at bar t is kept in row t + 1
    bar_prices = panel[1:]  # one row per bar: the close of each bar
    panels = _cut_extra(extra, bars)

    weights: FloatArray = np.zeros((bars + 1, columns))
    trade_on: BoolArray = np.zeros(bars + 1, dtype=bool)
    decisions: dict[int, FloatArray] = {}
    held: FloatArray = np.zeros(columns)
    current: FloatArray = np.zeros(columns)
    for t in range(bars):
        if t >= strategy.warmup and flags[t]:
            history = History(
                returns=frozen[: t + 1],
                prices=bar_prices[: t + 1],
                assets=names,
                held=held,
                dates=None if dates is None else tuple(dates[: t + 1]),
                extra={name: array[: t + 1] for name, array in panels.items()},
            )
            current = _decide(strategy, history, t, first=not decisions)
            decisions[t] = current
            held = current
            if t + 1 + lag <= bars:
                trade_on[t + 1 + lag] = True  # the trade for this decision is at that close
        weights[t + 1] = current

    result = run_backtest(panel, weights, cost_bps=rate, lag=lag, rebalance_on=trade_on)
    warnings: list[str] = []
    if not decisions:
        warnings.append("no rebalance bar came after the warmup, so the rule was never called.")
    elif not any(np.any(weight != 0.0) for weight in decisions.values()):
        warnings.append(
            "the rule returned zero weights at every rebalance bar: the book never held a position."
        )
    conventions = {
        "strategy": strategy.convention,
        "signal": "known at the close of bar t, from returns up to and including t",
        "trade": f"lag {lag} bar(s) after the decision, at the close, cost "
        + (f"{rate:g} bps" if np.ndim(rate) == 0 else "a rate per asset (bps)")
        + " per unit of turnover",
        "rebalance": "every bar" if bool(flags.all()) else "the flagged bars; drift between them",
    }
    return StrategyResult(
        backtest=result,
        decisions=decisions,
        spec_hash=strategy.spec_hash,
        conventions=conventions,
        warnings=warnings,
        dates=None if dates is None else tuple(dates),
        cost_bps=rate,
        name=strategy.name,
        version=strategy.version,
        lag=lag,
    )


def target_weights(
    strategy: Strategy,
    returns: Any,
    *,
    assets: Sequence[object] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, float]:
    """The weights the rule gives at the last bar, checked against the limits.

    The rule is called once, at the last bar, with a history of all the bars given and a zero
    book held: a rule that depends on earlier decisions through ``held`` gets none. Refuses (with
    `StrategyError`) fewer bars than the warmup plus one.
    """
    values = _as_returns(returns)
    bars, columns = values.shape
    if bars < strategy.warmup + 1:
        raise StrategyError(
            f"strategy {strategy.name!r} needs at least {strategy.warmup + 1} bars (its warmup "
            f"is {strategy.warmup}) to give target weights; got {bars}."
        )
    names = _names(assets, columns)
    frozen = values
    frozen.setflags(write=False)
    bar_prices = prices_from_returns(frozen)[1:]
    history = History(
        returns=frozen,
        prices=bar_prices,
        assets=names,
        held=np.zeros(columns),
        extra={name: array for name, array in _cut_extra(extra, bars).items()},
    )
    decided = _decide(strategy, history, bars - 1, first=True)
    return {name: float(weight) for name, weight in zip(names, decided, strict=True)}
