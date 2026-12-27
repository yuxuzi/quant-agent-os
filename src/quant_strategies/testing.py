"""The strategy contract: what a strategy is checked on, and what a pass proves.

`assert_strategy_contract` checks a `Strategy` against the protocol. The contract has three levels
(decision 0046), and each failure names its level and the property, as
``level 1 (mechanics), look-ahead: ...``:

- **Level 1, mechanics, on generated data.** Structure (one finite weight per asset where the rule
  decides), determinism, look-ahead, costs that only cost, the limits, the warm-up (the first bar
  with a weight must be the declared ``warmup``), the delisting rule against `History.listed`, and
  a closed bar held through, not exited. The walk is ``warmup + 252`` rows, with declared closed
  bars and one delisting. The edge check runs on random walks at zero cost: "on noise, this rule
  makes no money". It is never evidence of an edge.
- **Level 2, the declared inputs.** `Store.contract(name)` runs level 1's look-ahead, determinism,
  limits, and warm-up checks on the series the store declares for the strategy, exactly. An input
  that cannot be built is `InputUnavailableError`, never a pass.
- **Level 3, economics, is yours.** Known-answer tests in your repository, which no generated data
  can replace. Nothing here establishes it.

What a pass proves, by path: `Store.contract(name)` and `qaos strategies check` establish levels 1
and 2; `assert_strategy_contract(...)` called directly establishes level 1 only (there is no store,
so the prices or builder given are the caller's choice, not declared inputs); neither establishes
level 3. The generic bias checks it calls (look-ahead, costs, edge on random walks) are Quant
Toolbox's, in `quant_toolbox.testing`.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from quant_strategies._contract import (
    LEVEL_NAMES,
    ContractResult,
    InputUnavailableError,
)
from quant_strategies._protocol import (
    BoolArray,
    BuilderInput,
    FloatArray,
    LimitError,
    Strategy,
    StrategyError,
    StrategyResult,
    _cut_series,
    builder_takes_input,
    walk_forward,
)
from quant_toolbox.data import random_walk_panel
from quant_toolbox.research import prices_from_returns
from quant_toolbox.testing import (
    assert_costs_only_cost,
    assert_future_does_not_change_the_past,
)

StrategyDefinition = Strategy

__all__ = [
    "BLOCK_BARS",
    "EDGE_SE",
    "EDGE_WALKS",
    "ContractResult",
    "InputUnavailableError",
    "assert_strategy_contract",
]

WALK_BARS = 252
"""Rows the generated walk has beyond the warmup: a year of daily bars."""

BLOCK_BARS = 21
"""The block length when named series are resampled for the edge check: about a month of bars."""

EDGE_WALKS = 40
"""Independent random walks (one seed each) in one batch of the edge check."""

EDGE_SE = 3.0
"""The edge check refuses when a batch's mean return is more than this many standard errors from
zero and a second batch, of different seeds, agrees in sign and size."""


class _FailureError(AssertionError):
    """A contract failure that already names its level and property."""


def _returns_of(prices: FloatArray) -> FloatArray:
    """One-bar returns of a price panel: NaN where a price is missing or zero.

    This is how `Strategy` takes its returns.
    """
    with np.errstate(divide="ignore", invalid="ignore"):
        returns: FloatArray = prices[1:] / prices[:-1] - 1.0
    returns[~np.isfinite(returns)] = np.nan
    return returns


Builder = Callable[..., Mapping[str, FloatArray]]
"""A builder of prepared panels: prices, or a `BuilderInput` if its one parameter says so."""


@dataclass(frozen=True)
class _Run:
    """What a contract run is given: the builder, the asset names, the series, and the masks.

    ``series`` are panels aligned to the price rows. The contract moves them after each cut, as it
    moves the prices, so a builder or rule that reads a later row is refused. ``closed`` and
    ``listed`` (bars by assets) are the declared facts the walk is run with, or None for neither.
    ``level`` is the level the failures name, and ``note`` is added to a refusal of the walk.
    """

    extra: Builder | None
    assets: tuple[str, ...] | None
    series: Mapping[str, Any] | None = None
    level: int = 1
    closed: BoolArray | None = None
    listed: BoolArray | None = None
    note: str = ""

    def refuse(self, prop: str, text: str) -> _FailureError:
        """A failure that names its level and property."""
        return _FailureError(f"level {self.level} ({LEVEL_NAMES[self.level]}), {prop}: {text}")


def _names_of(
    strategy: StrategyDefinition,
    assets: Sequence[str] | None,
    series: Mapping[str, Any] | None = None,
) -> tuple[str, ...] | None:
    """The asset names a contract run uses: ``assets``, else the keys of the rule's groups.

    With neither, series with one column per asset (all 2-D panels of one width) set the count,
    named asset0..N, so a builder reading a per-asset series runs on as many assets as it has.
    Otherwise the contract names assets asset0..N (None), as walk_forward does.
    """
    widths = {np.shape(panel)[1] for panel in (series or {}).values() if np.ndim(panel) == 2}
    if assets is not None:
        names = tuple(str(name) for name in assets)
    elif strategy.limits.groups is not None:
        names = tuple(strategy.limits.groups)
    elif len(widths) == 1:
        names = tuple(f"asset{index}" for index in range(widths.pop()))
    else:
        return None
    if len(set(names)) != len(names):
        raise ValueError(f"The asset names must be unique; got {list(names)}.")
    return names


# ---------------------------------------------------------------------------------------------
# The public entry points


def assert_strategy_contract(
    strategy: StrategyDefinition,
    prices: FloatArray | None = None,
    *,
    extra: Builder | None = None,
    assets: Sequence[str] | None = None,
    series: Mapping[str, Any] | None = None,
) -> ContractResult:
    """A strategy passes level 1, the mechanics, on generated data, or says what failed.

    This path establishes level 1 only. There is no store here, so the ``prices``, builder, and
    ``series`` given are the caller's choice, not declared inputs: `Store.contract` and
    `qaos strategies check` establish level 2 on them. Neither establishes level 3, the economics,
    which is the firm's own known-answer tests. A failure is an AssertionError that starts
    ``level 1 (mechanics), <property>:``.

    The checks, on a walk of ``warmup + 252`` rows with declared closed bars and one delisting
    (passed as ``closed`` and ``listed``): determinism (two runs decide the same weights); structure
    (one finite weight per asset wherever the rule decides, None keeping the drifted book);
    look-ahead (the weights decided up to a bar do not change when later closes do, and
    `assert_future_does_not_change_the_past`); `assert_costs_only_cost` (by varying the cost); the
    limits (a breach is refused, never clipped); the warm-up (the first bar with a nonzero weight
    must be the declared ``warmup``, and a disagreement is refused); the delisting rule (from the
    first bar at which ``listed`` is False, the weight of that asset is 0); a closed bar held
    through (a position is not exited because its market is closed); and the edge check
    (the mean return of `EDGE_WALKS` independent random walks, at zero cost, is within `EDGE_SE`
    standard errors of 0, or a second batch of walks does not confirm it), so a strategy that only
    loses to its costs is not called an edge. The edge check says what it cannot prove: on noise,
    the rule makes no money, and that is not evidence of an edge on real data.

    ``prices`` is one row per price row and defaults to a random walk of ``warmup + 252`` rows. The
    declared closed bars and the delisting of asset 0 are applied to given prices too, and the
    prices are made consistent with them (a closed bar's price is the last close).

    ``extra`` is the builder of prepared data, if the rule reads a signal panel through
    ``history.extra``: it takes a price panel (one row per price row) and returns named panels with
    one row per bar, the returns rows, as `walk_forward`'s ``extra`` takes them. Row ``b`` is the
    value at the close of bar ``b``, and may use prices up to row ``b + 1``, no later. The contract
    rebuilds the panels from every price panel it uses, the perturbed ones included, so a builder
    that reads later prices moves earlier decisions and is refused as a look-ahead.

    ``series`` are the named panels a builder declared with a `BuilderInput` parameter receives.
    With generated prices they are resampled from themselves, by blocks of `BLOCK_BARS`, to the
    walk's length; given prices need series with one row per price row. The edge check always
    resamples them, which breaks the links between series and prices, between assets, and the
    calendar and missing-value patterns, so it checks that the rule does not mine noise and is not
    a verdict on the rule (finding BA-112).

    ``assets`` names the columns the rule is run on, in order, and is passed to every `walk_forward`
    the contract makes. The random-walk prices then have ``len(assets)`` columns, so a rule whose
    limits name assets (a sector cap keyed by name) is checked on those names. With ``assets`` None
    and ``strategy.limits.groups`` set, the columns are named by the keys of ``groups``, in their
    order. With neither, the columns are asset0..N. Given ``prices``, their column count must match.
    """
    names = _names_of(strategy, assets, series)
    run = _Run(extra, names, series)
    notes = _contract(strategy, prices, run, full=True)
    return ContractResult(
        strategy=strategy.name,
        levels=(1,),
        message=(
            f"Strategy {strategy.name!r} passes level 1 (mechanics, on generated data): "
            "structure, determinism, look-ahead, costs only cost, limits, warm-up, the delisting "
            "rule, a closed bar held through, and the edge check on noise. This path establishes "
            "level 1 only: level 2 (the store's declared inputs) needs Store.contract, and level "
            "3 (economics) is the firm's own known-answer tests."
            + "".join(f" {note}" for note in notes)
        ),
    )


def contract_on_declared_inputs(
    strategy: StrategyDefinition,
    *,
    extra: Builder | None,
    assets: Sequence[str] | None,
    series: Mapping[str, Any],
) -> list[str]:
    """Level 2: look-ahead, determinism, limits, and the warm-up, on the exact declared series.

    The prices are a random walk with the series' rows (the series are aligned to the price rows),
    and the series are the store's, unchanged, not resampled. A strategy that declares no series has
    no inputs beyond level 1's, and is not run here. Raises AssertionError starting
    ``level 2 (declared inputs), <property>:``.
    """
    rows = {np.shape(panel)[0] for panel in series.values()}
    if len(rows) != 1:
        raise _Run(extra, None, series, level=2).refuse(
            "structure",
            f"the declared series have different rows {sorted(rows)}; they are aligned to the "
            "price rows, so each needs the same number.",
        )
    (count,) = rows
    names = _names_of(strategy, assets, series)
    columns = 12 if names is None else len(names)
    if count - 1 <= strategy.warmup:
        raise _Run(extra, names, series, level=2).refuse(
            "warm-up",
            f"the declared series have {count} rows, so {count - 1} bars, and the warmup "
            f"({strategy.warmup}) leaves no bar to check.",
        )
    data = random_walk_panel(count, columns, seed=11)[0]
    return _contract(strategy, data, _Run(extra, names, series, level=2), full=False)


# ---------------------------------------------------------------------------------------------
# The checks


def _declared(
    strategy: StrategyDefinition, data: FloatArray
) -> tuple[FloatArray, BoolArray, BoolArray, int]:
    """The walk's prices with its delisting, and its declared ``closed`` and ``listed`` masks.

    Asset 0's prices stop half way between the warmup and the end (its ``listed`` is False from
    the last bar with a return), a market closes on every 41st bar from the 8th, and the last
    asset's own market on every 29th from the 12th. Returns the prices, the masks, and the bar from
    which asset 0's prices stop.
    """
    bars = data.shape[0] - 1
    columns = data.shape[1]
    stop = strategy.warmup + (bars - strategy.warmup) // 2
    gone = data.copy()
    gone[stop:, 0] = np.nan
    closed: BoolArray = np.zeros((bars, columns), dtype=bool)
    closed[7::41, :] = True
    closed[11::29, columns - 1] = True
    listed = np.isfinite(_returns_of(gone))  # a bar with no price of its own is not listed
    return gone, closed, listed, stop


def _conformed(prices: FloatArray, run: _Run) -> tuple[FloatArray, FloatArray]:
    """The prices and returns of a run: a closed bar's return is 0 and its price the last close.

    A price panel the contract moves after a cut would break that, so it is made consistent here,
    as a vendor's closed bar is: the bar's return is declared zero and the price carried.
    """
    returns = _returns_of(prices)
    if run.closed is None and run.listed is None:
        return prices, returns
    shut = np.zeros(returns.shape, dtype=bool) if run.closed is None else run.closed
    existing = np.ones(returns.shape, dtype=bool) if run.listed is None else run.listed
    in_force = shut & existing
    returns[in_force] = 0.0
    start = np.where(np.isfinite(prices[0]), prices[0], 1.0)
    return prices_from_returns(returns, in_force) * start, returns


def _walk(strategy: StrategyDefinition, prices: FloatArray, run: _Run) -> StrategyResult:
    """The run of ``strategy`` on the returns of ``prices``, with the panels ``extra`` builds."""
    prices, returns = _conformed(prices, run)
    panels: dict[str, FloatArray] | None = None
    if run.extra is not None:
        if builder_takes_input(run.extra):
            names = run.assets or tuple(f"asset{column}" for column in range(returns.shape[1]))
            built = run.extra(
                BuilderInput(
                    prices=prices,
                    dates=None,
                    assets=names,
                    series=_cut_series(run.series, prices.shape[0]),
                )
            )
        else:
            built = run.extra(prices)
        panels = dict(built)
        for name, panel in panels.items():
            if np.shape(panel)[:1] != (returns.shape[0],):
                raise run.refuse(
                    "structure",
                    f"the extra builder's panel {name!r} has shape {np.shape(panel)}; it needs "
                    f"one row per bar ({returns.shape[0]}), where row b is the value at the close "
                    "of bar b.",
                )
    series = None if run.series is None else _cut_series(run.series, prices.shape[0])
    return walk_forward(
        strategy,
        returns,
        assets=run.assets,
        extra=panels,
        series=series,
        closed=run.closed,
        listed=run.listed,
    )


def _net(strategy: StrategyDefinition, prices: FloatArray, run: _Run) -> FloatArray:
    """Net returns per price row, as `Strategy` gives them, with the prepared panels."""
    return _walk(strategy, prices, run).backtest.net


def _checked(
    strategy: StrategyDefinition, prices: FloatArray, what: str, run: _Run
) -> StrategyResult:
    """The run on ``prices``, or a failure naming the property, the refusal, and the data."""
    try:
        return _walk(strategy, prices, run)
    except LimitError as error:
        raise run.refuse(
            "limits", f"strategy {strategy.name!r} breaks the protocol on {what}: {error}{run.note}"
        ) from error
    except StrategyError as error:
        raise run.refuse(
            "structure",
            f"strategy {strategy.name!r} breaks the protocol on {what}: {error}{run.note}",
        ) from error
    except ValueError as error:
        if run.listed is None and run.closed is None:
            raise
        raise run.refuse(
            "structure", f"strategy {strategy.name!r} cannot run on {what}: {error}"
        ) from error


def _decisions(
    strategy: StrategyDefinition, prices: FloatArray, what: str, run: _Run
) -> dict[int, FloatArray]:
    """The weights the runner decides on ``prices``, or a failure naming the refusal."""
    return _checked(strategy, prices, what, run).decisions


def _guard(run: _Run, prop: str, check: Callable[[], None], note: str = "") -> None:
    """Run a Quant Toolbox bias check, and name its level and property if it fails."""
    try:
        check()
    except _FailureError:
        raise
    except AssertionError as error:
        raise run.refuse(prop, f"{error}{note}") from error


def _contract(
    strategy: StrategyDefinition, prices: FloatArray | None, run: _Run, *, full: bool
) -> list[str]:
    """The checks of a level. ``full`` is level 1; without it, only the checks level 2 repeats."""
    columns = 12 if run.assets is None else len(run.assets)
    warmup = strategy.warmup
    given = prices is not None
    data = (
        random_walk_panel(warmup + WALK_BARS, columns, seed=11)[0]
        if prices is None
        else np.asarray(prices, dtype=np.float64)
    )
    if run.assets is not None and data.shape[1] != len(run.assets):
        raise ValueError(
            f"assets names {len(run.assets)} assets, but the prices have {data.shape[1]} columns."
        )
    if run.series is not None:
        if full and not given:  # generated prices: the series are resampled to the walk
            run = replace(run, series=_resample(run.series, data.shape[0], seed=0))
        else:
            # Refused, naming the series, when a panel's rows are not the price rows.
            run = replace(run, series=_cut_series(run.series, data.shape[0]))
    bars = data.shape[0] - 1
    if not warmup < bars:
        raise run.refuse(
            "warm-up", f"the warmup ({warmup}) leaves no bar of the {bars}-bar prices to check."
        )
    stop = bars
    if full:
        gone, closed, listed, stop = _declared(strategy, data)
        data = gone
        run = replace(run, closed=closed, listed=listed)
    if full:
        run = replace(
            run,
            note=f" This walk delists asset 0 from bar {stop}: a delisted asset must be held at 0.",
        )
    # Determinism comes first: a rule that gives other weights on the same prices is named so, and
    # never reported as a look-ahead by the checks below.
    base = _assert_deterministic(strategy, data, run)
    _assert_decisions_ignore_the_later_closes(strategy, data, base, run)
    cut = warmup + (bars - warmup) * 3 // 4
    _guard(
        run,
        "look-ahead",
        lambda: assert_future_does_not_change_the_past(
            lambda panel: _net(strategy, panel, run), data, cut
        ),
    )
    warm = _assert_warmup(strategy, base, run)
    notes: list[str] = [] if warm is None else [warm]
    for bar in range(warmup, bars):
        if bar not in base:
            continue  # the rule returned None: it keeps its drifted book
        if base[bar].shape != (data.shape[1],) or not np.isfinite(base[bar]).all():
            raise run.refuse(
                "structure",
                f"strategy {strategy.name!r} gave weights at bar {bar} that are not one finite "
                "weight per asset.",
            )
    if not full:
        return notes
    _guard(
        run,
        "costs only cost",
        lambda: assert_costs_only_cost(
            lambda cost: _net(replace(strategy, cost_bps=cost), data, run)
        ),
    )
    _assert_delisting(strategy, base, run)
    _assert_closed_held(strategy, data, base, run)
    edge_assets = (
        len(run.assets)
        if run.assets
        else (data.shape[1] if given or run.series is not None else 20)
    )
    _assert_no_edge(strategy, run, edge_assets)
    return notes


def _assert_deterministic(
    strategy: StrategyDefinition, data: FloatArray, run: _Run
) -> dict[int, FloatArray]:
    """Two runs on the same prices decide the same weights and give the same returns.

    Returns the decisions of the first run. A difference is named "not deterministic", at the first
    bar where the two runs differ, so it is never mistaken for a look-ahead.
    """
    first = _checked(strategy, data, "the prices", run)
    second = _checked(strategy, data, "the prices", run)
    name = strategy.name
    for bar in sorted(set(first.decisions) | set(second.decisions)):
        if bar not in first.decisions or bar not in second.decisions:
            raise run.refuse(
                "determinism",
                f"strategy {name!r} is not deterministic: two runs on the same prices decide at "
                f"bar {bar} in one and not the other.",
            )
        if not np.array_equal(first.decisions[bar], second.decisions[bar], equal_nan=True):
            raise run.refuse(
                "determinism",
                f"strategy {name!r} is not deterministic: two runs on the same prices give "
                f"different weights at bar {bar}.",
            )
    if not np.array_equal(first.backtest.net, second.backtest.net, equal_nan=True):
        raise run.refuse(
            "determinism",
            f"strategy {name!r} is not deterministic: two runs on the same prices give different "
            "returns.",
        )
    return first.decisions


def _assert_warmup(
    strategy: StrategyDefinition, base: dict[int, FloatArray], run: _Run
) -> str | None:
    """The first bar with a weight is the declared ``warmup``, or the disagreement is refused.

    A rule may return None to keep its book only once it holds one, so it gives weights at its
    first bar. The first bar with a nonzero weight is the bar the rule really starts at: a rule
    that gives zeros until it has enough history shows a later bar than the warmup it declared.
    """
    warmup = strategy.warmup
    if warmup not in base:
        raise run.refuse(
            "warm-up",
            f"strategy {strategy.name!r} gave no weights at bar {warmup}, its first bar after "
            "the warmup: a rule may return None to keep its book only once it holds one.",
        )
    weighted = [bar for bar in sorted(base) if np.any(base[bar] != 0.0)]
    if not weighted:
        return (
            f"The warm-up was not checked: the rule gave no nonzero weight at any bar from "
            f"{warmup} to the end of the walk."
        )
    if weighted[0] != warmup:
        raise run.refuse(
            "warm-up",
            f"strategy {strategy.name!r} declares a warmup of {warmup} bars, but its first "
            f"weighted bar is {weighted[0]}: the rule gives no weight until it has the history it "
            "needs. Declare the warmup it really has, or the rule's first weights are zeros.",
        )
    return None


def _assert_delisting(strategy: StrategyDefinition, base: dict[int, FloatArray], run: _Run) -> None:
    """From the bar after the first at which ``listed`` is False, the asset's weight is 0.

    The contract before 1.3.0 checked a delisted asset from the bar after its first NaN return, so
    a rule that takes its signal one bar late (``signal_lag`` 1, as the multi-asset commodity trend
    does) saw the delisting only at the bar it was first checked. That grace is kept: a strategy
    that passed still passes. A rule that ignores a delisting is held to 0 from the second bar on,
    and is refused as before.
    """
    assert run.listed is not None
    names = run.assets or tuple(f"asset{column}" for column in range(run.listed.shape[1]))
    for bar in sorted(base):
        if bar < 1:
            continue
        gone = ~run.listed[bar - 1]
        held = np.flatnonzero(gone & (base[bar] != 0.0))
        if held.size:
            asset = int(held[0])
            raise run.refuse(
                "the delisting rule",
                f"strategy {strategy.name!r} holds {base[bar][asset]:.3g} of {names[asset]!r} at "
                f"bar {bar}, where it is delisted (History.listed is False): a delisted asset must "
                "be held at 0.",
            )


def _assert_closed_held(
    strategy: StrategyDefinition, data: FloatArray, base: dict[int, FloatArray], run: _Run
) -> None:
    """A position is not exited because its market is closed: it is held through the bar.

    A rule may exit a closed bar for its own reasons (a zero return is a data point), so this
    compares with the same walk where the closed bars are not declared, with the same returns. A
    rule that holds an asset there and exits it only when the bar is declared closed is refused.
    """
    assert run.closed is not None and run.listed is not None
    names = run.assets or tuple(f"asset{column}" for column in range(run.closed.shape[1]))
    conformed, _ = _conformed(data, run)  # the closed bars' returns stay zero
    undeclared = _decisions(
        strategy,
        conformed,
        "the same walk with its closed bars undeclared",
        replace(run, closed=None),
    )
    shut = run.closed & run.listed
    for bar in sorted(base):
        if bar not in undeclared:
            continue
        exited = np.flatnonzero(shut[bar] & (base[bar] == 0.0) & (undeclared[bar] != 0.0))
        if exited.size:
            asset = int(exited[0])
            raise run.refuse(
                "closed bar held through",
                f"strategy {strategy.name!r} exits {names[asset]!r} at bar {bar}, a bar its market "
                f"is closed, and holds {undeclared[bar][asset]:.3g} there when the bar is not "
                "declared closed: a closed bar is not a reason to exit, so hold the weight "
                "through it.",
            )


def _resample(series: Mapping[str, Any], rows: int, *, seed: int) -> dict[str, FloatArray]:
    """The named series resampled from themselves by blocks of `BLOCK_BARS`, to ``rows`` rows.

    Blocks of consecutive rows keep some serial dependence. One draw is used for every series of
    the same length, so the series keep their links to each other. The resampling breaks the links
    to the prices and between assets' calendars and missing-value patterns.
    """
    generator = np.random.default_rng(seed)
    draws: dict[int, FloatArray] = {}
    panels: dict[str, FloatArray] = {}
    for name, panel in series.items():
        array = np.asarray(panel, dtype=np.float64)
        source = array.shape[0]
        if source not in draws:
            block = max(1, min(BLOCK_BARS, source))
            count = math.ceil(rows / block)
            starts = generator.integers(0, source - block + 1, size=count)
            index = np.concatenate([np.arange(start, start + block) for start in starts])[:rows]
            draws[source] = np.asarray(index, dtype=np.float64)
        panels[name] = array[draws[source].astype(np.intp)]
    return panels


def _assert_no_edge(strategy: StrategyDefinition, run: _Run, assets: int) -> None:
    """On random walks at zero cost, the rule makes no money (it is not mining noise).

    This is a mechanical finding, never evidence of an edge. With named series, each walk gets
    a fresh block resample of them.
    """
    zero_cost = replace(strategy, cost_bps=0.0)
    edge_run = replace(run, closed=None, listed=None)
    rows = strategy.warmup + WALK_BARS
    source = run.series
    calls = {"walks": 0}

    def noise(panel: FloatArray) -> FloatArray:
        resampled = edge_run
        if source is not None:
            calls["walks"] += 1
            resampled = replace(
                edge_run, series=_resample(source, panel.shape[0], seed=calls["walks"])
            )
        return _net(zero_cost, panel, resampled)

    cannot = (
        " This checks only that the rule does not mine noise: on random walks at zero cost it "
        "makes no money. It cannot show the rule has an edge on real data"
        + (
            ", and its named series are resampled by blocks, which breaks the links between "
            "series and prices, between assets, and the calendar and missing-value patterns."
            if source is not None
            else "."
        )
    )

    def edge() -> None:
        first = _edge_statistic(noise, rows, assets, start=0)
        if abs(first[0]) <= EDGE_SE * first[1]:
            return
        # A fixed batch of walks fails by chance about one time in 500; an edge fails every batch.
        second = _edge_statistic(noise, rows, assets, start=EDGE_WALKS)
        if abs(second[0]) <= EDGE_SE * second[1] or first[0] * second[0] < 0.0:
            return
        raise AssertionError(
            f"Mean return {first[0]:.2e} on random walks is more than {EDGE_SE:g} standard errors "
            f"({first[1]:.2e}) from zero, and a second {EDGE_WALKS} walks agree "
            f"({second[0]:.2e}, error {second[1]:.2e}): the strategy finds an edge where none can "
            "exist."
        )

    _guard(run, "edge on noise", edge, cannot)


def _edge_statistic(
    strategy: Callable[[FloatArray], FloatArray], bars: int, assets: int, *, start: int
) -> tuple[float, float]:
    """The mean of the per-walk mean returns of `EDGE_WALKS` independent walks, and its error.

    Each walk is a different seed (``start`` on), so the walks are independent whatever the
    serial dependence of one walk's P&L, and the error is the spread of the walk means over
    their number: a persistent book's autocorrelation lies inside each mean and does not need
    a Newey-West term.
    """
    means = []
    for seed in range(start, start + EDGE_WALKS):
        prices, _ = random_walk_panel(bars, assets, seed=seed)
        means.append(float(np.nanmean(strategy(prices))))
    error = float(np.std(means, ddof=1)) / math.sqrt(len(means))
    return float(np.mean(means)), error


def _moved_after(panel: Any, start: int) -> FloatArray:
    """A copy of a series with its rows from ``start`` on moved, as the prices are moved."""
    moved: FloatArray = np.array(panel, dtype=np.float64)
    moved[start:] = moved[start:] * 1.5 + 1.0
    return moved


def _re_decision_bars(base: dict[int, FloatArray], limit: int = 5) -> list[int]:
    """Up to ``limit`` bars, spread across the run, where the weights change from the bar before.

    These are the bars the rule actually re-decides. A monthly rule changes its book on its
    rebalance bars and holds it between, so a leak at one of them shows only at a cut there: the
    fixed quarters can fall between two rebalances and miss it.
    """
    changes = [
        bar
        for bar in sorted(base)
        if bar - 1 in base and not np.array_equal(base[bar], base[bar - 1], equal_nan=True)
    ]
    if len(changes) <= limit:
        return changes
    picks = np.linspace(0, len(changes) - 1, limit).round().astype(int)
    return [changes[index] for index in sorted(set(picks.tolist()))]


def _assert_decisions_ignore_the_later_closes(
    strategy: StrategyDefinition,
    data: FloatArray,
    base: dict[int, FloatArray],
    run: _Run,
) -> None:
    """Changing the closes after bar ``cut`` leaves each weight decided up to ``cut`` alone.

    The cuts are the three quarters of the bars after the warmup and up to five bars where the rule
    re-decides. This compares weights, not returns, so it catches a one-bar look-ahead: a rule that
    reads the close the trade is placed at. The returns check cannot see that, because the position
    earns the bar after that close. The changed rows start two rows after bar ``cut``'s close, so
    the decision at ``cut`` may not read them.
    """
    bars = data.shape[0] - 1
    warmup = strategy.warmup
    slope = np.linspace(0.5, 1.5, data.shape[1])
    quarters = {warmup + (bars - warmup) * part // 4 for part in (1, 2, 3)}
    cuts = {cut for cut in quarters | set(_re_decision_bars(base)) if cut + 2 < data.shape[0]}
    for cut in sorted(cuts):
        changed = data.copy()
        changed[cut + 2 :] *= slope
        # The named series move after the same cut, so a read of a later series row is caught too.
        moved_series = (
            None
            if run.series is None
            else {name: _moved_after(panel, cut + 2) for name, panel in run.series.items()}
        )
        moved = _decisions(
            strategy,
            changed,
            f"the prices after bar {cut}",
            replace(run, series=moved_series),
        )
        for bar in range(cut + 1):
            if bar not in base:
                continue
            if bar not in moved or not np.array_equal(base[bar], moved[bar], equal_nan=True):
                raise run.refuse(
                    "look-ahead",
                    f"strategy {strategy.name!r} decides differently at bar {bar} when the closes "
                    f"after bar {cut} change: its weights read a price it would not have had.",
                )
