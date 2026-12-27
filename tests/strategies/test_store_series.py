"""Builders that receive more than prices (BA-30).

Old and new builders side by side, a look-ahead through a named series refused, and a series whose
rows are not the price rows refused, naming it.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from quant_strategies import (
    BuilderInput,
    History,
    Limits,
    Store,
    Strategy,
    StrategyError,
    target_weights,
    walk_forward,
)
from quant_strategies._protocol import builder_takes_input
from quant_strategies.testing import assert_strategy_contract
from quant_toolbox._types import FloatArray
from quant_toolbox.research import prices_from_returns


def _carry_rule(history: History) -> FloatArray:
    """Equal weight over the assets whose prepared carry is positive at the last bar."""
    carry = history.extra["carry"][-1]
    up = np.isfinite(carry) & (carry > 0.0)
    count = max(int(up.sum()), 1)
    result: FloatArray = np.where(up, 1.0 / count, 0.0)
    return result


CARRY = Strategy(
    name="carry",
    version="1.0.0",
    rule=_carry_rule,
    params={},
    limits=Limits(long_only=True, gross=1.0),
    convention="Equal weight over the assets whose carry is positive.",
    warmup=1,
)


def _old_trend_rule(history: History) -> FloatArray:
    """Equal weight over the assets with a positive prepared trend at the last bar."""
    trend = history.extra["trend"][-1]
    up = np.isfinite(trend) & (trend > 0.0)
    count = max(int(up.sum()), 1)
    result: FloatArray = np.where(up, 1.0 / count, 0.0)
    return result


TREND = Strategy(
    name="trend",
    version="1.0.0",
    rule=_old_trend_rule,
    params={},
    limits=Limits(long_only=True, gross=1.0),
    convention="Equal weight over the assets with a positive trend.",
    warmup=5,
)

RECEIVED: dict[str, type] = {}


def old_trend_builder(prices: FloatArray) -> dict[str, FloatArray]:
    """The one-array builder: it receives the prices alone, as every builder did before BA-30."""
    RECEIVED["trend"] = type(prices)
    trend = np.full((prices.shape[0] - 1, prices.shape[1]), np.nan)
    for bar in range(4, prices.shape[0] - 1):
        trend[bar] = prices[bar + 1] / prices[bar - 4] - 1.0
    return {"trend": trend}


def carry_builder(data: BuilderInput) -> dict[str, FloatArray]:
    """The BuilderInput builder: row b is the cash rate known at bar b's close (price row b + 1)."""
    RECEIVED["carry"] = type(data)
    rate = data.series["cash_rate"]
    carry = np.full((data.prices.shape[0] - 1, data.prices.shape[1]), np.nan)
    carry[:] = rate[1:]
    carry[~np.isfinite(data.prices[1:])] = np.nan  # a delisted asset has no carry to hold
    return {"carry": carry}


def look_ahead_builder(data: BuilderInput) -> dict[str, FloatArray]:
    """Reads the rate two price rows ahead: row b uses the close of bar b + 1, a look-ahead."""
    rate = data.series["cash_rate"]
    carry = np.full((data.prices.shape[0] - 1, data.prices.shape[1]), np.nan)
    carry[:-1] = rate[2:]
    return {"carry": carry}


def _prices(bars: int = 300, assets: int = 4, seed: int = 7) -> FloatArray:
    rng = np.random.default_rng(seed)
    returns = rng.normal(0.0004, 0.01, (bars, assets))
    result: FloatArray = prices_from_returns(returns)
    return result


def _frame(values: FloatArray) -> Any:
    pandas = pytest.importorskip("pandas")
    index = pandas.bdate_range("2020-01-01", periods=values.shape[0] - 1, name="date")
    return pandas.DataFrame(values[1:], index=index, columns=[f"A{i}" for i in range(4)])


def test_a_one_array_builder_still_receives_the_prices_and_a_new_one_the_input() -> None:
    assert builder_takes_input(carry_builder)
    assert not builder_takes_input(old_trend_builder)
    assert not builder_takes_input(lambda prices: {})

    prices = _prices()
    rate = np.random.default_rng(3).normal(0.0001, 0.00005, (prices.shape[0], 4))
    store = Store(
        (TREND, CARRY),
        builders={"trend": old_trend_builder, "carry": carry_builder},
        series={"cash_rate": rate},
    )
    frame = _frame(prices)

    trend = store.weights("trend", frame)
    carry = store.weights("carry", frame)
    run = store.run("carry", frame)

    assert RECEIVED["trend"] is np.ndarray
    assert RECEIVED["carry"] is BuilderInput
    assert trend.weights and carry.weights
    assert run.backtest.net.shape[0] == frame.shape[0] + 1  # one per price row, from the start


def test_a_builder_input_declared_by_string_annotation_is_recognised() -> None:
    def builder(data: BuilderInput) -> dict[str, FloatArray]:
        return {}

    assert builder_takes_input(builder)


def test_a_look_ahead_through_a_series_is_refused_by_the_contract() -> None:
    prices = _prices()
    rate = np.random.default_rng(5).normal(0.0001, 0.00005, (prices.shape[0], 4))

    with pytest.raises(AssertionError, match="decides differently"):
        assert_strategy_contract(
            CARRY,
            prices,
            extra=look_ahead_builder,
            series={"cash_rate": rate},
        )


def test_a_series_read_at_its_own_close_passes_the_contract() -> None:
    prices = _prices()
    rate = np.random.default_rng(5).normal(0.0001, 0.00005, (prices.shape[0], 4))

    assert_strategy_contract(CARRY, prices, extra=carry_builder, series={"cash_rate": rate})


def test_a_series_with_the_wrong_rows_is_refused_naming_it() -> None:
    prices = _prices()
    short = np.zeros((prices.shape[0] - 3, 4))

    with pytest.raises(ValueError, match="cash_rate"):
        assert_strategy_contract(CARRY, prices, extra=carry_builder, series={"cash_rate": short})


def test_a_store_refuses_a_series_that_does_not_match_the_returns_naming_it() -> None:
    prices = _prices()
    store = Store(
        (CARRY,), builders={"carry": carry_builder}, series={"cash_rate": np.zeros((10, 4))}
    )

    with pytest.raises(ValueError, match="cash_rate"):
        store.weights("carry", _frame(prices))


def test_walk_forward_refuses_a_series_with_one_row_per_bar_only_naming_it() -> None:
    returns = np.diff(_prices(), axis=0)

    with pytest.raises(ValueError, match="cash_rate"):
        walk_forward(CARRY, returns, series={"cash_rate": np.zeros((returns.shape[0], 4))})


def test_target_weights_gives_the_rule_its_series_cut_at_the_last_bar() -> None:
    seen: dict[str, Any] = {}

    def probe(history: History) -> FloatArray:
        seen["rows"] = history.series["cash_rate"].shape[0]
        seen["returns"] = history.returns.shape[0]
        return np.array([1.0, 0.0])

    strategy = Strategy(
        name="probe",
        version="1.0.0",
        rule=probe,
        params={},
        limits=Limits(long_only=True, gross=1.0),
        convention="Holds asset 0.",
        warmup=1,
    )
    returns = np.diff(_prices(bars=50, assets=2), axis=0)
    target_weights(
        strategy,
        returns,
        series={"cash_rate": np.zeros((returns.shape[0] + 1, 2))},
    )

    assert seen == {"rows": returns.shape[0] + 1, "returns": returns.shape[0]}


def test_a_strategy_without_a_series_builder_runs_on_returns_of_any_length() -> None:
    """BA-110: the store's series bind only the strategies whose builder reads them."""
    returns = _frame(np.random.default_rng(5).normal(0.0, 0.01, size=(120, 4)))
    plain = Strategy(
        name="desk.plain",
        version="1.0.0",
        rule=_carry_rule_free,
        params={},
        limits=Limits(),
        convention="equal weight",
    )
    store = Store([plain], series={"cash_rate": np.zeros((301, 1))})
    assert store.weights("desk.plain", returns).weights
    assert store.run("desk.plain", returns, rebalance="D").decisions


def _carry_rule_free(history: History) -> FloatArray:
    columns = history.returns.shape[1]
    return np.full(columns, 1.0 / columns)


def test_store_walk_supplies_the_series_and_panels_that_walk_forward_store_only_checks() -> None:
    prices = _prices()
    rate = np.random.default_rng(3).normal(0.0001, 0.00005, (prices.shape[0], 4))
    store = Store((CARRY,), builders={"carry": carry_builder}, series={"cash_rate": rate})
    frame = _frame(prices)

    walked = store.walk("carry", frame, rebalance="M", cost_bps=5.0)
    run = store.run("carry", frame, cost_bps=5.0, rebalance="M")

    np.testing.assert_array_equal(walked.backtest.net, run.backtest.net)
    with pytest.raises(StrategyError, match="carry"):  # walk_forward(store=) checks, not supplies
        walk_forward(CARRY, frame.to_numpy(), store=store)


def test_store_walk_takes_masks_as_frames_and_refuses_inputs_it_supplies() -> None:
    prices = _prices()
    rate = np.random.default_rng(3).normal(0.0001, 0.00005, (prices.shape[0], 4))
    store = Store((CARRY,), builders={"carry": carry_builder}, series={"cash_rate": rate})
    frame = _frame(prices)
    closed = frame.copy().astype(bool)
    closed[:] = False
    closed.iloc[40, :] = True
    frame.iloc[40, :] = 0.0

    walked = store.walk("carry", frame, closed=closed, listed=~closed | True)

    assert walked.backtest.net.shape[0] == frame.shape[0] + 1
    with pytest.raises(TypeError, match="series"):
        store.walk("carry", frame, series={})


def test_a_portfolio_leaf_gets_the_stores_builder_panels_and_series() -> None:
    from quant_strategies import PortfolioTree, run_portfolio

    prices = _prices()
    rate = np.random.default_rng(3).normal(0.0001, 0.00005, (prices.shape[0], 4))
    store = Store((CARRY,), builders={"carry": carry_builder}, series={"cash_rate": rate})
    frame = _frame(prices)
    tree = PortfolioTree.from_mapping(
        {
            "leaves": {"c": {"strategy": "carry", "returns": frame.to_numpy(),
                             "dates": tuple(frame.index)}},
            "parents": {"book": {"children": {"c": 1.0},
                                 "rebalance_on": np.zeros(len(frame), bool)}},
        }
    )  # fmt: skip

    run = run_portfolio(tree, store)
    walked = store.walk("carry", frame)

    final = np.prod(1 + walked.backtest.net)
    np.testing.assert_allclose(run.accounts["c"].valuation.nav[-1], final)


def test_the_drifted_book_holds_nothing_of_an_instrument_once_it_is_not_listed() -> None:
    seen: dict[int, FloatArray] = {}

    def recorder(history: History) -> FloatArray:
        seen[len(history.returns) - 1] = history.drifted.copy()
        return np.array([0.5, 0.5]) if len(history.returns) == 1 else None  # type: ignore[return-value]

    strategy = Strategy(
        name="hold", version="1.0.0", rule=recorder, params={},
        limits=Limits(), convention="buy once and hold", warmup=0,
    )  # fmt: skip
    returns = np.full((10, 2), 0.01)
    listed = np.ones((10, 2), dtype=bool)
    listed[6:, 1] = False
    returns[6:, 1] = np.nan

    walk_forward(strategy, returns, listed=listed, delisting_return=0.0)

    assert seen[5][1] > 0.0
    assert all(seen[bar][1] == 0.0 for bar in range(6, 10))


def test_an_instrument_listed_until_the_bar_before_the_last_is_written_off_on_the_last() -> None:
    # BA-140: with listed=, a stop on the run's last bar is a delisting, not a late report.
    strategy = Strategy(
        name="hold", version="1.0.0", rule=lambda history: np.array([0.5, 0.5]), params={},
        limits=Limits(), convention="half in each", warmup=0,
    )  # fmt: skip
    returns = np.full((6, 2), 0.01)
    returns[5, 1] = np.nan
    listed = np.ones((6, 2), dtype=bool)
    listed[5, 1] = False

    declared = walk_forward(strategy, returns, listed=listed, delisting_return=-0.5).backtest
    undeclared = walk_forward(strategy, returns, delisting_return=-0.5).backtest

    assert declared.forced_exits[-1] == 1.0
    assert declared.gross[-1] < 0.0
    assert undeclared.forced_exits[-1] == 0.0
