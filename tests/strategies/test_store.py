"""The Quant Strategies store: its weights and backtests equal the protocol's, its refusals name
what is valid, and its warnings say what the returns hold.

A store is what a firm's command line and served tools call, so these tests hold the numbers the
pack's own `backtest.py` gave: each strategy's run is equal, to 1e-12, to calling `walk_forward`
and `target_weights` directly with the same arguments. Tests that build a returns table need pandas
and skip without it; the rest run with numpy alone.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from quant_strategies import (
    REBALANCE_CODES,
    BacktestSummary,
    History,
    LimitError,
    Limits,
    RebalanceCodeError,
    Store,
    Strategy,
    StrategyListing,
    UnknownStrategyError,
    WeightsSummary,
    read_returns,
    target_weights,
    walk_forward,
)
from quant_strategies.examples import EQUAL_WEIGHT, INVERSE_VOLATILITY, MOMENTUM
from quant_toolbox._types import FloatArray
from quant_toolbox.research import prices_from_returns


def _leader(history: History) -> FloatArray:
    """All of the book in the asset with the higher return on the last bar; asset 0 on a tie."""
    weights: FloatArray = np.zeros(history.returns.shape[1])
    weights[int(np.argmax(history.returns[-1]))] = 1.0
    return weights


LEADER = Strategy(
    name="leader",
    version="1.0.0",
    rule=_leader,
    params={},
    limits=Limits(long_only=True, gross=1.0),
    convention="All of the book in the asset with the higher return on the last bar.",
    warmup=1,
)


def _trend(history: History) -> FloatArray:
    """Equal weight over the assets whose trend in the prepared panel is up at the last bar."""
    trend = history.extra["trend"][-1]
    up = np.isfinite(trend) & (trend > 0.0)
    count = max(int(up.sum()), 1)
    return np.where(up, 1.0 / count, 0.0)


TREND = Strategy(
    name="trend",
    version="1.0.0",
    rule=_trend,
    params={},
    limits=Limits(long_only=True, gross=1.0),
    convention="Equal weight over the assets whose 5-bar trend is up.",
    warmup=5,
)


def trend_builder(prices: FloatArray) -> dict[str, FloatArray]:
    """The 5-bar trend known at each bar's close: row b uses prices up to row b + 1, no later."""
    trend = np.full((prices.shape[0] - 1, prices.shape[1]), np.nan)
    for bar in range(4, prices.shape[0] - 1):
        trend[bar] = prices[bar + 1] / prices[bar - 4] - 1.0
    return {"trend": trend}


STORE = Store(
    (EQUAL_WEIGHT, INVERSE_VOLATILITY, MOMENTUM, LEADER, TREND), builders={"trend": trend_builder}
)


def _frame(values: FloatArray, columns: list[str] | None = None) -> Any:
    """A returns table with business-day dates, one column per asset; needs pandas."""
    pandas = pytest.importorskip("pandas")
    index = pandas.bdate_range("2020-01-01", periods=values.shape[0], name="date")
    names = columns or [f"A{i}" for i in range(values.shape[1])]
    return pandas.DataFrame(values, index=index, columns=names)


def _random_returns(bars: int = 300, assets: int = 4, seed: int = 7) -> FloatArray:
    rng = np.random.default_rng(seed)
    return rng.normal(0.0004, 0.01, (bars, assets))


def _month_flags(index: Any) -> FloatArray:
    """One flag per bar, True on the last bar of each month, as the store's rebalance codes give."""
    periods = index.to_period("M")
    return np.append(periods[1:] != periods[:-1], True)


# ------------------------------------------------------------ holding the store


def test_a_store_lists_its_strategies_in_order_with_their_identity() -> None:
    listing = STORE.listing()

    assert STORE.names == ["equal_weight", "inverse_volatility", "momentum", "leader", "trend"]
    assert [strategy.name for strategy in STORE.strategies] == STORE.names
    assert all(isinstance(entry, StrategyListing) for entry in listing)
    first = listing[0]
    assert (first.name, first.version, first.warmup) == ("equal_weight", "1.0.0", 0)
    assert first.spec_hash == EQUAL_WEIGHT.spec_hash
    assert first.convention == EQUAL_WEIGHT.convention


def test_a_store_iterates_over_its_strategies_as_a_tuple_of_them_does() -> None:
    assert len(STORE) == 5
    assert [strategy.name for strategy in STORE] == STORE.names


def test_a_repeated_strategy_name_is_refused_naming_the_names() -> None:
    with pytest.raises(ValueError, match="must be unique"):
        Store([EQUAL_WEIGHT, EQUAL_WEIGHT])


def test_a_builder_that_names_no_held_strategy_is_refused_naming_it() -> None:
    with pytest.raises(ValueError, match=r"not in the store: \['nope'\]"):
        Store([EQUAL_WEIGHT], builders={"nope": trend_builder})


def test_a_store_holds_strategy_objects_only() -> None:
    with pytest.raises(TypeError, match="Strategy objects"):
        Store(["equal_weight"])  # type: ignore[list-item]


def test_find_refuses_an_unknown_name_with_the_names_the_store_holds() -> None:
    with pytest.raises(UnknownStrategyError) as error:
        STORE.find("nope")

    assert "No strategy 'nope' in the store" in str(error.value)
    assert "It holds: equal_weight, inverse_volatility, momentum, leader, trend." in str(
        error.value
    )


def test_find_returns_the_strategy_by_name() -> None:
    assert STORE.find("momentum") is MOMENTUM


def test_the_rebalance_codes_are_the_four_a_store_takes() -> None:
    assert REBALANCE_CODES == ("D", "W", "M", "Q")


# ------------------------------------------------------------ known answers


def test_equal_weight_splits_the_book_evenly_over_three_assets() -> None:
    frame = _frame(np.full((70, 3), 0.001), columns=["X", "Y", "Z"])

    summary = STORE.weights("equal_weight", frame)

    assert isinstance(summary, WeightsSummary)
    assert summary.weights == pytest.approx({"X": 1 / 3, "Y": 1 / 3, "Z": 1 / 3})
    assert summary.conventions == {"strategy": EQUAL_WEIGHT.convention}
    assert summary.warnings == []


def test_inverse_volatility_weights_are_in_inverse_proportion_to_the_volatility() -> None:
    bars = 70
    alternate = np.where(np.arange(bars) % 2 == 0, 1.0, -1.0)
    # Asset X has twice the volatility of Y, so it gets half the weight of Y: (2/3, 1/3).
    frame = _frame(np.column_stack([0.01 * alternate, 0.02 * alternate]), columns=["X", "Y"])

    weights = STORE.weights("inverse_volatility", frame).weights

    assert weights == pytest.approx({"X": 2 / 3, "Y": 1 / 3}, abs=1e-12)


def test_momentum_holds_only_the_asset_with_the_highest_trailing_return() -> None:
    bars = 70
    drifts = np.array([0.0, 0.001, 0.002])  # constant returns: the compounded signal ranks them
    frame = _frame(np.tile(drifts, (bars, 1)), columns=["X", "Y", "Z"])

    weights = STORE.weights("momentum", frame).weights

    assert weights == pytest.approx({"X": 0.0, "Y": 0.0, "Z": 1.0})


def test_the_hand_written_leader_holds_the_asset_that_led_on_the_last_bar() -> None:
    values = np.array([[0.01, -0.02], [-0.01, 0.03], [0.02, 0.01], [-0.04, 0.00]])
    frame = _frame(values)

    result = STORE.run("leader", frame, rebalance="D")

    # Decided on every bar from the warmup (bar 1) on: bar t holds the asset that led on bar t.
    assert sorted(result.decisions) == [1, 2, 3]
    assert result.decisions[1].tolist() == [0.0, 1.0]
    assert result.decisions[2].tolist() == [1.0, 0.0]
    assert result.decisions[3].tolist() == [0.0, 1.0]


def test_a_constant_equal_book_earns_its_constant_return_from_its_first_trade() -> None:
    # Two assets, each returning 1% every bar: the book earns 1% on every bar it holds, at no cost.
    # Decided at bar 0, traded one bar later, so it holds from the second bar on.
    bars = 12
    frame = _frame(np.full((bars, 2), 0.01))

    summary = STORE.backtest("equal_weight", frame, cost_bps=0.0, rebalance="D")

    held = bars - 2
    assert summary.total_return == pytest.approx(1.01**held - 1.0, abs=1e-12)
    assert summary.total_costs == pytest.approx(0.0, abs=1e-15)


# ------------------------------------------------------------ equal to the protocol


def _direct(strategy: Strategy, values: FloatArray, frame: Any, cost: float, builder: Any) -> Any:
    """The pack's own call: walk_forward with the calendar flags, the names, and the panels."""
    return walk_forward(
        strategy,
        values,
        dates=[day.date() for day in frame.index],
        assets=[str(column) for column in frame.columns],
        rebalance=_month_flags(frame.index),
        cost_bps=cost,
        extra=None if builder is None else builder(prices_from_returns(values)),
    )


@pytest.mark.parametrize(
    "name", ["equal_weight", "inverse_volatility", "momentum", "leader", "trend"]
)
def test_each_run_equals_walk_forward_called_directly_to_1e_12(name: str) -> None:
    values = _random_returns()
    frame = _frame(values)
    builder = trend_builder if name == "trend" else None
    strategy = STORE.find(name)

    result = STORE.run(name, frame, cost_bps=5.0, rebalance="M")
    direct = _direct(strategy, values, frame, 5.0, builder)

    for field in ("net", "gross", "turnover", "costs"):
        np.testing.assert_allclose(
            getattr(result.backtest, field),
            getattr(direct.backtest, field),
            rtol=0.0,
            atol=1e-12,
            equal_nan=True,
        )
    assert sorted(result.decisions) == sorted(direct.decisions)
    for bar, weights in result.decisions.items():
        np.testing.assert_allclose(weights, direct.decisions[bar], rtol=0.0, atol=1e-12)
    assert result.spec_hash == direct.spec_hash
    assert result.conventions == direct.conventions


@pytest.mark.parametrize(
    "name", ["equal_weight", "inverse_volatility", "momentum", "leader", "trend"]
)
def test_each_weights_equal_target_weights_called_directly_to_1e_12(name: str) -> None:
    values = _random_returns()
    frame = _frame(values)
    builder = trend_builder if name == "trend" else None

    summary = STORE.weights(name, frame)
    direct = target_weights(
        STORE.find(name),
        values,
        assets=[str(column) for column in frame.columns],
        extra=None if builder is None else builder(prices_from_returns(values)),
    )

    assert summary.weights.keys() == direct.keys()
    for asset, weight in direct.items():
        assert summary.weights[asset] == pytest.approx(weight, abs=1e-12)


def test_the_backtest_summary_is_the_run_summed_up() -> None:
    frame = _frame(_random_returns())

    summary = STORE.backtest("momentum", frame, cost_bps=5.0, rebalance="M")
    result = STORE.run("momentum", frame, cost_bps=5.0, rebalance="M")

    net = np.nan_to_num(result.backtest.net, nan=0.0)
    assert isinstance(summary, BacktestSummary)
    assert summary.total_return == pytest.approx(float(np.prod(1.0 + net) - 1.0), abs=1e-15)
    assert summary.total_costs == pytest.approx(float(np.nansum(result.backtest.costs)), abs=1e-15)
    assert summary.decisions == len(result.decisions)
    assert summary.bars == 300
    assert summary.cost_bps == 5.0
    assert summary.rebalance == "M"


# ------------------------------------------------------------ refusals


def test_an_unknown_name_is_refused_by_every_method_naming_the_held_names() -> None:
    frame = _frame(_random_returns(bars=80))

    for call in (
        lambda: STORE.weights("nope", frame),
        lambda: STORE.run("nope", frame),
        lambda: STORE.backtest("nope", frame),
    ):
        with pytest.raises(UnknownStrategyError, match="It holds: equal_weight"):
            call()


def test_a_bad_rebalance_code_is_refused_naming_the_valid_ones() -> None:
    frame = _frame(_random_returns(bars=80))

    with pytest.raises(RebalanceCodeError, match=r"rebalance must be one of D, W, M, Q; got 'X'"):
        STORE.run("equal_weight", frame, rebalance="X")
    with pytest.raises(RebalanceCodeError, match="one of D, W, M, Q"):
        STORE.backtest("equal_weight", frame, rebalance="MS")


class _NoTable:
    """A stand-in for a returns table with no index: a bad code is refused before it is read."""

    index = None


def test_a_bad_rebalance_code_is_refused_before_any_pandas_work() -> None:
    with pytest.raises(RebalanceCodeError, match="one of D, W, M, Q"):
        STORE.run("equal_weight", _NoTable(), rebalance="Y")  # type: ignore[arg-type]


def test_a_rule_that_breaks_its_limits_is_refused_with_its_reason() -> None:
    short = Strategy(
        name="short",
        version="1.0.0",
        rule=lambda history: np.array([-1.0, 0.0]),
        params={},
        limits=Limits(long_only=True, gross=1.0),
        convention="Shorts the first asset, for a test.",
        warmup=0,
    )
    frame = _frame(_random_returns(bars=80, assets=2))

    with pytest.raises(LimitError, match="long"):
        Store([short]).weights("short", frame)


def test_a_builder_is_used_only_for_the_strategy_it_names() -> None:
    values = _random_returns(bars=30, assets=2)
    store = Store([EQUAL_WEIGHT, TREND], builders={"trend": trend_builder})

    # equal_weight reads no panel: the run equals the one a store without the builder gives.
    with_builder = store.run("equal_weight", _frame(values), rebalance="D")
    plain = Store([EQUAL_WEIGHT]).run("equal_weight", _frame(values), rebalance="D")
    np.testing.assert_allclose(
        with_builder.backtest.net, plain.backtest.net, rtol=0, atol=1e-15, equal_nan=True
    )


# ------------------------------------------------------------ returns: gaps and calendar


def test_a_missing_return_is_passed_as_nan_and_the_warning_names_the_asset() -> None:
    values = _random_returns(bars=300)
    values[10, 1] = np.nan
    frame = _frame(values)

    summary = STORE.backtest("equal_weight", frame, rebalance="D")

    text = " ".join(summary.warnings)
    assert "passed as NaN, never as zero" in text
    assert "A1" in text and "1 of 4 columns" in text


def test_a_missing_return_is_not_a_flat_bar_in_the_prices() -> None:
    returns = np.array([[0.1], [np.nan], [0.1]])

    prices = prices_from_returns(returns)

    assert prices[1, 0] == pytest.approx(1.1)
    assert np.isnan(prices[2, 0])
    assert prices[3, 0] == pytest.approx(1.21)


def test_a_monthly_code_on_a_daily_table_says_how_many_decisions_and_the_code_to_pass() -> None:
    frame = _frame(_random_returns(bars=300))

    summary = STORE.backtest("equal_weight", frame, rebalance="M")

    calendar = [warning for warning in summary.warnings if warning.startswith("rebalance 'M'")]
    assert len(calendar) == 1
    assert f"decided on {summary.decisions} month ends of 300 bars" in calendar[0]
    assert "pass rebalance='D' to decide every bar" in calendar[0]


def test_the_daily_code_on_a_daily_table_says_nothing_about_the_calendar() -> None:
    summary = STORE.backtest("equal_weight", _frame(_random_returns()), rebalance="D")

    assert not [warning for warning in summary.warnings if "rebalance" in warning]


# ------------------------------------------------------------ reading a returns file


def test_a_repeated_column_is_refused_by_name(tmp_path: Path) -> None:
    pytest.importorskip("pandas")
    path = tmp_path / "returns.csv"
    path.write_text("date,A,B,A\n2020-01-01,0.01,0.02,0.03\n2020-01-02,0.00,0.01,0.02\n")

    with pytest.raises(ValueError, match="repeats the column 'A'"):
        read_returns(path)


def test_a_file_with_distinct_columns_is_read_as_its_returns(tmp_path: Path) -> None:
    pytest.importorskip("pandas")
    path = tmp_path / "returns.csv"
    path.write_text("date,A,B\n2020-01-01,0.01,0.02\n2020-01-02,0.00,0.01\n")

    frame = read_returns(path)

    assert list(frame.columns) == ["A", "B"]
    assert frame.shape == (2, 2)


def _futures_inputs(name: str, frame: Any) -> dict[str, Any]:
    """A firm's run keywords: a cash rate on an unfunded book, and no loss on a delisting."""
    return {
        "cash_return": np.full(frame.shape[0], 0.0001),
        "funded": np.zeros(frame.shape[1], dtype=bool),
        "delisting_return": 0.0,
    }


def test_a_served_run_takes_the_store_s_run_inputs_as_the_walk_does() -> None:
    """BA-145: a served backtest (`run`) runs as the firm's simulation (`walk` with its inputs)."""
    values = _random_returns()
    frame = _frame(values)
    store = Store([EQUAL_WEIGHT], run_inputs=_futures_inputs)

    served = store.run("equal_weight", frame, cost_bps=5.0, rebalance="M")
    walked = Store([EQUAL_WEIGHT]).walk(
        "equal_weight",
        frame,
        rebalance=_month_flags(frame.index),
        cost_bps=5.0,
        **_futures_inputs("equal_weight", frame),
    )
    without = Store([EQUAL_WEIGHT]).run("equal_weight", frame, cost_bps=5.0, rebalance="M")

    np.testing.assert_allclose(served.backtest.net, walked.backtest.net, rtol=0.0, atol=1e-12)
    assert not np.allclose(served.backtest.net[1:], without.backtest.net[1:])  # the cash counts


def test_a_walk_given_any_run_keyword_uses_only_those_given() -> None:
    """One run never mixes two markets' inputs: given any, the store's are not called."""
    frame = _frame(_random_returns())

    def refuse(name: str, returns: Any) -> dict[str, Any]:
        raise AssertionError("run_inputs was called")

    store = Store([EQUAL_WEIGHT], run_inputs=refuse)
    plain = Store([EQUAL_WEIGHT])

    given = store.walk("equal_weight", frame, cash_return=np.zeros(frame.shape[0]), cost_bps=5.0)
    expected = plain.walk("equal_weight", frame, cash_return=np.zeros(frame.shape[0]), cost_bps=5.0)

    np.testing.assert_allclose(given.backtest.net, expected.backtest.net, rtol=0.0, atol=1e-12)
    with pytest.raises(AssertionError, match="was called"):
        store.walk("equal_weight", frame, cost_bps=5.0)  # cost is not a run input


def test_run_inputs_that_give_another_keyword_are_refused_naming_it() -> None:
    frame = _frame(_random_returns())
    store = Store([EQUAL_WEIGHT], run_inputs=lambda name, returns: {"cost_bps": 0.0})

    with pytest.raises(TypeError, match="run_inputs gave cost_bps"):
        store.run("equal_weight", frame)
    with pytest.raises(TypeError, match="must be a function"):
        Store([EQUAL_WEIGHT], run_inputs={"lag": 1})  # type: ignore[arg-type]


def test_run_inputs_that_refuse_a_strategy_s_returns_refuse_its_run_and_its_target() -> None:
    """BA-147: a strategy given another market's returns is refused, not answered with zeros."""
    frame = _frame(_random_returns())

    def inputs(name: str, returns: Any) -> dict[str, Any]:
        if name == "leader":
            raise ValueError("leader runs on the carried market, not these returns")
        return {}

    store = Store([EQUAL_WEIGHT, LEADER], run_inputs=inputs)

    with pytest.raises(ValueError, match="carried market"):
        store.run("leader", frame)
    with pytest.raises(ValueError, match="carried market"):
        store.weights("leader", frame)
    assert store.weights("equal_weight", frame).weights  # another strategy still answers
