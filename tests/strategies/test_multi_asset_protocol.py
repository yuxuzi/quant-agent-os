"""The protocol for multi-asset books: a rate per asset (A1), the cost basis in the conventions
(A2), a named error from a rule (A3), a rule that holds the drifted book (B1), and the cash,
financing, and holding keywords passed through `walk_forward` (B2), off by default."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from quant_strategies import History, Limits, Strategy, StrategyError, target_weights, walk_forward
from quant_toolbox.research import prices_from_returns, run_backtest

BASIS = (
    "per unit of one-way turnover (half the sum of absolute trades); "
    "a fee per traded notional is twice this rate"
)


def fixed(weights: list[float], **changes: Any) -> Strategy:
    """A strategy whose rule returns the same weights at every bar."""
    values = np.array(weights, dtype=np.float64)
    base: dict[str, Any] = {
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
    return Strategy(**base)


def returns_of(bars: int = 40, assets: int = 3, seed: int = 7) -> np.ndarray:
    return np.random.default_rng(seed).normal(0.0, 0.01, (bars, assets))


# A1: a rate per asset


def test_a_per_asset_cost_is_charged_exactly_as_run_backtest_charges_it() -> None:
    returns = returns_of()
    rates = np.array([2.0, 5.0, 11.0])
    result = walk_forward(fixed([0.5, 0.3, -0.2]), returns, cost_bps=rates)

    weights = np.zeros((41, 3))
    weights[1:] = [0.5, 0.3, -0.2]
    trade_on = np.zeros(41, dtype=bool)
    trade_on[2:] = True
    expected = run_backtest(
        prices_from_returns(returns), weights, cost_bps=rates, lag=1, rebalance_on=trade_on
    )
    assert np.array_equal(result.backtest.costs, expected.costs)
    assert np.array_equal(result.backtest.net, expected.net)
    assert np.array_equal(result.cost_bps, rates)


def test_a_strategy_takes_a_rate_per_asset_as_its_default_cost() -> None:
    strategy = fixed([0.5, 0.3, -0.2], cost_bps=[2.0, 5.0, 11.0])
    result = walk_forward(strategy, returns_of())
    assert np.array_equal(result.cost_bps, np.array([2.0, 5.0, 11.0]))
    assert strategy.spec_hash == fixed([0.5, 0.3, -0.2]).spec_hash  # costs are not a parameter


def test_the_conventions_name_a_rate_per_asset_instead_of_formatting_an_array() -> None:
    result = walk_forward(
        fixed([0.5, 0.3, -0.2]),
        returns_of(),
        assets=["EUR", "USD", "JPY"],
        cost_bps=np.array([2.0, 5.0, 11.0]),
    )
    assert "a rate per asset (EUR 2, USD 5, JPY 11 bps)" in result.conventions["trade"]
    assert BASIS in result.conventions["trade"]


def test_a_per_asset_cost_of_the_wrong_length_is_refused() -> None:
    with pytest.raises(ValueError, match="cost_bps"):
        walk_forward(fixed([0.5, 0.3, -0.2]), returns_of(), cost_bps=np.array([1.0, 2.0]))


@pytest.mark.parametrize("rates", [[1.0, np.nan], [[1.0], [2.0]], "fast"])
def test_a_strategy_refuses_a_cost_that_is_not_one_finite_rate_or_one_per_asset(rates: Any) -> None:
    with pytest.raises(ValueError, match="cost_bps"):
        fixed([0.5, 0.5], cost_bps=rates)


# A2: the cost basis in the conventions


def test_the_conventions_state_the_cost_basis_for_one_rate() -> None:
    result = walk_forward(fixed([0.5, 0.3, -0.2]), returns_of(), cost_bps=5.0)
    assert "5 bps " + BASIS in result.conventions["trade"]
    assert "one-way turnover" in result.conventions["trade"]
    assert "per unit of turnover" not in result.conventions["trade"]


# A3: a rule's exception is a StrategyError naming the strategy, the bar, and the date


def test_a_rule_indexing_one_bar_too_early_is_named_by_strategy_bar_and_date() -> None:
    def early(history: History) -> np.ndarray:
        return np.asarray(history.returns)[-3] * 0.0 + 0.5  # needs three bars of history

    dates = [f"2025-01-{day:02d}" for day in range(2, 42)]
    strategy = fixed([0.5, 0.5], name="early", rule=early, warmup=1)
    with pytest.raises(StrategyError) as caught:
        walk_forward(strategy, returns_of(40, 2), dates=dates)
    message = str(caught.value)
    assert "'early'" in message
    assert "bar 1" in message
    assert "2025-01-03" in message  # the date of bar 1
    assert "IndexError" in message
    assert isinstance(caught.value.__cause__, IndexError)


def test_the_bar_is_named_without_a_date_when_the_run_has_none() -> None:
    def early(history: History) -> np.ndarray:
        return np.asarray(history.returns)[-3] * 0.0 + 0.5

    strategy = fixed([0.5, 0.5], name="early", rule=early, warmup=1)
    with pytest.raises(StrategyError, match=r"'early' bar 1: the rule raised IndexError"):
        walk_forward(strategy, returns_of(40, 2))


def test_target_weights_names_a_rule_that_raises() -> None:
    def broken(history: History) -> np.ndarray:
        raise KeyError("panel")

    with pytest.raises(StrategyError, match=r"'broken' bar 39: the rule raised KeyError"):
        target_weights(fixed([0.5, 0.5], name="broken", rule=broken), returns_of(40, 2))


# B1: a rule may return None and keep the drifted book


def test_a_rule_returning_none_keeps_the_drifted_book_and_records_no_trade() -> None:
    returns = returns_of()
    calls: list[int] = []

    def trade_once(history: History) -> np.ndarray | None:
        calls.append(len(history.returns))
        return np.array([0.5, 0.3, -0.2]) if len(calls) == 1 else None

    result = walk_forward(fixed([0.0], name="once", rule=trade_once), returns)
    assert list(result.decisions) == [0]  # only the trade is recorded
    assert result.warnings == []

    weights = np.zeros((41, 3))
    weights[1] = [0.5, 0.3, -0.2]
    trade_on = np.zeros(41, dtype=bool)
    trade_on[2] = True  # the one trade, at the close of bar 1 (lag 1)
    expected = run_backtest(
        prices_from_returns(returns), weights, cost_bps=5.0, lag=1, rebalance_on=trade_on
    )
    assert np.array_equal(result.backtest.net, expected.net)
    assert np.array_equal(result.backtest.held, expected.held)
    assert len(calls) == 40


def test_history_drifted_is_the_book_after_drift_and_before_any_trade() -> None:
    returns = returns_of()
    seen: dict[int, np.ndarray] = {}

    def hold_after_first(history: History) -> np.ndarray | None:
        t = len(history.returns) - 1
        seen[t] = np.array(history.drifted)
        return np.array([0.5, 0.3, -0.2]) if t == 0 else None

    result = walk_forward(fixed([0.0], name="hold", rule=hold_after_first), returns)
    assert not seen[0].any()  # nothing is held before the first trade
    # Decision 0 trades at close 2 (lag 1), so the book is held from row 3. Where no trade follows,
    # the drifted book at close t + 1 is the book the backtest holds over the next bar.
    for t in range(2, 38):
        np.testing.assert_array_equal(seen[t], result.backtest.held[t + 2])


def test_the_drifted_book_at_a_bar_never_sees_a_later_return() -> None:
    returns = returns_of(60)
    changed = returns.copy()
    changed[30:] = np.random.default_rng(99).normal(0.0, 0.05, (30, 3))

    def drift_log(log: list[np.ndarray]) -> Any:
        def rule(history: History) -> np.ndarray | None:
            log.append(np.array(history.drifted))
            return np.array([0.5, 0.3, -0.2]) if len(log) % 3 == 1 else None

        return rule

    first: list[np.ndarray] = []
    second: list[np.ndarray] = []
    walk_forward(fixed([0.0], rule=drift_log(first)), returns)
    walk_forward(fixed([0.0], rule=drift_log(second)), changed)
    for early in range(30):  # every decision before the change sees the same drifted book
        np.testing.assert_array_equal(first[early], second[early])


def test_limits_are_checked_only_on_weights_a_rule_returns() -> None:
    strategy = fixed([0.0], rule=lambda history: None, limits=Limits(long_only=True, gross=0.5))
    result = walk_forward(strategy, returns_of())
    assert result.decisions == {}
    assert result.warnings == [
        "the rule returned None at every rebalance bar, so the book never traded."
    ]


def test_a_breaching_weight_is_still_refused_when_returned() -> None:
    def breach(history: History) -> np.ndarray | None:
        return None if len(history.returns) % 2 else np.array([0.9, 0.9, 0.0])

    strategy = fixed([0.0], rule=breach, limits=Limits(gross=1.0))
    with pytest.raises(ValueError, match="gross exposure"):
        walk_forward(strategy, returns_of())


def test_decisions_hold_only_the_bars_where_weights_were_returned() -> None:
    def every_other(history: History) -> np.ndarray | None:
        return np.array([0.2, 0.2, 0.2]) if len(history.returns) % 2 else None

    result = walk_forward(fixed([0.0], rule=every_other), returns_of(12))
    assert sorted(result.decisions) == [0, 2, 4, 6, 8, 10]


def test_target_weights_refuses_a_rule_that_returns_none_with_no_book_to_hold() -> None:
    strategy = fixed([0.0], rule=lambda history: None)
    with pytest.raises(StrategyError, match="returned None at the last bar"):
        target_weights(strategy, returns_of(40, 3))


def test_the_default_drifted_book_is_zeros_for_a_direct_history() -> None:
    history = History(
        returns=np.zeros((3, 2)), prices=np.ones((3, 2)), assets=("a", "b"), held=np.zeros(2)
    )
    assert history.drifted is not None
    assert not history.drifted.any()


# B2: cash, financing, and holding keywords pass through, off by default


def test_the_default_walk_forward_is_bit_for_bit_the_backtest_without_the_keywords() -> None:
    returns = returns_of()
    rebalance = np.random.default_rng(3).random(40) < 0.5
    result = walk_forward(fixed([0.5, 0.3, -0.2]), returns, rebalance=rebalance)

    weights = np.zeros((41, 3))
    weights[1:] = [0.5, 0.3, -0.2]
    trade_on = np.zeros(41, dtype=bool)
    for t in range(40):  # a decision at a flagged bar t trades at close t + 2 (lag 1)
        if rebalance[t] and t + 2 <= 40:
            trade_on[t + 2] = True
    expected = run_backtest(
        prices_from_returns(returns), weights, cost_bps=5.0, lag=1, rebalance_on=trade_on
    )
    assert np.array_equal(result.backtest.net, expected.net)
    assert np.array_equal(result.backtest.gross, expected.gross)
    assert np.array_equal(result.backtest.costs, expected.costs)
    assert result.backtest.cash.size == 41 and not result.backtest.cash.any()
    assert result.backtest.holding_costs.size == 41 and not result.backtest.holding_costs.any()


def test_cash_financing_and_holding_pass_through_to_run_backtest() -> None:
    returns = returns_of()
    funded = np.array([True, False, True])
    weights_of = [0.5, 0.3, -0.2]
    result = walk_forward(
        fixed(weights_of),
        returns,
        cash_return=0.02 / 252,
        funded=funded,
        financing_spread=0.01 / 252,
        holding_bps=np.array([10.0, 20.0, 30.0]),
        periods_per_year=252,
    )
    weights = np.zeros((41, 3))
    weights[1:] = weights_of
    trade_on = np.zeros(41, dtype=bool)
    trade_on[2:] = True
    expected = run_backtest(
        prices_from_returns(returns),
        weights,
        cost_bps=5.0,
        lag=1,
        rebalance_on=trade_on,
        cash_return=0.02 / 252,
        funded=funded,
        financing_spread=0.01 / 252,
        holding_bps=np.array([10.0, 20.0, 30.0]),
        periods_per_year=252,
    )
    assert np.array_equal(result.backtest.net, expected.net)
    assert np.array_equal(result.backtest.cash, expected.cash)
    assert np.array_equal(result.backtest.holding_costs, expected.holding_costs)
    assert result.backtest.cash.any() and result.backtest.holding_costs.any()


def test_a_cash_return_per_bar_is_one_per_returns_bar() -> None:
    per_bar = np.full(40, 0.0001)
    result = walk_forward(fixed([0.5, 0.3, -0.2]), returns_of(), cash_return=per_bar)
    assert result.backtest.cash.shape == (41,)
    with pytest.raises(ValueError, match="one rate per returns bar"):
        walk_forward(fixed([0.5, 0.3, -0.2]), returns_of(), cash_return=np.zeros(39))


def test_funded_without_cash_return_is_refused_by_the_backtest() -> None:
    with pytest.raises(ValueError, match="cash_return"):
        walk_forward(fixed([0.5, 0.3, -0.2]), returns_of(), funded=np.array([True, True, True]))


def test_holding_bps_without_periods_per_year_is_refused() -> None:
    with pytest.raises(ValueError, match="periods_per_year"):
        walk_forward(fixed([0.5, 0.3, -0.2]), returns_of(), holding_bps=10.0)
