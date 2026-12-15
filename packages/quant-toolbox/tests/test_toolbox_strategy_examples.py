"""Known answers for the three example strategies, on a 3-asset panel worked by hand.

Each example also passes the contract check."""

from __future__ import annotations

import numpy as np
import pytest

from quant_toolbox.strategies import History, Strategy, StrategyError, target_weights, walk_forward
from quant_toolbox.strategies.examples import (
    EQUAL_WEIGHT,
    INVERSE_VOLATILITY,
    MOMENTUM,
    equal_weight,
    inverse_volatility,
    momentum,
)
from quant_toolbox.testing import assert_strategy_contract

NAN = np.nan


def history_of(returns: list[list[float]]) -> History:
    values = np.array(returns, dtype=np.float64)
    return History(
        returns=values,
        prices=np.cumprod(1.0 + np.nan_to_num(values), axis=0),
        assets=("a", "b", "c"),
        held=np.zeros(3),
    )


def test_equal_weight_splits_the_book_over_the_assets_with_a_latest_return() -> None:
    history = history_of([[0.01, 0.02, 0.03], [0.01, NAN, -0.02]])

    np.testing.assert_allclose(equal_weight(history), [0.5, 0.0, 0.5])


def test_equal_weight_with_no_usable_return_holds_nothing() -> None:
    history = history_of([[0.01, 0.02, 0.03], [NAN, NAN, NAN]])

    np.testing.assert_array_equal(equal_weight(history), [0.0, 0.0, 0.0])


def test_inverse_volatility_weights_by_one_over_the_sample_volatility() -> None:
    # Over three bars: a has values -1, 0, 1 (in 1%), so its sample standard deviation is 1%;
    # b has -2, 0, 2 (in 1%), so 2%; c is flat, so its volatility is 0 and it gets nothing.
    # Inverses 100 and 50, renormalised: a gets 2/3, b gets 1/3.
    history = history_of([[-0.01, -0.02, 0.005], [0.0, 0.0, 0.005], [0.01, 0.02, 0.005]])

    np.testing.assert_allclose(inverse_volatility(history, lookback=3), [2 / 3, 1 / 3, 0.0])


def test_inverse_volatility_gives_zero_to_an_asset_with_a_missing_return_in_the_window() -> None:
    history = history_of([[-0.01, -0.02, NAN], [0.0, 0.0, 0.01], [0.01, 0.02, -0.01]])

    np.testing.assert_allclose(inverse_volatility(history, lookback=3), [2 / 3, 1 / 3, 0.0])


def test_inverse_volatility_with_no_volatility_anywhere_holds_nothing() -> None:
    history = history_of([[0.01, 0.01, 0.01], [0.01, 0.01, 0.01], [0.01, 0.01, 0.01]])

    np.testing.assert_array_equal(inverse_volatility(history, lookback=3), [0.0, 0.0, 0.0])


def test_inverse_volatility_refuses_a_lookback_under_two() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        inverse_volatility(history_of([[0.0, 0.0, 0.0]]), lookback=1)


def test_momentum_holds_the_top_asset_by_compounded_return() -> None:
    # Over two bars: a compounds 1.1 * 1.1 - 1 = 21%; b is flat, 0%; c compounds
    # 0.95 * 1.05 - 1 = -0.25%. With 3 assets and 2 quantiles the top 3 // 2 = 1 holds the book.
    history = history_of([[0.10, 0.00, -0.05], [0.10, 0.00, 0.05]])

    np.testing.assert_allclose(momentum(history, lookback=2, quantiles=2), [1.0, 0.0, 0.0])


def test_momentum_leaves_out_an_asset_whose_signal_is_missing() -> None:
    # a's latest return is missing, so it is not ranked; b (0%) is above c (-0.25%).
    history = history_of([[0.10, 0.00, -0.05], [NAN, 0.00, 0.05]])

    np.testing.assert_allclose(momentum(history, lookback=2, quantiles=2), [0.0, 1.0, 0.0])


def test_momentum_caps_each_weight_when_max_weight_is_given() -> None:
    history = history_of([[0.10, 0.00, -0.05], [0.10, 0.00, 0.05]])

    np.testing.assert_allclose(
        momentum(history, lookback=2, quantiles=2, max_weight=0.6), [0.6, 0.0, 0.0]
    )


def test_momentum_refuses_a_history_shorter_than_its_lookback() -> None:
    with pytest.raises(ValueError, match="needs 3 bars"):
        momentum(history_of([[0.0, 0.0, 0.0]]), lookback=3)


@pytest.mark.parametrize("strategy", [EQUAL_WEIGHT, INVERSE_VOLATILITY, MOMENTUM])
def test_each_example_passes_the_contract(strategy: Strategy) -> None:
    assert_strategy_contract(strategy)


def test_the_examples_carry_their_conventions_and_defaults() -> None:
    assert EQUAL_WEIGHT.warmup == 0
    assert INVERSE_VOLATILITY.warmup == 63 and INVERSE_VOLATILITY.params == {"lookback": 63}
    assert MOMENTUM.warmup == 63 and MOMENTUM.params == {"lookback": 63, "quantiles": 5}
    for strategy in (EQUAL_WEIGHT, INVERSE_VOLATILITY, MOMENTUM):
        assert strategy.convention.strip()
        assert len(strategy.spec_hash) == 64


def test_a_momentum_run_holds_nothing_before_its_warmup() -> None:
    returns = np.random.default_rng(5).normal(0.0, 0.01, (80, 3))
    result = walk_forward(MOMENTUM, returns)

    assert min(result.decisions) == MOMENTUM.warmup
    names = ["a", "b", "c"]
    assert target_weights(MOMENTUM, returns, assets=names) == pytest.approx(
        dict(zip(names, result.decisions[79].tolist(), strict=True))
    )


def test_target_weights_for_inverse_volatility_needs_its_warmup() -> None:
    with pytest.raises(StrategyError, match="needs at least 64 bars"):
        target_weights(INVERSE_VOLATILITY, np.zeros((63, 3)))
