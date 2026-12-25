"""The strategy protocol: the runner's alignment, the History cut, limits, the spec hash, warmup,
and the contract check that catches a leaky rule, a breaching rule, and a broken delisting."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable

import numpy as np
import pytest

from quant_strategies import (
    History,
    LimitError,
    Limits,
    Strategy,
    StrategyError,
    target_weights,
    testing,
    walk_forward,
)
from quant_strategies._protocol import FloatArray
from quant_strategies.testing import assert_strategy_contract
from quant_toolbox.data import random_walk_panel
from quant_toolbox.research import TRADE_LAG, prices_from_returns, run_backtest


def fixed(weights: list[float], **changes: object) -> Strategy:
    """A strategy whose rule returns the same weights at every bar."""
    values = np.array(weights, dtype=np.float64)
    base = {
        "name": "fixed",
        "version": "1.0.0",
        "rule": lambda history: values,
        "params": {},
        "limits": Limits(long_only=False),
        "convention": "Fixed weights, for a test.",
        "warmup": 0,
        "cost_bps": 5.0,
    }
    base.update(changes)
    return Strategy(**base)  # type: ignore[arg-type]


def test_fixed_weights_through_walk_forward_equal_run_backtest_to_1e_12() -> None:
    returns = np.random.default_rng(1).normal(0.0, 0.01, (40, 3))
    weights = [0.5, 0.3, -0.2]
    result = walk_forward(fixed(weights), returns)

    # The reference: the same weights on every price row after the first, traded every close.
    prices = prices_from_returns(returns)
    expected_weights = np.zeros((41, 3))
    expected_weights[1:] = weights
    expected = run_backtest(prices, expected_weights, cost_bps=5.0, lag=1)

    np.testing.assert_allclose(result.backtest.net, expected.net, rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(result.backtest.gross, expected.gross, rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(result.backtest.turnover, expected.turnover, rtol=0.0, atol=1e-12)


def test_the_first_decision_is_traded_one_bar_after_its_bar_and_earns_the_bar_after_that() -> None:
    # Decided at bar 0 from the close of bar 0; traded at the close of bar 1 (one bar of
    # lag), so the
    # book earns bar 2. Bar 0's own return (0.1) is not earned, and bar 2's (0.2) is.
    returns = np.array([[0.1, 0.0], [0.0, 0.0], [0.2, 0.0], [0.0, 0.0]])
    result = walk_forward(fixed([1.0, 0.0], cost_bps=0.0, limits=Limits(gross=1.0)), returns)

    assert result.backtest.net.shape == (5,)  # one entry per price row
    assert result.backtest.net[1] == pytest.approx(0.0)
    assert result.backtest.net[2] == pytest.approx(0.0)
    assert result.backtest.net[3] == pytest.approx(0.2)
    assert result.backtest.held[2, 0] == pytest.approx(0.0)
    assert result.backtest.held[3, 0] == pytest.approx(1.0)


def test_the_rule_never_sees_more_than_t_plus_one_bars() -> None:
    lengths: list[int] = []

    def rule(history: History) -> FloatArray:
        lengths.append(history.returns.shape[0])
        assert history.prices.shape == history.returns.shape
        return np.zeros(history.returns.shape[1])

    returns = np.random.default_rng(2).normal(size=(12, 2))
    walk_forward(
        Strategy(
            name="lengths",
            version="1",
            rule=rule,
            params={},
            limits=Limits(),
            convention="x",
            warmup=0,
        ),
        returns,
    )

    assert lengths == list(range(1, 13))


def test_extra_panels_and_dates_are_cut_at_the_bar() -> None:
    seen: list[tuple[int, int | None]] = []

    def rule(history: History, *, panel: str = "signal") -> FloatArray:
        seen.append(
            (history.extra[panel].shape[0], None if history.dates is None else len(history.dates))
        )
        return np.zeros(history.returns.shape[1])

    returns = np.zeros((6, 2))
    walk_forward(
        Strategy(name="cut", version="1", rule=rule, params={}, limits=Limits(), convention="x"),
        returns,
        dates=[f"2024-01-0{day}" for day in range(1, 7)],
        extra={"signal": np.arange(12.0).reshape(6, 2)},
    )

    assert seen == [(bar, bar) for bar in range(1, 7)]


def test_history_arrays_are_read_only_and_leave_the_callers_data_alone() -> None:
    caller = np.ones((3, 2))
    history = History(
        returns=caller,
        prices=caller,
        assets=("a", "b"),
        held=np.zeros(2),
        extra={"signal": np.ones((3, 2))},
    )

    for array in (history.returns, history.prices, history.held, history.extra["signal"]):
        assert not array.flags.writeable
        with pytest.raises(ValueError):
            array[0, 0] = 9.0
    caller[0, 0] = 5.0  # the caller's own array stays writeable and is not write-protected
    assert history.returns[0, 0] == 1.0  # a copy: the caller's later change does not reach it
    assert history.returns is not caller
    assert history.returns.base is None  # it owns its data, so .base is not the caller's run


def test_a_rule_reading_base_of_any_history_array_never_sees_a_later_bar() -> None:
    """History holds copies of the bars up to the one a rule is called on. So ``.base`` of any of
    its arrays, the extra panels included, is None or those bars, never the run: a rule that reads
    ``.base`` cannot see a bar after its own."""
    returns = np.random.default_rng(4).normal(0.0, 0.01, (9, 2))
    panel = np.arange(18.0).reshape(9, 2)
    cuts: list[int] = []

    def rule(history: History) -> FloatArray:
        bars = history.returns.shape[0]
        arrays: list[FloatArray] = [history.returns, history.prices, history.held]
        arrays += list(history.extra.values())
        for array in arrays:
            base = array.base
            assert base is None or base.shape[0] <= bars, (
                f"a History array's .base holds {base.shape[0]} rows, past the {bars}-bar cut"
            )
        for array in (history.returns, history.prices, *history.extra.values()):
            assert array.shape[0] == bars
        cuts.append(bars)
        return np.zeros(history.returns.shape[1])

    strategy = Strategy(
        name="base", version="1", rule=rule, params={}, limits=Limits(), convention="x"
    )
    walk_forward(strategy, returns, extra={"signal": panel})
    assert cuts == list(range(1, 10))


def test_a_rule_that_writes_into_its_history_is_refused_by_the_runner() -> None:
    def rule(history: History) -> FloatArray:
        history.returns[0, 0] = 1.0
        return np.zeros(history.returns.shape[1])

    strategy = Strategy(
        name="writer", version="1", rule=rule, params={}, limits=Limits(), convention="x"
    )
    with pytest.raises(ValueError, match="read-only"):
        walk_forward(strategy, np.zeros((4, 2)))


def _ahead(bars_ahead: int) -> Callable[[FloatArray], dict[str, FloatArray]]:
    """A prepared-data builder that reads the return ``bars_ahead`` bars after each bar: a leak."""

    def build(prices: FloatArray) -> dict[str, FloatArray]:
        returns = prices[1:] / prices[:-1] - 1.0
        panel = np.zeros_like(returns)
        panel[: returns.shape[0] - bars_ahead] = returns[bars_ahead:]
        return {"ahead": np.nan_to_num(panel)}

    return build


def _follow_the_ahead_signal(history: History) -> FloatArray:
    """Long the names whose prepared signal at the bar is positive, equal weight."""
    weights = np.where(history.extra["ahead"][-1] > 0.0, 1.0, 0.0)
    return weights / max(float(weights.sum()), 1.0)


def test_a_planted_leak_two_bars_ahead_is_caught_by_the_contract() -> None:
    """The rule reads a signal built from the return two bars after its bar, through extra."""
    leaky = Strategy(
        name="leaky",
        version="1",
        rule=_follow_the_ahead_signal,
        params={},
        limits=Limits(),
        convention="x",
    )
    with pytest.raises(AssertionError, match="closes after bar"):
        assert_strategy_contract(leaky, extra=_ahead(2))


def test_a_planted_leak_three_bars_ahead_is_caught_by_the_contract() -> None:
    leaky = Strategy(
        name="leaky3",
        version="1",
        rule=_follow_the_ahead_signal,
        params={},
        limits=Limits(),
        convention="x",
    )
    with pytest.raises(AssertionError, match="closes after bar"):
        assert_strategy_contract(leaky, extra=_ahead(3))


def test_the_contract_refuses_a_rule_that_is_not_deterministic_before_any_look_ahead_check() -> (
    None
):
    """Determinism is checked first, so a rule that gives other weights on the same prices is named
    "not deterministic", never as a look-ahead, with no bias check stubbed out."""
    counter = iter(range(10**9))

    def rule(history: History) -> FloatArray:
        weights = np.zeros(history.returns.shape[1])
        weights[next(counter) % weights.size] = 1.0
        return weights

    flaky = Strategy(
        name="flaky", version="1", rule=rule, params={}, limits=Limits(), convention="x"
    )
    with pytest.raises(AssertionError, match="not deterministic") as refused:
        testing.assert_strategy_contract(flaky)
    assert "would not have had" not in str(refused.value)


def test_the_contract_refuses_a_rule_that_holds_a_delisted_asset() -> None:
    def rule(history: History) -> FloatArray:
        return np.full(history.returns.shape[1], 1.0 / history.returns.shape[1])  # ignores NaN

    holder = Strategy(
        name="holder", version="1", rule=rule, params={}, limits=Limits(), convention="x"
    )
    with pytest.raises(AssertionError, match="delisted"):
        assert_strategy_contract(holder)


def test_the_contract_refuses_a_warmup_too_short_for_the_rule() -> None:
    def rule(history: History) -> FloatArray:
        if history.returns.shape[0] < 10:
            return np.full(history.returns.shape[1], np.nan)
        return np.full(history.returns.shape[1], 0.0)

    short = Strategy(
        name="short", version="1", rule=rule, params={}, limits=Limits(), convention="x", warmup=0
    )
    with pytest.raises(AssertionError, match="protocol"):
        assert_strategy_contract(short)


def test_a_first_decision_refusal_names_the_warmup_and_its_bar() -> None:
    """A rule with a warmup of 0 that needs 5 bars refuses its first decision, and names the bar,
    that this is the first bar after the warmup, and that the warmup may be too short."""

    def rule(history: History) -> FloatArray:
        if history.returns.shape[0] < 5:
            return np.full(history.returns.shape[1], np.nan)
        return np.zeros(history.returns.shape[1])

    short = Strategy(
        name="short", version="1", rule=rule, params={}, limits=Limits(), convention="x", warmup=0
    )
    with pytest.raises(StrategyError) as refused:
        walk_forward(short, np.zeros((8, 2)))
    message = str(refused.value)
    assert "bar 0" in message
    assert "first bar after the warmup (0 bars)" in message
    assert "the warmup may be shorter than the history the rule needs" in message

    with pytest.raises(AssertionError, match="warmup") as contract:
        assert_strategy_contract(short)
    assert "bar 0" in str(contract.value)


def test_a_wrong_shape_on_the_first_decision_names_the_warmup_too() -> None:
    def rule(history: History) -> FloatArray:
        return np.zeros(3)  # two assets, three weights

    wrong = Strategy(
        name="wide", version="1", rule=rule, params={}, limits=Limits(), convention="x"
    )
    with pytest.raises(StrategyError, match="first bar after the warmup"):
        walk_forward(wrong, np.zeros((6, 2)))


def test_a_refusal_after_the_first_decision_does_not_talk_of_the_warmup() -> None:
    def rule(history: History) -> FloatArray:
        if history.returns.shape[0] < 3:
            return np.zeros(history.returns.shape[1])
        return np.full(history.returns.shape[1], np.nan)

    later = Strategy(
        name="later", version="1", rule=rule, params={}, limits=Limits(), convention="x"
    )
    with pytest.raises(StrategyError) as refused:
        walk_forward(later, np.zeros((6, 2)))
    assert "bar 2" in str(refused.value)
    assert "warmup" not in str(refused.value)


def test_a_rule_that_only_loses_to_its_costs_is_not_called_an_edge() -> None:
    """A rule that flips every bar on the sign of the last return earns nothing before costs, and
    loses to its turnover after them. The edge check runs at zero cost, so it passes; the costs
    check still sees the loss rise with the cost."""

    def rule(history: History) -> FloatArray:
        return np.sign(np.nan_to_num(history.returns[-1]))

    flipper = Strategy(
        name="flipper",
        version="1",
        rule=rule,
        params={},
        limits=Limits(long_only=False),
        convention="x",
        warmup=1,
        cost_bps=5.0,
    )
    assert_strategy_contract(flipper)


def test_a_contract_passes_a_clean_strategy() -> None:
    def rule(history: History) -> FloatArray:
        return np.zeros(history.returns.shape[1])

    assert_strategy_contract(
        Strategy(name="flat", version="1", rule=rule, params={}, limits=Limits(), convention="x")
    )
    prices, _ = random_walk_panel(120, 4, seed=3)
    assert_strategy_contract(
        Strategy(name="flat", version="1", rule=rule, params={}, limits=Limits(), convention="x"),
        prices=prices,
    )


def test_each_limit_breach_is_refused_naming_the_bar_and_the_asset_or_group() -> None:
    assets = ("a", "b", "c", "d")

    with pytest.raises(LimitError, match=r"bar 3: asset 'b'.*short.*long_only"):
        Limits(long_only=True).check(np.array([0.5, -0.1, 0.3, 0.3]), assets, 3)
    with pytest.raises(LimitError, match=r"bar 2: asset 'c'.*max_weight 0.25"):
        Limits(long_only=False, max_weight=0.25).check(np.array([0.1, 0.1, 0.3, 0.0]), assets, 2)
    with pytest.raises(LimitError, match=r"bar 1: gross exposure 1.3.*gross 1"):
        Limits(long_only=False, gross=1.0).check(np.array([0.5, 0.5, 0.2, -0.1]), assets, 1)
    with pytest.raises(LimitError, match=r"bar 0: net exposure 0.5.*net 0"):
        Limits(long_only=False, net=0.0).check(np.array([0.5, 0.0, 0.0, 0.0]), assets, 0)
    groups = {"a": "tech", "b": "tech", "c": "energy", "d": "energy"}
    with pytest.raises(
        LimitError, match=r"bar 4: group 'tech' has gross weight 0.6.*group_max 0.5"
    ):
        Limits(groups=groups, group_max={"tech": 0.5}).check(
            np.array([0.3, 0.3, 0.2, 0.2]), assets, 4
        )


def test_a_group_limit_refuses_an_asset_without_a_group() -> None:
    with pytest.raises(LimitError, match=r"bar 0: asset 'd' has no group"):
        Limits(groups={"a": "tech", "b": "tech", "c": "energy"}, group_max={"tech": 1.0}).check(
            np.array([0.1, 0.1, 0.1, 0.1]), ("a", "b", "c", "d"), 0
        )


def test_limits_that_hold_are_accepted_inside_the_tolerance() -> None:
    Limits(long_only=True, max_weight=0.5, gross=1.0, net=1.0).check(
        np.array([0.5, 0.5 + 1e-12, 0.0, 0.0]), ("a", "b", "c", "d"), 0
    )


def test_a_rule_breaching_a_limit_stops_the_run_with_the_bar_named() -> None:
    def rule(history: History) -> FloatArray:
        return np.array([0.9, 0.0]) if history.returns.shape[0] == 3 else np.array([0.5, 0.5])

    strategy = Strategy(
        name="caps",
        version="1",
        rule=rule,
        params={},
        limits=Limits(max_weight=0.6),
        convention="x",
    )
    with pytest.raises(LimitError, match=r"bar 2: asset 'asset0'.*max_weight 0.6"):
        walk_forward(strategy, np.zeros((5, 2)))


def test_a_nan_weight_is_refused_naming_the_bar() -> None:
    def rule(history: History) -> FloatArray:
        return np.array([np.nan, 0.0]) if history.returns.shape[0] == 4 else np.zeros(2)

    strategy = Strategy(
        name="nan", version="1", rule=rule, params={}, limits=Limits(), convention="x"
    )
    with pytest.raises(StrategyError, match=r"bar 3.*asset 'asset0'"):
        walk_forward(strategy, np.zeros((6, 2)))


def test_a_wrong_shape_is_refused_naming_the_bar() -> None:
    strategy = fixed([0.5, 0.5, 0.0])
    with pytest.raises(StrategyError, match=r"bar 0: the rule returned shape \(3,\)"):
        walk_forward(strategy, np.zeros((4, 2)))


def test_the_spec_hash_ignores_param_order_and_changes_with_the_version() -> None:
    first = Strategy(
        name="s",
        version="1.0.0",
        rule=lambda h: np.zeros(1),
        params={"a": 1, "b": 2.5},
        limits=Limits(),
        convention="x",
    )
    reordered = dataclasses.replace(first, params={"b": 2.5, "a": 1})
    newer = dataclasses.replace(first, version="1.0.1")
    changed = dataclasses.replace(first, params={"a": 2, "b": 2.5})

    assert first.spec_hash == reordered.spec_hash
    assert first.spec_hash != newer.spec_hash
    assert first.spec_hash != changed.spec_hash
    assert len(first.spec_hash) == 64


def test_params_that_are_not_json_are_refused_at_construction() -> None:
    with pytest.raises(ValueError, match="not JSON"):
        Strategy(
            name="bad",
            version="1",
            rule=lambda h: np.zeros(1),
            params={"model": object()},
            limits=Limits(),
            convention="x",
        )


def test_the_strategy_result_carries_the_spec_hash_and_conventions() -> None:
    strategy = fixed([0.5, 0.5])
    result = walk_forward(strategy, np.zeros((5, 2)))

    assert result.spec_hash == strategy.spec_hash
    assert "strategy" in result.conventions
    assert result.warnings == []


def test_the_strategy_result_carries_its_dates_and_cost_so_net_rebuilds_at_any_rate() -> None:
    returns = np.random.default_rng(7).normal(0, 0.01, (12, 2))
    dates = [f"2026-01-{day:02d}" for day in range(1, 13)]
    strategy = fixed([0.6, 0.4], cost_bps=10.0)
    result = walk_forward(strategy, returns, dates=dates)
    doubled = walk_forward(strategy, returns, dates=dates, cost_bps=20.0)

    assert result.dates == tuple(dates)
    assert len(result.backtest.gross) == len(dates) + 1  # row 0 is the start
    assert result.cost_bps == 10.0
    # At its own rate net is exactly gross less costs; at another rate the rebuild is first order,
    # since costs paid from the book move its later trades a little (BA-40; measured 1e-7 a bar).
    own = result.backtest.gross - result.backtest.turnover * 10.0 / 10_000
    np.testing.assert_allclose(own, result.backtest.net, rtol=0.0, atol=1e-15)
    rebuilt = result.backtest.gross - result.backtest.turnover * 20.0 / 10_000
    np.testing.assert_allclose(rebuilt, doubled.backtest.net, rtol=0.0, atol=1e-6)
    assert walk_forward(strategy, returns).dates is None


def test_the_strategy_result_names_its_strategy_and_lag_for_a_ledger() -> None:
    strategy = fixed([0.6, 0.4])
    result = walk_forward(strategy, np.zeros((6, 2)), lag=2)

    assert (result.name, result.version, result.lag) == (strategy.name, strategy.version, 2)
    assert walk_forward(strategy, np.zeros((6, 2))).lag == TRADE_LAG


def test_a_rule_that_never_holds_anything_is_warned_about() -> None:
    result = walk_forward(fixed([0.0, 0.0]), np.zeros((5, 2)))

    assert result.warnings == [
        "the rule returned zero weights at every rebalance bar: the book never held a position."
    ]


def test_the_warmup_holds_zero_weights_and_no_rule_call_comes_before_it() -> None:
    calls: list[int] = []

    def rule(history: History) -> FloatArray:
        calls.append(history.returns.shape[0])
        return np.array([0.5, 0.5])

    strategy = Strategy(
        name="warm",
        version="1",
        rule=rule,
        params={},
        limits=Limits(gross=1.0),
        convention="x",
        warmup=4,
    )
    result = walk_forward(strategy, np.random.default_rng(4).normal(0, 0.01, (10, 2)))

    assert calls == list(range(5, 11))  # bars 4 to 9, with 5 to 10 bars of history
    assert sorted(result.decisions) == list(range(4, 10))
    assert not np.any(result.backtest.held[: 4 + 1])  # nothing is held before the first decision


def test_target_weights_refuses_a_history_shorter_than_the_warmup_and_gives_the_last_bar() -> None:
    def rule(history: History, *, lookback: int = 3) -> FloatArray:
        last = history.returns[-1]
        weights = np.where(last > 0.0, 1.0, 0.0)
        return weights / max(float(weights.sum()), 1.0)

    strategy = Strategy(
        name="tw",
        version="1",
        rule=rule,
        params={"lookback": 3},
        limits=Limits(gross=1.0),
        convention="x",
        warmup=3,
    )
    with pytest.raises(StrategyError, match="needs at least 4 bars"):
        target_weights(strategy, np.zeros((3, 2)))
    weights = target_weights(
        strategy, np.array([[0.0, 0.0], [0.0, 0.0], [0.01, -0.01], [0.02, -0.02]])
    )
    assert weights == {"asset0": 1.0, "asset1": 0.0}
    both = target_weights(
        strategy, np.array([[0.0, 0.0], [0.0, 0.0], [0.0, 0.0], [0.02, 0.01]]), assets=["x", "y"]
    )
    assert both == {"x": 0.5, "y": 0.5}  # both rise, so the rule splits the book


def test_rebalance_flags_trade_only_on_flagged_bars_and_the_book_drifts_between() -> None:
    decided: list[int] = []

    def rule(history: History) -> FloatArray:
        decided.append(history.returns.shape[0] - 1)
        return np.array([0.5, 0.5])

    strategy = Strategy(
        name="monthly", version="1", rule=rule, params={}, limits=Limits(), convention="x"
    )
    flags = np.zeros(9, dtype=bool)
    flags[[0, 4]] = True
    returns = np.zeros((9, 2))
    returns[:, 0] = 0.02  # asset 0 rises, so the book drifts between the two rebalances
    result = walk_forward(strategy, returns, rebalance=flags, cost_bps=0.0)

    assert decided == [0, 4]
    assert sorted(result.decisions) == [0, 4]
    # The first decision trades at the close of bar 2 and is held over bar 3, so it is back to 0.5
    # there; between the rebalances the book drifts toward asset 0 and is reset at bar 7.
    assert result.backtest.held[3, 0] == pytest.approx(0.5)
    assert result.backtest.held[4, 0] > 0.5
    assert result.backtest.held[7, 0] == pytest.approx(0.5)
    assert result.backtest.turnover[[1, 2, 4, 5, 6]].sum() == pytest.approx(0.0)


def test_a_strategy_called_on_prices_returns_one_entry_per_price_row_at_its_cost() -> None:
    def rule(history: History) -> FloatArray:
        return np.array([0.5, 0.5]) if history.returns.shape[0] % 2 else np.array([0.0, 0.0])

    strategy = Strategy(
        name="turn",
        version="1",
        rule=rule,
        params={},
        limits=Limits(),
        convention="x",
        cost_bps=5.0,
    )
    prices, _ = random_walk_panel(60, 2, seed=8)
    net_default = strategy(prices)
    net_free = dataclasses.replace(strategy, cost_bps=0.0)(prices)

    assert net_default.shape == (60,)
    assert np.sum(net_free) >= np.sum(net_default)
    assert np.all(np.isfinite(net_default))


def test_the_cost_check_uses_the_strategy_cost_by_replacing_it() -> None:
    def strategy_at(cost: float) -> Callable[[FloatArray], FloatArray]:
        return dataclasses.replace(fixed([0.5, -0.5]), cost_bps=cost)

    prices, _ = random_walk_panel(80, 2, seed=9)
    cheap = np.nansum(strategy_at(0.0)(prices))
    dear = np.nansum(strategy_at(50.0)(prices))
    assert dear < cheap


def _monthly_ahead(history: History, *, every: int) -> FloatArray:
    """Re-decides every ``every`` bars from the prepared signal at that bar, and holds between."""
    t = history.returns.shape[0] - 1
    if t % every and history.held.any():
        return history.held.copy()
    weights = np.where(history.extra["ahead"][-1] > 0.0, 1.0, 0.0)
    return weights / max(float(weights.sum()), 1.0)


def test_a_one_bar_leak_at_a_monthly_redecision_is_caught_by_the_contract() -> None:
    """The fixed cuts (a quarter, a half, three quarters) fall between this rule's re-decisions,
    so only a cut at one of its own re-decision bars shows the leak: the contract must find it."""
    monthly = Strategy(
        name="monthly_leak",
        version="1",
        rule=_monthly_ahead,
        params={"every": 30},
        limits=Limits(),
        convention="x",
    )
    with pytest.raises(AssertionError, match="closes after bar"):
        assert_strategy_contract(
            monthly, prices=random_walk_panel(300, 6, seed=21)[0], extra=_ahead(1)
        )


def test_a_one_bar_leak_is_caught_by_the_decisions_check() -> None:
    """The rule reads the close its trade is placed at, one bar after its decision. Its position
    earns the bar after that, so the returns look honest: only the weights show the leak."""
    leaky = Strategy(
        name="one_bar",
        version="1",
        rule=_follow_the_ahead_signal,
        params={},
        limits=Limits(),
        convention="x",
    )
    with pytest.raises(AssertionError, match="closes after bar"):
        assert_strategy_contract(leaky, extra=_ahead(1))


def test_a_trade_due_on_a_closed_bar_waits_and_the_rule_sees_the_waiting_book() -> None:
    """The decision of bar 3 is due at bar 3's close, which is closed: it trades at bar 4's close."""
    seen: dict[int, float] = {}

    def rule(history: History) -> FloatArray | None:
        bar = history.returns.shape[0] - 1
        seen[bar] = float(history.drifted[0])
        return {0: np.array([0.5]), 3: np.array([0.9])}.get(bar)

    strategy = Strategy(
        name="waits", version="1", rule=rule, params={}, limits=Limits(), convention="test"
    )
    returns = np.array([[0.01], [0.02], [0.0], [0.0], [-0.01], [0.005]])
    closed = np.array([False, False, False, True, False, False])
    rates = 20.0  # bps per unit of one-way turnover
    run = walk_forward(strategy, returns, lag=0, cost_bps=rates, closed=closed)
    waiting_view = dict(seen)
    plain = walk_forward(strategy, returns, lag=0, cost_bps=rates)
    held, net = run.backtest.held[:, 0], run.backtest.net
    assert plain.backtest.held[5, 0] == 0.9  # open: the trade happens at bar 3's close
    # Closed: bar 3's close (session 4) holds the book, which only drifts by that session.
    assert held[5] == pytest.approx(held[4] / (1.0 + net[4]), abs=1e-15)
    assert run.backtest.turnover[5] == 0.0
    # Bar 4's close is open: the target in force, 0.9, is traded from the drifted book.
    drift5 = held[5] * (1.0 - 0.01) / (1.0 + net[5])
    assert held[6] == 0.9
    assert waiting_view[4] == pytest.approx(drift5, abs=1e-15)  # the rule saw the book it held
    assert run.backtest.costs[6] == pytest.approx(abs(0.9 - drift5) / 2.0 * rates / 1e4, abs=1e-15)


def test_closed_bars_refuse_a_nonzero_return_and_a_wrong_length() -> None:
    returns = np.array([[0.01], [0.02], [0.0]])
    strategy = fixed([1.0])
    with pytest.raises(ValueError, match=r"row 2 is closed"):
        walk_forward(strategy, returns, closed=np.array([False, True, False]))
    with pytest.raises(ValueError, match="one flag per returns bar"):
        walk_forward(strategy, returns, closed=np.array([False, True]))
