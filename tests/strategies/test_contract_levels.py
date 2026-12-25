"""The contract's three levels (decision 0046): what each checks and what a pass says."""

from __future__ import annotations

import numpy as np
import pytest

from quant_strategies import (
    BuilderInput,
    ContractResult,
    History,
    InputUnavailableError,
    Limits,
    Store,
    Strategy,
)
from quant_strategies.testing import assert_strategy_contract
from quant_toolbox._types import FloatArray


def strategy(rule: object, name: str = "probe", warmup: int = 0, **changes: object) -> Strategy:
    base: dict[str, object] = {
        "name": name,
        "version": "1.0.0",
        "rule": rule,
        "params": {},
        "limits": Limits(long_only=True, gross=1.0),
        "convention": "A probe, for a test.",
        "warmup": warmup,
        "cost_bps": 5.0,
    }
    base.update(changes)
    return Strategy(**base)  # type: ignore[arg-type]


def equal(history: History) -> FloatArray:
    """Equal weight over the assets that are listed at the bar."""
    weights = history.listed[-1].astype(np.float64)
    return weights / max(weights.sum(), 1.0)


def test_a_direct_call_establishes_level_one_only_and_says_so() -> None:
    result = assert_strategy_contract(strategy(equal))
    assert isinstance(result, ContractResult)
    assert result.levels == (1,)
    assert "level 1" in result.message and "level 2" in result.message
    assert "level 3" in result.message and "known-answer" in result.message


def test_the_walk_is_the_warmup_plus_252_rows_so_a_long_warmup_is_checked() -> None:
    seen: list[int] = []

    def rule(history: History) -> FloatArray:
        seen.append(history.returns.shape[0])
        return equal(history)

    assert_strategy_contract(strategy(rule, warmup=1008))
    assert min(seen) == 1009  # the first call has the warmup's worth of bars, plus its own
    assert max(seen) == 1008 + 252 - 1  # warmup + 252 price rows is warmup + 251 bars


def test_a_warmup_that_is_too_short_is_refused_with_the_measured_first_weighted_bar() -> None:
    def rule(history: History) -> FloatArray:
        if history.returns.shape[0] < 11:  # needs 11 bars, so its first weight is at bar 10
            return np.zeros(history.returns.shape[1])
        return equal(history)

    with pytest.raises(
        AssertionError, match=r"level 1 \(mechanics\), warm-up:.*first weighted bar is 10"
    ):
        assert_strategy_contract(strategy(rule, warmup=5))
    assert_strategy_contract(strategy(rule, warmup=10))


def test_a_rule_that_never_weights_passes_with_the_warmup_unchecked_said_so() -> None:
    result = assert_strategy_contract(
        strategy(lambda history: np.zeros(history.returns.shape[1]), name="flat")
    )
    assert "warm-up was not checked" in result.message


def test_a_rule_that_holds_a_delisted_asset_is_refused_by_level_and_property() -> None:
    def rule(history: History) -> FloatArray:
        count = history.returns.shape[1]
        return np.full(count, 1.0 / count)  # ignores history.listed

    with pytest.raises(AssertionError, match=r"level 1 \(mechanics\), the delisting rule:"):
        assert_strategy_contract(strategy(rule))


def test_a_rule_that_reads_listed_passes_the_delisting_rule() -> None:
    def rule(history: History) -> FloatArray:
        weights = history.listed[-1].astype(np.float64)
        return weights / max(weights.sum(), 1.0)

    assert_strategy_contract(strategy(rule))


def test_a_rule_that_exits_on_a_closed_bar_is_refused_and_one_that_holds_through_passes() -> None:
    def exits(history: History) -> FloatArray:
        weights = history.listed[-1].astype(np.float64)
        weights[history.closed[-1]] = 0.0  # a closed market is not a reason to exit
        return weights / max(weights.sum(), 1.0)

    def holds(history: History) -> FloatArray:
        weights = history.listed[-1].astype(np.float64)
        return weights / max(weights.sum(), 1.0)

    with pytest.raises(AssertionError, match=r"level 1 \(mechanics\), closed bar held through:"):
        assert_strategy_contract(strategy(exits))
    assert_strategy_contract(strategy(holds))


def test_a_rule_that_zeroes_a_missing_price_does_not_exit_on_a_closed_bar() -> None:
    """BA-92: a closed bar's price is carried forward, so NaN means not listed only."""

    def rule(history: History) -> FloatArray:
        priced = np.isfinite(history.prices[-1])
        return priced / max(priced.sum(), 1.0)

    assert_strategy_contract(strategy(rule))


def test_a_look_ahead_names_its_level_and_property() -> None:
    def rule(history: History) -> FloatArray:
        # Reads the last return, which is known; but its weight depends on a leak through extra.
        return history.extra["lead"][-1]

    def leaky(prices: FloatArray) -> dict[str, FloatArray]:
        lead = np.full((prices.shape[0] - 1, prices.shape[1]), 0.0)
        lead[:-1] = (prices[2:] > prices[1:-1]) / prices.shape[1]
        return {"lead": lead}

    with pytest.raises(AssertionError, match=r"^level 1 \(mechanics\), look-ahead:"):
        assert_strategy_contract(strategy(rule), extra=leaky)


def test_a_rule_that_reads_a_series_is_checked_on_resampled_series_by_the_edge_check() -> None:
    seen: list[float] = []

    def builder(data: BuilderInput) -> dict[str, FloatArray]:
        seen.append(float(data.series["rate"].sum()))
        panel = np.zeros((data.prices.shape[0] - 1, data.prices.shape[1]))
        panel[:] = data.series["rate"][1:]
        return {"rate": panel}

    def rule(history: History) -> FloatArray:
        return equal(history)

    rate = np.random.default_rng(3).normal(0.0, 1.0, (300, 12))
    result = assert_strategy_contract(strategy(rule), extra=builder, series={"rate": rate})
    assert result.levels == (1,)
    assert len(set(seen)) > 40  # the edge check drew its own resample for each random walk


def _series_store(builder_series: object) -> Store:
    def builder(data: BuilderInput) -> dict[str, FloatArray]:
        panel = np.zeros((data.prices.shape[0] - 1, data.prices.shape[1]))
        panel[:] = data.series["rate"][1:, :1]
        return {"rate": panel}

    def rule(history: History) -> FloatArray:
        return equal(history) * (1.0 if history.extra["rate"][-1, 0] > -9 else 0.0)

    held = strategy(rule, name="carry", limits=Limits(long_only=True, gross=1.0))
    return Store((held,), builders={"carry": builder}, series={"rate": builder_series})


def test_store_contract_runs_level_two_on_the_declared_series_exactly() -> None:
    rate = np.random.default_rng(4).normal(0.0, 0.01, (400, 12))
    result = _series_store(rate).contract("carry")
    assert result.levels == (1, 2)
    assert "level 2" in result.message and "rate" in result.message
    assert "Level 3" in result.message


def test_a_store_strategy_with_no_series_says_level_two_had_no_inputs() -> None:
    store = Store((strategy(equal),))
    result = store.contract("probe")
    assert result.levels == (1,)
    assert "no inputs" in result.message


def test_level_two_catches_a_look_ahead_through_a_declared_series() -> None:
    def builder(data: BuilderInput) -> dict[str, FloatArray]:
        panel = np.zeros((data.prices.shape[0] - 1, data.prices.shape[1]))
        panel[:-1] = data.series["rate"][2:, :1]  # reads one price row ahead
        return {"rate": panel}

    def rule(history: History) -> FloatArray:
        return np.full(history.returns.shape[1], 0.05) * (history.extra["rate"][-1, 0] > 0)

    leaky = strategy(rule, name="leaky")
    # Level 1 resamples the series too, so the leak shows at level 1 already; the failure names
    # the level at which it was found.
    store = Store(
        (leaky,),
        builders={"leaky": builder},
        series={"rate": np.random.default_rng(1).normal(0, 1, (400, 1))},
    )
    with pytest.raises(AssertionError, match=r"level [12] \(.*\), look-ahead:"):
        store.contract("leaky")


def test_an_input_that_cannot_be_built_is_level_two_not_run_never_a_pass() -> None:
    def warehouse() -> FloatArray:
        raise ConnectionError("the warehouse does not answer")

    store = _series_store(warehouse)
    with pytest.raises(
        InputUnavailableError, match=r"level 2 not run: input 'rate' unavailable"
    ) as raised:
        store.contract("carry")
    assert raised.value.input == "rate"
    assert "warehouse does not answer" in str(raised.value)


def test_level_two_warmup_is_checked_on_the_declared_series_length() -> None:
    short = np.random.default_rng(4).normal(0.0, 0.01, (30, 12))
    held = strategy(equal, name="carry", warmup=60)

    def builder(data: BuilderInput) -> dict[str, FloatArray]:
        return {}

    store = Store((held,), builders={"carry": builder}, series={"rate": short})
    with pytest.raises(AssertionError, match=r"level 2 \(declared inputs\), warm-up:"):
        store.contract("carry")


def test_a_rule_one_bar_late_in_seeing_a_delisting_still_passes_ba121() -> None:
    """BA-121: a rule with a one-bar signal lag reads returns[-2], so at the first bar whose return
    is NaN it still holds the asset. The contract before 1.3.0 first checked the next bar; that
    grace is kept, and the rule that ignores delistings is still refused (test above)."""

    def late(history: History) -> FloatArray:
        weights = np.isfinite(history.returns[-2]).astype(np.float64)
        return weights / max(weights.sum(), 1.0)

    assert_strategy_contract(strategy(late, warmup=1))


def _peek_builder(prices: FloatArray) -> dict[str, FloatArray]:
    """A planted edge, for this test only: row b holds the sign of the return of bar b + 2, the
    bar a decision at b earns after the lag of one."""
    returns = prices[1:] / prices[:-1] - 1.0
    ahead = np.vstack([np.sign(returns[2:]), np.zeros((2, returns.shape[1]))])
    return {"peek": ahead}


def test_the_edge_check_refuses_a_rule_with_a_planted_edge_and_passes_a_persistent_trend() -> None:
    """BA-122: a rule that peeks ahead is refused by the edge check; a persistent trend
    book on the same walks (no edge by construction) is not."""
    from quant_strategies.testing import _assert_no_edge, _Run  # type: ignore[attr-defined]

    def peek(history: History) -> FloatArray:
        row = history.extra["peek"][-1]
        return np.asarray(row, dtype=np.float64) / row.shape[0]

    def trend(history: History) -> FloatArray:
        mean = np.nan_to_num(history.returns[-63:]).mean(axis=0)
        return np.sign(mean) / mean.shape[0]

    with pytest.raises(AssertionError, match="edge on noise"):
        _assert_no_edge(
            strategy(peek, warmup=0, limits=Limits(long_only=False, gross=1.0)),
            _Run(_peek_builder, None, None, level=1),
            8,
        )
    _assert_no_edge(
        strategy(trend, warmup=63, limits=Limits(long_only=False, gross=1.0)),
        _Run(None, None, None, level=1),
        8,
    )
