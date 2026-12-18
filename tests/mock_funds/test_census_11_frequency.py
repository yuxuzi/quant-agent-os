import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402
from census_study import StudyBench  # type: ignore[import-not-found]  # noqa: E402

from quant_agent_os.mcp.adapters import input_schema  # noqa: E402
from quant_agent_os.runs import MemoryRunStore  # noqa: E402
from quant_agent_os.runtime import ToolCallRecord  # noqa: E402
from quant_agent_os.tools.references import with_references  # noqa: E402
from quant_analytics.selection import SelectionReport, candidate_hash  # noqa: E402
from quant_toolbox.performance import minimum_track_record  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}


@pytest.fixture(scope="module")
def funds_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("census_frequency")
    for spec in FUNDS.values():
        census_build.build_fund(spec, root)
    return root


def _bench(root: Path, slug: str, **kwargs: Any) -> StudyBench:
    return StudyBench(FUNDS[slug], root, runs=MemoryRunStore(), **kwargs)


def _run_all(bench: StudyBench, *, leak: bool = True) -> list[ToolCallRecord]:
    signals = [bench.planted, *bench.noise] + ([bench.leak] if leak else [])
    return [bench.backtest(signal) for signal in signals]


def _warnings(record: ToolCallRecord) -> list[str]:
    return list((record.output or {}).get("warnings", []))


def _net_sharpe(record: ToolCallRecord, cost_bps: float, periods: int) -> float:
    assert record.series is not None
    net = np.asarray(record.series.net(cost_bps))
    return float(net.mean() / net.std(ddof=1) * np.sqrt(periods))


# C1: ivelmoor, quarterly, 48 bars, 6 assets.


def test_c1_ivelmoor_default_gate_selects_the_leak_and_warns_of_its_autocorrelation(
    funds_root: Path,
) -> None:
    bench = _bench(funds_root, "ivelmoor")
    bench.register("s1", gate={})  # the default gate: blocks 16
    _run_all(bench)

    report = bench.report()

    # Finding: the look-ahead candidate passes the gate (its lag-1 edge is the smoothing
    # autocorrelation, see C2). C-1, fixed for 1.1 as a warning: the report says so. A Lo-adjusted
    # Sharpe ratio in the gate is the owner's decision (1.1 step 8).
    assert report.gate == "pass" and report.failed_checks == []
    assert report.selected is not None
    chosen = next(item for item in report.candidates if item.candidate == report.selected)
    assert chosen.signal == bench.leak
    assert chosen.confidence == pytest.approx(0.995, abs=0.01)
    assert report.trials.n == 6 and report.trials.raw_calls == 6
    assert any("returns are autocorrelated" in text for text in chosen.warnings)
    assert any("autocorrelated" in text for text in report.statements)


def test_c1_ivelmoor_pbo_at_16_and_8_blocks_on_34_shared_bars_is_silent_today(
    funds_root: Path,
) -> None:
    sixteen = _bench(funds_root, "ivelmoor")
    sixteen.register("s1", gate={})
    _run_all(sixteen)
    eight = _bench(funds_root, "ivelmoor")
    eight.register("s1")  # the bench's blocks=8
    _run_all(eight)

    at_16 = sixteen.report()
    at_8 = eight.report()

    # Both are computed, though 34 shared bars cut into 16 blocks gives 2-bar blocks: no note,
    # no warning, and the value moves with the block count.
    assert at_16.pbo is not None and at_8.pbo is not None
    assert at_16.pbo == pytest.approx(0.000544, abs=1e-5)
    assert at_8.pbo == pytest.approx(0.0, abs=1e-9)
    assert "12870 splits of 16 blocks" in at_16.pbo_note
    assert "34 shared bars" in at_16.pbo_note and "34 shared bars" in at_8.pbo_note
    assert all("block" not in w.lower() for w in at_16.statements)


def test_c1_smoke_gate_fails_with_no_failed_checks_but_names_the_check_in_the_statement(
    funds_root: Path,
) -> None:
    bench = _bench(funds_root, "ivelmoor")
    bench.register("s1")
    _run_all(bench, leak=False)  # the smoke run: the look-ahead candidate is absent

    report: SelectionReport = bench.report()

    # Why it failed: the planted candidate's DSR (0.936) is under the 0.95 bar. failed_checks is
    # still empty (study-wide checks only). The statement now names the best candidate's failed
    # check, dsr_at_bar, in the uncommitted selection.py change in this worktree.
    assert report.gate == "fail" and report.selected is None and report.failed_checks == []
    planted = next(item for item in report.candidates if item.signal == bench.planted)
    assert planted.checks["dsr_at_bar"] is False
    assert planted.confidence == pytest.approx(0.9356, abs=1e-3)
    assert any("fails: " in line and "dsr_at_bar" in line for line in report.statements)
    assert any("luck" in line for line in report.statements)


def test_c1_gate_bars_show_the_block_count(funds_root: Path) -> None:
    bench = _bench(funds_root, "ivelmoor")
    bench.register("s1")
    _run_all(bench)

    report = bench.report()

    assert report.gate_bars["blocks"] == 8  # C-4, fixed: the blocks the PBO used are shown
    assert report.gate_bars["max_pbo"] == 0.2


# C2: eskerfield, monthly, appraisal-smoothed.


def test_c2_eskerfield_sharpe_is_annualized_at_12_holds(funds_root: Path) -> None:
    bench = _bench(funds_root, "eskerfield")
    bench.register("s1")
    records = _run_all(bench)
    report = bench.report()

    planted = records[0]
    assert planted.series is not None and planted.series.periods_per_year == 12
    candidate = next(item for item in report.candidates if item.signal == bench.planted)
    recomputed = _net_sharpe(planted, 5.0, 12)
    assert candidate.sharpe_ratio == pytest.approx(recomputed, rel=1e-9)
    assert recomputed == pytest.approx(2.8662, abs=1e-3)


def test_c2_smoothed_returns_autocorrelation_is_named_since_1_0_5(
    funds_root: Path,
) -> None:
    bench = _bench(funds_root, "eskerfield")
    bench.register("s1")
    records = _run_all(bench)
    report = bench.report()

    returns = pd.read_csv(bench.folder / f"{bench.spec.slug}_returns.csv", index_col="date")
    values = returns.to_numpy(dtype=float)
    lag_one = [
        float(np.corrcoef(column[:-1], column[1:])[0, 1])
        for column in values.T
        if not np.isnan(column).any()
    ]
    # The returns are strongly autocorrelated; since 1.0.5 the backtest's warnings say so.
    assert float(np.mean(lag_one)) > 0.5
    text = (
        report.model_dump_json().lower()
        + " ".join(w for r in records for w in _warnings(r)).lower()
    )
    assert "first-order autocorrelation" in text and "understate volatility" in text

    # The look-ahead candidate passes the gate at lag 1; the only warning on it says look-ahead.
    assert report.selected is not None
    leak_record = next(r for r in records if r.arguments["signal"]["dataset"] == bench.leak)
    assert any("look-ahead" in w for w in _warnings(leak_record))
    assert any(item.passed and item.signal == bench.leak for item in report.candidates)

    # Plain momentum on the fund's own smoothed returns, in sample, earns at lag 1 too.
    momentum = bench.backtest(bench.returns, study=None, window=bench.in_sample)
    assert momentum.series is not None
    assert _net_sharpe(momentum, 5.0, 12) > 2.0


# C3: northam, quarterly, last asset's final row blank.


def test_c3_northam_holdout_bars_are_13_of_the_15_window_rows_is_silent_today(
    funds_root: Path,
) -> None:
    bench = _bench(funds_root, "northam")
    bench.register("s1")
    records = _run_all(bench)
    report = bench.report()
    assert report.selected is not None
    chosen = next(record for record in records if candidate_hash(record) == report.selected)

    result = bench.holdout(chosen)

    window_rows = sum(
        1 for day in bench.dates if bench.holdout_window.start <= day <= bench.holdout_window.end
    )
    assert window_rows == 15
    assert result.status == "ok" and result.bars == 13
    assert result.statement.count("13 bars") == 1 and "15" not in result.statement


def test_c3_northam_holdout_reads_the_blank_final_row_as_a_late_report(
    funds_root: Path,
) -> None:
    bench = _bench(funds_root, "northam")
    bench.register("s1")
    records = _run_all(bench)
    report = bench.report()
    chosen = next(record for record in records if candidate_hash(record) == report.selected)

    result = bench.holdout(chosen)

    calls = bench.runs.list_calls(
        datetime.min.replace(tzinfo=UTC), datetime.max.replace(tzinfo=UTC)
    )
    holdout_call = next(call for call in calls if call.call_id == result.call_id)
    # C-8, fixed for 1.1: the blank final row of NOR007 is a late report, held flat on
    # 2026-09-30, not a -30% delisting charged in the holdout run.
    warnings = _warnings(holdout_call)
    assert any("NOR007" in w and "a late report" in w for w in warnings)
    assert not any("NOR007" in w and "-30% once" in w for w in warnings)
    assert holdout_call.series is not None
    assert holdout_call.series.gross[-1] > -0.05
    reread = bench.report()
    assert reread.holdout.spent is True


# C4: saltash, weekly.


def test_c4_saltash_sharpe_is_annualized_at_52_holds(funds_root: Path) -> None:
    bench = _bench(funds_root, "saltash")
    bench.register("s1")
    records = _run_all(bench)
    report = bench.report()

    planted = records[0]
    assert planted.series is not None and planted.series.periods_per_year == 52
    candidate = next(item for item in report.candidates if item.signal == bench.planted)
    recomputed = _net_sharpe(planted, 5.0, 52)
    assert candidate.sharpe_ratio == pytest.approx(recomputed, rel=1e-9)
    assert recomputed == pytest.approx(6.2534, abs=1e-3)


def test_c4_saltash_years_needed_is_in_years_holds(funds_root: Path) -> None:
    bench = _bench(funds_root, "saltash")
    bench.register("s1", gate={"blocks": 8})
    records = _run_all(bench, leak=False)
    report = bench.report()
    best = records[0]
    assert best.series is not None

    bars_needed = minimum_track_record(best.series.net(5.0), 52, 0.0, 0.95)
    assert report.years_needed is not None
    assert report.years_needed == pytest.approx(bars_needed / 52, rel=1e-9)
    assert report.years_needed * 52 < len(best.series.dates)  # in years, not bars


# C5: lowther, daily, 400 assets.


def test_c5_lowther_sizes_and_speed_hold(funds_root: Path) -> None:
    bench = _bench(funds_root, "lowther")
    bench.register("s1")
    timings: list[float] = []
    records: list[ToolCallRecord] = []
    for signal in [bench.planted, *bench.noise, bench.leak]:
        started = datetime.now(UTC)
        records.append(bench.backtest(signal))
        timings.append((datetime.now(UTC) - started).total_seconds())
    report = bench.report()

    assert all(record.status == "ok" for record in records)
    assert report.gate in ("pass", "fail")
    report_bytes = len(report.model_dump_json().encode())
    output_bytes = len(str(records[0].output).encode())
    assert 4_000 < report_bytes < 10_000  # measured 6438 bytes for 6 candidates
    assert 3_000 < output_bytes < 9_000  # measured 5464 bytes for one record's output
    assert max(timings) < 6.0  # measured about 0.22 s each; loose, as CI machines are often loaded
    assert report.holdout.records_checked == 6  # six backtests in this run store


def test_c5_lowther_schema_lists_datasets_and_not_columns_holds(funds_root: Path) -> None:
    bench = _bench(funds_root, "lowther")
    spec = next(s for s in bench.executor.registry.specs() if s.name == "run_backtest")

    schema = input_schema(spec)

    text = str(schema)
    assert "enum" in text
    ids: list[str] = sorted(bench.datasets.ids())
    assert len(ids) == 10
    dataset_enums = [
        node["enum"] for node in _walk(schema) if node.get("title") == "Dataset" and "enum" in node
    ]
    assert dataset_enums and sorted(dataset_enums[0]) == ids
    column_nodes = [node for node in _walk(schema) if node.get("title") == "Column"]
    assert column_nodes and all("enum" not in node for node in column_nodes)


def test_c5_many_datasets_drop_the_column_enum_even_under_300_columns_is_silent_today() -> None:
    schema = {
        "type": "object",
        "properties": {
            "dataset": {"type": "string"},
            "column": {"type": "string"},
        },
    }
    served = {f"ds{i:03d}": ["a", "b"] for i in range(101)}  # 101 datasets, 2 columns

    listed = with_references(schema, served)

    # The docstring says the enum is left out above 100 datasets or 300 columns; this drops the
    # column enum too, though there are 2 columns.
    assert "enum" not in listed["properties"]["dataset"]
    assert "enum" not in listed["properties"]["column"]


def _walk(node: object) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(node, dict):
        found.append(node)
        for value in node.values():
            found.extend(_walk(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(_walk(value))
    return found
