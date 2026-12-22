"""The strategy store as a served app: the platform contract, the same tool schemas for any store,
a refusal that names the held strategies, and a backtest noted for the ledger (1.1 step 5c).

The store is a `quant_toolbox.strategies.Store`, and `quant_platform.strategy_store` serves it. Two
different stores must give the same three tools with the same schemas, because a strategy is named
by a string, so qaos can hold the tools to one contract and a skill can name them.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import pandas as pd
import pytest

from quant_agent_os.data import MemoryDatasetStore
from quant_agent_os.runs import MemoryRunStore, RunRecorder, StudyContract, Window
from quant_agent_os.runtime import ToolCall, ToolCallRecord, ToolExecutor
from quant_agent_os.testing import check_app
from quant_agent_os.tools import PermissionPolicy, ToolRegistry
from quant_platform.studies import register_study
from quant_strategies import Store, UnknownStrategyError, strategy_store
from quant_toolbox.strategies import History, Limits, Strategy
from quant_toolbox.strategies.examples import EQUAL_WEIGHT, MOMENTUM

TOOLS = ("list_strategies", "strategy_weights", "strategy_backtest")


def _leader(history: History) -> np.ndarray:
    weights = np.zeros(history.returns.shape[1])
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


def _returns(bars: int = 90) -> pd.DataFrame:
    rng = np.random.default_rng(11)
    index = pd.bdate_range("2021-01-01", periods=bars, name="date")
    return pd.DataFrame(rng.normal(0.0003, 0.01, (bars, 3)), index=index, columns=["A", "B", "C"])


def _datasets() -> MemoryDatasetStore:
    datasets = MemoryDatasetStore()
    datasets.put("returns", _returns())
    return datasets


def _examples(strategy: str) -> dict[str, dict[str, Any]]:
    returns = {"dataset": "returns"}
    return {
        "list_strategies": {},
        "strategy_weights": {"strategy": strategy, "returns": returns},
        "strategy_backtest": {"strategy": strategy, "returns": returns, "rebalance": "D"},
    }


def _executor(store: Store) -> ToolExecutor:
    app = strategy_store(store)
    return ToolExecutor(ToolRegistry(app.tools(_datasets())), PermissionPolicy())


def _call(store: Store, tool: str, arguments: dict[str, Any]) -> ToolCallRecord:
    return RunRecorder(MemoryRunStore()).call(
        _executor(store), ToolCall(tool=tool, arguments=arguments)
    )


def test_the_app_is_a_firm_app_named_strategies_with_the_three_tools() -> None:
    app = strategy_store(Store([EQUAL_WEIGHT, MOMENTUM]))

    assert app.name == "strategies"
    assert app.names == list(TOOLS)
    assert app.instructions is not None and "not orders" in app.instructions


def test_the_name_and_the_instructions_can_be_given() -> None:
    app = strategy_store(Store([EQUAL_WEIGHT]), name="desk", instructions="Desk strategies.")

    assert app.name == "desk"
    assert app.instructions == "Desk strategies."


def test_it_refuses_anything_that_is_not_a_store() -> None:
    with pytest.raises(TypeError, match="serves a quant_toolbox Store"):
        strategy_store([EQUAL_WEIGHT])  # type: ignore[arg-type]


def test_the_app_honours_the_platform_contract() -> None:
    store = Store([EQUAL_WEIGHT, MOMENTUM])
    datasets = _datasets()

    records = check_app(strategy_store(store), _examples("momentum"), datasets=datasets)

    assert {record.tool for record in records} == set(TOOLS)
    assert len(records) == 3


def test_the_three_tools_have_the_same_schemas_for_two_different_stores() -> None:
    first = {
        tool.name: tool
        for tool in strategy_store(Store([EQUAL_WEIGHT, MOMENTUM])).tools(_datasets())
    }
    second = {tool.name: tool for tool in strategy_store(Store([LEADER])).tools(_datasets())}

    assert set(first) == set(second) == set(TOOLS)
    for tool in TOOLS:
        assert first[tool].input_model.model_json_schema() == (
            second[tool].input_model.model_json_schema()
        ), tool
        assert first[tool].output_model.model_json_schema() == (
            second[tool].output_model.model_json_schema()
        ), tool


def test_the_strategy_is_a_string_not_a_list_of_the_stores_names() -> None:
    tool = {spec.name: spec for spec in strategy_store(Store([LEADER])).tools(_datasets())}
    strategy = tool["strategy_weights"].input_model.model_json_schema()["properties"]["strategy"]

    assert strategy.get("type") == "string"
    assert "enum" not in strategy and "const" not in strategy


def test_a_listing_names_each_strategy_with_its_identity() -> None:
    record = _call(Store([EQUAL_WEIGHT, MOMENTUM]), "list_strategies", {})

    assert record.status == "ok", record.error
    listing = (record.output or {})["result"]  # a list is returned under "result"
    assert [entry["name"] for entry in listing] == ["equal_weight", "momentum"]
    assert listing[1]["spec_hash"] == MOMENTUM.spec_hash


def test_an_unknown_strategy_is_refused_naming_the_strategies_the_store_holds() -> None:
    record = _call(
        Store([EQUAL_WEIGHT, LEADER]),
        "strategy_weights",
        {"strategy": "nope", "returns": {"dataset": "returns"}},
    )

    assert record.status != "ok"
    assert "No strategy 'nope' in the store" in (record.error or "")
    assert "It holds: equal_weight, leader." in (record.error or "")


def test_the_store_refuses_an_unknown_name_too() -> None:
    with pytest.raises(UnknownStrategyError, match="It holds: equal_weight"):
        Store([EQUAL_WEIGHT]).find("nope")


def test_a_served_weights_call_returns_the_store_weights() -> None:
    store = Store([EQUAL_WEIGHT])
    record = _call(
        store, "strategy_weights", {"strategy": "equal_weight", "returns": {"dataset": "returns"}}
    )

    assert record.status == "ok", record.error
    weights = (record.output or {})["weights"]
    assert weights == pytest.approx({"A": 1 / 3, "B": 1 / 3, "C": 1 / 3})


def test_a_served_backtest_is_noted_for_the_ledger_as_a_strategy_backtest() -> None:
    """Step 5c: the backtest's series is in the ledger, so a study counts the call."""
    record = _call(
        Store([MOMENTUM]),
        "strategy_backtest",
        {"strategy": "momentum", "returns": {"dataset": "returns"}, "rebalance": "D"},
    )

    assert record.status == "ok", record.error
    output = record.output or {}
    assert output["noted"] is True
    assert output["spec_hash"] == MOMENTUM.spec_hash
    assert output["decisions"] > 0
    assert record.series is not None  # the ledger keeps the per-bar series, not the client


def test_a_served_backtest_with_an_unknown_rebalance_code_is_refused() -> None:
    record = _call(
        Store([EQUAL_WEIGHT]),
        "strategy_backtest",
        {"strategy": "equal_weight", "returns": {"dataset": "returns"}, "rebalance": "X"},
    )

    assert record.status != "ok"
    assert "rebalance must be one of D, W, M, Q" in (record.error or "")


def _study(run_store: MemoryRunStore) -> None:
    """A registered study whose in-sample window is the first two months of the returns."""
    contract = StudyContract(
        study="s1",
        signals=["signal"],
        returns="returns",
        in_sample=Window(start=date(2021, 1, 1), end=date(2021, 3, 31)),
        holdout=Window(start=date(2021, 4, 1), end=date(2021, 4, 30)),
        cost_bps=5.0,
    )
    register_study(run_store, contract)


def _tagged(run_store: MemoryRunStore, start: str, end: str) -> ToolCallRecord:
    # equal_weight has no warmup: momentum's 63 bars would leave no decision in this window.
    arguments = {
        "strategy": "equal_weight",
        "returns": {"dataset": "returns"},
        "rebalance": "D",
        "study": "s1",
        "start": start,
        "end": end,
    }
    return RunRecorder(run_store).call(
        _executor(Store([EQUAL_WEIGHT])), ToolCall(tool="strategy_backtest", arguments=arguments)
    )


def test_a_tagged_served_backtest_counts_in_its_study_inside_the_in_sample_window() -> None:
    run_store = MemoryRunStore()
    _study(run_store)

    record = _tagged(run_store, "2021-01-04", "2021-03-31")

    assert record.status == "ok", record.error
    assert (record.output or {})["study"] == "s1"
    assert (record.output or {})["noted"] is True


def test_a_tagged_served_backtest_outside_the_in_sample_window_is_refused() -> None:
    run_store = MemoryRunStore()
    _study(run_store)

    record = _tagged(run_store, "2021-04-05", "2021-04-20")

    assert record.status != "ok"
    assert "reads only its in-sample window" in (record.error or "")
