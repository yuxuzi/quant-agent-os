"""A one-row table is a dataset (Ostley's collateral); a tool that needs a series refuses it."""

import pytest

from quant_agent_os.data import MemoryDatasetStore
from quant_agent_os.runtime import ToolCall, ToolExecutor
from quant_agent_os.tools import PermissionPolicy, ToolRegistry
from quant_platform import compose

pandas = pytest.importorskip("pandas")


@pytest.fixture
def executor() -> ToolExecutor:
    store = MemoryDatasetStore(units="decimal")
    frame = pandas.DataFrame({"A": [0.01], "B": [-0.02]}, index=pandas.to_datetime(["2024-01-02"]))
    store.put("one", frame)
    catalog = compose(policy=PermissionPolicy(), datasets=store)
    return ToolExecutor(ToolRegistry(catalog.tools), PermissionPolicy())


def test_a_one_row_table_is_listed(executor: ToolExecutor) -> None:
    record = executor.execute(ToolCall(tool="list_datasets", arguments={}))

    assert record.status == "ok", record.error
    assert "one" in str(record.output)


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("analyze_performance", {"returns": {"dataset": "one", "column": "A"}}),
        (
            "analyze_risk",
            {
                "portfolio_id": "p",
                "weights": {"A": 0.5, "B": 0.5},
                "asset_returns": {"dataset": "one"},
            },
        ),
    ],
)
def test_a_series_tool_refuses_one_row_and_says_why(
    executor: ToolExecutor, tool: str, arguments: dict[str, object]
) -> None:
    record = executor.execute(ToolCall(tool=tool, arguments=arguments))

    assert record.status == "error"
    assert "Fewer than 2 rows" in (record.error or "")
