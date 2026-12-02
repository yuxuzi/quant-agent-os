"""Sablecroft Alternatives, round 4: the nightly data-quality job and its notices.

The job (`site/sablecroft_quality.py`) runs the toolbox's checks over the fund's generated lake,
with the fund's thresholds (`site/sablecroft_quality.toml`). It sends one notice through an outbox
file and the fund's Teams webhook. Everything is offline: the Teams transport is a fake, and the
lake is built in a temporary folder by `build_sablecroft.py`.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "sablecroft"
for _folder in ("site", "facility/warehouse"):
    sys.path.insert(0, str(ROOT / _folder))

import build_sablecroft as build_module  # noqa: E402
import sablecroft_quality as job  # noqa: E402
from sablecroft_warehouse import LocalDeltaWarehouse  # noqa: E402

from quant_toolbox.data import Table, load_config  # noqa: E402
from quant_toolbox.notify import Notice, Severity  # noqa: E402
from quant_toolbox.quality import QualityConfig, Subject, check_restatements  # noqa: E402
from quant_toolbox.testing import assert_channel_contract  # noqa: E402

CUT = dt.date(2026, 1, 10)
WEBHOOK = "https://hooks.sablecroft.example/teams/fake-token-123"
T0 = dt.datetime(2026, 1, 10, 6, 0, tzinfo=dt.UTC)
# The three planted NAV breaks: our value minus the administrator's, in USD.
PLANTED_BREAKS = {"EQ02": 2500.0, "EV01": -4100.0, "MS02": 18000.0}
# The three estimate-to-final revisions above the fund's 50 bp tolerance (not planted errors).
LARGE_REVISIONS = {("IC01", "2022-12-31"), ("MS01", "2023-01-31"), ("RA01", "2022-04-30")}
# The round-1 quarterly first prints: the final plus a fixed error (points), per manager.
FIRST_PRINT_ERROR = {"IC02": 0.0100, "RA02": -0.0060, "RA03": 0.0080}
REVISED_ISSUED = dt.date(2026, 3, 16)


class FakeTeams:
    """A transport that records each post, or raises the error it was given."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.posts: list[tuple[str, bytes]] = []

    def __call__(self, url: str, body: bytes) -> None:
        self.posts.append((url, body))
        if self.error is not None:
            raise self.error


@pytest.fixture(scope="module")
def lake(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("sablecroft-round4")
    build_module.build(path)
    return path


@pytest.fixture(scope="module")
def inputs(lake: Path) -> job.Inputs:
    warehouse = LocalDeltaWarehouse(lake)
    try:
        return job.read_inputs(warehouse, CUT)
    finally:
        warehouse.close()


@pytest.fixture(scope="module")
def config() -> QualityConfig:
    return load_config(job.CONFIG, QualityConfig)


def subject(inputs: job.Inputs, name: str) -> Subject:
    return next(item for item in inputs.subjects if item.name == name)


def run(
    inputs: job.Inputs,
    config: QualityConfig,
    out: Path,
    *,
    teams: FakeTeams | None = None,
    clock: dt.datetime = T0,
) -> tuple[job.JobResult, FakeTeams]:
    transport = teams or FakeTeams()
    result = job.run_job(
        inputs,
        config,
        outbox=out / "outbox" / "notices.jsonl",
        teams=job.TeamsWebhook(WEBHOOK, transport=transport),
        state=out / "state" / "notifier.json",
        secrets=[WEBHOOK],
        clock=lambda: clock,
    )
    return result, transport


def pairs(report: Any) -> set[tuple[str, str]]:
    return {(finding.check, finding.column) for finding in report.findings}


# ---- the fund's configuration and inputs ------------------------------------------------------


def test_the_fund_thresholds_are_the_three_it_changed_and_nothing_else(
    config: QualityConfig,
) -> None:
    defaults = QualityConfig()
    changed = {
        name: getattr(config, name)
        for name in QualityConfig.__dataclass_fields__
        if getattr(config, name) != getattr(defaults, name)
    }
    assert changed == {
        "late_periods": 2.5,
        "restatement_tolerance": 0.005,
        "mismatch_tolerance": 1000.0,
    }


def test_the_job_reads_the_live_datasets_and_leaves_liquidated_ev04_out(inputs: job.Inputs) -> None:
    names = [item.name for item in inputs.subjects]
    assert names == [
        "monthly finals",
        "monthly estimates",
        "quarterly finals",
        "fund weights",
        "public indices (weekdays, no exchange holidays)",
        "EURUSD",
        "NAV reconciliation (ours vs administrator, USD)",
    ]
    monthly = subject(inputs, "monthly finals")
    assert monthly.values.shape == (59, 21)  # 22 monthly managers, less the liquidated EV04
    assert "EV04" not in monthly.columns
    assert subject(inputs, "quarterly finals").columns == ["IC02", "RA02", "RA03"]
    assert "EV04" not in subject(inputs, "fund weights").columns


def test_a_nightly_run_on_the_generated_lake_finds_the_known_problems_only(
    inputs: job.Inputs, config: QualityConfig, tmp_path: Path
) -> None:
    result, _ = run(inputs, config, tmp_path)
    expected = {
        ("source_mismatch", "EQ02"),
        ("source_mismatch", "EV01"),
        ("source_mismatch", "MS02"),
        ("late", "SCI_EU"),  # the lake's index ends 2025-12-31; the cut is 2026-01-10
        ("late", "SCI_US"),
        ("restatement", "IC01"),
        ("restatement", "MS01"),
        ("restatement", "RA01"),
    }
    assert pairs(result.report) == expected
    assert len(result.report.findings) == 8
    assert result.report.worst is Severity.ERROR


def test_the_nav_breaks_are_the_planted_ones_and_their_amounts(inputs: job.Inputs) -> None:
    nav = subject(inputs, "NAV reconciliation (ours vs administrator, USD)")
    assert nav.reference is not None
    difference = nav.values - nav.reference.values
    breaks = {
        name: float(difference[row, col])
        for row in range(len(nav.dates))
        for col, name in enumerate(nav.columns)
        if np.isfinite(difference[row, col]) and difference[row, col] != 0.0
    }
    assert breaks == PLANTED_BREAKS


def test_the_standard_returns_table_maps_the_fund_without_a_problem(inputs: job.Inputs) -> None:
    quality = job.quality_report(inputs, QualityConfig())
    assert not [f for f in quality.findings if f.check == "schema"]
    assert "returns table" not in {f.column for f in quality.findings}


# ---- planted defects are caught -------------------------------------------------------------


def test_a_percent_typo_in_one_monthly_final_is_caught(
    inputs: job.Inputs, config: QualityConfig
) -> None:
    finals = subject(inputs, "monthly finals")
    values = finals.values.copy()
    row = finals.dates.index(dt.date(2024, 3, 31))
    values[row, finals.columns.index("EQ01")] = 4.2  # 4.2 as a fraction: 420% a month
    planted = replace(
        inputs,
        subjects=tuple(
            replace(item, values=values) if item is finals else item for item in inputs.subjects
        ),
    )
    report = job.quality_report(planted, config)
    assert ("outliers", "EQ01") in pairs(report)


def test_a_return_below_minus_one_is_caught_by_the_funds_own_check(
    inputs: job.Inputs, config: QualityConfig
) -> None:
    estimates = subject(inputs, "monthly estimates")
    values = estimates.values.copy()
    values[estimates.dates.index(dt.date(2023, 6, 30)), estimates.columns.index("RV02")] = -1.2
    planted = replace(
        inputs,
        subjects=tuple(
            replace(item, values=values) if item is estimates else item for item in inputs.subjects
        ),
    )
    report = job.quality_report(planted, config)
    assert ("return_floor", "RV02") in pairs(report)


def test_a_dropped_month_in_the_finals_is_caught_by_the_month_end_calendar(
    inputs: job.Inputs, config: QualityConfig
) -> None:
    finals = subject(inputs, "monthly finals")
    keep = [i for i, day in enumerate(finals.dates) if day != dt.date(2025, 10, 31)]
    planted = replace(
        inputs,
        subjects=tuple(
            replace(
                item,
                dates=[finals.dates[i] for i in keep],
                values=finals.values[keep],
            )
            if item is finals
            else item
            for item in inputs.subjects
        ),
    )
    report = job.quality_report(planted, config)
    missing = [f for f in report.findings if f.check == "missing_sessions" and f.column == ""]
    assert missing and dt.date(2025, 10, 31) in missing[0].dates


def test_a_quarterly_first_print_restated_by_the_administrator_is_caught(
    lake: Path, config: QualityConfig
) -> None:
    warehouse = LocalDeltaWarehouse(lake)
    try:
        finals = {
            row[0]: row
            for row in warehouse.query(
                "SELECT manager_id, period_end, return_local, published_date "
                "FROM sablecroft.curated.mgr_returns_q WHERE period_end = '2025-09-30'"
            )[1]
        }
    finally:
        warehouse.close()
    rows: list[dict[str, Any]] = []
    for manager, error in FIRST_PRINT_ERROR.items():
        _, period, value, published = finals[manager]
        rows.append(
            {"manager_id": manager, "date": period, "as_of": published, "value": value + error}
        )
        rows.append(
            {
                "manager_id": manager,
                "date": period,
                "as_of": REVISED_ISSUED.isoformat(),
                "value": value,
            }
        )
    report = check_restatements(rows, key=("manager_id", "date"), value="value", config=config)
    assert {f.column for f in report.findings} == set(FIRST_PRINT_ERROR)
    assert all(
        f.check == "restatement" and f.dates == (dt.date(2025, 9, 30),) for f in report.findings
    )


# ---- notices: one send, muted repeats, and a channel that fails -----------------------------


def test_the_whole_report_is_written_beside_the_outbox_because_the_notice_caps_its_facts(
    inputs: job.Inputs, config: QualityConfig, tmp_path: Path
) -> None:
    result, _ = run(inputs, config, tmp_path)
    written = json.loads((tmp_path / "outbox" / "report.json").read_text(encoding="utf-8"))
    assert written["worst"] == "error"
    assert len(written["findings"]) == len(result.report.findings) == 8
    assert {(f["check"], f["column"]) for f in written["findings"]} == pairs(result.report)
    assert len(result.notice.facts) <= 10


def test_a_repeat_is_muted_for_a_day_in_the_state_file_and_sent_again_after(
    inputs: job.Inputs, config: QualityConfig, tmp_path: Path
) -> None:
    first, teams = run(inputs, config, tmp_path, clock=T0)
    assert [d.status for d in first.deliveries] == ["sent", "sent"]
    assert len(teams.posts) == 1
    body = json.loads(teams.posts[0][1])
    assert body["text"].startswith("**[ERROR] Data quality: 8 problem(s) in Sablecroft**")

    again, teams2 = run(inputs, config, tmp_path, clock=T0 + dt.timedelta(hours=1))
    assert [d.status for d in again.deliveries] == ["muted", "muted"]
    assert teams2.posts == []

    later, teams3 = run(inputs, config, tmp_path, clock=T0 + dt.timedelta(hours=25))
    assert [d.status for d in later.deliveries] == ["sent", "sent"]
    assert len(teams3.posts) == 1
    lines = (tmp_path / "outbox" / "notices.jsonl").read_text().splitlines()
    assert len(lines) == 2


def test_a_failing_teams_channel_is_recorded_without_the_secret_and_the_outbox_still_gets_it(
    inputs: job.Inputs, config: QualityConfig, tmp_path: Path
) -> None:
    error = OSError(f"HTTP Error 503 posting to {WEBHOOK}")
    result, _ = run(inputs, config, tmp_path, teams=FakeTeams(error))
    statuses = {d.channel: d.status for d in result.deliveries}
    assert statuses == {"file": "sent", "teams": "failed"}
    failed = next(d for d in result.deliveries if d.channel == "teams")
    assert "OSError" in failed.error
    assert WEBHOOK not in failed.error
    assert "fake-token-123" not in failed.error
    assert (tmp_path / "outbox" / "notices.jsonl").read_text().count("\n") == 1


def test_the_teams_channel_meets_the_notify_contract_with_a_fake_transport() -> None:
    assert_channel_contract(
        lambda: job.TeamsWebhook(WEBHOOK, transport=FakeTeams()),
        broken=lambda: job.TeamsWebhook(WEBHOOK, transport=FakeTeams(OSError("unreachable"))),
    )


def test_a_clean_run_sends_nothing_above_the_warning_level(
    tmp_path: Path, config: QualityConfig
) -> None:
    dates = [dt.date(2025, 1, 31) + dt.timedelta(days=31 * i) for i in range(12)]
    rng = np.random.default_rng(4)
    clean = Subject("clean", dates, ["ASSET"], rng.normal(0.005, 0.01, (12, 1)), "returns")
    empty_returns: dict[str, list[Any]] = {
        name: [] for name in ("entity", "date", "as_of", "value", "frequency", "basis", "currency")
    }
    clean_inputs = job.Inputs((clean,), (), empty_returns)
    result, teams = run(clean_inputs, config, tmp_path)
    assert result.report.findings == ()
    assert [d.status for d in result.deliveries] == ["below_minimum", "below_minimum"]
    assert teams.posts == []
    assert not (tmp_path / "outbox" / "notices.jsonl").exists()
    assert isinstance(result.notice, Notice) and result.notice.severity is Severity.INFO


def test_the_job_refuses_to_run_without_its_lake_or_its_webhook(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("SAB_LAKE_ROOT", raising=False)
    with pytest.raises(SystemExit, match="SAB_LAKE_ROOT"):
        job.main(["sablecroft_quality.py", str(tmp_path)])
    monkeypatch.setenv("SAB_LAKE_ROOT", str(tmp_path))
    monkeypatch.delenv("SAB_TEAMS_WEBHOOK", raising=False)
    with pytest.raises(SystemExit, match="SAB_TEAMS_WEBHOOK"):
        job.main(["sablecroft_quality.py", str(tmp_path)])
    monkeypatch.setenv("SAB_TEAMS_WEBHOOK", WEBHOOK)
    monkeypatch.delenv("SAB_AS_OF", raising=False)
    with pytest.raises(SystemExit, match="SAB_AS_OF"):
        job.main(["sablecroft_quality.py", str(tmp_path)])


def test_the_table_of_quarter_ends_is_the_quarter_ends_only() -> None:
    calendar = job.period_calendar(dt.date(2025, 1, 31), dt.date(2025, 12, 31), quarterly=True)
    sessions = list(calendar.sessions(dt.date(2025, 1, 31), dt.date(2025, 12, 31)))  # type: ignore[attr-defined]
    assert sessions == [
        dt.date(2025, 3, 31),
        dt.date(2025, 6, 30),
        dt.date(2025, 9, 30),
        dt.date(2025, 12, 31),
    ]


def test_the_nav_reference_is_a_table_of_the_administrators_values(inputs: job.Inputs) -> None:
    nav = subject(inputs, "NAV reconciliation (ours vs administrator, USD)")
    assert isinstance(nav.reference, Table)
    assert nav.reference.dates == nav.dates
