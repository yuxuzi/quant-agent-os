import sys
from pathlib import Path

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402
from census_study import StudyBench  # type: ignore[import-not-found]  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}

import dataclasses  # noqa: E402
import json  # noqa: E402
from datetime import date  # noqa: E402
from typing import Any  # noqa: E402

import pandas as pd  # noqa: E402
import pytest  # noqa: E402
from typer.testing import CliRunner  # noqa: E402

from quant_agent_os.runs import (  # noqa: E402
    MemoryRunStore,
    RunStore,
    SqliteRunStore,
    StudyError,
    load_contract,
)
from quant_analytics.selection import SelectionReport, selection_report  # noqa: E402
from quant_platform.cli import app  # noqa: E402


@pytest.fixture(scope="module")
def census_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("census_contracts")


def _bench(root: Path, slug: str, runs: RunStore | None = None) -> StudyBench:
    return StudyBench(FUNDS[slug], root, runs=runs)


def _contract_toml(
    bench: StudyBench,
    *,
    holdout_start: date | None = None,
    blocks: int = 8,
    signals: list[str] | None = None,
    cost: float = 5.0,
    extra: str = "",
) -> str:
    """A contract file as a user would write it for ``bench``'s fund."""
    names = signals if signals is not None else [bench.planted, *bench.noise]
    rendered = "[" + ", ".join(f'"{name}"' for name in names) + "]"
    start = holdout_start or bench.holdout_window.start
    return f"""study = "s1"
returns = "{bench.returns}"
signals = {rendered}
cost_bps = {cost}
{extra}
[in_sample]
start = {bench.in_sample.start}
end = {bench.in_sample.end}

[holdout]
start = {start}
end = {bench.holdout_window.end}

[gate]
blocks = {blocks}
"""


def _smoke(bench: StudyBench) -> SelectionReport:
    """Register s1 and run every candidate tagged and in-sample, as a smoke run does."""
    bench.register("s1")
    for signal in [bench.planted, *bench.noise, bench.leak]:
        record = bench.backtest(signal)
        assert record.status == "ok", record.error
    report: SelectionReport = bench.report("s1")
    return report


# E1 farrowgate: a changed contract, and two studies in one store.


def test_a_changed_contract_is_refused_as_a_new_study(census_root: Path) -> None:
    bench = _bench(census_root, "farrowgate", MemoryRunStore())
    bench.register("s1")
    assert bench.backtest(bench.planted).status == "ok"
    assert bench.backtest(bench.noise[0]).status == "ok"

    with pytest.raises(StudyError, match="A changed contract is a new study") as info:
        bench.register("s1", cost_bps=10.0)

    assert "give it a new id" in str(info.value)
    assert bench.report("s1").contract_sha256 == bench.contract("s1").sha256()


def test_related_study_trials_are_reported_together(census_root: Path) -> None:
    # docs/plans/release-1.1.md: "trials of related studies are reported together" (E-2, fixed).
    bench = _bench(census_root, "farrowgate", MemoryRunStore())
    bench.register("s1")
    bench.backtest(bench.planted)
    bench.backtest(bench.noise[0])
    bench.register("s2", cost_bps=10.0)
    bench.backtest(bench.planted, study="s2")
    bench.backtest(bench.noise[0], study="s2")

    s2 = bench.report("s2")

    assert s2.trials.n == 2 and s2.trials.raw_calls == 2  # s1's calls are still not counted
    assert s2.related_studies == ["'s1' (2 tagged calls)"]
    assert any("Related studies" in text and "'s1'" in text for text in s2.statements)


def test_an_untagged_call_counts_in_every_study_on_its_signal_and_says_so(
    census_root: Path,
) -> None:
    bench = _bench(census_root, "farrowgate", MemoryRunStore())
    bench.register("s1")
    bench.backtest(bench.planted)
    bench.backtest(bench.noise[0])
    bench.register("s2", cost_bps=10.0)
    bench.backtest(bench.planted, study="s2")
    bench.backtest(bench.noise[0], study="s2")

    untagged = bench.backtest(bench.planted, study=None, window=bench.in_sample)

    assert untagged.status == "ok"
    s1, s2 = bench.report("s1"), bench.report("s2")
    assert s1.trials.raw_calls == 3 and s2.trials.raw_calls == 3  # one call, two studies
    assert s2.trials.n == 2  # same spec hash, so no new distinct candidate
    # E-3, fixed for 1.1: each report names the other study and says untagged calls count in both.
    assert any("counts in each of them" in text and "'s1'" in text for text in s2.statements)
    assert any("counts in each of them" in text and "'s2'" in text for text in s1.statements)


# E2 glenhollow: the commands end to end with CliRunner.


def test_the_study_commands_run_end_to_end(census_root: Path, tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    store = SqliteRunStore(db)
    bench = _bench(census_root, "glenhollow", store)
    contract = tmp_path / "glenhollow.toml"
    contract.write_text(
        _contract_toml(bench, signals=[bench.planted, bench.noise[0], bench.noise[1], bench.leak]),
        encoding="utf-8",
    )
    runner = CliRunner()

    new = runner.invoke(app, ["study", "new", str(contract), "--runs", str(db)])
    shown = runner.invoke(app, ["study", "show", "s1", "--runs", str(db)])
    for name in [bench.planted, bench.noise[0], bench.noise[1], bench.leak]:
        assert bench.backtest(name).status == "ok"
    report = bench.report("s1")
    assert report.gate == "pass" and report.selected is not None
    prefix = report.selected[:12]
    holdout_args = [
        "study", "holdout", "s1", "--candidate", prefix,
        "--dir", str(census_root / "glenhollow"), "--runs", str(db), "--by", "pm",
    ]  # fmt: skip
    first = runner.invoke(app, holdout_args)
    second = runner.invoke(app, holdout_args)
    store.close()

    assert new.exit_code == 0, new.output
    assert shown.exit_code == 0 and bench.planted in shown.output
    assert first.exit_code == 0, first.output
    text = " ".join(first.output.split())
    assert "simulated Sharpe ratio is" in text
    result = json.loads(first.output[first.output.index("{") :])
    assert result["status"] == "ok" and result["receipt"]["opened_by"] == "pm"
    assert result["bars"] == 23  # the holdout window is 24 months; the first month is lost to lag
    assert second.exit_code == 1 and "opens once" in second.output


def test_the_second_holdout_refusal_doubles_a_quote_around_the_id_today(
    census_root: Path, tmp_path: Path
) -> None:
    db = tmp_path / "runs.db"
    store = SqliteRunStore(db)
    bench = _bench(census_root, "glenhollow", store)
    bench.register("s1")
    bench.backtest(bench.planted)
    candidate = bench.report("s1").candidates[0].candidate
    args = ["study", "holdout", "s1", "--candidate", candidate[:12], "--dir",
            str(census_root / "glenhollow"), "--runs", str(db), "--by", "pm"]  # fmt: skip
    runner = CliRunner()
    assert runner.invoke(app, args).exit_code == 0

    second = runner.invoke(app, args)
    store.close()

    assert second.exit_code == 1
    assert "The holdout of study 's1' was spent" in second.output


# E3 marlowe: contract errors, and a tagged call outside the contract's signals.


@pytest.mark.parametrize(
    ("name", "kwargs", "expected", "unexpected"),
    [
        (
            "holdout_before_insample_end",
            {"holdout_start": "in_sample_end"},
            ["the holdout must start after the in-sample window ends"],
            [],
        ),
        ("blocks_7", {"blocks": 7}, ["gate.blocks", "multiple of 2"], []),
        ("empty_signals", {"signals": []}, ["signals", "at least 1 item"], []),
        (
            "unknown_key",
            {"extra": "cost = 3.0"},
            ["cost: Extra inputs are not permitted"],
            ["cost_bps"],  # the message does not suggest the key the user meant
        ),
        ("negative_cost", {"cost": -5.0}, ["cost_bps", "greater than or equal to 0"], []),
        (
            "min_lag_0",
            {"extra": "min_lag = 0"},
            ["min_lag", "greater than or equal to 1"],
            ["look-ahead"],  # the message does not say why lag 0 is refused
        ),
    ],
)
def test_a_contract_error_is_named_in_the_message(
    census_root: Path,
    tmp_path: Path,
    name: str,
    kwargs: dict[str, Any],
    expected: list[str],
    unexpected: list[str],
) -> None:
    bench = _bench(census_root, "marlowe")
    if kwargs.get("holdout_start") == "in_sample_end":
        kwargs["holdout_start"] = bench.in_sample.end
    text = _contract_toml(bench, **kwargs)
    path = tmp_path / f"{name}.toml"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(StudyError) as info:
        load_contract(path)

    message = str(info.value)
    assert str(path) in message
    for fragment in expected:
        assert fragment in message, message
    for fragment in unexpected:
        assert fragment not in message, message


def test_a_tagged_call_outside_the_contract_signals_is_refused_and_fails_the_gate(
    census_root: Path,
) -> None:
    bench = _bench(census_root, "marlowe", MemoryRunStore())
    bench.register("s1", signals=[bench.planted])

    record = bench.backtest(bench.noise[1])

    assert record.status == "error"
    assert "does not name the signal" in (record.error or "")
    report = bench.report("s1")
    assert (report.trials.n, report.trials.raw_calls, report.trials.failed_calls) == (0, 1, 1)
    assert report.gate == "fail" and report.failed_checks == ["a_candidate_has_a_series"]
    assert any("does not name the signal" in line for line in report.statements)


# E4 oakhanger: persistence across a reopened SQLite store.


def test_a_sqlite_study_reads_back_identically_after_reopen(
    census_root: Path, tmp_path: Path
) -> None:
    db = tmp_path / "oakhanger.db"
    store = SqliteRunStore(db)
    bench = _bench(census_root, "oakhanger", store)
    bench.register("s1")
    for signal in [bench.planted, bench.noise[0], bench.noise[1]]:
        assert bench.backtest(signal).status == "ok"
    before = bench.report("s1")
    store.close()

    reopened = SqliteRunStore(db)
    study = reopened.get_study("s1")
    assert study is not None
    after = selection_report(study, reopened)
    reopened.close()

    assert after.contract_sha256 == before.contract_sha256
    assert after.trials.n == before.trials.n == 3
    confidence = {c.candidate: c.confidence for c in before.candidates}
    assert {c.candidate: c.confidence for c in after.candidates} == confidence
    assert after.model_dump(mode="json") == before.model_dump(mode="json")


# E5 brackenridge: why the gate fails, and the late asset.


def test_the_smoke_gate_fails_with_no_failed_check_is_silent_today(census_root: Path) -> None:
    bench = _bench(census_root, "brackenridge", MemoryRunStore())
    report = _smoke(bench)

    assert report.gate == "fail" and report.selected is None
    assert report.failed_checks == [] and report.pbo == 0.0
    planted = next(c for c in report.candidates if c.signal == bench.planted)
    assert planted.checks["dsr_at_bar"] is False and not planted.passed
    assert planted.confidence == pytest.approx(0.76, abs=0.01)
    assert report.years_needed is not None and report.years_needed == pytest.approx(0.84, abs=0.02)


def test_the_jumps_fail_the_gate_and_the_late_asset_does_not(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    base = FUNDS["brackenridge"]
    outcome: dict[tuple[str, ...], bool] = {}
    for quirks in [(), ("late_asset",), ("jumps",), ("jumps", "late_asset")]:
        root = tmp_path_factory.mktemp("ablation")
        spec = dataclasses.replace(base, quirks=quirks)
        bench = StudyBench(spec, root, runs=MemoryRunStore())
        outcome[quirks] = _smoke(bench).gate == "pass"

    assert outcome == {
        (): True,
        ("late_asset",): True,
        ("jumps",): False,
        ("jumps", "late_asset"): False,
    }


def test_a_tagged_backtest_counts_the_late_assets_blanks_since_1_0_5(
    census_root: Path,
) -> None:
    bench = _bench(census_root, "brackenridge", MemoryRunStore())
    bench.register("s1")
    record = bench.backtest(bench.planted)
    assert record.status == "ok", record.error

    frame = pd.read_csv(bench.folder / f"{bench.returns}.csv", index_col="date")
    late = str(frame.columns[-1])
    in_sample = frame.loc[: str(bench.in_sample.end)]
    blank_share = float(in_sample[late].isna().mean())
    warnings = list((record.output or {}).get("warnings", []))

    assert blank_share == pytest.approx(0.667, abs=0.01)  # 522 of 783 in-sample rows
    assert any(f"most in {late} (522)" in text for text in warnings), warnings
