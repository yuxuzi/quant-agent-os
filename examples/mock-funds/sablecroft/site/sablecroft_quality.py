"""Sablecroft's nightly data-quality job: the fund's own code, run over the fund's own datasets.

It reads the lake through the warehouse, as the server does: the wide datasets through
`SablecroftStore`, and the curated and reference tables directly where a check needs what the store
does not serve (each vintage's published date, and both sides of the NAV reconciliation). It builds
`quant_toolbox.quality.Subject`s, runs the toolbox checks with the fund's thresholds
(`sablecroft_quality.toml`), checks the restated figures and the returns table, and sends one notice
through the fund's channels: an outbox file, and the fund's Teams webhook. A problem already sent is
muted for a day.

The job only reads. Checks report and never change a value. The Teams channel is a short class here,
because the toolbox ships none; its transport is injected, so tests never reach the network.

Usage (operator, nightly):
    SAB_LAKE_ROOT=<built lake> SAB_TEAMS_WEBHOOK=<incoming webhook URL> \\
        python sablecroft_quality.py OUT_DIR
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from sablecroft_store import SablecroftStore
from sablecroft_warehouse import LocalDeltaWarehouse, SqlWarehouse

from quant_agent_os.data import Dataset
from quant_toolbox.data import Table, as_calendar, load_config
from quant_toolbox.notify import (
    Channel,
    Delivery,
    FileChannel,
    Notice,
    Notifier,
    Severity,
    render_markdown,
)
from quant_toolbox.quality import (
    CHECKS,
    Check,
    Finding,
    Kind,
    QualityConfig,
    QualityReport,
    Subject,
    check_model,
    check_restatements,
    run_checks,
)

CONFIG = Path(__file__).with_name("sablecroft_quality.toml")
FIRST_MONTH_END = dt.date(2021, 1, 31)  # the first month of the estate's history
ESTIMATE_DAYS = 5  # an estimate is published this many days after month-end (the build's rule)
MUTE = dt.timedelta(hours=24)  # a problem already sent is not sent again for a day
SOURCE = "sablecroft nightly data quality"


class QualityJobError(ValueError):
    """Raised when the lake cannot be checked at all; the message says what is missing."""


# ---- the fund's Teams channel -----------------------------------------------------------------


def _post(url: str, body: bytes) -> None:
    """POST ``body`` as JSON to ``url``; raises on any HTTP or network failure."""
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        response.read()


class TeamsWebhook:
    """Posts each notice to the fund's Microsoft Teams incoming webhook as {"text": markdown}.

    ``transport`` receives the URL and the JSON body. The job uses urllib; tests inject a fake.
    """

    def __init__(
        self,
        url: str,
        *,
        transport: Callable[[str, bytes], None] | None = None,
        name: str = "teams",
    ) -> None:
        self._url = url
        self._transport = transport or _post
        self._name = name

    @property
    def name(self) -> str:
        """The channel's name, shown in each delivery."""
        return self._name

    def send(self, notice: Notice) -> None:
        """Post ``notice``; a transport failure propagates, and the notifier records it."""
        body = json.dumps({"text": render_markdown(notice)}).encode("utf-8")
        self._transport(self._url, body)


# ---- what the job reads -----------------------------------------------------------------------


@dataclass(frozen=True)
class Manager:
    """One row of the security master that the job needs."""

    id: str
    frequency: str  # "M" or "Q"
    lag_days: int  # days from period end to publication of the final
    currency: str
    status: str  # "active" or "liquidated"


@dataclass(frozen=True)
class Inputs:
    """What the checks read, gathered once from the lake as it stood at the run's date."""

    subjects: tuple[Subject, ...]
    revisions: tuple[
        dict[str, Any], ...
    ]  # rows for check_restatements: manager, date, as_of, value
    returns: dict[str, list[Any]]  # columns of the standard "returns" table, for check_model


def _rows(warehouse: SqlWarehouse, statement: str) -> list[dict[str, Any]]:
    columns, data = warehouse.query(statement)
    return [dict(zip(columns, row, strict=True)) for row in data]


def managers(warehouse: SqlWarehouse) -> list[Manager]:
    """Every manager in the security master, liquidated ones included."""
    return [
        Manager(
            str(row["manager_id"]),
            str(row["frequency"]),
            int(row["nav_lag_days"]),
            str(row["currency"]),
            str(row["status"]),
        )
        for row in _rows(
            warehouse,
            "SELECT manager_id, frequency, nav_lag_days, currency, status "
            "FROM sablecroft.ref.managers ORDER BY manager_id",
        )
    ]


def period_calendar(first: dt.date, last: dt.date, *, quarterly: bool = False) -> object:
    """The period ends from ``first`` to ``last``: every month-end, or only quarter-ends.

    The toolbox takes a calendar of sessions, not a list of days. So the weekdays that are not
    period ends are closed as holidays, and a period end that falls on a weekend is opened.
    """
    days = [first + dt.timedelta(days=offset) for offset in range((last - first).days + 1)]
    ends = {day for day in days if (day + dt.timedelta(days=1)).month != day.month}
    if quarterly:
        ends = {day for day in ends if day.month % 3 == 0}
    holidays = [day for day in days if day.weekday() < 5 and day not in ends]
    return as_calendar(
        None,
        first,
        last,
        holidays=holidays,
        open_days=sorted(ends),
        name="quarter-ends" if quarterly else "month-ends",
    )


def _dates(data: Dataset) -> list[dt.date]:
    if data.dates is None:
        raise QualityJobError(f"{data.id}: its index is not dates.")
    return list(data.dates)


def _through(data: Dataset, as_of: dt.date, days: int) -> dt.date:
    """The last day a calendar must cover: the as-of date less ``days``, or the data's own last."""
    return max(as_of - dt.timedelta(days=days), _dates(data)[-1])


def _subject(
    name: str,
    data: Dataset,
    keep: Sequence[str],
    *,
    kind: Kind,
    as_of: dt.date | None,
    calendar: object = None,
) -> Subject:
    """A subject of the columns ``keep`` of a dataset; a column that is missing is refused."""
    missing = [column for column in keep if column not in data.columns]
    if missing:
        raise QualityJobError(f"{name}: the dataset has no column for {', '.join(missing)}.")
    values = np.column_stack([np.asarray(data.columns[c], dtype=np.float64) for c in keep])
    return Subject(name, _dates(data), list(keep), values, kind, calendar=calendar, as_of=as_of)


def _nav_reconciliation(warehouse: SqlWarehouse, active: set[str], as_of: dt.date) -> Subject:
    """Our NAV against the administrator's, by manager and month-end, with the administrator as
    the reference.

    The store serves only the difference (`ops_recon_diff_usd`), so the two sides are read here.
    """
    found = [
        row
        for row in _rows(
            warehouse,
            "SELECT manager_id, period_end, our_value_usd, admin_value_usd "
            "FROM sablecroft.ref.nav_recon",
        )
        if str(row["manager_id"]) in active
    ]
    if not found:
        raise QualityJobError("ref.nav_recon has no rows for the live managers.")
    days = sorted({str(row["period_end"]) for row in found})
    names = sorted({str(row["manager_id"]) for row in found})
    ours = np.full((len(days), len(names)), np.nan)
    theirs = np.full((len(days), len(names)), np.nan)
    for row in found:
        r, c = days.index(str(row["period_end"])), names.index(str(row["manager_id"]))
        ours[r, c] = float(row["our_value_usd"])
        theirs[r, c] = float(row["admin_value_usd"])
    dates = [dt.date.fromisoformat(day) for day in days]
    return Subject(
        "NAV reconciliation (ours vs administrator, USD)",
        dates,
        names,
        ours,
        "prices",
        as_of=as_of,
        reference=Table(dates, names, theirs),
    )


def read_inputs(warehouse: SqlWarehouse, as_of: dt.date) -> Inputs:
    """Gather the checks' inputs from the lake, as published by ``as_of``.

    Liquidated managers are left out: their NAVs are zero and their series stop, which every
    check would report every night. Only ``active`` managers are checked.
    """
    store = SablecroftStore(warehouse)
    everyone = managers(warehouse)
    live = [manager for manager in everyone if manager.status == "active"]
    monthly = [manager.id for manager in live if manager.frequency == "M"]
    quarterly = [manager.id for manager in live if manager.frequency == "Q"]
    monthly_lag = min(manager.lag_days for manager in live if manager.frequency == "M")
    quarterly_lag = min(manager.lag_days for manager in live if manager.frequency == "Q")

    finals = store.get("ret_final")
    estimates = store.get("ret_est")
    quarters = store.get("ret_final_q")
    weights = store.get("fof_weights")
    index = store.get("idx_public")
    fx = store.get("fx_eurusd")
    subjects = [
        _subject(
            "monthly finals",
            finals,
            monthly,
            kind="returns",
            as_of=as_of,
            calendar=period_calendar(FIRST_MONTH_END, _through(finals, as_of, monthly_lag)),
        ),
        _subject(
            "monthly estimates",
            estimates,
            monthly,
            kind="returns",
            as_of=as_of,
            calendar=period_calendar(FIRST_MONTH_END, _through(estimates, as_of, ESTIMATE_DAYS)),
        ),
        _subject(
            "quarterly finals",
            quarters,
            quarterly,
            kind="returns",
            as_of=as_of,
            calendar=period_calendar(
                FIRST_MONTH_END, _through(quarters, as_of, quarterly_lag), quarterly=True
            ),
        ),
        _subject(
            "fund weights",
            weights,
            monthly + quarterly,
            kind="weights",
            as_of=None,
            calendar=period_calendar(FIRST_MONTH_END, _through(weights, as_of, 0)),
        ),
        _subject(
            "public indices (weekdays, no exchange holidays)",
            index,
            list(index.columns),
            kind="prices",
            as_of=as_of,
            calendar=as_calendar(None, _dates(index)[0], _through(index, as_of, 0)),
        ),
        _subject(
            "EURUSD",
            fx,
            list(fx.columns),
            kind="prices",
            as_of=as_of,
            calendar=period_calendar(FIRST_MONTH_END, _through(fx, as_of, 0)),
        ),
        _nav_reconciliation(warehouse, {manager.id for manager in live}, as_of),
    ]

    vintages = [
        row
        for row in _rows(
            warehouse,
            "SELECT manager_id, period_end, vintage, return_local, published_date "
            "FROM sablecroft.curated.mgr_returns ORDER BY manager_id, period_end",
        )
        if dt.date.fromisoformat(str(row["published_date"])) <= as_of
    ]
    quarter_rows = [
        row
        for row in _rows(
            warehouse,
            "SELECT manager_id, period_end, return_local, published_date "
            "FROM sablecroft.curated.mgr_returns_q",
        )
        if dt.date.fromisoformat(str(row["published_date"])) <= as_of
    ]
    currency = {manager.id: manager.currency for manager in live}
    revisions = tuple(
        {
            "manager_id": str(row["manager_id"]),
            "date": str(row["period_end"]),
            "as_of": str(row["published_date"]),
            "value": row["return_local"],
            "vintage": str(row["vintage"]),
        }
        for row in vintages
        if str(row["manager_id"]) in monthly
    )
    # One table of every return the curated layer holds: monthly by vintage, quarterly as finals.
    long = [
        (
            row["manager_id"],
            row["period_end"],
            row["published_date"],
            row["return_local"],
            row["vintage"],
            "M",
        )
        for row in vintages
        if str(row["manager_id"]) in currency
    ] + [
        (
            row["manager_id"],
            row["period_end"],
            row["published_date"],
            row["return_local"],
            "final",
            "Q",
        )
        for row in quarter_rows
        if str(row["manager_id"]) in currency
    ]
    returns: dict[str, list[Any]] = {
        "entity": [str(entry[0]) for entry in long],
        "date": [str(entry[1]) for entry in long],
        "as_of": [str(entry[2]) for entry in long],
        "value": [entry[3] for entry in long],
        "frequency": [entry[5] for entry in long],
        "basis": [str(entry[4]) for entry in long],
        "currency": [currency[str(entry[0])] for entry in long],
    }
    return Inputs(tuple(subjects), revisions, returns)


# ---- the fund's own check -----------------------------------------------------------------------


def _return_floor(subject: Subject, config: QualityConfig) -> list[Finding]:
    """A return cannot lose more than the whole capital: -100% or below is a sign or units error."""
    findings = []
    for name in subject.columns:
        values = subject.column(name)
        rows = [int(row) for row in np.flatnonzero(np.isfinite(values) & (values <= -1.0))]
        if rows:
            findings.append(
                Finding(
                    f"{name} has {len(rows)} return(s) at or below -100%, the first on "
                    f"{subject.dates[rows[0]]}; check the sign and the units.",
                    column=name,
                    dates=tuple(subject.dates[row] for row in rows),
                    count=len(rows),
                )
            )
    return findings


RETURN_FLOOR = Check(
    "return_floor",
    Severity.ERROR,
    _return_floor,
    ("returns",),
    description="A return at or below -100%: a sign or units error (the fund's own rule).",
)
FUND_CHECKS: tuple[Check, ...] = (*CHECKS.values(), RETURN_FLOOR)


# ---- the report, the notice, and the send -------------------------------------------------------


def quality_report(inputs: Inputs, config: QualityConfig) -> QualityReport:
    """Run every check on ``inputs`` (the toolbox's and the fund's own) and merge the results."""
    parts = [run_checks(subject, checks=FUND_CHECKS, config=config) for subject in inputs.subjects]
    parts.append(
        check_restatements(
            list(inputs.revisions),
            key=("manager_id", "date"),
            value="value",
            config=config,
            name="monthly revisions",
        )
    )
    parts.append(check_model("returns", inputs.returns, name="returns table"))
    return QualityReport(
        "Sablecroft",
        tuple(finding for part in parts for finding in part.findings),
        tuple(name for part in parts for name in part.checked),
        tuple(name for part in parts for name in part.skipped),
    )


@dataclass(frozen=True)
class JobResult:
    """What the job found, the notice it made, and what happened to it at each channel."""

    report: QualityReport
    notice: Notice
    deliveries: list[Delivery]


def run_job(
    inputs: Inputs,
    config: QualityConfig,
    *,
    outbox: Path,
    teams: Channel,
    state: Path | None,
    secrets: Sequence[str],
    clock: Callable[[], dt.datetime] | None = None,
) -> JobResult:
    """Check, then send one notice through the outbox and Teams; never raises for a channel.

    The notice carries at most ten findings, and says more are "in the report". So the whole
    report is also written beside the outbox, as ``report.json``, on every run.
    """
    report = quality_report(inputs, config)
    outbox.parent.mkdir(parents=True, exist_ok=True)
    outbox.with_name("report.json").write_text(
        json.dumps(report.to_dict(), indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    notice = report.to_notice(source=SOURCE)
    notifier = Notifier(
        [FileChannel(outbox), teams],
        minimum=Severity.WARNING,
        mute_repeats_for=MUTE,
        state=state,
        secrets=secrets,
        clock=clock,
    )
    return JobResult(report, notice, notifier.notify(notice))


def main(argv: Sequence[str]) -> int:
    """The nightly run: read the lake, check, send. Exit 1 when a channel failed."""
    if len(argv) != 2:
        print("Usage: sablecroft_quality.py OUT_DIR", file=sys.stderr)
        return 2
    lake = os.environ.get("SAB_LAKE_ROOT", "")
    if not lake or not Path(lake).is_dir():
        raise SystemExit("Set SAB_LAKE_ROOT to the built lake directory (build_sablecroft.py).")
    url = os.environ.get("SAB_TEAMS_WEBHOOK", "")
    if not url:
        raise SystemExit("Set SAB_TEAMS_WEBHOOK to the Teams incoming webhook (a secret).")
    cut = os.environ.get("SAB_AS_OF", "")
    try:
        as_of = dt.date.fromisoformat(cut)
    except ValueError:
        raise SystemExit(
            "Set SAB_AS_OF to the data cut, YYYY-MM-DD (the lake's cut, not today's date): "
            "a run dated later than the cut would flag every series as late."
        ) from None
    out = Path(argv[1])
    config = load_config(CONFIG, QualityConfig)
    warehouse = LocalDeltaWarehouse(Path(lake))
    try:
        inputs = read_inputs(warehouse, as_of)
    finally:
        warehouse.close()
    result = run_job(
        inputs,
        config,
        outbox=out / "outbox" / "notices.jsonl",
        teams=TeamsWebhook(url),
        state=out / "state" / "notifier.json",
        secrets=[url],
    )
    for delivery in result.deliveries:
        suffix = f" ({delivery.error})" if delivery.error else ""
        print(f"{delivery.channel}: {delivery.status}{suffix}")
    return 1 if any(delivery.status == "failed" for delivery in result.deliveries) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
