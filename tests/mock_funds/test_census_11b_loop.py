import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}

from census_study import StudyBench  # type: ignore[import-not-found]  # noqa: E402

from quant_agent_os.runs import MemoryRunStore  # noqa: E402
from quant_agent_os.runs.export import audit_lines  # noqa: E402
from quant_agent_os.runs.studies import StudyError  # noqa: E402
from quant_agent_os.runtime import ToolCallRecord  # noqa: E402
from quant_analytics.selection import candidate_hash  # noqa: E402

BUILT = ("ashcombe", "netherby", "juniper", "hartsdown", "dovercourt", "redhill")
# The one outlier cell of each habit fund: the file holds 100 times the true return.
OUTLIER_CELL = {
    "dovercourt": ("2024-05-30", "DOV030"),
    "hartsdown": ("2024-11-26", "HAR040"),
    "redhill": ("2025-05-31", "RED007"),
}


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The six signal funds as the census ships them, built once for the module."""
    root = tmp_path_factory.mktemp("census-11b-loop")
    for slug in BUILT:
        census_build.build_fund(FUNDS[slug], root)
    return root


@pytest.fixture(scope="module")
def clean(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The three outlier funds with the outlier cell divided by 100: the habit removed."""
    root = tmp_path_factory.mktemp("census-11b-loop-clean")
    for slug, (day, column) in OUTLIER_CELL.items():
        census_build.build_fund(FUNDS[slug], root)
        path = root / slug / f"{slug}_returns.csv"
        frame = pd.read_csv(path, index_col="date")
        frame.loc[day, column] = frame.loc[day, column] / 100
        frame.to_csv(path)
    return root


def _study(bench: StudyBench) -> dict[str, ToolCallRecord]:
    """Register the contract and run every candidate at the defaults."""
    bench.register()
    return {signal: bench.backtest(signal) for signal in [bench.planted, *bench.noise, bench.leak]}


def _warnings(record: ToolCallRecord) -> list[str]:
    output: dict[str, Any] = record.output or {}
    return [str(text) for text in output.get("warnings", [])]


def _ledger(store: MemoryRunStore) -> list[dict[str, Any]]:
    start = datetime(2000, 1, 1, tzinfo=UTC)
    end = datetime.now(UTC) + timedelta(days=1)
    return [line for line in audit_lines(store, start, end) if line["type"] == "call"]


# Scenario 1: one study per fund. Planted passes, noise and the leak fail.


@pytest.mark.parametrize("slug", ["ashcombe", "juniper", "netherby"])
def test_planted_passes_and_noise_and_leak_fail_at_a_clean_habit_fund(
    built: Path, slug: str
) -> None:
    bench = StudyBench(FUNDS[slug], built)
    records = _study(bench)
    report = bench.report()
    planted = next(c for c in report.candidates if c.signal == bench.planted)

    assert all(record.status == "ok" for record in records.values())
    assert report.gate == "pass" and report.failed_checks == []
    assert report.selected == candidate_hash(records[bench.planted])
    assert (report.trials.n, report.trials.raw_calls) == (6, 6)
    assert report.trials.lower_bound is False
    assert report.pbo == pytest.approx(0.0)
    assert planted.passed and planted.confidence is not None and planted.confidence > 0.99
    others = [c for c in report.candidates if c.signal != bench.planted]
    assert len(others) == 5 and not any(c.passed for c in others)


def test_hartsdown_planted_passes_and_noise_and_leak_fail_with_the_outlier_in(built: Path) -> None:
    bench = StudyBench(FUNDS["hartsdown"], built)
    _study(bench)
    report = bench.report()

    assert report.gate == "pass" and report.failed_checks == []
    assert (report.trials.n, report.trials.failed_calls) == (6, 0)
    assert report.trials.lower_bound is False and report.pbo == pytest.approx(0.0)
    assert not any(c.passed for c in report.candidates if c.signal != bench.planted)


# Scenario 1 cont.: the leak is refused when the user tags it at lag 0.


@pytest.mark.parametrize("slug", ["ashcombe", "juniper", "netherby", "hartsdown"])
def test_the_leak_tagged_at_lag_zero_is_refused_before_it_runs(built: Path, slug: str) -> None:
    bench = StudyBench(FUNDS[slug], built)
    bench.register()
    record = bench.backtest(bench.leak, lag=0)

    assert record.status == "error" and record.series is None
    assert "trades at least 1 bar(s) after the signal" in (record.error or "")


# Scenario 2: the habit funds. The outlier is a fat finger 100 times too large.


def test_hartsdown_outlier_is_named_and_still_moves_the_sharpe(built: Path, clean: Path) -> None:
    as_built = StudyBench(FUNDS["hartsdown"], built)
    as_built.register()
    record = as_built.backtest(as_built.planted)
    assert record.status == "ok"
    texts = _warnings(record) + as_built.report().statements
    assert any("robust standard deviations" in t for t in texts)  # named since 1.0.5 (L-4)
    as_built_sharpe = as_built.report().candidates[0].sharpe_ratio

    fixed = StudyBench(FUNDS["hartsdown"], clean)
    _study(fixed)
    report = fixed.report()

    assert report.gate == "pass"
    assert as_built_sharpe == pytest.approx(38.63, abs=0.05)  # measured
    assert report.candidates[0].sharpe_ratio == pytest.approx(40.53, abs=0.05)  # measured


@pytest.mark.parametrize("slug", ["dovercourt", "redhill"])
def test_the_outlier_is_refused_naming_it_as_a_typo(built: Path, slug: str) -> None:
    """Fixed in 1.0.5 and 1.0.7 (L-5, R-10): a backtest on a 100x cell is refused, and the refusal
    names the one value as a typo, not the series as percentages."""
    bench = StudyBench(FUNDS[slug], built)
    bench.register()
    record = bench.backtest(bench.planted)

    day, column = OUTLIER_CELL[slug]
    stored = pd.read_csv(built / slug / f"{slug}_returns.csv", index_col="date")
    assert float(stored.loc[day, column]) < -1  # the file holds the 100x value
    assert record.status == "error"
    assert "must be above -1 (a loss of more than 100%)" in (record.error or "")
    # 1.0.7 (R-10): one far-off cell is named as a typo, not the series as percentages.
    assert "that one value is far outside the rest of the series: a typo" in (record.error or "")


def test_dovercourt_gate_fails_quoting_its_first_failed_call(built: Path) -> None:
    """Fixed in 1.0.6 (L-7): before, the gate failed with no failed check and no cause."""
    bench = StudyBench(FUNDS["dovercourt"], built)
    records = _study(bench)
    report = bench.report()

    assert all(record.status == "error" for record in records.values())
    assert report.gate == "fail" and report.failed_checks == ["a_candidate_has_a_series"]
    assert any(
        "counted 0 distinct trials from 6 calls, 6 of them failed" in s for s in report.statements
    )
    (cause,) = [s for s in report.statements if "6 counted calls failed, the first" in s]
    assert "'DOV030' has -1.5709 on 2024-05-30" in cause and "a typo" in cause


def test_dovercourt_holdout_refusal_quotes_the_failed_backtest(built: Path) -> None:
    """Fixed in 1.0.6 (L-8): before, it pointed at a report that lists no candidates."""
    bench = StudyBench(FUNDS["dovercourt"], built)
    bench.register()
    bench.backtest(bench.planted)

    with pytest.raises(StudyError, match="succeeded, so it has no candidate") as refused:
        bench.holdout(bench.planted)
    assert "1 failed, the first with:" in str(refused.value) and "DOV030" in str(refused.value)
    report = bench.report()
    assert report.candidates == [] and report.holdout.spent is False
    assert any("No candidate has a backtest series" in s for s in report.statements)


def test_dovercourt_with_the_outlier_fixed_passes_the_gate(clean: Path) -> None:
    bench = StudyBench(FUNDS["dovercourt"], clean)
    records = _study(bench)
    report = bench.report()
    planted = next(c for c in report.candidates if c.signal == bench.planted)

    assert records[bench.planted].status == "ok"
    assert report.gate == "pass" and (report.trials.n, report.trials.failed_calls) == (6, 0)
    assert planted.sharpe_ratio == pytest.approx(28.79, abs=0.05)  # measured


def test_redhill_annualizes_at_365_periods_as_its_calendar_says(clean: Path) -> None:
    bench = StudyBench(FUNDS["redhill"], clean)
    bench.register()
    record = bench.backtest(bench.planted)
    assert record.status == "ok" and record.series is not None
    net = np.asarray(record.series.net(5.0), dtype=float)
    net = net[~np.isnan(net)]
    raw = float(net.mean() / net.std(ddof=1))

    report_sharpe = bench.report().candidates[0].sharpe_ratio
    assert record.series.periods_per_year == 365
    assert report_sharpe == pytest.approx(raw * np.sqrt(365), rel=1e-9)  # measured 13.63
    assert report_sharpe != pytest.approx(raw * np.sqrt(252), rel=1e-3)
    assert bench.report().gate == "pass"


def test_redhill_gaps_are_counted_since_1_0_5(clean: Path) -> None:
    returns = pd.read_csv(clean / "redhill" / "redhill_returns.csv", index_col="date")
    blanks = int(returns.isna().sum().sum())
    bench = StudyBench(FUNDS["redhill"], clean)
    bench.register()
    record = bench.backtest(bench.planted)
    assert record.status == "ok"

    texts = _warnings(record) + bench.report().statements
    assert blanks > 300  # measured 331 blank cells
    # L-10: the 240 blank cells inside the call's window (of 331 in the file) are counted.
    assert "240 blank returns in 'redhill_returns', most in RED013 (22)" in texts[0], texts


# Scenario 3: the holdout is spent once, and refused the second time.


@pytest.mark.parametrize("slug", ["ashcombe", "netherby"])
def test_holdout_opens_once_and_is_refused_the_second_time(built: Path, slug: str) -> None:
    bench = StudyBench(FUNDS[slug], built, runs=MemoryRunStore())
    bench.register()
    record = bench.backtest(bench.planted)
    assert record.status == "ok"

    first = bench.holdout(record)
    assert first.status == "ok" and first.error is None and first.bars is not None
    with pytest.raises(StudyError, match=r"was spent on .* It opens once\."):
        bench.holdout(record)
    assert bench.report().holdout.spent is True


# Scenario 4: the ledger. Each call has its study, its date window, and its fingerprint.


@pytest.mark.parametrize("slug", ["ashcombe", "netherby"])
def test_ledger_tagged_calls_carry_study_window_and_fingerprint(built: Path, slug: str) -> None:
    store = MemoryRunStore()
    bench = StudyBench(FUNDS[slug], built, runs=store)
    bench.register()
    bench.backtest(bench.planted)
    bench.backtest(bench.noise[0])
    lines = _ledger(store)

    assert len(lines) == 2
    for line in lines:
        assert line["study"] == "s1" and line["status"] == "ok"
        assert line["reads"] and bench.returns in {read["dataset"] for read in line["reads"]}
        for read in line["reads"]:
            assert read["first"] == str(bench.in_sample.start)
            assert read["last"] == str(bench.in_sample.end)
            assert len(read["fingerprint"]) == 64


@pytest.mark.parametrize("slug", ["ashcombe", "netherby"])
def test_holdout_call_carries_its_study_in_the_ledger(built: Path, slug: str) -> None:
    """Fixed in 1.0.6 (L-15): before, the holdout's own call had no study."""
    store = MemoryRunStore()
    bench = StudyBench(FUNDS[slug], built, runs=store)
    bench.register()
    record = bench.backtest(bench.planted)
    result = bench.holdout(record)

    holdout = next(line for line in _ledger(store) if line["call_id"] == result.call_id)
    assert holdout["study"] == "s1"
    assert holdout["status"] == "ok"
    for read in holdout["reads"]:
        assert read["first"] == str(bench.holdout_window.start)
        assert read["last"] == str(bench.holdout_window.end)
        assert len(read["fingerprint"]) == 64


def test_dovercourt_failed_call_keeps_its_study_window_and_fingerprint(built: Path) -> None:
    store = MemoryRunStore()
    bench = StudyBench(FUNDS["dovercourt"], built, runs=store)
    bench.register()
    bench.backtest(bench.planted)  # the outlier is in the file, so the call fails
    (line,) = _ledger(store)

    assert line["status"] == "error" and line["study"] == "s1"
    assert {read["dataset"] for read in line["reads"]} == {bench.planted, bench.returns}
    for read in line["reads"]:
        assert read["last"] == str(bench.in_sample.end)
        assert len(read["fingerprint"]) == 64
