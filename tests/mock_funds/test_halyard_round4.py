"""examples/mock-funds/halyard, round 4: the daily data-quality job and its notices, offline.

Every number here comes from the generated estate (seed 20261130) or a copy of it with one planted
defect. The findings these pin are recorded in examples/mock-funds/halyard/FINDINGS.md, "Round 4".
"""

import datetime as dt
import itertools
import json
import shutil
import sqlite3
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "halyard"
for sub in ("facility/warehouse", "site"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

import halyard_quality as job  # noqa: E402
import halyard_store  # noqa: E402
import halyard_tools  # noqa: E402
from build_halyard import DEFAULT_SEED, build  # noqa: E402

from quant_toolbox.data import Table, as_calendar, load_config  # noqa: E402
from quant_toolbox.notify import Severity  # noqa: E402
from quant_toolbox.quality import QualityConfig, Subject, run_checks  # noqa: E402
from quant_toolbox.testing import assert_channel_contract  # noqa: E402

AS_OF = dt.date(2027, 2, 25)  # the store's last session: the job's default as-of
PLANT_ROW = 280  # a session inside the job's 60-session window (2027-01-29)
WEBHOOK = "https://hooks.example.com/services/T000/B000/secret-token"
SMTP_PASSWORD = "smtp-pass-9f2c"
FROZEN_ES = "UPDATE prices SET close = (SELECT p.close FROM prices p WHERE p.contract_code = 'ES_H7' AND p.date = ?) WHERE contract_code = 'ES_H7' AND date BETWEEN ? AND ?"  # noqa: E501
Edit = tuple[str, tuple[object, ...]]
Transport = Callable[[str, bytes], None]


@pytest.fixture(scope="module")
def estate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("halyard_r4") / "estate"
    build(path, DEFAULT_SEED)
    return path / "halyard.sqlite"


@pytest.fixture(scope="module")
def store(estate: Path) -> Any:
    return halyard_store.build_store(f"sqlite:///{estate}")


@pytest.fixture(scope="module")
def fund_config() -> QualityConfig:
    return load_config(job.CONFIG_PATH, QualityConfig)


def _day(store: Any, row: int) -> str:
    return str(store.get("cont_px").index[row])


def _plant(estate: Path, folder: Path, edits: Sequence[Edit]) -> Any:
    """A store over a copy of the estate in ``folder``, with each SQL edit applied to its prices."""
    folder.mkdir(parents=True)
    path = folder / "planted.sqlite"
    shutil.copy(estate, path)
    connection = sqlite3.connect(path)
    for sql, arguments in edits:
        connection.execute(sql, arguments)
    connection.commit()
    connection.close()
    return halyard_store.build_store(f"sqlite:///{path}")


def _stale_es(estate: Path, folder: Path, store: Any) -> Any:
    """ES_H7 frozen for eight sessions: the feed stopped updating the contract."""
    return _plant(
        estate,
        folder,
        [(FROZEN_ES, (_day(store, 289), _day(store, 290), _day(store, 297)))],
    )


def _scaled(estate: Path, folder: Path, store: Any, contract: str, factor: float, row: int) -> Any:
    return _plant(
        estate,
        folder,
        [
            (
                "UPDATE prices SET close = close * ? WHERE contract_code = ? AND date = ?",
                (factor, contract, _day(store, row)),
            )
        ],
    )


# ---- the clean estate, and the toolbox defaults the job replaces --------------------------------


def test_the_clean_estate_passes_the_fund_config(store: Any, fund_config: QualityConfig) -> None:
    report = job.run_job(store, AS_OF, fund_config)
    assert report.findings == ()
    # Round 4 ran 43; four checks were added in 1.0.x, and early_end, late_start, and
    # duplicate_column (1.1 step 2), and id_change and zeros_for_missing (1.1 step 2b), run on each
    # of the four subjects... where they apply.
    assert len(report.checked) == 65
    assert report.passed(Severity.ERROR)
    assert report.to_notice().severity == Severity.INFO


def test_the_as_of_default_is_the_last_session(store: Any) -> None:
    assert job.default_as_of(store) == AS_OF


def test_the_toolbox_defaults_report_false_alarms_on_the_clean_estate(store: Any) -> None:
    """Measured: each default the job changes fires on data with no planted defect."""
    dates = job._dates(store.get("cont_px"))
    calendar = as_calendar(None, dates[0], dates[-1])
    every_row = list(range(len(dates)))
    px = store.get("px_contract")
    expiry = job._expiries(store)
    late = run_checks(
        Subject(
            "px", dates, px.columns, job._rows(px, every_row, px.columns), "prices", calendar, AS_OF
        ),
        checks=["late"],
    )
    assert len(late.findings) == 36 == sum(1 for code in px.columns if expiry[code] < AS_OF)
    ret = store.get("ret_cont")
    cont = store.get("cont_px")
    cont_table = Table(dates, list(cont.columns), job._rows(cont, every_row, cont.columns))
    mismatch = run_checks(
        Subject(
            "ret",
            dates,
            ret.columns,
            job._rows(ret, every_row, ret.columns),
            "returns",
            calendar,
            AS_OF,
            prices=cont_table,
        ),
        checks=["price_return_mismatch"],
    )
    assert len(mismatch.findings) == 24  # every root
    assert sum(found.count for found in mismatch.findings) == 6220  # 175 to 288 rows each
    frame = pd.DataFrame(cont.columns, index=pd.to_datetime(dates), dtype=float)
    weights = np.array(
        [
            [
                halyard_tools.vol_target_weights(frame, dates[i].isoformat()).weights[root]
                for root in cont.columns
            ]
            for i in range(126, len(dates))
        ]
    )
    leverage = run_checks(
        Subject("w", dates[126:], cont.columns, weights, "weights", calendar, AS_OF),
        checks=["leverage"],
    )
    gross = [found for found in leverage.findings if "gross" in found.message]
    assert len(gross) == 1 and gross[0].count == 174


def test_the_job_checks_the_window_and_skips_what_is_not_its_to_check(store: Any) -> None:
    subjects = job.build_subjects(store, AS_OF)
    assert [subject.name for subject, _ in subjects] == [
        "px_contract",
        "cont_px",
        "ret_cont",
        "targets",
    ]
    contracts, _ = subjects[0]
    assert len(contracts.dates) == 60 and contracts.dates[-1] == AS_OF
    assert len(contracts.columns) == 24  # the contracts not yet expired on the as-of date
    returns, _ = subjects[2]
    assert returns.dates[0] > job._dates(store.get("cont_px"))[0]  # no return on the first date
    assert subjects[3][1] == job.WEIGHT_CHECKS
    assert "outliers" not in job.WEIGHT_CHECKS


def test_roll_gaps_are_small_so_no_roll_fires_split_or_outliers(store: Any) -> None:
    """Measured: the held contract jumps 1.3% at a median roll, at most 4.4%; split_like (a
    factor near 2, 3, 0.5, ...) and outliers have no roll to report."""
    dates = job._dates(store.get("cont_px"))
    px = store.get("px_contract")
    expiry = job._expiries(store)
    gaps: list[float] = []
    for root in store.get("cont_px").columns:
        chain = sorted((c for c in px.columns if c.split("_")[0] == root), key=expiry.__getitem__)
        for front, far in itertools.pairwise(chain):
            row = dates.index(halyard_store.roll_date(expiry[front]))
            gaps.append(px.column(far)[row] / px.column(front)[row - 1] - 1.0)
    assert len(gaps) == 36
    assert float(np.median(np.abs(gaps))) == pytest.approx(0.0131, abs=5e-4)
    assert max(abs(gap) for gap in gaps) < 0.05


# ---- planted defects ---------------------------------------------------------------------------


def test_a_stale_contract_is_caught_by_name(
    estate: Path, tmp_path: Path, store: Any, fund_config: QualityConfig
) -> None:
    report = job.run_job(_stale_es(estate, tmp_path / "stale", store), AS_OF, fund_config)
    stale = [f for f in report.findings if f.check == "stale_values" and f.column == "ES_H7"]
    assert len(stale) == 1
    assert stale[0].count == 9 and stale[0].severity == Severity.WARNING


def test_a_fat_finger_at_a_split_ratio_is_caught_in_the_price_and_the_return(
    estate: Path, tmp_path: Path, store: Any, fund_config: QualityConfig
) -> None:
    planted = _scaled(estate, tmp_path / "x10", store, "ZN_H7", 10.0, PLANT_ROW)
    found = {(f.check, f.column) for f in job.run_job(planted, AS_OF, fund_config).findings}
    assert ("split_like", "ZN_H7") in found
    assert ("outliers", "ZN") in found


def _subject_findings(store: Any, as_of: dt.date, config: QualityConfig) -> tuple[Any, Any]:
    """Findings of the job's contract-price subject and its returns subject, as the job builds
    them (the targets are left out: they need 126 sessions of history before ``as_of``)."""
    dates = job._dates(store.get("cont_px"))
    rows = job.window_rows(dates, as_of)
    window = [dates[i] for i in rows]
    calendar = as_calendar(None, dates[0], dates[-1])
    px = store.get("px_contract")
    expiry = job._expiries(store)
    live = [code for code in px.columns if expiry[code] >= as_of]
    contracts = Subject(
        "px_contract", window, live, job._rows(px, rows, live), "prices", calendar, as_of
    )
    cont = store.get("cont_px")
    ret = store.get("ret_cont")
    cont_table = Table(window, list(cont.columns), job._rows(cont, rows, cont.columns))
    ret_rows = [i for i in rows if i >= 1]
    returns = Subject(
        "ret_cont",
        [dates[i] for i in ret_rows],
        list(ret.columns),
        np.expm1(job._rows(ret, ret_rows, ret.columns)),
        "returns",
        calendar,
        as_of,
        prices=cont_table,
    )
    return (
        run_checks(contracts, config=config).findings,
        run_checks(returns, config=config).findings,
    )


def test_a_non_split_typo_on_a_live_contract_that_is_not_held_is_caught_by_price_jumps(
    estate: Path, tmp_path: Path, store: Any, fund_config: QualityConfig
) -> None:
    """Measured: ES_H6 x1.5 on 2026-03-16 is live but not held (the roll is 2026-03-13, so the
    held contract is ES_U6). Round 4 missed it (R4-H9); the toolbox's price_jumps now reports it
    on the contract. The same typo on 2026-03-12, while ES_H6 is held, is also caught by return
    outliers on ES."""
    dates = job._dates(store.get("cont_px"))
    as_of = dt.date(2026, 3, 19)
    missed_row = dates.index(dt.date(2026, 3, 16))
    held_row = dates.index(dt.date(2026, 3, 12))
    missed = _scaled(estate, tmp_path / "nonheld", store, "ES_H6", 1.5, missed_row)
    contracts, returns = _subject_findings(missed, as_of, fund_config)
    assert {(f.check, f.column) for f in contracts} == {("price_jumps", "ES_H6")}
    assert not returns
    caught = _scaled(estate, tmp_path / "held", store, "ES_H6", 1.5, held_row)
    _, returns = _subject_findings(caught, as_of, fund_config)
    assert ("outliers", "ES") in {(f.check, f.column) for f in returns}


def test_the_window_refuses_a_date_that_is_not_a_session(store: Any) -> None:
    with pytest.raises(ValueError, match="not a date in the store"):
        job.window_rows(job._dates(store.get("cont_px")), dt.date(2027, 2, 27))


# ---- notices: the outbox, email, the webhook, muting, and failures -----------------------------


class FakeSMTP:
    """Records what the email channel does, with no network."""

    def __init__(self, sink: list[Any], host: str, port: int = 0, **_: object) -> None:
        self.host = host
        self.sink = sink

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def starttls(self, **_: object) -> None:
        return None

    def login(self, user: str, password: str) -> None:
        return None

    def send_message(self, message: Any) -> None:
        self.sink.append(message)


class Recorder:
    """A webhook transport that records each post, and raises ``error`` when it is set."""

    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, bytes]] = []
        self.error = error

    def __call__(self, url: str, body: bytes) -> None:
        self.calls.append((url, body))
        if self.error is not None:
            raise self.error


def _env(**overrides: str) -> dict[str, str]:
    environment = {
        "HALYARD_SMTP_HOST": "smtp.example.com",
        "HALYARD_MAIL_FROM": "alerts@example.com",
        "HALYARD_MAIL_TO": "desk@example.com,risk@example.com",
        "HALYARD_SMTP_USER": "alerts",
        "HALYARD_SMTP_PASSWORD": SMTP_PASSWORD,
        "HALYARD_SLACK_WEBHOOK": WEBHOOK,
    }
    environment.update(overrides)
    return environment


def _quiet_env() -> dict[str, str]:
    return _env(HALYARD_SMTP_HOST="", HALYARD_SLACK_WEBHOOK="")


def test_the_slack_style_channel_meets_the_notify_contract() -> None:
    def failing(url: str, body: bytes) -> None:
        raise OSError(f"could not reach {url}")

    assert_channel_contract(
        lambda: job.HalyardSlack(WEBHOOK, transport=Recorder()),
        broken=lambda: job.HalyardSlack(WEBHOOK, transport=failing),
    )


def test_every_channel_gets_the_notice_and_a_failed_webhook_is_recorded_not_raised(
    estate: Path, tmp_path: Path, store: Any, fund_config: QualityConfig
) -> None:
    sent: list[Any] = []
    webhook = Recorder(error=OSError(f"could not reach {WEBHOOK}"))
    notifier = job.build_notifier(
        tmp_path / "outbox.jsonl",
        tmp_path / "state.json",
        _env(),
        transport=webhook,
        smtp_factory=lambda host, port=0, **kw: FakeSMTP(sent, host, port, **kw),
    )
    report = job.run_job(_stale_es(estate, tmp_path / "stale", store), AS_OF, fund_config)
    deliveries = notifier.notify(report.to_notice(source="halyard_quality"))
    assert {d.channel: d.status for d in deliveries} == {
        "outbox": "sent",
        "email": "sent",
        "slack": "failed",
    }
    failed = next(d for d in deliveries if d.channel == "slack")
    assert WEBHOOK not in failed.error and "***" in failed.error
    assert json.loads(webhook.calls[0][1])["text"].startswith("**[WARNING]")
    assert WEBHOOK not in (tmp_path / "outbox.jsonl").read_text()
    message = sent[0]
    assert message["To"] == "desk@example.com, risk@example.com"
    assert message["Subject"].startswith("[WARNING] Data quality: 3 problem(s) in halyard")
    assert SMTP_PASSWORD not in str(message)


def test_a_repeat_is_muted_for_a_day_and_a_new_day_sends_it_again(
    estate: Path, tmp_path: Path, store: Any, fund_config: QualityConfig
) -> None:
    now = [dt.datetime(2027, 3, 1, 8, 0, tzinfo=dt.UTC)]
    webhook = Recorder()
    outbox = tmp_path / "outbox.jsonl"
    state = tmp_path / "state.json"
    stale = _stale_es(estate, tmp_path / "stale", store)

    def run_once() -> dict[str, str]:
        notifier = job.build_notifier(
            outbox, state, _env(HALYARD_SMTP_HOST=""), transport=webhook, clock=lambda: now[0]
        )
        report = job.run_job(stale, AS_OF, fund_config)
        return {d.channel: d.status for d in notifier.notify(report.to_notice())}

    assert run_once() == {"outbox": "sent", "slack": "sent"}
    now[0] += dt.timedelta(hours=1)
    assert run_once() == {"outbox": "muted", "slack": "muted"}
    assert len(outbox.read_text().splitlines()) == 1
    assert len(webhook.calls) == 1
    now[0] += dt.timedelta(hours=25)
    assert run_once() == {"outbox": "sent", "slack": "sent"}


def test_a_different_problem_is_sent_while_the_old_one_is_muted(
    estate: Path, tmp_path: Path, store: Any, fund_config: QualityConfig
) -> None:
    now = dt.datetime(2027, 3, 1, 8, 0, tzinfo=dt.UTC)
    outbox = tmp_path / "outbox.jsonl"
    state = tmp_path / "state.json"
    stale = _stale_es(estate, tmp_path / "stale", store)
    first = job.build_notifier(outbox, state, _quiet_env(), clock=lambda: now)
    first.notify(job.run_job(stale, AS_OF, fund_config).to_notice())
    split = _scaled(estate, tmp_path / "split", store, "ZN_H7", 10.0, PLANT_ROW)
    second = job.build_notifier(outbox, state, _quiet_env(), clock=lambda: now)
    assert [
        d.status for d in second.notify(job.run_job(split, AS_OF, fund_config).to_notice())
    ] == ["sent"]
    assert len(outbox.read_text().splitlines()) == 2


def test_a_clean_estate_is_below_the_minimum_and_an_unwritable_outbox_is_recorded(
    tmp_path: Path, store: Any, estate: Path, fund_config: QualityConfig
) -> None:
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("a file where the outbox folder should be")
    notifier = job.build_notifier(blocker / "outbox.jsonl", tmp_path / "s.json", _quiet_env())
    clean = notifier.notify(job.run_job(store, AS_OF, fund_config).to_notice())
    assert [d.status for d in clean] == ["below_minimum"]
    stale = _stale_es(estate, tmp_path / "stale", store)
    failed = notifier.notify(job.run_job(stale, AS_OF, fund_config).to_notice())
    assert [d.status for d in failed] == ["failed"] and failed[0].error


def test_the_job_refuses_to_run_without_a_database(tmp_path: Path) -> None:
    code = job.main(["--outbox", str(tmp_path / "o.jsonl")], env={})
    assert code == 2
    assert not (tmp_path / "o.jsonl").exists()


def test_the_notice_facts_are_the_findings_and_its_key_follows_the_problem(
    estate: Path, tmp_path: Path, store: Any, fund_config: QualityConfig
) -> None:
    notice = job.run_job(
        _stale_es(estate, tmp_path / "stale", store), AS_OF, fund_config
    ).to_notice()
    assert notice.facts and notice.facts[0][0] == "warning stale_values"
    assert notice.key.startswith("quality:halyard:")
