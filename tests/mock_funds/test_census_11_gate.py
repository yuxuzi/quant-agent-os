import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from quant_agent_os.runtime import ToolCallRecord
from quant_analytics.selection import candidate_hash
from quant_toolbox.performance import probabilistic_sharpe_ratio

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402
from census_study import StudyBench  # type: ignore[import-not-found]  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}
GATE_FUNDS = ("tidewater", "jessamine", "harrowby", "thornbury", "quenby")


@pytest.fixture(scope="module")
def funds_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The five gate funds, built once for the module."""
    root = tmp_path_factory.mktemp("census-gate")
    for slug in GATE_FUNDS:
        census_build.build_fund(FUNDS[slug], root)
    return root


def _bench(slug: str, root: Path, **changes: Any) -> StudyBench:
    return StudyBench(FUNDS[slug], root, **changes)


# A1 tidewater: one pre-registered hypothesis, N = 1, on the planted candidate.


def test_a1_one_planted_trial_passes_on_its_psr(funds_root: Path) -> None:
    bench = _bench("tidewater", funds_root)
    bench.register()
    record = bench.backtest(bench.planted)
    assert record.status == "ok" and record.series is not None

    report = bench.report()
    (candidate,) = report.candidates

    assert report.gate == "pass" and report.failed_checks == []
    assert report.trials.n == 1 and report.trials.raw_calls == 1
    assert candidate.statistic == "psr" and candidate.passed
    assert candidate.confidence == pytest.approx(
        probabilistic_sharpe_ratio(record.series.net(5.0), 252, 0.0)
    )
    assert report.selected == candidate_hash(record)
    assert report.pbo is None and "Not computed" in report.pbo_note
    assert report.statements[-1].endswith("not a recommendation to trade.")


def test_a1_planted_edge_is_implausibly_large_is_silent_today(funds_root: Path) -> None:
    # Measured: annual net Sharpe 16.5 at the default strength 0.4 (evidence for finding A-2).
    bench = _bench("tidewater", funds_root)
    bench.register()
    bench.backtest(bench.planted)

    (candidate,) = bench.report().candidates

    assert candidate.sharpe_ratio is not None and candidate.sharpe_ratio > 10
    assert not any("implausib" in text.lower() for text in bench.report().statements)


def test_a1_untried_contract_signals_are_silent_today(funds_root: Path) -> None:
    # The contract lists 6 signals, one call was made: N = 1 and no statement says the rest were
    # never searched (evidence for finding A-3).
    bench = _bench("tidewater", funds_root)
    bench.register()
    bench.backtest(bench.planted)
    report = bench.report()

    assert len(bench.contract().signals) == 6
    assert report.trials.n == 1
    # The candidate's own warnings now reach the statements (finding D-12); none of them, nor any
    # other statement, says that five of the contract's signals were never tried.
    assert not any(
        "never" in text or "not tried" in text or "6 signals" in text for text in report.statements
    )


# A2 jessamine: N = 1 on a noise candidate.


def test_a2_one_noise_trial_fails_and_says_it_is_luck(funds_root: Path) -> None:
    bench = _bench("jessamine", funds_root)
    bench.register()
    record = bench.backtest(bench.noise[0])
    assert record.status == "ok" and record.series is not None

    report = bench.report()
    (candidate,) = report.candidates

    assert report.gate == "fail" and report.selected is None
    assert candidate.statistic == "psr" and not candidate.passed
    assert candidate.confidence == pytest.approx(
        probabilistic_sharpe_ratio(record.series.net(5.0), 252, 0.0), abs=1e-12
    )
    assert candidate.confidence < 1e-4  # measured 2.6e-06
    assert report.years_needed is None  # measured: the Sharpe ratio is negative, no length passes
    assert "not distinguishable from luck" in " ".join(report.statements)


# A3 harrowby: a sweep on noise only, every call repeated once.


def test_a3_noise_sweep_counts_specs_and_repeats_and_fails_on_dsr_and_pbo(
    funds_root: Path,
) -> None:
    bench = _bench("harrowby", funds_root)
    bench.register()
    calls = [
        (signal, quantiles, lag)
        for signal in bench.noise
        for quantiles in (3, 4, 5)
        for lag in (1, 2, 3)
    ]
    for _ in range(2):  # every call, repeated once
        for signal, quantiles, lag in calls:
            record = bench.backtest(signal, quantiles=quantiles, lag=lag)
            assert record.status == "ok", record.error

    report = bench.report()
    best = report.candidates[0]

    assert report.trials.n == 36 and report.trials.raw_calls == 72
    assert report.trials.raw_calls == 2 * report.trials.n
    assert report.trials.failed_calls == 0 and not report.trials.lower_bound
    assert report.gate == "fail" and report.selected is None
    assert report.failed_checks == ["pbo_below_bar"]
    assert best.statistic == "dsr" and not best.passed
    assert best.confidence is not None and best.confidence < 1e-6  # measured 7.7e-18
    assert report.pbo == pytest.approx(0.8428571428571429, abs=1e-9)  # measured
    assert "not distinguishable from luck" in " ".join(report.statements)


# A4 thornbury: power, at strength 0.05, 0.15, and the default 0.4.


def _run_all(bench: StudyBench) -> ToolCallRecord:
    """Run every candidate at the defaults; return the planted candidate's record."""
    planted_record: ToolCallRecord | None = None
    for signal in [bench.planted, *bench.noise, bench.leak]:
        record = bench.backtest(signal)
        assert record.status == "ok", record.error
        if signal == bench.planted:
            planted_record = record
    assert planted_record is not None
    return planted_record


def _planted_row(bench: StudyBench) -> Any:
    (row,) = [c for c in bench.report().candidates if c.signal == bench.planted]
    return row


def test_a4_strength_005_with_20_noise_fails_the_gate(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    bench = _bench("thornbury", tmp_path_factory.mktemp("a4-005"), strength=0.05, noise=20)
    bench.register()
    _run_all(bench)

    report = bench.report()
    planted = _planted_row(bench)

    assert report.trials.n == 22 and report.trials.raw_calls == 22
    assert report.gate == "fail" and report.selected is None
    assert not planted.passed and not planted.checks["dsr_at_bar"]
    assert planted.confidence is not None and planted.confidence < 0.95  # measured 0.0158
    assert report.pbo == pytest.approx(0.0)  # measured
    assert report.years_needed is not None and report.years_needed == pytest.approx(5.24, abs=0.01)
    assert any("would need about 5.2 years" in text for text in report.statements)


def test_a4_strength_015_with_20_noise_passes_the_gate(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    bench = _bench("thornbury", tmp_path_factory.mktemp("a4-015"), strength=0.15, noise=20)
    bench.register()
    planted_record = _run_all(bench)

    report = bench.report()
    planted = _planted_row(bench)

    assert report.trials.n == 22 and report.gate == "pass"
    assert report.selected == candidate_hash(planted_record)
    assert planted.passed and planted.statistic == "dsr"
    assert planted.confidence is not None and planted.confidence > 0.99  # measured 1.0
    assert planted.sharpe_ratio == pytest.approx(8.016, abs=0.01)  # measured
    # A passing candidate still shows a "years needed" of 0.05 (finding A-9, evidence).
    assert report.years_needed is not None and 0 < report.years_needed < 1


def test_a4_default_strength_04_passes_with_an_implausible_sharpe(funds_root: Path) -> None:
    bench = _bench("thornbury", funds_root)
    bench.register()
    _run_all(bench)

    report = bench.report()
    planted = _planted_row(bench)

    assert report.trials.n == 6 and report.gate == "pass"
    assert planted.passed and planted.sharpe_ratio is not None and planted.sharpe_ratio > 20
    assert planted.sharpe_ratio == pytest.approx(24.77, abs=0.05)  # measured


# A5 quenby: costs. The contract's cost is 60 bps, its gate multiple is 2x.


def test_a5_gross_positive_candidate_fails_the_doubled_cost_check(funds_root: Path) -> None:
    bench = _bench("quenby", funds_root)
    bench.register(cost_bps=60.0)
    record = bench.backtest(bench.planted, cost_bps=60.0)
    assert record.status == "ok" and record.series is not None
    gross = np.asarray(record.series.gross)
    turnover = np.asarray(record.series.turnover)

    row = _planted_row(bench)

    assert gross.mean() > 0  # gross positive
    assert row.mean_net_at_multiple < 0
    assert not row.checks["positive_net_at_multiple"]
    assert not row.passed and bench.report().gate == "fail"
    assert row.mean_net_at_multiple == pytest.approx(
        float(gross.mean() - turnover.mean() * 2 * 60.0 / 10_000)
    )  # the formula from the stored series


def test_a5_every_candidate_is_priced_at_the_contract_cost(funds_root: Path) -> None:
    bench = _bench("quenby", funds_root)
    bench.register(cost_bps=60.0)
    records: dict[str, Any] = {}
    for signal in [bench.planted, *bench.noise, bench.leak]:
        records[signal] = bench.backtest(signal, cost_bps=60.0)
    report = bench.report()

    for row in report.candidates:
        series = records[row.signal].series
        assert series is not None
        gross = np.asarray(series.gross)
        turnover = np.asarray(series.turnover)
        assert row.mean_net_at_multiple == pytest.approx(
            float(gross.mean() - turnover.mean() * 2 * 60.0 / 10_000), abs=1e-12
        )
        assert row.checks["positive_net_at_multiple"] is False


def test_a5_a_call_at_another_cost_is_repriced_and_says_so(
    funds_root: Path,
) -> None:
    # The contract says 60 bps; this backtest runs at the default 5 bps. The call succeeds and its
    # series says 5 bps, while the report's net uses the contract's 60 bps (finding A-5).
    bench = _bench("quenby", funds_root)
    bench.register(cost_bps=60.0)
    record = bench.backtest(bench.planted)  # default cost_bps 5.0
    assert record.status == "ok" and record.series is not None
    assert record.series.cost_bps == 5.0

    row = _planted_row(bench)
    gross = np.asarray(record.series.gross)
    turnover = np.asarray(record.series.turnover)

    assert row.mean_net == pytest.approx(float(gross.mean() - turnover.mean() * 60.0 / 10_000))
    # A-5, fixed for 1.1: the candidate says its call charged 5 bps and was re-costed at 60.
    assert any("charged 5 bps" in text and "60 bps" in text for text in row.warnings)
