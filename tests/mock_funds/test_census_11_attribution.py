import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402
from census_study import StudyBench  # type: ignore[import-not-found]  # noqa: E402
from typer.testing import CliRunner  # noqa: E402

from quant_agent_os.runs import AuditEvent, MemoryRunStore, SqliteRunStore  # noqa: E402
from quant_agent_os.runtime import ToolCall, ToolExecutor  # noqa: E402
from quant_agent_os.tools import PermissionPolicy  # noqa: E402
from quant_analytics.tools import analytics_tools  # noqa: E402
from quant_platform.cli import app  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}
RUNNER = CliRunner()


@pytest.fixture(scope="module")
def census(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The five census funds built once, with ulverston's returns copied in percent units."""
    root = tmp_path_factory.mktemp("census_11_attribution")
    for slug in ("whitlock", "varley", "zennor", "rosscarbery", "ulverston"):
        census_build.build_fund(FUNDS[slug], root)
    returns = pd.read_csv(root / "ulverston" / "ulverston_returns.csv", index_col="date")
    (returns * 100).to_csv(root / "ulverston" / "ulverston_returns_pct.csv")
    varley = pd.read_csv(root / "varley" / "varley_returns.csv", index_col="date")
    (varley * 100).to_csv(root / "varley" / "varley_returns_pct.csv")
    return root


# D1 whitlock: trace ids, and the export of the ledger fields.


def test_whitlock_trace_id_study_and_reads_are_kept_on_the_record(census: Path) -> None:
    bench = StudyBench(FUNDS["whitlock"], census, runs=MemoryRunStore())
    bench.register()

    record = bench.backtest(bench.planted, trace_id="task-42")

    assert record.status == "ok", record.error
    assert (record.study, record.trace_id) == ("s1", "task-42")
    reads = {read.dataset: read for read in record.reads}
    in_sample_rows = sum(day <= bench.in_sample.end for day in bench.dates)
    assert set(reads) == {bench.planted, bench.returns}
    for read in reads.values():
        assert len(read.fingerprint) == 64
        assert read.rows == in_sample_rows
        assert str(read.first) == str(bench.dates[0])
        assert str(read.last) == str(bench.in_sample.end)


def test_whitlock_invalid_trace_id_is_refused_as_invalid_input(census: Path) -> None:
    bench = StudyBench(FUNDS["whitlock"], census, runs=MemoryRunStore())
    bench.register()

    record = bench.backtest(bench.planted, trace_id="bad id with spaces")

    assert record.status == "invalid_input"
    assert "trace id" in (record.error or "")
    assert record.trace_id is None and record.reads == []


def test_whitlock_export_carries_study_trace_id_and_reads(census: Path, tmp_path: Path) -> None:
    path = tmp_path / "runs.db"
    bench = StudyBench(FUNDS["whitlock"], census, runs=SqliteRunStore(path))
    bench.register()
    bench.backtest(bench.planted, trace_id="task-42")
    bench.runs.close()

    done = RUNNER.invoke(app, ["runs", "export", "--runs", str(path)])

    assert done.exit_code == 0, done.output
    calls = [line for line in done.stdout.splitlines() if '"type": "call"' in line]
    tagged = [line for line in calls if '"trace_id": "task-42"' in line]
    assert len(tagged) == 1
    assert '"study": "s1"' in tagged[0] and '"reads": [{' in tagged[0]
    assert bench.returns in tagged[0] and bench.planted in tagged[0]


# D2 varley: a team server, alice's principal and tenant acme.


def test_varley_team_server_counts_alices_untagged_calls_and_bobs_tagged_call(
    census: Path,
) -> None:
    bench = StudyBench(FUNDS["varley"], census, runs=MemoryRunStore())
    bench.register("s1", principal="alice", tenant="acme")
    window = bench.in_sample

    bench.backtest(bench.planted, principal="alice", tenant="acme")
    bench.backtest(bench.noise[0], study=None, window=window, principal="alice", tenant="acme")
    bench.backtest(bench.noise[1], study=None, window=window, principal="bob", tenant="acme")
    bench.backtest(bench.noise[2], principal="bob", tenant="acme")
    report = bench.report(tenant="acme")

    assert report.trials.n == 3 and report.trials.tagged_calls == 2
    assert report.trials.raw_calls == 3 and report.trials.lower_bound is False


def test_varley_a_tagged_call_from_another_tenant_is_refused(census: Path) -> None:
    bench = StudyBench(FUNDS["varley"], census, runs=MemoryRunStore())
    bench.register("s1", principal="alice", tenant="acme")
    assert bench.backtest(bench.planted, principal="alice", tenant="acme").status == "ok"

    other = bench.backtest(bench.noise[3], principal="alice", tenant="other")

    assert other.status == "error"
    assert "No study 's1' is registered" in (other.error or "")
    acme = bench.report(tenant="acme")
    assert acme.trials.n == 1 and acme.trials.raw_calls == 1


# D3 zennor: stdio, no principal, 80 assets, a text column.


def test_zennor_stdio_counts_signal_studies_in_n_and_tagged_calls_in_both(census: Path) -> None:
    bench = StudyBench(FUNDS["zennor"], census, runs=MemoryRunStore())
    bench.register()
    bench.backtest(bench.planted)
    bench.backtest(bench.noise[0], study=None, window=bench.in_sample)
    bench.backtest(bench.noise[1], study=None, window=bench.in_sample)
    bench.signal(bench.noise[2])
    bench.signal(bench.noise[3])

    report = bench.report()

    assert report.trials.with_series == 3 and report.trials.signal_studies == 2
    assert report.trials.n == 5 == report.trials.with_series + report.trials.signal_studies
    assert report.trials.raw_calls == 5 and report.trials.tagged_calls == 3
    assert report.trials.lower_bound is False and report.gate == "pass"


def test_zennor_a_call_on_candidate_scores_as_returns_is_refused_and_not_counted(
    census: Path,
) -> None:
    bench = StudyBench(FUNDS["zennor"], census, runs=MemoryRunStore())
    bench.register()
    bench.backtest(bench.planted)

    other = bench.backtest(
        bench.noise[0],
        study=None,
        window=bench.in_sample,
        returns={"dataset": "zennor_cand_noise0"},
    )

    assert other.status == "error"
    assert "must be above -1" in (other.error or "")
    assert bench.report().trials.raw_calls == 1


# D4 rosscarbery: monthly, early end, gaps. A lower bound and unattributed calls.


def test_rosscarbery_a_prune_after_registration_is_a_lower_bound_that_fails_the_gate(
    census: Path,
) -> None:
    bench = StudyBench(FUNDS["rosscarbery"], census, runs=MemoryRunStore())
    bench.register()
    assert bench.backtest(bench.planted).status == "ok"
    pruned_before = datetime(2026, 6, 1, tzinfo=UTC).isoformat()
    bench.runs.append_event(
        AuditEvent(run_id="", actor="cli", event="runs.pruned", subject=pruned_before)
    )

    report = bench.report()

    assert report.trials.lower_bound is True and report.gate == "fail"
    assert report.failed_checks == ["all_calls_attributed"]
    assert report.trials.reasons == [
        "Runs were pruned from this store after the study was registered "
        f"(before {pruned_before}), so calls may be missing and the trial count is a lower bound."
    ]


def test_rosscarbery_a_call_stripped_of_its_reads_is_unattributed(census: Path) -> None:
    bench = StudyBench(FUNDS["rosscarbery"], census, runs=MemoryRunStore())
    bench.register()
    record = bench.backtest(bench.planted)
    stripped = record.model_copy(update={"reads": [], "call_id": "c-old", "run_id": None})
    bench.runs.add_call(stripped)

    report = bench.report()

    assert report.trials.unattributed == ["c-old"] and report.trials.lower_bound is True
    assert report.gate == "fail" and "all_calls_attributed" in report.failed_checks


# D5 ulverston: returns filed in percent, copied x100 next to the fund.


def test_ulverston_percent_returns_are_refused_by_the_backtest_with_no_percent_warning(
    census: Path,
) -> None:
    bench = StudyBench(FUNDS["ulverston"], census, runs=MemoryRunStore())
    bench.register("s1", returns="ulverston_returns_pct")

    record = bench.backtest(bench.planted, returns={"dataset": "ulverston_returns_pct"})

    assert record.status == "error" and record.output is None
    assert "must be above -1" in (record.error or "")
    assert "give them as fractions" in (record.error or "")
    report = bench.report()
    assert report.trials.n == 0 and report.gate == "fail"


def test_ulverston_analyze_performance_warns_on_percent_and_sharpe_is_scale_free(
    census: Path,
) -> None:
    executor = ToolExecutor(
        analytics_tools(StudyBench(FUNDS["ulverston"], census).datasets), PermissionPolicy()
    )

    def perf(dataset: str) -> dict[str, Any]:
        record = executor.execute(
            ToolCall(
                tool="analyze_performance",
                arguments={"returns": {"dataset": dataset, "column": "ULV000"}},
            )
        )
        assert record.status == "ok", record.error
        assert record.output is not None
        return record.output

    decimal = perf("ulverston_returns")
    percent = perf("ulverston_returns_pct")

    assert decimal["warnings"] == []
    assert any("look like percentages" in text for text in percent["warnings"])
    assert percent["metrics"]["sharpe_ratio"] == pytest.approx(decimal["metrics"]["sharpe_ratio"])
    assert percent["metrics"]["annualized_volatility"] == pytest.approx(
        100 * decimal["metrics"]["annualized_volatility"]
    )


def test_varley_percent_copy_fails_the_gate_on_the_records_percent_warning(
    census: Path,
) -> None:
    # Varley's daily losses are small, so no value is at or below -1 after x100 and the
    # backtest accepts the series. D-12, fixed for 1.1: the record's percent warning reaches the
    # report, and the candidate fails `returns_are_fractions`.
    bench = StudyBench(FUNDS["varley"], census, runs=MemoryRunStore())
    bench.register("s1", returns="varley_returns_pct")

    record = bench.backtest(bench.planted, returns={"dataset": "varley_returns_pct"})

    assert record.status == "ok", record.error
    warnings = (record.output or {}).get("warnings", [])
    assert any("look like percentages" in text for text in warnings)
    report = bench.report()
    (candidate,) = report.candidates
    assert report.gate == "fail" and report.selected is None
    assert candidate.checks["returns_are_fractions"] is False
    assert any("look like percentages" in text for text in candidate.warnings)
    assert candidate.sharpe_ratio is not None
    assert candidate.sharpe_ratio > 2.9  # decimal returns give about 2.53 here
