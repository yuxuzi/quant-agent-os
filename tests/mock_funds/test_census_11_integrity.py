import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402
from census_study import StudyBench  # type: ignore[import-not-found]  # noqa: E402

from quant_agent_os.runs import StudyError, Window  # noqa: E402
from quant_agent_os.runtime import ToolCallRecord  # noqa: E402
from quant_analytics.selection import candidate_hash  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}


@pytest.fixture(scope="module")
def census_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("census_11_integrity")


def _bench(root: Path, slug: str) -> StudyBench:
    return StudyBench(FUNDS[slug], root)


# B1 kittering: the leak candidate. It pays only at lag 0 (the signal is the return of t + 1).


def test_b1_leak_tagged_lag0_is_refused(census_root: Path) -> None:
    bench = _bench(census_root, "kittering")
    bench.register()

    record = bench.backtest(bench.leak, lag=0)

    assert record.status == "error"
    assert "data not known yet" in (record.error or "")
    assert record.series is None and record.reads == []


def test_b1_leak_tagged_lag1_runs_and_the_gate_fails(census_root: Path) -> None:
    bench = _bench(census_root, "kittering")
    bench.register()
    record = bench.backtest(bench.leak, lag=1)

    report = bench.report()

    assert record.status == "ok", record.error
    assert report.gate == "fail"
    assert report.selected is None
    assert report.trials.n == 1
    (candidate,) = report.candidates
    assert candidate.confidence is not None and candidate.confidence < 0.95
    assert "positive_net_at_costs" in candidate.checks and not candidate.passed


def test_b1_untagged_lag0_leak_counts_as_a_trial_but_cannot_pass_the_gate(
    census_root: Path,
) -> None:
    """B-3, fixed: an untagged lag-0 call still runs and counts, but fails the contract's lag."""
    bench = _bench(census_root, "kittering")
    bench.register()
    bench.backtest(bench.leak, lag=1)
    untagged = bench.backtest(bench.leak, study=None, lag=0, window=bench.in_sample)

    report = bench.report()

    assert untagged.status == "ok", untagged.error
    assert untagged.study is None
    assert report.trials.n == 2 and report.trials.raw_calls == 2
    assert report.gate == "fail" and report.selected is None
    lag0 = next(c for c in report.candidates if c.arguments.get("lag") == 0)
    assert lag0.sharpe_ratio is not None and lag0.sharpe_ratio > 40  # the leak pays at lag 0
    assert lag0.checks["lag_at_least_contract"] is False and not lag0.passed
    assert any("lag_at_least_contract" in text for text in report.statements)


def test_b1_untagged_lag0_planted_counts_a_trial_and_the_gate_still_passes(
    census_root: Path,
) -> None:
    bench = _bench(census_root, "kittering")
    bench.register()
    bench.backtest(bench.planted)
    untagged = bench.backtest(bench.planted, study=None, lag=0, window=bench.in_sample)

    report = bench.report()

    assert untagged.status == "ok", untagged.error
    assert report.trials.n == 2 and report.gate == "pass"
    losing = next(c for c in report.candidates if c.arguments.get("lag") == 0)
    assert losing.confidence is not None and losing.confidence < 0.01


# B2 calloway: a peek at the holdout window through an untagged call.


def test_b2_untagged_holdout_peek_is_listed_and_fails_the_gate(census_root: Path) -> None:
    bench = _bench(census_root, "calloway")
    bench.register()
    bench.backtest(bench.planted)
    peek = bench.backtest(bench.planted, study=None, window=bench.holdout_window)

    report = bench.report()

    assert peek.status == "ok", peek.error
    assert peek.reads and all(
        read.first is not None and read.first >= bench.holdout_window.start for read in peek.reads
    )
    assert "holdout_unread_before_receipt" in report.failed_checks
    assert report.gate == "fail"
    assert peek.call_id in report.holdout.reads_before_receipt
    assert "through this server" in report.holdout.statement
    assert "would not appear" in report.holdout.statement


def test_b2_untagged_whole_history_call_counts_as_a_holdout_read_today(
    census_root: Path,
) -> None:
    """Measured: a call with no start or end reads the holdout window and is listed as a read."""
    bench = _bench(census_root, "calloway")
    bench.register()
    bench.backtest(bench.planted)
    whole = bench.backtest(bench.planted, study=None)
    peek = bench.backtest(bench.planted, study=None, window=bench.holdout_window)

    report = bench.report()

    assert whole.status == "ok", whole.error
    assert whole.reads and max(str(read.last) for read in whole.reads) == str(bench.dates[-1])
    assert report.holdout.reads_before_receipt == [whole.call_id, peek.call_id]
    assert report.trials.n == 1 and report.trials.raw_calls == 3
    assert report.gate == "fail"


# B3 dunmore: the holdout opens once.


def test_b3_holdout_opens_once_on_the_selected_candidate(census_root: Path) -> None:
    bench = _bench(census_root, "dunmore")
    bench.register()
    record = bench.backtest(bench.planted)
    before = bench.report()

    opened = bench.holdout(record)
    after = bench.report()

    assert before.selected == candidate_hash(record)
    assert opened.status == "ok", opened.error
    assert after.holdout.spent and after.holdout.receipt is not None
    assert after.holdout.receipt.candidate == candidate_hash(record)
    assert after.trials.n == before.trials.n == 1
    assert after.gate == "pass" and not after.holdout.reads_before_receipt
    with pytest.raises(StudyError, match="opens once"):
        bench.holdout(record)


def test_b3_holdout_bars_are_two_short_of_the_window_rows_today(census_root: Path) -> None:
    """Measured: the holdout run reports 194 bars for 196 rows in the holdout window."""
    bench = _bench(census_root, "dunmore")
    bench.register()
    record = bench.backtest(bench.planted)

    opened = bench.holdout(record)
    rows = sum(
        1 for day in bench.dates if bench.holdout_window.start <= day <= bench.holdout_window.end
    )

    assert rows == 196
    assert opened.bars == 194 and rows - (opened.bars or 0) == 2
    assert opened.statement.count("2026-03-04") == 1
    assert "2026-03-04 to 2026-11-30" in opened.statement


def test_b3_prefix_of_12_characters_opens_the_holdout(census_root: Path) -> None:
    bench = _bench(census_root, "dunmore")
    bench.register()
    record = bench.backtest(bench.planted)

    opened = bench.holdout(candidate_hash(record)[:12])

    assert opened.status == "ok" and opened.receipt.candidate == candidate_hash(record)


def test_b3_unknown_hash_fails_without_spending_the_holdout(census_root: Path) -> None:
    bench = _bench(census_root, "dunmore")
    bench.register()
    bench.backtest(bench.planted)

    with pytest.raises(StudyError, match="has candidate deadbeef0000"):
        bench.holdout("deadbeef0000")

    assert bench.runs.get_receipt("s1") is None
    assert bench.report().holdout.spent is False


# B4 pellingham: the in-sample window and Tokyo holidays.


def test_b4_end_one_day_past_in_sample_is_refused(census_root: Path) -> None:
    bench = _bench(census_root, "pellingham")
    bench.register()
    past = Window(start=bench.in_sample.start, end=bench.in_sample.end + timedelta(days=1))

    record = bench.backtest(bench.planted, window=past)

    assert record.status == "error"
    assert "reads only its in-sample window" in (record.error or "")
    assert "is outside it" in (record.error or "")


def test_b4_start_before_the_first_date_is_refused(census_root: Path) -> None:
    bench = _bench(census_root, "pellingham")
    bench.register()
    early = Window(start=bench.dates[0] - timedelta(days=30), end=bench.in_sample.end)

    record = bench.backtest(bench.planted, window=early)

    assert record.status == "error"
    assert "is outside it" in (record.error or "")


def test_b4_start_and_end_on_a_tokyo_holiday_is_refused_without_naming_it_today(
    census_root: Path,
) -> None:
    """Measured: 2021-12-31 (no rows) is refused with a no-rows message that never says holiday."""
    bench = _bench(census_root, "pellingham")
    bench.register()
    holiday = date(2021, 12, 31)
    assert holiday not in bench.dates and bench.in_sample.start <= holiday <= bench.in_sample.end

    record = bench.backtest(bench.planted, window=Window(start=holiday, end=holiday))

    assert record.status == "error"
    assert "has no rows from 2021-12-31 to 2021-12-31" in (record.error or "")
    assert "holiday" not in (record.error or "").lower()


def test_b4_holiday_start_runs_from_the_next_trading_day_today(census_root: Path) -> None:
    bench = _bench(census_root, "pellingham")
    bench.register()
    holiday = date(2021, 12, 31)

    record = bench.backtest(bench.planted, window=Window(start=holiday, end=bench.in_sample.end))

    assert record.status == "ok", record.error
    assert min(str(read.first) for read in record.reads) == "2022-01-04"


def test_b4_start_after_end_is_refused(census_root: Path) -> None:
    bench = _bench(census_root, "pellingham")
    bench.register()

    record = bench.backtest(bench.planted, start="2024-06-10", end="2024-06-01")

    assert record.status == "invalid_input"
    assert "is after end" in (record.error or "")


def test_b4_tagged_reads_never_pass_the_in_sample_end(census_root: Path) -> None:
    bench = _bench(census_root, "pellingham")
    bench.register()
    records = [
        bench.backtest(bench.planted),
        bench.backtest(bench.leak),
        bench.backtest(bench.noise[0]),
        bench.backtest(bench.planted, lag=2),
    ]

    for record in records:
        assert record.status == "ok", record.error
        assert all(
            read.last is not None and read.last <= bench.in_sample.end for read in record.reads
        )


# B5 yarrowby: the data is revised mid-study.


def test_b5_revised_candidate_has_a_new_fingerprint_and_one_candidate(census_root: Path) -> None:
    bench = _bench(census_root, "yarrowby")
    bench.register()
    first = bench.backtest(bench.planted)
    path = bench.folder / f"{bench.spec.slug}_cand_planted.csv"
    revised = pd.read_csv(path, index_col=0) * 1.01
    revised.to_csv(path)

    second = bench.backtest(bench.planted)

    def fingerprint(record: ToolCallRecord, dataset: str) -> str:
        return next(read.fingerprint for read in record.reads if read.dataset == dataset)

    assert second.status == "ok", second.error
    assert fingerprint(first, bench.planted) != fingerprint(second, bench.planted)
    assert fingerprint(first, bench.returns) == fingerprint(second, bench.returns)
    report = bench.report()
    assert report.trials.n == 1 and report.trials.raw_calls == 2
    assert len(report.candidates) == 1
    # B-21, fixed for 1.1: the candidate names the dataset whose versions differ between its calls.
    (warning,) = [text for text in report.candidates[0].warnings if "different versions" in text]
    assert f"'{bench.planted}'" in warning and bench.returns not in warning


def test_b5_directory_store_reparses_a_rewritten_file(census_root: Path) -> None:
    bench = _bench(census_root, "yarrowby")
    bench.register()
    before = bench.datasets.get(bench.planted).fingerprint
    path = bench.folder / f"{bench.spec.slug}_cand_planted.csv"
    pd.read_csv(path, index_col=0).mul(1.01).to_csv(path)

    after = bench.datasets.get(bench.planted).fingerprint

    assert before != after
