"""Valid data references by construction (1.1 plan, C10): schemas list the caller's datasets."""

from pathlib import Path
from typing import Any

import pytest

from quant_agent_os.data import DirectoryDatasetStore, GuardedDatasetStore
from quant_agent_os.mcp import tool_definitions
from quant_agent_os.runtime import ToolExecutor
from quant_agent_os.tools import Caller, PermissionPolicy
from quant_agent_os.tools.access import acting_as
from quant_agent_os.tools.references import MAX_COLUMNS, MAX_DATASETS, with_references
from quant_analytics.tools import analytics_tools

ROWS = "month,fund,bench\n" + "".join(f"2024-{m:02d},0.01,0.02\n" for m in range(1, 13))


class ByPrefix:
    """Alice reads the growth datasets, Bob the value ones; every tool is served."""

    def allows(self, caller: Caller, action: str, resource: str) -> bool:
        if action == "tool.call":
            return True
        prefix = {"alice": "growth", "bob": "value"}.get(caller.principal or "")
        return prefix is not None and resource.startswith(prefix)


@pytest.fixture
def store(tmp_path: Path) -> DirectoryDatasetStore:
    datasets = DirectoryDatasetStore(tmp_path / "datasets")
    for name in ("growth-fund", "value-fund"):
        source = tmp_path / f"{name}.csv"
        source.write_text(ROWS)
        datasets.put(name, source)
    return datasets


def _schemas(executor: ToolExecutor) -> dict[str, Any]:
    return {item["name"]: item["inputSchema"] for item in tool_definitions(executor)}


def _enums(schema: Any, name: str) -> list[list[str]]:
    """Every enum on a property called ``name``, anywhere in ``schema``."""
    found: list[list[str]] = []
    if isinstance(schema, dict):
        for key, value in schema.get("properties", {}).items():
            if key == name and isinstance(value, dict) and "enum" in value:
                found.append(value["enum"])
        for value in schema.values():
            found += _enums(value, name)
    elif isinstance(schema, list):
        for item in schema:
            found += _enums(item, name)
    return found


def test_every_dataset_reference_lists_the_served_ids_and_columns(
    store: DirectoryDatasetStore,
) -> None:
    executor = ToolExecutor(analytics_tools(store), PermissionPolicy())

    schemas = _schemas(executor)
    performance = schemas["analyze_performance"]

    assert _enums(performance, "dataset")
    assert all(enum == ["growth-fund", "value-fund"] for enum in _enums(performance, "dataset"))
    assert all(enum == ["bench", "fund"] for enum in _enums(performance, "column"))
    assert _enums(schemas["run_backtest"], "dataset")


def test_a_refused_dataset_is_absent_from_every_schema(store: DirectoryDatasetStore) -> None:
    guarded = GuardedDatasetStore(store, ByPrefix())
    executor = ToolExecutor(analytics_tools(guarded), PermissionPolicy(), access=ByPrefix())

    with acting_as(Caller("alice")):
        alice = _schemas(executor)
    with acting_as(Caller("bob")):
        bob = _schemas(executor)

    for schema in alice.values():
        assert "value-fund" not in str(schema)
        assert all(enum == ["growth-fund"] for enum in _enums(schema, "dataset"))
    for schema in bob.values():
        assert "growth-fund" not in str(schema)


def test_without_a_bound_caller_a_guarded_store_lists_nothing(
    store: DirectoryDatasetStore,
) -> None:
    executor = ToolExecutor(
        analytics_tools(GuardedDatasetStore(store, ByPrefix())), PermissionPolicy()
    )

    schemas = _schemas(executor)

    assert "growth-fund" not in str(schemas) and "value-fund" not in str(schemas)
    assert _enums(schemas["analyze_performance"], "dataset") == []  # no empty enum either


def test_a_failing_references_function_lists_nothing(store: DirectoryDatasetStore) -> None:
    class Broken(DirectoryDatasetStore):
        def ids(self) -> list[str]:
            raise ConnectionError("the warehouse is down")

    executor = ToolExecutor(analytics_tools(Broken(store.root)), PermissionPolicy())

    schemas = _schemas(executor)

    assert _enums(schemas["analyze_performance"], "dataset") == []
    assert "warehouse" not in str(schemas)


SCHEMA = {
    "properties": {
        "returns": {"$ref": "#/$defs/ColumnRef"},
        "signal": {"$ref": "#/$defs/FrameRef"},
    },
    "$defs": {
        "ColumnRef": {"properties": {"dataset": {"type": "string"}, "column": {"type": "string"}}},
        "FrameRef": {
            "properties": {
                "dataset": {"type": "string"},
                "columns": {
                    "anyOf": [{"type": "array", "items": {"type": "string"}}, {"type": "null"}]
                },
            }
        },
    },
}


def test_above_the_caps_the_enum_is_left_out_never_truncated() -> None:
    many_ids = {f"d{i:03d}": ["a"] for i in range(MAX_DATASETS + 1)}
    many_columns = {"d": [f"c{i:03d}" for i in range(MAX_COLUMNS + 1)]}

    no_ids = with_references(SCHEMA, many_ids)
    ids_only = with_references(SCHEMA, many_columns)
    both = with_references(SCHEMA, {"d": ["a", "b"]})

    assert _enums(no_ids, "dataset") == [] and _enums(no_ids, "column") == []
    assert _enums(ids_only, "dataset") == [["d"], ["d"]] and _enums(ids_only, "column") == []
    assert _enums(both, "column") == [["a", "b"]]
    items = both["$defs"]["FrameRef"]["properties"]["columns"]["anyOf"][0]["items"]
    assert items["enum"] == ["a", "b"]
