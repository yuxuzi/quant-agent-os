import re
import sys
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}

from census_study import StudyBench  # noqa: E402

from quant_agent_os.runs import MemoryRunStore  # noqa: E402
from quant_agent_os.runs.export import audit_lines  # noqa: E402
from quant_agent_os.runtime import ToolCallRecord  # noqa: E402
from quant_analytics.selection import candidate_hash  # noqa: E402

SIGNAL = ("deverell", "glenmorris", "ickworth", "pennard", "stainmore", "yarcombe", "cotterstock")
HABITS = {
    "stale_run",
    "split_unadjusted",
    "ticker_change",
    "zero_for_missing",
    "month_start_dates",
    "percent_text",
    "summary_row",
}
# The old id of each ticker change, as the census builds it (the last asset, changed at 60%).
TICKER_OLD_ID = {
    "ickworth": "ICK149",
    "stainmore": "STA025",
    "yarcombe": "YAR049",
    "cotterstock": "COT034",
}
# Sharpe of the planted candidate as built, and with the fund's habits removed (measured).
SHARPE_AS_BUILT = {
    "deverell": 31.925452176614517,
    "glenmorris": 14.909874597518757,
    "ickworth": 52.671893322332586,
    "pennard": 33.32298426574201,
    "stainmore": 20.129414518496535,
    "yarcombe": 28.087657548757008,
    "cotterstock": 21.304097692939887,
}
SHARPE_NO_HABITS = {
    "deverell": 33.407197853834774,
    "glenmorris": 14.99678522500711,
    "ickworth": 52.17930762516408,
    "pennard": 35.521741447007976,
    "stainmore": 19.10988017380722,
    "yarcombe": 27.565189336592375,
    "cotterstock": 24.285177461302766,
}


@dataclass
class Study:
    """One signal fund's bench, its run store, and the six calls of its study."""

    bench: StudyBench
    store: MemoryRunStore
    records: dict[str, ToolCallRecord]


def _run(bench: StudyBench) -> dict[str, ToolCallRecord]:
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


def _no_habits(slug: str) -> Any:
    """The fund's spec with its habits removed: the same generator, the habit cells clean."""
    spec = FUNDS[slug]
    return replace(spec, quirks=tuple(q for q in spec.quirks if q not in HABITS))


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The seven signal funds as the census ships them, built once for the module."""
    root = tmp_path_factory.mktemp("census-11c-loop")
    for slug in SIGNAL:
        census_build.build_fund(FUNDS[slug], root)
    return root


@pytest.fixture(scope="module")
def clean(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The seven signal funds with each fund's habits removed from the generator."""
    root = tmp_path_factory.mktemp("census-11c-loop-clean")
    for slug in SIGNAL:
        census_build.build_fund(_no_habits(slug), root)
    return root


@pytest.fixture(scope="module")
def studies(built: Path) -> dict[str, Study]:
    """One study per signal fund, run once, each with its own run store."""
    out: dict[str, Study] = {}
    for slug in SIGNAL:
        store = MemoryRunStore()
        bench = StudyBench(FUNDS[slug], built, runs=store)
        out[slug] = Study(bench=bench, store=store, records=_run(bench))
    return out


@pytest.fixture(scope="module")
def stripped(clean: Path) -> dict[str, Study]:
    """One study per signal fund with its habits removed, run once."""
    out: dict[str, Study] = {}
    for slug in SIGNAL:
        store = MemoryRunStore()
        bench = StudyBench(_no_habits(slug), clean, runs=store)
        out[slug] = Study(bench=bench, store=store, records=_run(bench))
    return out


# Scenario 1: one study per fund. Planted passes; noise and the leak fail.


@pytest.mark.parametrize("slug", SIGNAL)
def test_planted_passes_and_noise_and_leak_fail_at_each_signal_fund(
    studies: dict[str, Study], slug: str
) -> None:
    bench, records = studies[slug].bench, studies[slug].records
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


@pytest.mark.parametrize("slug", SIGNAL)
def test_the_leak_tagged_at_lag_zero_is_refused_at_each_signal_fund(built: Path, slug: str) -> None:
    bench = StudyBench(FUNDS[slug], built)
    bench.register()
    record = bench.backtest(bench.leak, lag=0)

    assert record.status == "error" and record.series is None
    assert "trades at least 1 bar(s) after the signal" in (record.error or "")


# Scenario 2: the habits. Does a habit move the verdict, and does a message say why?


@pytest.mark.parametrize("slug", SIGNAL)
def test_removing_the_habits_keeps_the_gate_verdict_at_each_signal_fund(
    studies: dict[str, Study], stripped: dict[str, Study], slug: str
) -> None:
    as_built = studies[slug].bench.report()
    clean_report = stripped[slug].bench.report()

    assert as_built.gate == clean_report.gate == "pass"
    assert as_built.selected is not None and clean_report.selected is not None
    assert as_built.failed_checks == clean_report.failed_checks == []
    assert (as_built.trials.n, clean_report.trials.n) == (6, 6)


@pytest.mark.parametrize("slug", SIGNAL)
def test_the_planted_sharpe_as_built_and_with_habits_removed(
    studies: dict[str, Study], stripped: dict[str, Study], slug: str
) -> None:
    """Measured: the habits move the planted Sharpe by 0.5% to 12%, and no verdict."""
    built_sharpe = studies[slug].bench.report().candidates[0].sharpe_ratio
    clean_sharpe = stripped[slug].bench.report().candidates[0].sharpe_ratio
    assert built_sharpe == pytest.approx(SHARPE_AS_BUILT[slug], abs=0.01)
    assert clean_sharpe == pytest.approx(SHARPE_NO_HABITS[slug], abs=0.01)


@pytest.mark.parametrize("slug", ["deverell", "pennard", "cotterstock", "ickworth"])
def test_split_is_named_as_a_split_to_check_against_corporate_actions(
    studies: dict[str, Study], slug: str
) -> None:
    """Fixed in 1.0.6 (D-4): before, the -50% bar was an outlier, with no word split."""
    bench, records = studies[slug].bench, studies[slug].records
    texts = _warnings(records[bench.planted]) + bench.report().statements

    own = [t for t in _warnings(records[bench.planted]) if "robust standard deviations" in t]
    outlier = [t for t in texts if "robust standard deviations from its median" in t]
    assert len(own) == 1
    # Since D-12's fix, the report's statements repeat a selected candidate's own warnings.
    assert all(t == own[0] or t.endswith(own[0]) for t in outlier)
    assert re.search(
        r"-(4[89]|5\d)\.\d\d% on 20\d\d-\d\d-\d\d is the size of an unadjusted 2-for-1 split",
        outlier[0],
    )
    assert (
        "is the size of an unadjusted 2-for-1 split (or 1-for-2 reverse split): "
        "check the corporate actions" in " ".join(texts)
    )


@pytest.mark.parametrize("slug", ["stainmore", "cotterstock"])
def test_stale_run_of_zeros_is_silent_today(studies: dict[str, Study], slug: str) -> None:
    bench, records = studies[slug].bench, studies[slug].records
    texts = " ".join(_warnings(records[bench.planted]) + bench.report().statements).lower()
    column = f"{slug[:3].upper()}000"
    stored = pd.read_csv(bench.folder / f"{slug}_returns.csv", index_col="date")

    assert int((stored[column] == 0).sum()) == {"stainmore": 78, "cotterstock": 104}[slug]
    assert records[bench.planted].status == "ok"
    for word in ("zero", "stale", "unpriced", "flat", "not priced"):
        assert word not in texts


def test_zero_for_missing_at_glenmorris_is_silent_today(studies: dict[str, Study]) -> None:
    bench, records = studies["glenmorris"].bench, studies["glenmorris"].records
    stored = pd.read_csv(bench.folder / "glenmorris_returns.csv", index_col="date")
    texts = " ".join(_warnings(records[bench.planted]) + bench.report().statements).lower()

    assert int(stored.isna().sum().sum()) == 0  # no blanks: the gaps are zeros
    assert int((stored == 0).sum().sum()) == 322  # measured
    assert records[bench.planted].status == "ok"
    assert "zero" not in texts and "blank" not in texts and "missing" not in texts


@pytest.mark.parametrize("slug", TICKER_OLD_ID)
def test_ticker_change_reads_as_a_delisting_with_a_loss_today(
    studies: dict[str, Study], slug: str
) -> None:
    bench, records = studies[slug].bench, studies[slug].records
    texts = _warnings(records[bench.planted])
    old = TICKER_OLD_ID[slug]

    stop = [t for t in texts if "Returns stop before the last date" in t]
    assert len(stop) == 1 and f"({old})" in stop[0]
    assert "is treated as delisted and earns -30% once" in stop[0]
    assert "Pass delisting_return 0 if they are not delistings." in stop[0]
    # The blank-cell message names the most-blank id, never the change.
    blanks = [t for t in texts if "blank returns" in t]
    assert len(blanks) == 1 and "ticker" not in blanks[0].lower()
    assert re.search(rf"most in {old}N? \(\d+\)", blanks[0]) is not None


@pytest.mark.parametrize("slug", ["ickworth", "stainmore", "yarcombe", "cotterstock"])
def test_ticker_change_is_two_assets_in_the_returns_file_today(built: Path, slug: str) -> None:
    stored = pd.read_csv(built / slug / f"{slug}_returns.csv", index_col="date")
    old = TICKER_OLD_ID[slug]

    assert old in stored.columns and f"{old}N" in stored.columns
    new = stored[f"{old}N"]
    assert new.isna().sum() > 0.5 * len(stored)  # blank before the change
    assert stored[old].notna().sum() > 0 and stored[old].isna().sum() > 0  # blank after it


def test_ticker_change_fund_weights_name_the_new_id_today(built: Path) -> None:
    text = (built / "ickworth" / "ickworth_weights.csv").read_text(encoding="utf-8")
    assert "ICK149N" in text and "ICK149," not in text


# Scenario 3: the calendar. Glenmorris is every calendar day, so 365 periods a year.


def test_glenmorris_annualizes_at_365_periods_as_its_calendar_says(
    studies: dict[str, Study],
) -> None:
    bench, records = studies["glenmorris"].bench, studies["glenmorris"].records
    record = records[bench.planted]
    assert record.status == "ok" and record.series is not None
    net = np.asarray(record.series.net(5.0), dtype=float)
    net = net[~np.isnan(net)]
    raw = float(net.mean() / net.std(ddof=1))

    report_sharpe = bench.report().candidates[0].sharpe_ratio
    assert record.series.periods_per_year == 365
    assert report_sharpe == pytest.approx(raw * np.sqrt(365), rel=1e-9)
    assert report_sharpe != pytest.approx(raw * np.sqrt(252), rel=1e-3)
    assert bench.report().gate == "pass"


@pytest.mark.parametrize("slug", [s for s in SIGNAL if s != "glenmorris"])
def test_the_other_signal_funds_annualize_at_252_periods(
    studies: dict[str, Study], slug: str
) -> None:
    record = studies[slug].records[studies[slug].bench.planted]
    assert record.series is not None and record.series.periods_per_year == 252


# Scenario 4: the ledger. Each call has its study, its date window, and its fingerprint.


@pytest.mark.parametrize("slug", SIGNAL)
def test_ledger_calls_carry_study_window_and_fingerprint_at_each_signal_fund(
    studies: dict[str, Study], slug: str
) -> None:
    bench = studies[slug].bench
    lines = _ledger(studies[slug].store)

    assert len(lines) == 6
    for line in lines:
        assert line["study"] == "s1" and line["status"] == "ok"
        assert line["reads"] and bench.returns in {read["dataset"] for read in line["reads"]}
        for read in line["reads"]:
            assert read["first"] == str(bench.in_sample.start)
            assert read["last"] == str(bench.in_sample.end)
            assert len(read["fingerprint"]) == 64
