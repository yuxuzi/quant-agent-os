"""Round 4: Corvane's morning data-quality job and its notices, offline on the generated data.

The job reads the generated estate through the store and the vendor files. Each test runs it on
that estate, or on a copy with one planted defect. The Discord channel's transport is a fake, and
an autouse fixture makes any attempt to open a network connection fail the test.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import urllib.request
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "corvane"
for sub in ("facility/warehouse", "site"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

import corvane_quality as job  # noqa: E402
from build_corvane import build  # noqa: E402
from corvane_store import connect  # noqa: E402

from quant_toolbox.data import Table, load_config  # noqa: E402
from quant_toolbox.notify import FileChannel, Notice, Notifier, Severity  # noqa: E402
from quant_toolbox.quality import Finding, QualityConfig, run_checks  # noqa: E402
from quant_toolbox.testing import assert_channel_contract  # noqa: E402

AS_OF = dt.date(2026, 6, 4)  # the business date the generated feed reaches
WEBHOOK = "https://discord.example.test/api/webhooks/corvane/fake-token"
FUND_CONFIG = load_config(job.CONFIG, QualityConfig)
# The toolbox defaults on the same subjects; 126 before the follow-up, 87 before 1.1 step 2 named
# the spin-off's new listing (late_start) and the acquired company's end (early_end), each on its
# prices and its returns.
NAIVE_ALARMS = 91
SWF_BREACHES = 10  # the planted SMA_SWF_C cap breaches (known_answers.json)
EXCLUDED_DAYS = tuple(
    dt.date.fromisoformat(day) for day in ("2026-03-12", "2026-03-13", "2026-03-16", "2026-03-17")
)


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any attempt to open a network connection fails the test."""

    def refuse(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("the test tried to open a network connection")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)


@pytest.fixture(scope="module")
def estate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("corvane-round4") / "estate"
    build(path)
    return path


@pytest.fixture(scope="module")
def known(estate: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((estate / "known_answers.json").read_text())
    return loaded


@pytest.fixture(scope="module")
def inputs(estate: Path) -> job.Inputs:
    connection = connect({"CORVANE_SQL_URL": f"estate://{estate}"})
    return job.load_inputs(connection, estate / "s3" / "corvane-raw" / "raw" / "vendor-benchmark")


# ===== helpers ===================================================================================


def _subject(inputs: job.Inputs, name: str) -> Any:
    """The subject the job builds for ``name``."""
    for subject, _ in job.plan(inputs, AS_OF):
        if subject.name == name:
            return subject
    raise KeyError(name)


def _subject_of(finding: Finding) -> str:
    """The subject a finding names: the message's first word, before its colon."""
    return finding.message.split(":", 1)[0]


def _with_values(table: Table, edits: list[tuple[int, str, float]]) -> Table:
    """A copy of ``table`` with (row, column, value) edits."""
    values = np.array(table.values, dtype=np.float64, copy=True)
    for row, column, value in edits:
        values[row, table.columns.index(column)] = value
    return Table(list(table.dates), list(table.columns), values)


def _scaled_row(table: Table, row: int, factor: float) -> list[tuple[int, str, float]]:
    """Edits that multiply every value on one row by ``factor``."""
    return [
        (row, column, float(table.values[row, number]) * factor)
        for number, column in enumerate(table.columns)
    ]


def _argv(estate: Path, outbox: Path) -> list[str]:
    vendor = estate / "s3" / "corvane-raw" / "raw" / "vendor-benchmark"
    return ["--as-of", AS_OF.isoformat(), "--vendor-dir", str(vendor), "--outbox", str(outbox)]


def _environ(estate: Path) -> dict[str, str]:
    return {"CORVANE_SQL_URL": f"estate://{estate}", "CORVANE_DISCORD_WEBHOOK": WEBHOOK}


def _days(*iso: str) -> tuple[dt.date, ...]:
    return tuple(dt.date.fromisoformat(day) for day in iso)


# ===== the generated estate ======================================================================


def test_the_estate_leaves_exactly_the_known_findings(inputs: job.Inputs) -> None:
    assessment = job.assess(inputs, AS_OF, FUND_CONFIG)

    # Five corporate-action findings are explained: the split and two price mismatches on prices
    # and returns, and the delisting's late value on each of prices and returns.
    assert assessment.explained == 5
    remaining = sorted(
        (f.check, _subject_of(f), f.column, tuple(f.dates))
        for f in assessment.report.findings
        if f.check != "position_limits"
    )
    assert remaining == [
        ("excluded_holdings", "weights_sma_fnd_b", "US0301", EXCLUDED_DAYS),
        ("excluded_holdings", "weights_sma_swf_c", "US0301", EXCLUDED_DAYS),
        ("outliers", "returns", "US0026", _days("2026-04-06")),
    ]


def test_position_cap_breaches_are_the_generators_planted_breaches(
    inputs: job.Inputs, known: dict[str, Any]
) -> None:
    assessment = job.assess(inputs, AS_OF, FUND_CONFIG)
    planted = {
        (breach["security_id"], dt.date.fromisoformat(breach["date"]))
        for breach in known["breaches"]["SMA_SWF_C"]
        if breach["kind"] == "max_position"
    }
    found = {
        (f.column, day)
        for f in assessment.report.findings
        if f.check == "position_limits"
        for day in f.dates
    }
    assert len(planted) == SWF_BREACHES
    assert found == planted


def test_mandate_exclusions_are_the_generators_planted_breaches(
    inputs: job.Inputs, known: dict[str, Any]
) -> None:
    assessment = job.assess(inputs, AS_OF, FUND_CONFIG)
    for account, dataset in (
        ("SMA_FND_B", "weights_sma_fnd_b"),
        ("SMA_SWF_C", "weights_sma_swf_c"),
    ):
        planted = {
            (breach["security_id"], dt.date.fromisoformat(breach["date"]))
            for breach in known["breaches"][account]
            if breach["kind"] == "excluded"
        }
        found = {
            (f.column, day)
            for f in assessment.report.findings
            if f.check == "excluded_holdings" and _subject_of(f) == dataset
            for day in f.dates
        }
        assert planted and found == planted


def test_the_explanation_removes_five_expected_findings_and_nothing_else(
    inputs: job.Inputs, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(job, "explain", lambda findings, actions, as_of: (list(findings), 0))
    raw = job.assess(inputs, AS_OF, FUND_CONFIG)
    assert sorted(
        f.check
        for f in raw.report.findings
        if f.check in ("late", "split_like", "price_return_mismatch")
    ) == [
        "late",
        "late",
        "price_return_mismatch",
        "price_return_mismatch",
        "split_like",
    ]
    assert len(raw.report.findings) == 10


def test_the_toolbox_defaults_on_the_same_data_raise_many_more_alarms(inputs: job.Inputs) -> None:
    alarms = 0
    for subject, _ in job.plan(inputs, AS_OF):
        alarms += len(run_checks(subject, config=QualityConfig()).findings)
    assert alarms == NAIVE_ALARMS


# ===== planted defects ===========================================================================


def test_a_planted_unadjusted_split_is_caught_on_prices_and_returns(inputs: job.Inputs) -> None:
    day = inputs.prices.dates[60]
    column = inputs.prices.columns.index("DE0001")
    before = float(inputs.prices.values[59, column])
    after = float(inputs.prices.values[60, column])
    # A 2-for-1 split with an exact 0.5 ratio on the day, and no corporate action recorded for it.
    # The later prices are scaled by the same factor, so their returns do not change.
    factor = 0.5 * before / after
    edits = [
        (row, "DE0001", float(inputs.prices.values[row, column]) * factor)
        for row in range(60, len(inputs.prices.dates))
    ]
    planted = replace(inputs, prices=_with_values(inputs.prices, edits))

    assessment = job.assess(planted, AS_OF, FUND_CONFIG)

    found = {
        (f.check, _subject_of(f), f.column) for f in assessment.report.findings if day in f.dates
    }
    assert ("split_like", "prices", "DE0001") in found
    assert ("price_return_mismatch", "returns", "DE0001") in found


def test_a_benchmark_that_does_not_sum_to_one_is_caught(inputs: job.Inputs) -> None:
    table = inputs.benchmarks["bench_w_bm_us300"]
    day = table.dates[10]  # not a rebalance date, so the vendor reference is not involved
    edited = _with_values(table, _scaled_row(table, 10, 0.98))
    planted = replace(inputs, benchmarks={**inputs.benchmarks, "bench_w_bm_us300": edited})

    assessment = job.assess(planted, AS_OF, FUND_CONFIG)

    sums = [
        (_subject_of(f), f.severity, tuple(f.dates))
        for f in assessment.report.findings
        if f.check == "weights_sum_to_one"
    ]
    assert sums == [("bench_w_bm_us300", Severity.ERROR, (day,))]


def test_a_weight_above_the_pension_cap_and_a_negative_weight_are_caught(
    inputs: job.Inputs,
) -> None:
    pension = inputs.holdings["weights_sma_pen_a"]
    gq = inputs.holdings["weights_gq"]
    planted = replace(
        inputs,
        holdings={
            **inputs.holdings,
            "weights_sma_pen_a": _with_values(pension, [(4, "US0002", 0.08)]),
            "weights_gq": _with_values(gq, [(5, "DE0001", -0.01)]),
        },
    )

    assessment = job.assess(planted, AS_OF, FUND_CONFIG)

    found = {
        (_subject_of(f), f.column, day)
        for f in assessment.report.findings
        if f.check == "position_limits"
        for day in f.dates
    }
    assert ("weights_sma_pen_a", "US0002", pension.dates[4]) in found
    assert ("weights_gq", "DE0001", gq.dates[5]) in found


def test_a_short_that_nets_out_is_caught_by_the_gross_limit_for_the_long_only_book(
    inputs: job.Inputs,
) -> None:
    # A 1% short in one name, offset by 1% more long in another: net exposure stays at 1, gross
    # rises to 1.02. Net-only checks miss it; the long-only gross limit (1) does not.
    gq = inputs.holdings["weights_gq"]
    old_short_name = float(gq.values[3, gq.columns.index("DE0001")])
    other = float(gq.values[3, gq.columns.index("DE0002")])
    edits = [
        (3, "DE0001", -0.01),  # a 1% short
        (3, "DE0002", other + old_short_name + 0.01),  # the long side makes up the difference
    ]
    planted = replace(inputs, holdings={**inputs.holdings, "weights_gq": _with_values(gq, edits)})

    fund = job.assess(planted, AS_OF, FUND_CONFIG)
    toolbox = job.assess(planted, AS_OF, QualityConfig())  # the toolbox's gross limit of 2

    gross = [f for f in fund.report.findings if f.check == "leverage"]
    assert [(f.message.split(" ")[0], tuple(f.dates)) for f in gross] == [
        ("weights_gq:", (gq.dates[3],))
    ]
    assert "gross" in gross[0].message
    assert [f for f in toolbox.report.findings if f.check == "leverage"] == []
    # The long-only check names the negative weight on the same date, whatever the limits.
    negative = [
        (f.column, tuple(f.dates))
        for f in fund.report.findings
        if f.check == "position_limits" and _subject_of(f) == "weights_gq"
    ]
    assert negative == [("DE0001", (gq.dates[3],))]


def test_a_second_source_that_disagrees_on_a_rebalance_date_is_caught(inputs: job.Inputs) -> None:
    vendor = inputs.vendor["bench_w_bm_us300"]
    day = vendor.dates[1]
    column = next(name for name in vendor.columns if vendor.column(name)[1] > 0)
    shifted = vendor.column(column)[1] + 0.001
    edited = _with_values(vendor, [(1, column, shifted)])
    planted = replace(inputs, vendor={**inputs.vendor, "bench_w_bm_us300": edited})

    assessment = job.assess(planted, AS_OF, FUND_CONFIG)

    found = [
        (f.column, tuple(f.dates))
        for f in assessment.report.findings
        if f.check == "source_mismatch"
    ]
    assert found == [(column, (day,))]


def test_the_vendor_and_internal_benchmarks_agree_on_the_generated_estate(
    inputs: job.Inputs,
) -> None:
    assessment = job.assess(inputs, AS_OF, FUND_CONFIG)
    assert [f for f in assessment.report.findings if f.check == "source_mismatch"] == []


# ===== the job's run, notices and muting =========================================================


def test_the_job_sends_one_notice_and_mutes_its_repeat(estate: Path, tmp_path: Path) -> None:
    outbox = tmp_path / "outbox"
    posts: list[tuple[str, bytes]] = []

    def transport(url: str, body: bytes) -> None:
        posts.append((url, body))

    assert job.main(_argv(estate, outbox), environ=_environ(estate), transport=transport) == 0
    assert job.main(_argv(estate, outbox), environ=_environ(estate), transport=transport) == 0

    assert [url for url, _ in posts] == [WEBHOOK]  # the repeat is muted on both channels
    notices = (outbox / "notices.jsonl").read_text().splitlines()
    assert len(notices) == 1
    assert json.loads(notices[0])["severity"] == "error"
    assert len(json.loads((outbox / "notifier-state.json").read_text())) == 2


def test_a_new_problem_set_has_a_new_key_and_a_mute_expires(
    tmp_path: Path, inputs: job.Inputs
) -> None:
    first = job.assess(inputs, AS_OF, FUND_CONFIG).report.to_notice(source="job")
    table = inputs.benchmarks["bench_w_bm_us300"]
    planted = replace(
        inputs,
        benchmarks={
            **inputs.benchmarks,
            "bench_w_bm_us300": _with_values(table, _scaled_row(table, 10, 0.98)),
        },
    )
    second = job.assess(planted, AS_OF, FUND_CONFIG).report.to_notice(source="job")
    assert first.key != second.key

    start = dt.datetime(2026, 12, 1, 6, 0, tzinfo=dt.UTC)
    clock = [start]
    notifier = Notifier(
        [FileChannel(tmp_path / "notices.jsonl")],
        mute_repeats_for=job.MUTE_FOR,
        state=tmp_path / "state.json",
        clock=lambda: clock[0],
    )
    assert [d.status for d in notifier.notify(first)] == ["sent"]
    assert [d.status for d in notifier.notify(first)] == ["muted"]
    clock[0] = start + dt.timedelta(hours=21)
    assert [d.status for d in notifier.notify(first)] == ["sent"]


def test_a_failing_channel_is_recorded_not_raised(
    estate: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(url: str, body: bytes) -> None:
        raise OSError(f"could not reach {url}")

    code = job.main(_argv(estate, tmp_path / "outbox"), environ=_environ(estate), transport=broken)

    printed = capsys.readouterr().out
    assert code == 0
    assert "discord: failed (OSError: could not reach ***)" in printed
    assert WEBHOOK not in printed  # the webhook is a secret, removed from the recorded error
    assert "file: sent" in printed  # the other channel still gets the notice


def test_the_fund_discord_channel_meets_the_notify_contract() -> None:
    def ok(url: str, body: bytes) -> None:
        return None

    def refuse(url: str, body: bytes) -> None:
        raise OSError("connection refused")

    assert_channel_contract(
        lambda: job.DiscordWebhook(WEBHOOK, transport=ok),
        broken=lambda: job.DiscordWebhook(WEBHOOK, transport=refuse),
    )


def test_the_discord_message_is_cut_to_the_service_limit() -> None:
    posted: list[bytes] = []
    channel = job.DiscordWebhook(WEBHOOK, transport=lambda url, body: posted.append(body))

    channel.send(Notice("A long notice", "x" * 5000, Severity.ERROR, facts=(("f", "v" * 3000),)))

    assert len(json.loads(posted[0])["content"]) == job.DISCORD_LIMIT


def test_a_vendor_directory_without_files_is_refused(tmp_path: Path) -> None:
    with pytest.raises(job.QualityError, match="No vendor constituent files"):
        job.read_vendor(tmp_path, "BM_US300")
