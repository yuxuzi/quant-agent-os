"""The ledger (decision 0041, H1): a call's study, the client's trace id, and the data it read."""

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from quant_agent_os.api import KeyRing, add_key, build_app, load_keys
from quant_agent_os.data import Dataset, parse_dataset
from quant_agent_os.mcp import call_tool
from quant_agent_os.mcp.adapters import trace_of
from quant_agent_os.runs import MemoryRunStore, RunRecorder, RunStore, SqliteRunStore, audit_lines
from quant_agent_os.runtime import DataRead, ToolCall, ToolCallRecord, ToolExecutor, note_read
from quant_agent_os.tools import PermissionPolicy, ToolRegistry, tool
from quant_analytics.tools import analytics_tools

SOON = timedelta(seconds=5)


class Tagged(BaseModel):
    study: str | None = None


class Done(BaseModel):
    done: bool = True


@tool(name="tagged", description="Note one read, as a study's backtest does.")
def tagged(params: Tagged) -> Done:
    note_read("prices", "sha:1", [date(2020, 1, 31), date(2020, 3, 31)], 3)
    note_read("prices", "sha:1", [date(2020, 1, 31), date(2020, 3, 31)], 3)  # noted once
    return Done()


EXECUTOR = ToolExecutor(ToolRegistry([tagged]), PermissionPolicy())
READ = DataRead(
    dataset="prices", fingerprint="sha:1", rows=3, first=date(2020, 1, 31), last=date(2020, 3, 31)
)


def test_a_record_keeps_the_study_the_trace_and_each_read_once() -> None:
    record = EXECUTOR.execute(
        ToolCall(tool="tagged", arguments={"study": "mom-12-1"}, trace_id="task-7:run.2")
    )

    assert record.status == "ok"
    assert (record.study, record.trace_id) == ("mom-12-1", "task-7:run.2")
    assert record.reads == [READ]


def test_an_untagged_call_has_no_study_and_a_failed_call_keeps_its_trace() -> None:
    untagged = EXECUTOR.execute(ToolCall(tool="tagged"))
    invalid = EXECUTOR.execute(ToolCall(tool="tagged", arguments={"study": 3}, trace_id="t1"))

    assert untagged.study is None and untagged.trace_id is None
    assert invalid.status == "invalid_input" and invalid.trace_id == "t1"
    assert invalid.study is None and invalid.reads == []


@pytest.mark.parametrize("trace_id", ["", "a b", "x" * 129, "naïve", "a\nb"])
def test_an_invalid_trace_id_is_refused_and_never_stored(trace_id: str) -> None:
    record = EXECUTOR.execute(ToolCall(tool="tagged", trace_id=trace_id))

    assert record.status == "invalid_input"
    assert "trace id" in (record.error or "")
    assert record.trace_id is None and record.reads == []


def test_mcp_takes_the_trace_from_the_request_meta() -> None:
    store = MemoryRunStore()
    recorder = RunRecorder(store, actor="mcp")

    result = call_tool(
        EXECUTOR, "tagged", {}, recorder=recorder, trace_id=trace_of({"qaos/trace": "t-mcp"})
    )
    (run,) = store.list_runs()
    stored = store.get_run(run.run_id)

    assert result["isError"] is False
    assert stored is not None and stored.calls[0].trace_id == "t-mcp"
    assert trace_of(None) is None and trace_of({"progressToken": 1}) is None
    assert trace_of({"qaos/trace": 7}) == ""  # not text: refused by the executor


def test_rest_takes_the_trace_from_the_body(tmp_path: Path) -> None:
    keys = tmp_path / "keys.toml"
    issued = add_key(keys, "alice", ["tools:call"])
    store = MemoryRunStore()
    client = TestClient(build_app(ToolRegistry([tagged]), KeyRing(load_keys(keys)), store))

    response = client.post(
        "/v1/tools/tagged/call",
        headers={"Authorization": f"Bearer {issued}"},
        json={"arguments": {}, "trace_id": "t-rest"},
    )

    assert response.status_code == 200
    (run,) = store.list_runs()
    stored = store.get_run(run.run_id)
    assert stored is not None and stored.calls[0].trace_id == "t-rest"


@pytest.fixture(params=["memory", "sqlite"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[RunStore]:
    run_store = MemoryRunStore() if request.param == "memory" else SqliteRunStore(tmp_path / "r.db")
    yield run_store
    run_store.close()


def test_the_store_and_the_export_keep_the_ledger_fields(store: RunStore) -> None:
    now = datetime.now(UTC)
    recorder = RunRecorder(store, actor="sdk")
    record = recorder.call(
        EXECUTOR, ToolCall(tool="tagged", arguments={"study": "s1"}, trace_id="t1")
    )
    assert record.run_id is not None
    stored = store.get_run(record.run_id)

    (line,) = [
        line for line in audit_lines(store, now - SOON, now + SOON) if line["type"] == "call"
    ]

    assert stored is not None and stored.calls[0].reads == [READ]
    assert (line["study"], line["trace_id"]) == ("s1", "t1")
    assert line["reads"] == [json.loads(READ.model_dump_json())]


def test_a_record_written_before_the_ledger_reads_back_with_it_empty() -> None:
    old = {
        "tool": "lookup",
        "tool_version": "1.0.0",
        "arguments": {},
        "status": "ok",
        "call_id": "c1",
        "started_at": "2026-11-01T00:00:00Z",
        "data_versions": {"dataset:prices": "sha:1"},
        "refused": [],
    }

    record = ToolCallRecord.model_validate_json(json.dumps(old))

    assert (record.study, record.trace_id, record.reads) == (None, None, [])


class _Store:
    def __init__(self, *datasets: Dataset) -> None:
        self.datasets = {dataset.id: dataset for dataset in datasets}

    def get(self, dataset_id: str) -> Dataset:
        return self.datasets[dataset_id]

    def ids(self) -> list[str]:
        return sorted(self.datasets)

    def check(self) -> None:
        return None


def _frame(dataset_id: str, rows: list[tuple[str, float, float]]) -> Dataset:
    text = "date,a,b\n" + "".join(f"{day},{a},{b}\n" for day, a, b in rows)
    return parse_dataset(dataset_id, text.encode(), index_column="date", units="decimal")


def test_a_backtest_records_each_dataset_it_read_with_its_dates() -> None:
    days = [f"2020-{month:02d}-28" for month in range(1, 13)]
    signal = _frame("signal", [(day, i % 3, -(i % 2)) for i, day in enumerate(days)])
    returns = _frame("returns", [(day, 0.01 * (i % 4), -0.005) for i, day in enumerate(days)])
    executor = ToolExecutor(analytics_tools(_Store(signal, returns)), PermissionPolicy())

    record = executor.execute(
        ToolCall(
            tool="run_backtest",
            arguments={
                "signal": {"dataset": "signal"},
                "returns": {"dataset": "returns"},
                "cost_bps": 5,
                "weighting": "long_only",
                "quantiles": 2,
            },
        )
    )

    assert record.status == "ok", record.error
    assert {read.dataset: (read.rows, read.first, read.last) for read in record.reads} == {
        "signal": (12, date(2020, 1, 28), date(2020, 12, 28)),
        "returns": (12, date(2020, 1, 28), date(2020, 12, 28)),
    }
    assert {f"dataset:{read.dataset}": read.fingerprint for read in record.reads} == (
        record.data_versions
    )
