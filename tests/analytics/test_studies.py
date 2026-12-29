"""Studies and the selection gate (1.1 plan, H3; decision 0041), on a seeded synthetic market."""

from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from typer.testing import CliRunner

from quant_agent_os.data import Dataset, parse_dataset
from quant_agent_os.runs import (
    AuditEvent,
    MemoryRunStore,
    RunRecorder,
    RunStore,
    SqliteRunStore,
    StudyContract,
    StudyError,
    Window,
)
from quant_agent_os.runtime import ToolCall, ToolCallRecord, ToolExecutor
from quant_agent_os.tools import PermissionPolicy
from quant_analytics.selection import candidate_hash, selection_report
from quant_analytics.tools import analytics_tools
from quant_platform.cli import app
from quant_platform.studies import open_holdout, register_study
from quant_toolbox.performance import (
    deflated_sharpe_ratio,
    probabilistic_sharpe_ratio,
    probability_of_backtest_overfitting,
)

BARS, ASSETS, IN_SAMPLE = 600, 12, 450


def _days() -> list[date]:
    days, day = [], date(2019, 1, 1)
    while len(days) < BARS:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


DAYS = _days()
IN = Window(start=DAYS[0], end=DAYS[IN_SAMPLE - 1])
OUT = Window(start=DAYS[IN_SAMPLE], end=DAYS[-1])


def _frame(dataset_id: str, values: np.ndarray) -> Dataset:
    names = [f"A{i:02d}" for i in range(ASSETS)]
    lines = ["date," + ",".join(names)]
    lines += [
        f"{d}," + ",".join(f"{v:.8f}" for v in row) for d, row in zip(DAYS, values, strict=True)
    ]
    return parse_dataset(
        dataset_id, ("\n".join(lines) + "\n").encode(), index_column="date", units="decimal"
    )


class _Store:
    def __init__(self, *datasets: Dataset) -> None:
        self.datasets = {dataset.id: dataset for dataset in datasets}

    def get(self, dataset_id: str) -> Dataset:
        return self.datasets[dataset_id]

    def ids(self) -> list[str]:
        return sorted(self.datasets)

    def check(self) -> None:
        return None


def _market() -> _Store:
    rng = np.random.default_rng(11)
    returns = 0.0002 + 0.01 * rng.standard_normal((BARS, ASSETS))
    z = (returns - 0.0002) / 0.01
    planted = np.zeros((BARS, ASSETS))
    planted[:-2] = 0.4 * z[2:]  # a signal at t, traded with lag 1, earns the return of t + 2
    planted += rng.standard_normal((BARS, ASSETS))
    noise = [rng.standard_normal((BARS, ASSETS)) for _ in range(4)]
    return _Store(
        _frame("rets", returns),
        _frame("planted", planted),
        *(_frame(f"noise{i}", values) for i, values in enumerate(noise)),
    )


MARKET = _market()
SIGNALS = ["planted", "noise0", "noise1", "noise2", "noise3"]


def _contract(**changes: Any) -> StudyContract:
    fields: dict[str, Any] = {
        "study": "s1",
        "signals": SIGNALS,
        "returns": "rets",
        "in_sample": IN,
        "holdout": OUT,
        "cost_bps": 2.0,
        "gate": {"blocks": 8},
    }
    return StudyContract.model_validate({**fields, **changes})


@pytest.fixture(params=["memory", "sqlite"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[RunStore]:
    run_store = MemoryRunStore() if request.param == "memory" else SqliteRunStore(tmp_path / "r.db")
    yield run_store
    run_store.close()


EXECUTOR = ToolExecutor(analytics_tools(MARKET), PermissionPolicy())


def _backtest(
    recorder: RunRecorder | None, signal: str, study: str | None = "s1", **changes: Any
) -> ToolCallRecord:
    arguments: dict[str, Any] = {
        "signal": {"dataset": signal},
        "returns": {"dataset": "rets"},
        "cost_bps": 2.0,
        "weighting": "long_short",
        "quantiles": 4,
        "lag": 1,
    }
    if study is not None:
        arguments |= {"study": study, "start": str(IN.start), "end": str(IN.end)}
    step = ToolCall(tool="run_backtest", arguments={**arguments, **changes})
    return recorder.call(EXECUTOR, step) if recorder else EXECUTOR.execute(step)


def test_a_contract_is_checked_and_a_changed_one_is_a_new_study(store: RunStore) -> None:
    with pytest.raises(ValueError, match="holdout must start after"):
        _contract(holdout={"start": str(IN.end), "end": str(OUT.end)})
    with pytest.raises(ValueError, match="multiple"):
        _contract(gate={"blocks": 7})
    first = register_study(store, _contract())

    assert register_study(store, _contract()).sha256 == first.sha256  # the same one again
    with pytest.raises(StudyError, match="new study"):
        register_study(store, _contract(cost_bps=5.0))


def test_a_study_call_reads_only_its_window_and_counts(store: RunStore) -> None:
    register_study(store, _contract())
    record = _backtest(RunRecorder(store), "planted")

    assert record.status == "ok", record.error
    assert record.study == "s1"
    assert {read.dataset for read in record.reads} == {"planted", "rets"}
    assert all(read.last is not None and read.last <= IN.end for read in record.reads)
    assert record.series is not None and record.series.dates[-1] <= IN.end


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"lag": 0}, "data not known yet"),
        ({"end": str(OUT.end)}, "outside it"),
        ({"study": "nope"}, "No study 'nope'"),
    ],
)
def test_a_study_call_outside_its_contract_is_refused(
    store: RunStore, changes: dict[str, Any], message: str
) -> None:
    register_study(store, _contract())

    record = _backtest(RunRecorder(store), "planted", **changes)

    assert record.status == "error" and message in (record.error or "")
    assert record.series is None


def test_a_study_call_needs_its_window_and_a_recorded_server(store: RunStore) -> None:
    register_study(store, _contract())
    windowless = EXECUTOR.execute(
        ToolCall(
            tool="run_backtest",
            arguments={
                "signal": {"dataset": "planted"},
                "returns": {"dataset": "rets"},
                "cost_bps": 2.0,
                "study": "s1",
            },
        )
    )

    assert windowless.status == "invalid_input" and "start and end" in (windowless.error or "")
    unrecorded = _backtest(None, "planted")
    assert unrecorded.status == "error" and "not recorded" in (unrecorded.error or "")


def test_one_trial_is_judged_by_its_probabilistic_sharpe_ratio(store: RunStore) -> None:
    register_study(store, _contract())
    record = _backtest(RunRecorder(store), "planted")
    assert record.series is not None

    report = selection_report(store.get_study("s1"), store)  # type: ignore[arg-type]
    (candidate,) = report.candidates
    net = record.series.net(2.0)

    assert report.trials.n == 1 and candidate.statistic == "psr"
    assert candidate.confidence == pytest.approx(probabilistic_sharpe_ratio(net, 252, 0.0))
    assert report.pbo is None and report.gate == "pass"
    assert report.selected == candidate_hash(record)
    assert "not a recommendation to trade" in report.statements[-1]


def test_many_trials_are_deflated_and_checked_for_overfitting(store: RunStore) -> None:
    register_study(store, _contract())
    recorder = RunRecorder(store)
    records = [_backtest(recorder, signal) for signal in SIGNALS]
    records.append(_backtest(recorder, "planted", quantiles=3))  # a sweep point: one more trial
    nets = {candidate_hash(r): np.asarray(r.series.net(2.0)) for r in records if r.series}

    report = selection_report(store.get_study("s1"), store)  # type: ignore[arg-type]
    sharpes = [net.mean() / net.std(ddof=1) * np.sqrt(252) for net in nets.values()]
    variance = float(np.var(sharpes, ddof=1))
    best = report.candidates[0]
    expected_pbo = probability_of_backtest_overfitting(np.column_stack(list(nets.values())), 8).pbo

    assert report.trials.n == 6 and report.trials.raw_calls == 6
    assert report.sharpe_variance == pytest.approx(variance)
    assert best.statistic == "dsr"
    assert best.confidence == pytest.approx(
        deflated_sharpe_ratio(nets[best.candidate], 252, 6, variance)
    )
    assert report.pbo == pytest.approx(expected_pbo)
    assert best.signal == "planted"


def test_the_doubled_cost_check_is_rebuilt_from_the_stored_series(store: RunStore) -> None:
    register_study(store, _contract())
    recorder = RunRecorder(store)
    _backtest(recorder, "planted")
    rerun = _backtest(
        None, "planted", study=None, cost_bps=4.0, start=str(IN.start), end=str(IN.end)
    )
    assert rerun.series is not None

    report = selection_report(store.get_study("s1"), store)  # type: ignore[arg-type]

    # The report rebuilds the doubled cost from the run at the contract's cost: first order, since
    # costs paid from the book move its later trades a little (BA-40; measured 5e-6 relative).
    assert report.candidates[0].mean_net_at_multiple == pytest.approx(
        float(np.mean(rerun.series.gross) - np.mean(rerun.series.turnover) * 4.0 / 10_000),
        rel=1e-4,
    )
    gross = np.asarray(rerun.series.gross)
    turnover = np.asarray(rerun.series.turnover)
    assert np.allclose(gross - turnover * 4.0 / 10_000, rerun.series.net(4.0))


def test_on_stdio_every_matching_call_counts_tagged_or_not(store: RunStore) -> None:
    register_study(store, _contract())
    recorder = RunRecorder(store)
    _backtest(recorder, "planted")
    _backtest(recorder, "noise0", study=None, start=str(IN.start), end=str(IN.end))
    _backtest(recorder, "noise1", study=None, returns={"dataset": "noise2"})  # other returns

    report = selection_report(store.get_study("s1"), store)  # type: ignore[arg-type]

    assert (report.trials.n, report.trials.tagged_calls) == (2, 1)


def test_on_a_team_server_untagged_calls_count_from_the_studys_principal() -> None:
    store = MemoryRunStore()
    register_study(store, _contract(), tenant="acme", principal="alice")
    alice = RunRecorder(store, principal="alice", tenant="acme")
    bob = RunRecorder(store, principal="bob", tenant="acme")
    other = RunRecorder(store, principal="alice", tenant="other")
    window = {"start": str(IN.start), "end": str(IN.end)}
    _backtest(alice, "planted")
    _backtest(alice, "noise0", study=None, **window)
    _backtest(bob, "noise1", study=None, **window)
    _backtest(other, "noise2", study=None, **window)
    tagged_by_bob = _backtest(bob, "noise3")

    report = selection_report(store.get_study("s1", tenant="acme"), store)  # type: ignore[arg-type]

    assert tagged_by_bob.status == "ok"
    assert report.trials.n == 3 and report.trials.tagged_calls == 2
    assert _backtest(other, "planted").status == "error"  # another tenant's study is missing


def test_a_call_whose_window_cannot_be_recovered_makes_the_count_a_lower_bound(
    store: RunStore,
) -> None:
    register_study(store, _contract())
    record = _backtest(RunRecorder(store), "planted")
    stripped = record.model_copy(update={"reads": [], "call_id": "c-old", "run_id": None})
    store.add_call(stripped)

    report = selection_report(store.get_study("s1"), store)  # type: ignore[arg-type]

    assert report.trials.lower_bound and report.trials.unattributed == ["c-old"]
    assert "all_calls_attributed" in report.failed_checks and report.gate == "fail"


def test_a_prune_after_registration_makes_the_count_a_lower_bound(store: RunStore) -> None:
    register_study(store, _contract())
    _backtest(RunRecorder(store), "planted")
    store.append_event(AuditEvent(run_id="", actor="cli", event="runs.pruned", subject="2030"))

    report = selection_report(store.get_study("s1"), store)  # type: ignore[arg-type]

    assert report.trials.lower_bound and report.gate == "fail"


def test_a_planted_look_ahead_cannot_pass_through_a_study() -> None:
    store = MemoryRunStore()
    rng = np.random.default_rng(3)
    returns = 0.01 * rng.standard_normal((BARS, ASSETS))
    leak = np.zeros((BARS, ASSETS))
    leak[:-1] = returns[1:]  # pays only when traded the bar it is known: lag 0
    market = _Store(_frame("rets", returns), _frame("leak", leak))
    executor = ToolExecutor(analytics_tools(market), PermissionPolicy())
    register_study(store, _contract(signals=["leak"]))
    recorder = RunRecorder(store)
    arguments = {
        "signal": {"dataset": "leak"},
        "returns": {"dataset": "rets"},
        "cost_bps": 2.0,
        "study": "s1",
        "start": str(IN.start),
        "end": str(IN.end),
    }

    leaky = recorder.call(
        executor, ToolCall(tool="run_backtest", arguments={**arguments, "lag": 0})
    )
    honest = recorder.call(
        executor, ToolCall(tool="run_backtest", arguments={**arguments, "lag": 1})
    )
    report = selection_report(store.get_study("s1"), store)  # type: ignore[arg-type]

    assert leaky.status == "error" and "lag=0" in (leaky.error or "")
    assert honest.status == "ok" and report.gate == "fail"


def test_a_read_of_the_holdout_window_fails_the_gate_and_is_scoped(store: RunStore) -> None:
    register_study(store, _contract())
    recorder = RunRecorder(store)
    _backtest(recorder, "planted")
    peek = _backtest(recorder, "noise0", study=None, start=str(OUT.start), end=str(OUT.end))

    report = selection_report(store.get_study("s1"), store)  # type: ignore[arg-type]

    assert report.holdout.reads_before_receipt == [peek.call_id]
    assert "holdout_unread_before_receipt" in report.failed_checks and report.gate == "fail"
    assert "through this server" in report.holdout.statement
    assert "would not appear" in report.holdout.statement


def test_the_holdout_opens_once_and_its_run_is_not_a_trial(store: RunStore) -> None:
    register_study(store, _contract())
    record = _backtest(RunRecorder(store), "planted")
    candidate = candidate_hash(record)

    result = open_holdout(store, MARKET, "s1", candidate[:12], opened_by="ana")
    report = selection_report(store.get_study("s1"), store)  # type: ignore[arg-type]

    assert result.status == "ok" and result.bars is not None
    assert result.receipt.candidate == candidate
    assert report.trials.n == 1 and report.holdout.spent
    assert not report.holdout.reads_before_receipt and report.gate == "pass"
    with pytest.raises(StudyError, match="opens once"):
        open_holdout(store, MARKET, "s1", candidate, opened_by="ana")


def test_a_crash_after_the_receipt_still_spends_the_holdout(
    store: RunStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    register_study(store, _contract())
    candidate = candidate_hash(_backtest(RunRecorder(store), "planted"))

    def crash(*_: object, **__: object) -> None:
        raise RuntimeError("the machine went down")

    monkeypatch.setattr(RunRecorder, "call", crash)
    with pytest.raises(RuntimeError):
        open_holdout(store, MARKET, "s1", candidate, opened_by="ana")
    monkeypatch.undo()

    receipt = store.get_receipt("s1")
    assert receipt is not None and receipt.candidate == candidate
    with pytest.raises(StudyError, match="opens once"):
        open_holdout(store, MARKET, "s1", candidate, opened_by="ana")


def test_selection_report_is_a_tool_over_the_recorded_store() -> None:
    store = MemoryRunStore()
    register_study(store, _contract())
    recorder = RunRecorder(store)
    _backtest(recorder, "planted")

    record = recorder.call(EXECUTOR, ToolCall(tool="selection_report", arguments={"study": "s1"}))
    missing = recorder.call(EXECUTOR, ToolCall(tool="selection_report", arguments={"study": "x"}))

    assert record.status == "ok" and record.output is not None
    assert record.output["gate"] == "pass" and record.output["trials"]["n"] == 1
    assert missing.status == "error" and "No study 'x'" in (missing.error or "")


def test_the_study_commands(tmp_path: Path) -> None:
    runs = tmp_path / "runs.db"
    contract = tmp_path / "s1.toml"
    contract.write_text(
        f'study = "s1"\nsignals = ["planted"]\nreturns = "rets"\ncost_bps = 2.0\n'
        f'in_sample = {{ start = "{IN.start}", end = "{IN.end}" }}\n'
        f'holdout = {{ start = "{OUT.start}", end = "{OUT.end}" }}\n',
        encoding="utf-8",
    )
    runner = CliRunner()

    created = runner.invoke(app, ["study", "new", str(contract), "--runs", str(runs)])
    shown = runner.invoke(app, ["study", "show", "s1", "--runs", str(runs)])
    bad = tmp_path / "bad.toml"
    bad.write_text('study = "s2"\nsignals = []\n', encoding="utf-8")
    refused = runner.invoke(app, ["study", "new", str(bad), "--runs", str(runs)])

    assert created.exit_code == 0, created.output
    assert "Registered study s1" in created.output
    assert shown.exit_code == 0 and '"gate": "fail"' in shown.output
    assert refused.exit_code == 1 and "not a valid study contract" in refused.output
