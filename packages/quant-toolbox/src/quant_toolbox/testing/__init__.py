"""Bias checks a project's tests call in one line each, for its own signals and strategies.

A template that quietly leaks future data does more harm than none, because it looks finished.
These checks catch the common ways: a signal that reads later prices, a strategy whose past
returns move when the future changes, costs that ever add return, and an edge on data that cannot
have one. Each raises ``AssertionError`` with a message saying what failed.

`assert_strategy_contract` runs the bias checks on a `strategies.Strategy`, then checks its
protocol: deterministic, one finite weight per asset after its warmup, its limits met on random
walks, and a delisted asset held at 0 after it. Its ``extra`` takes the builder of any prepared
panel the rule reads, so a leak in that panel is caught too.

`assert_channel_contract` checks a firm's own notification channel (Slack, Teams, a pager) against
the `notify.Channel` contract: a name, a send that returns nothing for any notice, and a failure
that a `Notifier` records instead of raising. A firm runs it with a fake transport.

`assert_parity` compares a rebuild with a reference run stage by stage (signal, target, weights,
P&L) and, when a stage differs, names where and what the difference looks like (a scale, sign, lag,
or offset); `parity_report` gives the same without raising, and `assert_same_events` compares trades
and other events as sets.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise

import numpy as np

from quant_toolbox._types import FloatArray
from quant_toolbox.data import random_walk_panel
from quant_toolbox.notify import Channel, Notice, Notifier, Severity
from quant_toolbox.research import look_ahead_bars
from quant_toolbox.strategies import LimitError, StrategyError, StrategyResult, walk_forward
from quant_toolbox.strategies import Strategy as StrategyDefinition
from quant_toolbox.testing._parity import (
    Parity,
    StageParity,
    Tolerance,
    assert_parity,
    assert_same_events,
    parity_report,
)

Signal = Callable[[FloatArray], FloatArray]
Strategy = Callable[[FloatArray], FloatArray]  # prices (bars by assets) to returns per bar

__all__ = [
    "Parity",
    "Signal",
    "StageParity",
    "Strategy",
    "Tolerance",
    "assert_channel_contract",
    "assert_costs_only_cost",
    "assert_future_does_not_change_the_past",
    "assert_no_edge_on_random_walks",
    "assert_no_look_ahead",
    "assert_parity",
    "assert_same_events",
    "assert_strategy_contract",
    "parity_report",
]


def assert_no_look_ahead(signal: Signal, prices: FloatArray | None = None) -> None:
    """A signal at bar t uses prices up to bar t only: cutting later prices changes nothing."""
    data = random_walk_panel(300, 12, seed=3)[0] if prices is None else prices
    bad = look_ahead_bars(signal, data)
    assert not bad, (
        f"The signal looks ahead: its value at bar {bad[0]} changes when later prices are removed."
    )


def assert_future_does_not_change_the_past(
    strategy: Strategy, prices: FloatArray | None = None, cut: int | None = None
) -> None:
    """Changing prices after bar ``cut`` leaves every return before it unchanged.

    It catches a strategy that reads two or more bars ahead. A one-bar look-ahead changes only
    returns that the later prices move anyway, so check weights with `assert_no_look_ahead` too.
    """
    data = random_walk_panel(200, 10, seed=5)[0] if prices is None else prices
    at = data.shape[0] * 3 // 4 if cut is None else cut
    changed = data.copy()
    changed[at:] *= np.linspace(0.5, 1.5, data.shape[1])
    before, after = strategy(data)[:at], strategy(changed)[:at]
    moved = np.flatnonzero(~np.isclose(before, after, equal_nan=True, rtol=0.0, atol=0.0))
    assert moved.size == 0, (
        f"Returns before bar {at} change when later prices change, first at bar {moved[0]}: "
        "the strategy uses data it would not have had."
    )


def assert_costs_only_cost(
    strategy_at_cost: Callable[[float], FloatArray], costs: Sequence[float] = (0.0, 5.0, 50.0)
) -> None:
    """Total return falls as the cost per trade (in basis points) rises."""
    totals = [float(np.nansum(strategy_at_cost(cost))) for cost in costs]
    for (low, high), (left, right) in zip(pairwise(costs), pairwise(totals), strict=True):
        assert right <= left, f"Raising costs from {low} to {high} bps raised returns."


def assert_no_edge_on_random_walks(
    strategy: Strategy, *, seeds: int = 40, bars: int = 500, assets: int = 20
) -> None:
    """On random walks nothing can earn: the mean return across seeds is within 3 errors of 0."""
    means = []
    for seed in range(seeds):
        prices, _ = random_walk_panel(bars, assets, seed=seed)
        means.append(float(np.nanmean(strategy(prices))))
    error = float(np.std(means, ddof=1)) / np.sqrt(len(means))
    average = float(np.mean(means))
    assert abs(average) <= 3 * error, (
        f"Mean return {average:.2e} on random walks is more than three standard errors "
        f"({error:.2e}) from zero: the strategy finds an edge where none can exist."
    )


def assert_channel_contract(
    make_channel: Callable[[], Channel], *, broken: Callable[[], Channel] | None = None
) -> None:
    """A channel meets the notify contract: a name, a send that returns nothing, and no escape.

    ``make_channel`` builds the channel. It must accept a WARNING notice and an INFO notice with a
    unicode subject and many facts, and a `Notifier` must report one "sent" delivery for it. With
    ``broken``, a channel whose transport fails must make the notifier report "failed" with an
    error, and must not raise.
    """
    channel = make_channel()
    assert isinstance(channel, Channel), (
        "The channel lacks a name property or a send(notice) method, so it is not a notify.Channel."
    )
    assert isinstance(channel.name, str) and channel.name.strip(), (
        f"The channel's name must be a non-empty string, not {channel.name!r}."
    )
    warning = Notice(
        "Contract check",
        "A warning for the contract test.",
        Severity.WARNING,
        source="contract",
        facts=(("Level", "high"),),
        link="https://example.com/contract",
    )
    info = Notice(
        "Δ NAV ≥ 2%",
        "An information notice with a unicode subject and many facts.",
        Severity.INFO,
        facts=tuple((f"fact {number}", f"value {number} >= 0") for number in range(50)),
    )
    for notice in (warning, info):
        try:
            channel.send(notice)
        except Exception as error:
            raise AssertionError(
                f"send() raised {type(error).__name__} for a {notice.severity.name} notice: {error}"
            ) from error
    deliveries = Notifier([channel]).notify(warning)
    assert [delivery.status for delivery in deliveries] == ["sent"], (
        f"A notifier sending one warning should report one 'sent' delivery, got {deliveries}."
    )
    if broken is None:
        return
    failing = broken()
    assert isinstance(failing, Channel), "The broken channel is not a notify.Channel."
    try:
        failures = Notifier([failing]).notify(warning)
    except Exception as error:
        raise AssertionError(
            f"A failing send must be recorded, not raised; got {type(error).__name__}: {error}"
        ) from error
    assert [delivery.status for delivery in failures] == ["failed"], (
        f"A failing channel should give one 'failed' delivery, got {failures}."
    )
    assert failures[0].error.strip(), "A failed delivery must say why, but its error is empty."


def _returns_of(prices: FloatArray) -> FloatArray:
    """One-bar returns of a price panel: NaN where a price is missing or zero.

    This is how `Strategy` takes its returns.
    """
    with np.errstate(divide="ignore", invalid="ignore"):
        returns: FloatArray = prices[1:] / prices[:-1] - 1.0
    returns[~np.isfinite(returns)] = np.nan
    return returns


Builder = Callable[[FloatArray], Mapping[str, FloatArray]]


@dataclass(frozen=True)
class _Run:
    """What a contract run is given: the builder of prepared panels, and the asset names, if any."""

    extra: Builder | None
    assets: tuple[str, ...] | None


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
) -> None:
    """A strategy passes the bias checks and keeps the protocol's promises, or says what failed.

    Deprecated in 1.1.0: import it from quant_strategies (Quant Strategies); removed in 2.0.

    First, two calls on the same prices must decide the same weights and give the same returns.
    Then the bias checks: the weights decided up to a bar must not change when later closes do
    (`_assert_decisions_ignore_the_later_closes`), `assert_future_does_not_change_the_past`,
    `assert_costs_only_cost` (by varying the cost), and `assert_no_edge_on_random_walks` at zero
    cost, so a strategy that only loses to its costs is not called an edge. Then: from its warmup
    on, the rule gives one finite weight per asset at every bar; the limits hold on random walks;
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
        _run_strategy_contract(strategy, prices, _Run(extra, names))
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
    # Determinism comes first: a rule that gives other weights on the same prices is named so, and
    # never reported as a look-ahead by the checks below.
    base = _assert_deterministic(strategy, data, run)
    _assert_decisions_ignore_the_later_closes(strategy, data, base, run)
    assert_future_does_not_change_the_past(lambda panel: _net(strategy, panel, run), data)
    assert_costs_only_cost(lambda cost: _net(replace(strategy, cost_bps=cost), data, run))
    # At zero cost: a strategy that loses to its costs is not an edge, so it is not refused here.
    zero_cost = replace(strategy, cost_bps=0.0)
    edge_assets = 20 if run.assets is None else len(run.assets)
    assert_no_edge_on_random_walks(lambda panel: _net(zero_cost, panel, run), assets=edge_assets)

    bars = data.shape[0] - 1
    assert strategy.warmup < bars, (
        f"The warmup ({strategy.warmup}) leaves no bar of the {bars}-bar prices to check."
    )
    for bar in range(strategy.warmup, bars):
        assert bar in base, f"Strategy {strategy.name!r} gave no weights at bar {bar}."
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
        panels = dict(run.extra(prices))
        for name, panel in panels.items():
            if np.shape(panel)[:1] != (returns.shape[0],):
                raise AssertionError(
                    f"The extra builder's panel {name!r} has shape {np.shape(panel)}; it needs one "
                    f"row per bar ({returns.shape[0]}), where row b is the value at the close of "
                    "bar b."
                )
    return walk_forward(strategy, returns, assets=run.assets, extra=panels)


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
        moved = _decisions(strategy, changed, f"the prices after bar {cut}", run)
        for bar in range(cut + 1):
            if bar not in base:
                continue
            assert bar in moved and np.array_equal(base[bar], moved[bar], equal_nan=True), (
                f"Strategy {strategy.name!r} decides differently at bar {bar} when the "
                f"closes after bar {cut} change: its weights read a price it would not have had."
            )
