"""A strategy is a plain rule from the history up to a bar to target weights, with its limits.

Timing convention: a rule called at returns bar ``t`` sees ``returns[:t + 1]``, and nothing later.
Its weights are known at the close of bar ``t``, and `research.run_backtest` trades them ``lag``
bars later (`TRADE_LAG`, one bar, by default), so they earn the returns of bar ``t + 1 + lag``.
Between rebalances the book is held and drifts with prices. A rule may return ``None`` to mean no
trade: the drifted book is kept, and `History.drifted` gives that book at the close the rule is
called on, after the drift and before any trade, so a rule can compare it with a target.

Row layout: `walk_forward` takes ``returns`` with one row per bar. The weights it hands the
backtest have one more row, because `research.prices_from_returns` does: row ``t + 1`` holds the
decision made at bar ``t``, row 0 holds nothing. `StrategyResult.backtest` therefore has one entry
per price row, and its ``net[b]`` is the return of bar ``b - 1``.

What a rule is given is read-only. Its arrays are copies of the bars up to its own, marked
read-only: a rule cannot write into the caller's data, and ``.base`` of any of them is never the
run, so no later bar is reachable from them. `History.held` is the last target the runner decided,
not the drifted book, and is zeros before the first decision. `History.drifted` is the drifted book
(zeros before the first trade). Drift uses only the bars up to the call, so it is causal.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import inspect
import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

import numpy as np
from numpy.typing import NDArray

from quant_toolbox.performance import bar_returns
from quant_toolbox.research import (
    DELISTING_RETURN,
    TRADE_LAG,
    BacktestResult,
    prices_from_returns,
    run_backtest,
)
from quant_toolbox.research._backtest import zero_closed_returns

FloatArray = NDArray[np.float64]
BoolArray = NDArray[np.bool_]

_TOLERANCE = 1e-9

__all__ = [
    "BuilderInput",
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
class BuilderInput:
    """What a builder declared with one `BuilderInput` parameter receives: prices and named series.

    ``prices`` has one row per price row (the bars plus a start row of 1.0, as `prices_from_returns`
    gives them), and ``series`` holds named panels aligned to those price rows, such as a cash rate
    or a roll yield. ``dates`` has one date per bar (the close of each return row), or None when the
    caller has none; ``assets`` names the columns. Every array is a read-only copy: a builder cannot
    reach a row a caller did not give it, and the contract perturbs the series after each cut, as it
    does the prices, so a builder that reads a later row is refused as a look-ahead.
    """

    prices: FloatArray
    dates: tuple[dt.date, ...] | None
    assets: tuple[str, ...]
    series: Mapping[str, FloatArray]


def builder_takes_input(builder: Callable[..., Any]) -> bool:
    """Whether a builder takes a `BuilderInput`: its one parameter is annotated so.

    Any other builder takes the price panel alone, as before. The answer is read once, when a
    builder is registered with a store or a contract, and never per call.
    """
    try:
        parameters = list(inspect.signature(builder).parameters.values())
    except (TypeError, ValueError):
        return False
    if len(parameters) != 1:
        return False
    annotation = parameters[0].annotation
    if isinstance(annotation, str):
        return annotation.strip("'\"").rsplit(".", 1)[-1] == "BuilderInput"
    return annotation is BuilderInput


def _cut_series(series: Mapping[str, Any] | None, rows: int) -> dict[str, FloatArray]:
    """Read-only copies of named series, each with ``rows`` rows (one per price row), or refused."""
    panels: dict[str, FloatArray] = {}
    for name, panel in (series or {}).items():
        array = _read_only(panel, f"series[{name!r}]")
        if array.shape[:1] != (rows,):
            raise ValueError(
                f"series[{name!r}] needs one row per price row ({rows}: the bars plus the start "
                f"row), got shape {array.shape}."
            )
        panels[name] = array
    return panels


@dataclass(frozen=True)
class History:
    """What a rule sees at bar ``t``: the data up to and including that bar, and nothing later.

    ``drifted`` is the book at this close after drift and before any trade, one weight per asset
    (zeros when not given). It drifts by the returns up to this close only, so for an asset that
    delists later it can differ from the book the backtest holds once the exit is known.
    ``returns`` and ``prices`` have one row per bar (``prices[j]`` is the
    close of bar ``j``, so ``prices[j] / prices[j - 1] - 1`` is ``returns[j]``), cut at ``t``.
    ``held`` is the last target the runner decided, one weight per asset. ``extra`` holds named
    panels, each with one row per bar and cut at ``t``. Every array is a read-only copy of those
    bars: it owns its data, so ``.base`` of it is None and never the run, and a rule cannot reach a
    bar after ``t`` from it.

    ``closed`` and ``listed`` (bars by assets, bool, rows up to and including ``t``, never a later
    one) are the facts the firm declared: ``closed`` says the asset cannot trade at that close but
    still exists (a holiday, a halt), and ``listed`` says the instrument exists. A delisting shows
    at the first bar after the last listed one. ``tradable`` is ``listed & ~closed``. When
    `walk_forward` is given neither mask, ``closed`` is False everywhere and ``listed`` reads a
    missing price as not listed, as that run always has.
    """

    returns: FloatArray
    prices: FloatArray
    assets: tuple[str, ...]
    held: FloatArray
    dates: tuple[Any, ...] | None = None
    extra: Mapping[str, FloatArray] = field(default_factory=lambda: MappingProxyType({}))
    drifted: FloatArray | None = None
    series: Mapping[str, FloatArray] = field(default_factory=lambda: MappingProxyType({}))
    closed: BoolArray | None = None
    listed: BoolArray | None = None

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
        if self.drifted is None:
            drifted = _read_only(np.zeros(returns.shape[1]), "drifted")
        else:
            drifted = _read_only(self.drifted, "drifted")
            if drifted.shape != (returns.shape[1],):
                raise ValueError(
                    f"drifted needs one weight per asset ({returns.shape[1]}), got {drifted.shape}."
                )
        object.__setattr__(self, "drifted", drifted)
        for flag, default in (
            ("closed", np.zeros(returns.shape, dtype=bool)),
            ("listed", np.isfinite(prices)),
        ):
            given = getattr(self, flag)
            mask: BoolArray = np.array(default if given is None else given, dtype=bool)
            if mask.shape != returns.shape:
                raise ValueError(
                    f"{flag} needs one flag per bar and asset {returns.shape}, got {mask.shape}."
                )
            mask.setflags(write=False)
            object.__setattr__(self, flag, mask)
        if self.series:
            cut = _cut_series(self.series, returns.shape[0] + 1)
            object.__setattr__(self, "series", MappingProxyType(cut))
        else:
            object.__setattr__(self, "series", MappingProxyType({}))

    @property
    def tradable(self) -> BoolArray:
        """``listed & ~closed``: the assets that exist and can trade at each bar's close."""
        assert self.listed is not None and self.closed is not None
        tradable: BoolArray = self.listed & ~self.closed
        tradable.setflags(write=False)
        return tradable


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


def _cost_rates(value: Any, label: str) -> float | FloatArray:
    """One cost rate in basis points, or one per asset as a one-dimensional array."""
    try:
        rates: FloatArray = np.array(value, dtype=np.float64)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{label} must be a number, or one number per asset: {error}") from error
    if rates.ndim not in (0, 1) or not np.isfinite(rates).all():
        raise ValueError(
            f"{label} must be a finite number of basis points, or one finite number per asset in "
            f"a one-dimensional array; got shape {rates.shape}."
        )
    if rates.ndim == 0:
        return float(rates)
    rates.setflags(write=False)
    return rates


@dataclass(frozen=True, kw_only=True)
class Strategy:
    """A named, versioned rule with its parameters, warmup, limits, and convention.

    ``rule`` is called as ``rule(history, **params)`` and returns one weight per asset, or None for
    no trade. ``warmup`` bars come before the first decision, and hold zero. ``cost_bps`` is the
    default cost for calling the strategy on prices, which makes it the `Strategy` the bias checks
    take: one rate, or one rate per asset, per unit of one-way turnover (see `StrategyResult`).
    ``params`` must be JSON values, since `spec_hash` hashes them.
    """

    name: str
    version: str
    rule: Callable[..., FloatArray | None]
    params: Mapping[str, object]
    limits: Limits
    convention: str
    warmup: int = 0
    cost_bps: float | FloatArray | Sequence[float] = 5.0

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
        rates = _cost_rates(self.cost_bps, f"strategy {self.name!r} cost_bps")
        stored: float | tuple[float, ...] = (
            rates if isinstance(rates, float) else tuple(float(rate) for rate in rates)
        )
        object.__setattr__(self, "cost_bps", stored)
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

    ``decisions`` maps each returns bar at which the rule returned weights (not None) to those
    weights: only trades are recorded.
    ``warnings`` names anything the run should not pass without a look. ``dates`` are the dates
    given to `walk_forward` (None if none were), one per returns bar: ``backtest`` has one row more,
    the start, so ``dates[j]`` is the date of its row ``j + 1``. ``cost_bps`` is the rate the run
    charged per unit of one-way turnover (one rate, or one per asset), so the net return at any
    other rate can be rebuilt from ``backtest.gross`` and ``backtest.turnover``. ``name``,
    ``version``, and ``lag`` are the strategy's name and version and the bars between a decision and
    its trade, so a ledger can name the candidate and check the lag without the strategy itself.
    """

    backtest: BacktestResult
    decisions: dict[int, FloatArray]
    spec_hash: str
    conventions: dict[str, str]
    warnings: list[str]
    dates: tuple[Any, ...] | None
    cost_bps: float | FloatArray
    name: str = ""
    version: str = ""
    lag: int = TRADE_LAG


def _decide(strategy: Strategy, history: History, t: int, *, first: bool) -> FloatArray | None:
    """Call the rule at bar ``t``; refuse weights of the wrong shape or not finite.

    ``None`` from the rule is no trade, and is returned as None. A rule that raises is re-raised as
    `StrategyError` naming the strategy, the bar, and the date when the run has dates.
    ``first`` marks the first decision of a run: a refusal there names the warmup, because a warmup
    shorter than the history the rule reads (a volatility over 63 bars after no warmup) fails first
    on that bar.
    """
    where = f"strategy {strategy.name!r} bar {t}"
    if history.dates is not None and history.dates:
        where += f", date {history.dates[-1]}"
    try:
        returned = strategy.rule(history, **dict(strategy.params))
        if returned is None:
            return None
        decided = np.asarray(returned, dtype=np.float64)
    except Exception as error:
        raise StrategyError(f"{where}: the rule raised {type(error).__name__}: {error}") from error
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


def _cash_path(cash_return: Any, bars: int) -> FloatArray:
    """The cash return per row of the panel: one rate, or one per returns bar; row 0 holds zero."""
    values = np.asarray(cash_return, dtype=np.float64)
    if values.ndim == 0:
        per_bar = np.full(bars, float(values))
    elif values.shape == (bars,):
        per_bar = values
    else:
        raise ValueError(
            f"cash_return needs one rate, or one rate per returns bar ({bars}); got shape "
            f"{values.shape}."
        )
    if not np.isfinite(per_bar).all():
        raise ValueError("cash_return must hold finite rates.")
    path: FloatArray = np.r_[0.0, per_bar]
    return path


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


def _per_asset(rate: float | FloatArray, columns: int) -> FloatArray | None:
    """One rate per asset from one rate or a vector, or None when the vector's length is wrong.

    A wrong length is left to `research.run_backtest`, which refuses it with its own message.
    """
    values = np.asarray(rate, dtype=np.float64)
    if values.ndim == 0:
        return np.full(columns, float(values))
    return values if values.shape == (columns,) else None


def walk_forward(
    strategy: Strategy,
    returns: Any,
    *,
    dates: Sequence[Any] | None = None,
    assets: Sequence[object] | None = None,
    rebalance: BoolArray | None = None,
    cost_bps: float | FloatArray | Sequence[float] | None = None,
    lag: int = TRADE_LAG,
    extra: Mapping[str, Any] | None = None,
    series: Mapping[str, Any] | None = None,
    cash_return: float | FloatArray | None = None,
    funded: BoolArray | None = None,
    financing_spread: float = 0.0,
    holding_bps: float | FloatArray | None = None,
    periods_per_year: int | None = None,
    store: Any = None,
    closed: BoolArray | None = None,
    listed: BoolArray | None = None,
    delisting_return: float | FloatArray = DELISTING_RETURN,
) -> StrategyResult:
    """Call the rule at each rebalance bar, hold its weights until the next, and run the backtest.

    ``returns`` has one row per bar. At each flagged bar ``t`` from the warmup on, the rule sees
    the history cut at ``t`` (never later), with `History.drifted` the book at ``t`` after drift.
    If it returns weights they are checked against the limits and traded ``lag`` bars later; if
    it returns None the drifted book is kept. ``rebalance`` has one flag per bar (None means every
    bar). ``cost_bps`` defaults to the strategy's: one rate, or one per asset, per unit of one-way
    turnover. ``lag`` is the bars between a decision and the trade.

    The cash and holding keywords pass through to `research.run_backtest` and are off by default:
    ``cash_return`` is one rate or one per returns bar (what the unfunded balance earns per bar),
    ``funded`` one flag per asset, ``financing_spread`` the extra rate a negative balance pays,
    ``holding_bps`` a rate per year on gross notional (one rate or one per asset), and
    ``periods_per_year`` the bars a year, required with ``holding_bps``. With ``cash_return`` the
    drifted book includes cash, as the backtest does, and it drifts by the net return: the trade
    and holding costs are paid from the book before its weights are taken.

    ``store``, a `Store`, is checked first (`Store.check`): a strategy the store holds under its
    name with another version or other parameters is refused, so a simulation cannot run settings
    the store does not serve.

    ``closed``, one flag per returns bar or one per bar and asset, marks the bars whose market is
    closed (the asset exists but cannot trade at that close): the bar's returns must be 0 or NaN
    (any other value is refused), and both are 0. Nothing trades at a bar closed for every asset,
    and a trade that falls due there waits for the next open close, where the target then in force
    applies; a bar closed for some assets only declares their returns zero and shows the rule
    their flags, and trades as usual (a trade per asset waits in a later release).
    `History.drifted` is the book that was held, so the rule never sees a trade that did not
    happen. Cash, financing, and holding costs accrue on a closed bar.

    ``listed`` (bars by assets) says the instrument exists at each bar. Returns supplied on bars
    after a delisting are ignored, and the first listed-to-unlisted transition books
    ``delisting_return`` on that bar, even when it is the final bar. A pre-listing reference close
    can establish the first return but is not tradable. The rule sees both masks as `History.closed`
    and `History.listed`, cut at its bar.
    Passing neither mask keeps the run as it always was, NaN read as it was. Passing either is
    explicit mode: the other defaults to the strict reading (listed everywhere, closed nowhere),
    and a NaN return on a bar that is listed and not closed is refused, naming the bar and asset,
    so a missing value never silently means "closed" or "gone".

    A return below -1 (a loss of more than 100%: a price that crossed zero, or a mistyped value) is
    refused, naming the asset, the bar, and the date when the run has dates.

    ``delisting_return`` is the return booked on an asset's last priced bar when it is held into a
    delisting, one return or one per asset, passed to `research.run_backtest` (default
    `DELISTING_RETURN`, -30%). Use 0.0 when the delisting price is already in the returns. With
    ``listed``, an asset not listed on the last bar is written off even when its price stops only
    on that bar; without it, a price missing only on the last bar is a late report.
    """
    if store is not None:
        store.check(strategy)
    values = _as_returns(returns)
    bars, columns = values.shape
    names = _names(assets, columns)
    if dates is not None and len(dates) != bars:
        raise ValueError(f"dates need one per bar ({bars}), got {len(dates)}.")
    below = np.argwhere(values < -1.0)  # NaN compares false: a missing return is not here
    if below.size:
        bar, asset = (int(at) for at in below[0])
        when = f", date {dates[bar]}" if dates is not None else ""
        raise ValueError(
            f"the return of asset {names[asset]!r} at bar {bar}{when} is {values[bar, asset]:g}, "
            "below -100%: a simple return cannot lose more than the price, so the price crossed "
            "zero (as crude oil's did in April 2020) or the value is mistyped. Model an instrument "
            "whose price can be negative by its P&L in money, or correct the value."
        )
    flags: BoolArray
    if rebalance is None:
        flags = np.ones(bars, dtype=bool)
    else:
        flags = np.asarray(rebalance, dtype=bool)
        if flags.shape != (bars,):
            raise ValueError(f"rebalance needs one flag per bar ({bars}), got shape {flags.shape}.")
    if lag < 0:
        raise ValueError("lag must be zero or more bars.")
    explicit = closed is not None or listed is not None
    shut_rows: BoolArray = np.zeros(bars + 1, dtype=bool)  # per panel row; row 0 is the start
    shut_cells: BoolArray = np.zeros((bars, columns), dtype=bool)
    exec_closed = False  # whether the backtest gets a closed mask
    if closed is not None:
        shut = np.asarray(closed, dtype=bool)
        if shut.shape not in ((bars,), (bars, columns)):
            raise ValueError(
                f"closed needs one flag per returns bar ({bars}) or one per bar and asset "
                f"{(bars, columns)}, got {shut.shape}."
            )
        shut_cells = np.broadcast_to(shut[:, None] if shut.ndim == 1 else shut, (bars, columns))
        shut_rows[1:] = shut_cells.all(axis=1)
        exec_closed = True
    if listed is None:
        listed_cells: BoolArray = np.ones((bars, columns), dtype=bool)
    else:
        listed_cells = np.asarray(listed, dtype=bool)
        if listed_cells.shape != (bars, columns):
            raise ValueError(
                f"listed needs one flag per bar and asset {(bars, columns)}, "
                f"got {listed_cells.shape}."
            )
    raw = values
    if explicit:
        unexplained = np.argwhere(np.isnan(raw) & listed_cells & ~shut_cells)
        if unexplained.size:
            bar, asset = (int(at) for at in unexplained[0])
            raise ValueError(
                f"the return of asset {names[asset]!r} at bar {bar} is missing, but the asset is "
                "listed and open there: a missing value is never read as closed or gone. Declare "
                "the bar closed (closed=) if the market did not trade, or not listed (listed=) "
                "if the instrument does not exist."
            )
        # A closed bar's return is declared zero where the asset still exists; an unlisted bar
        # keeps its NaN.
        in_force = shut_cells & listed_cells
        if listed is not None:
            # Some price feeds keep emitting stale or flat returns after the last listed date.
            # The explicit listing lifecycle is authoritative: keep any pre-listing reference
            # history, but do not carry returns forward after the first listing has ended.
            had_listed = np.maximum.accumulate(listed_cells, axis=0)
            after_delisting = had_listed & ~listed_cells
            raw = values.copy()
            raw[after_delisting] = np.nan
            values = np.where(in_force, 0.0, raw)
        values = zero_closed_returns(values, in_force, first_row=1)
    else:
        listed_cells = np.isfinite(values)
        in_force = shut_cells
    rate = _cost_rates(strategy.cost_bps if cost_bps is None else cost_bps, "cost_bps")
    frozen = values
    frozen.setflags(write=False)
    # bars + 1 rows; the decision at bar t is kept in row t + 1. A closed bar carries its price.
    panel = prices_from_returns(raw if explicit else frozen, in_force if explicit else None)
    bar_prices = panel[1:]  # one row per bar: the close of each bar
    listed_panel: BoolArray | None = None
    if listed is not None:
        # Price panels have the initial close as row 0, then one close per return row. The first
        # listing state also describes that initial close; subsequent states align to the bars.
        listed_panel = np.vstack((listed_cells[:1], listed_cells))
    panels = _cut_extra(extra, bars)
    series_panels = _cut_series(series, bars + 1)
    cash_path = None if cash_return is None else _cash_path(cash_return, bars)
    funded_mask = np.ones(columns, dtype=bool) if funded is None else np.asarray(funded, dtype=bool)
    if funded_mask.shape != (columns,):
        raise ValueError(f"funded needs one flag per asset ({columns}), got {funded_mask.shape}.")
    # Drift for History.drifted, row by row: only the return of each bar and the book held over it,
    # so a decision never sees a later bar. Row r is the return over bar r - 1.
    priced: BoolArray = np.isfinite(panel)
    if listed_panel is not None:
        priced &= listed_panel
    bar_return, _ = bar_returns(panel, delisting_return, listed=listed_panel)
    # The book drifts by the net return, as the backtest's does: a trade's cost and the holding
    # cost are paid from the book before its weights are taken.
    rate_per_asset = _per_asset(rate, columns)
    holding_rates = None if holding_bps is None else _per_asset(holding_bps, columns)
    holding_per_bar = (
        holding_rates / 10_000.0 / float(periods_per_year)
        if holding_rates is not None and periods_per_year is not None
        else None
    )

    weights: FloatArray = np.zeros((bars + 1, columns))
    trade_on: BoolArray = np.zeros(bars + 1, dtype=bool)
    decisions: dict[int, FloatArray] = {}
    calls = 0
    held: FloatArray = np.zeros(columns)
    current: FloatArray = np.zeros(columns)
    drifted: FloatArray = np.zeros(columns)  # the book at close t, after drift, before its trade
    waiting = False  # a trade fell due at a closed close and waits for the next open one
    for t in range(bars):
        # The trade at close t is the decision of bar t - 1 - lag, if the rule returned weights.
        decided_before = decisions.get(t - 1 - lag)
        if exec_closed:
            due = decided_before is not None or waiting
            waiting = due and bool(shut_rows[t])
            # the target in force: what the run_backtest weights hold at this close
            decided_before = weights[t - lag] if due and not waiting else None
        book = drifted if decided_before is None else np.where(priced[t], decided_before, drifted)
        ahead = bar_return[t + 1]  # the return of bar t, which the book held over bar t earns
        gross = float(book @ ahead)
        if cash_path is not None:
            unfunded = 1.0 - float(book[funded_mask].sum())
            cash_rate = cash_path[t + 1] + (financing_spread if unfunded < 0.0 else 0.0)
            gross += unfunded * cash_rate
        cost = (
            0.0
            if rate_per_asset is None
            else float(np.abs(book - drifted) @ rate_per_asset) / 2.0 / 10_000.0
        )
        holding = 0.0 if holding_per_bar is None else float(np.abs(book) @ holding_per_bar)
        growth = 1.0 + gross - cost - holding
        drifted = book * (1.0 + ahead) / growth if growth > 0.0 else np.zeros(columns)
        if explicit:  # an instrument not listed at bar t is gone: nothing of it is held after t
            drifted = np.where(listed_cells[t], drifted, 0.0)
        if t >= strategy.warmup and flags[t]:
            history = History(
                returns=frozen[: t + 1],
                prices=bar_prices[: t + 1],
                assets=names,
                held=held,
                dates=None if dates is None else tuple(dates[: t + 1]),
                extra={name: array[: t + 1] for name, array in panels.items()},
                drifted=drifted,
                series={name: array[: t + 2] for name, array in series_panels.items()},
                closed=shut_cells[: t + 1],
                listed=listed_cells[: t + 1],
            )
            calls += 1
            decided = _decide(strategy, history, t, first=not decisions)
            if decided is not None:
                decisions[t] = decided
                held = decided
                current = decided
                if t + 1 + lag <= bars:
                    trade_on[t + 1 + lag] = True  # the trade for this decision is at that close
        weights[t + 1] = current

    result = run_backtest(
        panel,
        weights,
        cost_bps=rate,
        lag=lag,
        rebalance_on=trade_on,
        cash_return=cash_path,
        funded=None if funded is None else funded_mask,
        financing_spread=financing_spread,
        holding_bps=holding_bps,
        periods_per_year=periods_per_year,
        closed=shut_rows if exec_closed else None,
        listed=listed_panel,
        delisting_return=delisting_return,
    )
    warnings: list[str] = []
    if not calls:
        warnings.append("no rebalance bar came after the warmup, so the rule was never called.")
    elif not decisions:
        warnings.append("the rule returned None at every rebalance bar, so the book never traded.")
    elif not any(np.any(weight != 0.0) for weight in decisions.values()):
        warnings.append(
            "the rule returned zero weights at every rebalance bar: the book never held a position."
        )
    if isinstance(rate, float):
        rate_text = f"{rate:g} bps"
    else:
        per_asset = ", ".join(f"{name} {value:g}" for name, value in zip(names, rate, strict=True))
        rate_text = f"a rate per asset ({per_asset} bps)"
    conventions = {
        "strategy": strategy.convention,
        "signal": "known at the close of bar t, from returns up to and including t",
        "trade": f"lag {lag} bar(s) after the decision, at the close, cost {rate_text} per unit of "
        "one-way turnover (half the sum of absolute trades); a fee per traded notional is twice "
        "this rate",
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
    series: Mapping[str, Any] | None = None,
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
        series=_cut_series(series, bars + 1),
    )
    decided = _decide(strategy, history, bars - 1, first=True)
    if decided is None:
        raise StrategyError(
            f"strategy {strategy.name!r} returned None at the last bar: a target needs weights. "
            "A rule that holds its book returns None only inside walk_forward, where a book exists."
        )
    return {name: float(weight) for name, weight in zip(names, decided, strict=True)}
