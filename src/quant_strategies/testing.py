"""The strategy contract: one call that checks a strategy against the protocol and the bias checks.

`assert_strategy_contract` runs the protocol's checks on a `Strategy`: that two runs decide the same
weights, that no later close changes an earlier decision, that the cost-free edge on random walks is
nil, and that the weights are finite, within limits, and held at zero for a delisted asset. The
generic bias checks it calls (look-ahead, costs, edge on random walks) are Quant Toolbox's, in
`quant_toolbox.testing`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from quant_strategies._protocol import (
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
from quant_toolbox.testing import (
    assert_costs_only_cost,
    assert_future_does_not_change_the_past,
    assert_no_edge_on_random_walks,
)

StrategyDefinition = Strategy

__all__ = ["assert_strategy_contract"]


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
    """What a contract run is given: the builder, the asset names, and the named series, if any.

    ``series`` are panels aligned to the price rows. The contract moves them after each cut, as it
    moves the prices, so a builder or rule that reads a later row is refused.
    """

    extra: Builder | None
    assets: tuple[str, ...] | None
    series: Mapping[str, Any] | None = None


def _names_of(
    strategy: StrategyDefinition, assets: Sequence[str] | None, prices: FloatArray | None
) -> tuple[str, ...] | None:
    """The asset names a contract run uses: ``assets``, else the keys of the rule's groups.

    With neither, the contract names assets asset0..N (None), as walk_forward does.
    """
    if assets is not None:
        names = tuple(str(name) for name in assets)
    elif strategy.limits.groups is not None:
        names = tuple(strategy.limits.groups)
    else:
        return None
    if len(set(names)) != len(names):
        raise ValueError(f"The asset names must be unique; got {list(names)}.")
    return names


def assert_strategy_contract(
    strategy: StrategyDefinition,
    prices: FloatArray | None = None,
    *,
    extra: Builder | None = None,
    assets: Sequence[str] | None = None,
    series: Mapping[str, Any] | None = None,
) -> None:
    """A strategy passes the bias checks and keeps the protocol's promises, or says what failed.

    First, two calls on the same prices must decide the same weights and give the same returns.
    Then the bias checks: the weights decided up to a bar must not change when later closes do
    (`_assert_decisions_ignore_the_later_closes`), `assert_future_does_not_change_the_past`,
    `assert_costs_only_cost` (by varying the cost), and `assert_no_edge_on_random_walks` at zero
    cost, so a strategy that only loses to its costs is not called an edge. Then: the rule gives
    one finite weight per asset at its first bar after the warmup and at every later bar where it
    does not return None (None keeps the drifted book, as `walk_forward` allows); the limits hold
    on random walks;
    and an asset whose prices stop is held at 0 from then on. ``prices`` is
    one row per bar and defaults to a random walk. A breach of the protocol that `walk_forward`
    refuses, at any of these steps, is reported as an AssertionError naming the bar.

    ``extra`` is the builder of prepared data, if the rule reads a signal panel through
    ``history.extra``: it takes a price panel (one row per price row) and returns named panels with
    one row per bar, the returns rows, as `walk_forward`'s ``extra`` takes them. Row ``b`` is the
    value at the close of bar ``b``, and may use prices up to row ``b + 1``, no later. The contract
    rebuilds the panels from every price panel it uses, the perturbed ones included, so a builder
    that reads later prices moves earlier decisions and is refused as a look-ahead.

    ``assets`` names the columns the rule is run on, in order, and is passed to every `walk_forward`
    the contract makes. The random-walk prices then have ``len(assets)`` columns, so a rule whose
    limits name assets (a sector cap keyed by name) is checked on those names. With ``assets`` None
    and ``strategy.limits.groups`` set, the columns are named by the keys of ``groups``, in their
    order, so a cap keyed by the firm's real names is checked on those names with no extra step.
    With neither, the columns are asset0..N. Given ``prices``, their column count must match.
    """
    try:
        names = _names_of(strategy, assets, prices)
        _run_strategy_contract(strategy, prices, _Run(extra, names, series))
    except (StrategyError, LimitError) as error:
        raise AssertionError(f"Strategy {strategy.name!r} breaks the protocol: {error}") from error


def _run_strategy_contract(
    strategy: StrategyDefinition, prices: FloatArray | None, run: _Run
) -> None:
    columns = 12 if run.assets is None else len(run.assets)
    data = (
        random_walk_panel(300, columns, seed=11)[0]
        if prices is None
        else np.asarray(prices, dtype=np.float64)
    )
    if run.assets is not None and data.shape[1] != len(run.assets):
        raise ValueError(
            f"assets names {len(run.assets)} assets, but the prices have {data.shape[1]} columns."
        )
    if run.series is not None:
        # Refused, naming the series, when a panel's rows are not the price rows.
        run = replace(run, series=_cut_series(run.series, data.shape[0]))
    # Determinism comes first: a rule that gives other weights on the same prices is named so, and
    # never reported as a look-ahead by the checks below.
    base = _assert_deterministic(strategy, data, run)
    _assert_decisions_ignore_the_later_closes(strategy, data, base, run)
    assert_future_does_not_change_the_past(lambda panel: _net(strategy, panel, run), data)
    assert_costs_only_cost(lambda cost: _net(replace(strategy, cost_bps=cost), data, run))
    # At zero cost: a strategy that loses to its costs is not an edge, so it is not refused here.
    zero_cost = replace(strategy, cost_bps=0.0)
    # The edge check runs on random walks of its own size, which a firm's named series cannot be
    # matched to, so it is skipped when series are given (the other checks still move them).
    if run.series is None:
        edge_assets = 20 if run.assets is None else len(run.assets)
        assert_no_edge_on_random_walks(
            lambda panel: _net(zero_cost, panel, run), assets=edge_assets
        )

    bars = data.shape[0] - 1
    assert strategy.warmup < bars, (
        f"The warmup ({strategy.warmup}) leaves no bar of the {bars}-bar prices to check."
    )
    # A rule may return None at a bar to keep its drifted book (no trade): such a bar has no
    # decision, and is not a failure. The rule must give weights at its first bar after the warmup,
    # since it has no book to keep before it has decided one.
    assert strategy.warmup in base, (
        f"Strategy {strategy.name!r} gave no weights at bar {strategy.warmup}, its first bar after "
        "the warmup: a rule may return None to keep its book only once it holds one."
    )
    for bar in range(strategy.warmup, bars):
        if bar not in base:
            continue  # the rule returned None: it keeps its drifted book
        assert base[bar].shape == (data.shape[1],) and np.isfinite(base[bar]).all(), (
            f"Strategy {strategy.name!r} gave weights at bar {bar} that are not one finite "
            "weight per asset."
        )

    gone = data.copy()
    stop = bars // 2
    gone[stop:, 0] = np.nan  # asset 0's prices stop: it is delisted from bar ``stop``
    held = _decisions(strategy, gone, "a delisted asset", run)
    for bar in range(stop, bars):
        if bar in held:
            assert held[bar][0] == 0.0, (
                f"Strategy {strategy.name!r} holds {held[bar][0]:.3g} of asset 0 at bar "
                f"{bar}, after "
                f"its prices stop at bar {stop}: a delisted asset must be held at 0."
            )


def _assert_deterministic(
    strategy: StrategyDefinition, data: FloatArray, run: _Run
) -> dict[int, FloatArray]:
    """Two runs on the same prices decide the same weights and give the same returns.

    Returns the decisions of the first run. A difference is named "not deterministic", at the first
    bar where the two runs differ, so it is never mistaken for a look-ahead.
    """
    first = _checked(strategy, data, "the prices", run)
    second = _checked(strategy, data, "the prices", run)
    for bar in sorted(set(first.decisions) | set(second.decisions)):
        if bar not in first.decisions or bar not in second.decisions:
            raise AssertionError(
                f"Strategy {strategy.name!r} is not deterministic: two runs on the same prices "
                f"decide at bar {bar} in one and not the other."
            )
        if not np.array_equal(first.decisions[bar], second.decisions[bar], equal_nan=True):
            raise AssertionError(
                f"Strategy {strategy.name!r} is not deterministic: two runs on the same prices "
                f"give different weights at bar {bar}."
            )
    if not np.array_equal(first.backtest.net, second.backtest.net, equal_nan=True):
        raise AssertionError(
            f"Strategy {strategy.name!r} is not deterministic: two runs on the same prices give "
            "different returns."
        )
    return first.decisions


def _walk(strategy: StrategyDefinition, prices: FloatArray, run: _Run) -> StrategyResult:
    """The run of ``strategy`` on the returns of ``prices``, with the panels ``extra`` builds."""
    returns = _returns_of(prices)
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
                raise AssertionError(
                    f"The extra builder's panel {name!r} has shape {np.shape(panel)}; it needs one "
                    f"row per bar ({returns.shape[0]}), where row b is the value at the close of "
                    "bar b."
                )
    series = None if run.series is None else _cut_series(run.series, prices.shape[0])
    return walk_forward(strategy, returns, assets=run.assets, extra=panels, series=series)


def _net(strategy: StrategyDefinition, prices: FloatArray, run: _Run) -> FloatArray:
    """Net returns per price row, as `Strategy` gives them, with the prepared panels."""
    return _walk(strategy, prices, run).backtest.net


def _checked(
    strategy: StrategyDefinition, prices: FloatArray, what: str, run: _Run
) -> StrategyResult:
    """The run on ``prices``, or an AssertionError naming the refusal and what it was run on."""
    try:
        return _walk(strategy, prices, run)
    except (StrategyError, LimitError) as error:
        raise AssertionError(
            f"Strategy {strategy.name!r} breaks the protocol on {what}: {error}"
        ) from error


def _decisions(
    strategy: StrategyDefinition, prices: FloatArray, what: str, run: _Run
) -> dict[int, FloatArray]:
    """The weights the runner decides on ``prices``, or an AssertionError naming the refusal."""
    return _checked(strategy, prices, what, run).decisions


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

    The cuts are the three fixed quarters and up to five bars where the rule re-decides. This
    compares weights, not returns, so it catches a one-bar look-ahead: a rule that reads the close
    the trade is placed at. The returns check cannot see that, because the position earns the bar
    after that close. The changed rows start two rows after bar ``cut``'s close, so the decision at
    ``cut`` may not read them.
    """
    bars = data.shape[0] - 1
    slope = np.linspace(0.5, 1.5, data.shape[1])
    cuts = {bars // 4, bars // 2, (3 * bars) // 4} | set(_re_decision_bars(base))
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
            assert bar in moved and np.array_equal(base[bar], moved[bar], equal_nan=True), (
                f"Strategy {strategy.name!r} decides differently at bar {bar} when the "
                f"closes after bar {cut} change: its weights read a price it would not have had."
            )
