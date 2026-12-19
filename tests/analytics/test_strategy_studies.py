"""Strategies in studies (1.1 plan, step 5c; decision 0043): one candidate identity, and a firm's
strategy counted in a study beside the served backtest."""

from typing import Any

import numpy as np

from quant_agent_os.runs import spec_hash
from quant_agent_os.runtime import CallSeries, ToolCallRecord
from quant_analytics.selection import candidate_hash
from quant_analytics.selection import spec_hash as backtest_spec_hash
from quant_toolbox.strategies import Limits, Strategy


def _rule(history: Any, *, tilt: float) -> np.ndarray:
    weights = np.full(len(history.assets), 1.0 / len(history.assets))
    weights[0] += tilt
    return weights / weights.sum()


def _strategy(version: str = "1.0.0", tilt: float = 0.0) -> Strategy:
    return Strategy(
        name="tilted",
        version=version,
        rule=_rule,
        params={"tilt": tilt},
        limits=Limits(),
        convention="equal weight, tilted to the first asset",
    )


def _record(tool: str, version: str, arguments: dict[str, Any], **series: Any) -> ToolCallRecord:
    noted = (
        CallSeries(dates=[], gross=[], turnover=[], cost_bps=0.0, periods_per_year=252, **series)
        if series
        else None
    )
    return ToolCallRecord.model_validate(
        {
            "tool": tool,
            "tool_version": version,
            "status": "ok",
            "arguments": arguments,
            "series": noted,
        }
    )


def test_the_core_hash_is_the_bytes_a_strategy_hashes() -> None:
    strategy = _strategy(tilt=0.25)

    assert spec_hash("tilted", "1.0.0", {"tilt": 0.25}) == strategy.spec_hash


def test_a_new_version_of_a_strategy_is_a_new_candidate() -> None:
    assert _strategy("1.0.0").spec_hash != _strategy("1.1.0").spec_hash


def test_a_served_backtest_is_named_by_its_tool_and_major_version() -> None:
    arguments = {"signal": {"dataset": "s"}, "quantiles": 5, "start": "2020-01-01", "cost_bps": 9}
    one = _record("run_backtest", "1.0.9", arguments)

    # The window and the costs are not the candidate; the params are.
    assert candidate_hash(one) == spec_hash(
        "run_backtest", "1", {"signal": {"dataset": "s"}, "quantiles": 5}
    )
    assert candidate_hash(one) == candidate_hash(_record("run_backtest", "1.1.0", arguments))
    assert candidate_hash(one) != candidate_hash(_record("run_backtest", "2.0.0", arguments))
    assert backtest_spec_hash("run_backtest", "1.0.9", arguments) == candidate_hash(one)


def test_a_firm_strategy_is_its_own_spec_hash_whatever_its_tool() -> None:
    strategy = _strategy()
    record = _record(
        "strategy_backtest", "1.0.0", {"strategy": "tilted"}, candidate=strategy.spec_hash
    )

    assert candidate_hash(record) == strategy.spec_hash
