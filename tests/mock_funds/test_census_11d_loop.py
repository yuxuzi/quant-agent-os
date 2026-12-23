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
import census_build  # type: ignore[import-not-found]  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}

from census_study import StudyBench  # type: ignore[import-not-found]  # noqa: E402

from quant_agent_os.runs import MemoryRunStore  # noqa: E402
from quant_agent_os.runs.export import audit_lines  # noqa: E402
from quant_agent_os.runtime import ToolCallRecord  # noqa: E402
from quant_analytics.selection import candidate_hash  # noqa: E402

SIGNAL = ("aldwincle", "fotheringhay", "kersey", "polperro", "wendens", "alfriston", "buckden")
# This round's habits; the study-side clean version removes these and nothing else.
HABITS = {"reverse_split", "ticker_chain", "ticker_overlap", "holiday_zeros", "restated_row"}
# Measured. Planted Sharpe as built, and with this round's habits removed (polperro also without
# its fat finger, which refuses the whole study; see test_polperro_fat_finger_...).
SHARPE_AS_BUILT = {
    "aldwincle": 22.7546,  # 21.3033 before C-8: ALD022's blank last row was charged -30%
    "fotheringhay": 26.1914,
    "kersey": 27.9487,
    "polperro": 17.9545,
    "wendens": 6.0041,
    "alfriston": 9.5280,
    "buckden": 20.4966,
}
SHARPE_NO_HABITS = {
    "aldwincle": 24.3210,  # 23.2087 before C-8
    "fotheringhay": 26.2741,
    "kersey": 28.1396,
    "polperro": 19.1087,
    "wendens": 26.8724,
    "alfriston": 9.5280,
    "buckden": 18.8868,
}


@dataclass
class Study:
    """One signal fund's bench, its run store, and the six calls of its study."""

    bench: StudyBench
    store: MemoryRunStore
    records: dict[str, ToolCallRecord]


def _study_spec(slug: str) -> Any:
    """The fund as the study runs it: polperro's fat finger removed, or it refuses every call."""
    spec = FUNDS[slug]
    if slug == "polperro":
        return replace(spec, quirks=tuple(q for q in spec.quirks if q != "outlier"))
    return spec


def _clean_spec(slug: str) -> Any:
    """The study's spec with this round's habits removed from the generator."""
    spec = _study_spec(slug)
    return replace(spec, quirks=tuple(q for q in spec.quirks if q not in HABITS))


def _run(bench: StudyBench) -> dict[str, ToolCallRecord]:
    """Register the contract and run every candidate at the defaults."""
    bench.register()
    return {signal: bench.backtest(signal) for signal in [bench.planted, *bench.noise, bench.leak]}


def _texts(record: ToolCallRecord, bench: StudyBench) -> str:
    output: dict[str, Any] = record.output or {}
    warnings = [str(text) for text in output.get("warnings", [])]
    return " ".join(warnings + bench.report().statements)


def _ledger(store: MemoryRunStore) -> list[dict[str, Any]]:
    start = datetime(2000, 1, 1, tzinfo=UTC)
    end = datetime.now(UTC) + timedelta(days=1)
    return [line for line in audit_lines(store, start, end) if line["type"] == "call"]


def _planted_sharpe(bench: StudyBench) -> Any:
    return next(c for c in bench.report().candidates if c.signal == bench.planted)


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The seven signal funds as the study runs them (habits present)."""
    root = tmp_path_factory.mktemp("census-11d-loop")
    for slug in SIGNAL:
        census_build.build_fund(_study_spec(slug), root)
    return root


@pytest.fixture(scope="module")
def clean(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The seven signal funds with this round's habits removed from the generator."""
    root = tmp_path_factory.mktemp("census-11d-loop-clean")
    for slug in SIGNAL:
        census_build.build_fund(_clean_spec(slug), root)
    return root


@pytest.fixture(scope="module")
def studies(built: Path) -> dict[str, Study]:
    """One study per signal fund, run once, each with its own run store."""
    out: dict[str, Study] = {}
    for slug in SIGNAL:
        store = MemoryRunStore()
        bench = StudyBench(_study_spec(slug), built, runs=store)
        out[slug] = Study(bench=bench, store=store, records=_run(bench))
    return out


@pytest.fixture(scope="module")
def stripped(clean: Path) -> dict[str, Study]:
    """One study per signal fund with this round's habits removed, run once."""
    out: dict[str, Study] = {}
    for slug in SIGNAL:
        store = MemoryRunStore()
        bench = StudyBench(_clean_spec(slug), clean, runs=store)
        out[slug] = Study(bench=bench, store=store, records=_run(bench))
    return out


@pytest.fixture(scope="module")
def restated_only(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Buckden with its restated row removed and its overlap kept: isolates the restatement."""
    root = tmp_path_factory.mktemp("census-11d-loop-restated")
    spec = FUNDS["buckden"]
    census_build.build_fund(
        replace(spec, quirks=tuple(q for q in spec.quirks if q != "restated_row")), root
    )
    return root


@pytest.fixture(scope="module")
def full_polperro(tmp_path_factory: pytest.TempPathFactory) -> StudyBench:
    """Polperro as the census ships it, fat finger included."""
    root = tmp_path_factory.mktemp("census-11d-loop-polperro")
    bench = StudyBench(FUNDS["polperro"], root, runs=MemoryRunStore())
    bench.register()
    return bench


# Scenario 1: one study per signal fund. Planted passes; noise and the leak fail.


@pytest.mark.parametrize("slug", [s for s in SIGNAL if s != "wendens"])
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
    assert all(c.confidence is not None and c.confidence < 0.01 for c in others)


@pytest.mark.parametrize("slug", SIGNAL)
def test_planted_sharpe_as_built_and_with_habits_removed(
    studies: dict[str, Study], stripped: dict[str, Study], slug: str
) -> None:
    """Measured: the habits move the planted Sharpe by 0% to 78%; see the findings table."""
    assert _planted_sharpe(studies[slug].bench).sharpe_ratio == pytest.approx(
        SHARPE_AS_BUILT[slug], abs=0.0001
    )
    assert _planted_sharpe(stripped[slug].bench).sharpe_ratio == pytest.approx(
        SHARPE_NO_HABITS[slug], abs=0.0001
    )


# Scenario 2: the habits. Does a habit move the verdict, and does a message say why?


def test_wendens_reverse_split_flips_the_gate_to_fail_today(
    studies: dict[str, Study], stripped: dict[str, Study]
) -> None:
    """A +900% bar fails the planted candidate's DSR; the statement names no data cause."""
    as_built = studies["wendens"].bench.report()
    clean_report = stripped["wendens"].bench.report()

    assert as_built.gate == "fail" and as_built.selected is None
    assert as_built.failed_checks == []  # the check that fails is per candidate
    assert _planted_sharpe(studies["wendens"].bench).confidence == pytest.approx(0.7833, abs=0.0001)
    assert clean_report.gate == "pass" and clean_report.selected is not None
    assert "fails: dsr_at_bar" in " ".join(as_built.statements)
    assert "split" not in " ".join(as_built.statements).lower()


def test_wendens_reverse_split_is_named_as_a_split_in_every_text(
    studies: dict[str, Study],
) -> None:
    """Fixed in 1.0.7 (R-6): the outlier text names WEN002 at +906.89% as a 1-for-10 split."""
    bench, records = studies["wendens"].bench, studies["wendens"].records
    texts = _texts(records[bench.planted], bench)
    outlier = [t for t in texts.split(". ") if "robust standard deviations" in t]

    assert len(outlier) == 1
    assert "WEN002 has 1 return(s) more than 40 robust standard deviations" in outlier[0]
    assert "906.89% on 2022-12-15 is the size of an unadjusted 10-for-1 split" in outlier[0]
    assert "a percent among fractions" not in outlier[0]


def test_aldwincle_ticker_chain_reads_as_two_delistings_and_moves_the_sharpe_today(
    built: Path, studies: dict[str, Study]
) -> None:
    """Two ids stop early, each 'treated as delisted and earns -30% once'; it moves Sharpe.

    A third, ALD022, is blank only on the last row: a late report since C-8, not a delisting.
    """
    bench, records = studies["aldwincle"].bench, studies["aldwincle"].records
    texts = _warnings_of(records[bench.planted])
    stop = [t for t in texts if "Returns stop before the last date" in t]

    assert len(stop) == 1
    assert "for 2 instruments (ALD039, ALD039N)" in stop[0]
    assert any("ALD022" in t and "a late report" in t for t in texts)
    assert "is treated as delisted and earns -30% once" in stop[0]
    # A separate bench, so the study's six counted calls stay six.
    probe = StudyBench(_study_spec("aldwincle"), built, runs=MemoryRunStore())
    probe.register()
    no_delisting = probe.backtest(probe.planted, delisting_return=0)
    assert no_delisting.status == "ok", no_delisting.error
    assert no_delisting.series is not None
    shifted = _planted_sharpe_of(probe, no_delisting)
    assert shifted == pytest.approx(24.1336, abs=0.0001)
    assert shifted / SHARPE_AS_BUILT["aldwincle"] - 1 == pytest.approx(0.0606, abs=0.001)


@pytest.mark.parametrize("slug", ["fotheringhay", "buckden"])
def test_ticker_overlap_prices_both_ids_for_three_periods_and_is_silent_today(
    built: Path, studies: dict[str, Study], slug: str
) -> None:
    bench, records = studies[slug].bench, studies[slug].records
    old = {"fotheringhay": "FOT046", "buckden": "BUC031"}[slug]
    returns = pd.read_csv(built / slug / f"{slug}_returns.csv", index_col="date")
    both = returns[[old, f"{old}N"]].dropna()
    texts = _texts(records[bench.planted], bench).lower()

    assert len(both) == 3 and bool((both[old] == both[f"{old}N"]).all())
    assert "overlap" not in texts and "both" not in texts and "same return" not in texts


def test_ticker_overlap_moves_buckdens_sharpe_by_eight_percent_with_no_verdict_change_today(
    studies: dict[str, Study], stripped: dict[str, Study]
) -> None:
    as_built = _planted_sharpe(studies["buckden"].bench).sharpe_ratio
    clean_sharpe = _planted_sharpe(stripped["buckden"].bench).sharpe_ratio
    assert as_built / clean_sharpe - 1 == pytest.approx(0.0852, abs=0.001)
    assert studies["buckden"].bench.report().gate == stripped["buckden"].bench.report().gate
    assert _planted_sharpe(studies["fotheringhay"].bench).sharpe_ratio / SHARPE_NO_HABITS[
        "fotheringhay"
    ] - 1 == pytest.approx(-0.0031, abs=0.0005)


def test_holiday_zeros_at_kersey_are_true_zeros_and_are_not_named_today(
    built: Path, studies: dict[str, Study], stripped: dict[str, Study]
) -> None:
    bench, records = studies["kersey"].bench, studies["kersey"].records
    returns = pd.read_csv(built / "kersey" / "kersey_returns.csv", index_col="date")
    zero_columns = [c for c in returns.columns if (returns[c] == 0).any()]
    texts = _texts(records[bench.planted], bench).lower()

    assert int((returns == 0).sum().sum()) == 1020
    # The first third of the 46 assets trade in Tokyo: the zeros sit in those columns.
    assert set(zero_columns) <= set(returns.columns[:15])
    assert "zero" not in texts and "missing" not in texts
    assert studies["kersey"].bench.report().gate == "pass"
    assert stripped["kersey"].bench.report().gate == "pass"


def test_restated_row_at_buckden_never_reaches_the_study_today(
    built: Path, restated_only: Path, studies: dict[str, Study]
) -> None:
    """The restatement is in the NAV file, which the study does not read: returns are identical."""
    with_row = pd.read_csv(built / "buckden" / "buckden_returns.csv", index_col="date")
    without = pd.read_csv(restated_only / "buckden" / "buckden_returns.csv", index_col="date")
    nav = pd.read_csv(built / "buckden" / "buckden_nav.csv")

    pd.testing.assert_frame_equal(with_row, without)
    assert int(nav.iloc[:, 0].duplicated().sum()) == 1  # the repeated date, in NAV only
    spec = replace(
        FUNDS["buckden"], quirks=tuple(q for q in FUNDS["buckden"].quirks if q != "restated_row")
    )
    bench = StudyBench(spec, restated_only, runs=MemoryRunStore())
    records = _run(bench)
    assert records[bench.planted].status == "ok"
    assert _planted_sharpe(bench).sharpe_ratio == pytest.approx(
        SHARPE_AS_BUILT["buckden"], abs=0.0001
    )
    assert _planted_sharpe(studies["buckden"].bench).sharpe_ratio == pytest.approx(
        _planted_sharpe(bench).sharpe_ratio, abs=1e-12
    )


# Scenario 3: the calendar. Alfriston is weekly (52); Polperro is every calendar day (365).


def test_alfriston_weekly_sharpe_is_annualized_with_52_periods(studies: dict[str, Study]) -> None:
    bench, records = studies["alfriston"].bench, studies["alfriston"].records
    record = records[bench.planted]
    assert record.series is not None and record.series.periods_per_year == 52
    net = np.asarray(record.series.net(5.0), dtype=float)
    net = net[~np.isnan(net)]
    raw = float(net.mean() / net.std(ddof=1))
    sharpe = _planted_sharpe(bench).sharpe_ratio
    assert sharpe == pytest.approx(raw * np.sqrt(52), rel=1e-9)
    assert sharpe != pytest.approx(raw * np.sqrt(252), rel=1e-3)


def test_polperro_calendar_sharpe_is_annualized_with_365_periods(studies: dict[str, Study]) -> None:
    bench, records = studies["polperro"].bench, studies["polperro"].records
    record = records[bench.planted]
    assert record.series is not None and record.series.periods_per_year == 365
    net = np.asarray(record.series.net(5.0), dtype=float)
    net = net[~np.isnan(net)]
    raw = float(net.mean() / net.std(ddof=1))
    sharpe = _planted_sharpe(bench).sharpe_ratio
    assert sharpe == pytest.approx(raw * np.sqrt(365), rel=1e-9)
    assert sharpe != pytest.approx(raw * np.sqrt(252), rel=1e-3)


def test_polperro_fat_finger_refuses_every_candidate_today(full_polperro: StudyBench) -> None:
    """One 100-times value refuses all six calls: the study cannot drop one instrument."""
    bench = full_polperro
    records = {x: bench.backtest(x) for x in [bench.planted, *bench.noise, bench.leak]}
    report = bench.report()

    assert all(r.status == "error" and r.series is None for r in records.values())
    error = records[bench.planted].error or ""
    assert "'POL010' has -1.53644 on 2024-11-30" in error
    assert "far outside the rest of the series: a typo" in error  # 1.0.7, R-10
    assert report.gate == "fail" and report.selected is None
    assert report.failed_checks == ["a_candidate_has_a_series"]


# Scenario 4: the ledger. Each call has its study, its window, and a fingerprint of its data.


@pytest.mark.parametrize("slug", SIGNAL)
def test_ledger_calls_carry_study_window_and_fingerprint_at_each_signal_fund(
    studies: dict[str, Study], slug: str
) -> None:
    bench = studies[slug].bench
    lines = _ledger(studies[slug].store)

    assert len(lines) == 6
    for line in lines:
        assert line["study"] == "s1" and line["status"] == "ok"
        assert bench.returns in {read["dataset"] for read in line["reads"]}
        for read in line["reads"]:
            assert read["first"] == str(bench.in_sample.start)
            assert read["last"] == str(bench.in_sample.end)
            assert len(read["fingerprint"]) == 64


def test_ledger_fingerprint_follows_the_returns_data_today(
    studies: dict[str, Study], stripped: dict[str, Study]
) -> None:
    def returns_print(study: Study) -> str:
        line = _ledger(study.store)[0]
        return str(
            next(r["fingerprint"] for r in line["reads"] if r["dataset"] == study.bench.returns)
        )

    assert returns_print(studies["alfriston"]) == returns_print(stripped["alfriston"])
    assert returns_print(studies["aldwincle"]) != returns_print(stripped["aldwincle"])


def _warnings_of(record: ToolCallRecord) -> list[str]:
    output: dict[str, Any] = record.output or {}
    return [str(text) for text in output.get("warnings", [])]


def _planted_sharpe_of(bench: StudyBench, record: ToolCallRecord) -> float:
    """The planted candidate's Sharpe from a single call, net of the contract's costs."""
    net = np.asarray(record.series.net(5.0), dtype=float)  # type: ignore[union-attr]
    net = net[~np.isnan(net)]
    ppy = record.series.periods_per_year  # type: ignore[union-attr]
    return float(net.mean() / net.std(ddof=1) * np.sqrt(ppy))
