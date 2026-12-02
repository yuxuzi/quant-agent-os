"""Halyard Systematic Macro's daily pre-trade data-quality job, run before the book trades.

    HALYARD_SQL_URL=sqlite:///<estate>/halyard.sqlite python site/halyard_quality.py \
        [--outbox PATH] [--state PATH] [--as-of YYYY-MM-DD]

It reads the fund's datasets through `halyard_store`, checks four subjects with the toolbox's
quality checks (contract prices, back-adjusted continuous prices, returns, and the vol-targeted
target weights), and sends one notice through the notifier. Thresholds are in
``halyard_quality.toml``. The job's own choices, each measured in FINDINGS.md "Round 4":

- The subjects cover the last 60 sessions. Contracts list at different dates, so over the whole
  history the live contracts' count ramps up in the first days, and `coverage_drop` reports that.
- The contract-price subject holds only the contracts still alive on the as-of date. An expired
  contract's last price is months behind the as-of date, and `late` would report it every day.
- The returns are log returns in the store, so the subject takes ``expm1`` of them: the
  toolbox's price check compares simple returns. The first date of the store has no return, so it
  is never in the returns subject.
- Target weights skip `outliers`. A weight is the trend signal (the mean of three signs, so
  -1, -2/3, -1/3, 0, ...) times the size, so a root's weights sit on a few levels; 6E's median is
  -1.05 with a median absolute deviation of 0.06, so a step from -1 to -1/3 is 11 deviations and
  is reported as an outlier. A step between levels is the signal changing, not a typo.
- The calendar is weekdays with no holidays, which is what the store's dates are. The toolbox
  needs an explicit calendar before its calendar checks run at all.

Secrets come from the environment and are never printed: the SQL URL is read by the store, and
the SMTP password and the Slack webhook URL are passed to the notifier as secrets. Channels are
optional: an email channel needs ``HALYARD_SMTP_HOST``, ``HALYARD_MAIL_FROM`` and
``HALYARD_MAIL_TO``; the Slack-style channel needs ``HALYARD_SLACK_WEBHOOK``. The outbox
(``FileChannel``) is always written. Exit status 1 means an error-level finding, so a scheduler
can stop the morning's order run.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import halyard_store
import halyard_tools
import numpy as np
import pandas as pd

from quant_toolbox.data import Table, as_calendar, load_config
from quant_toolbox.notify import (
    Channel,
    Delivery,
    EmailChannel,
    FileChannel,
    Notice,
    Notifier,
    Severity,
    render_markdown,
)
from quant_toolbox.quality import CHECKS, QualityConfig, QualityReport, Subject, run_checks

CONFIG_PATH = Path(__file__).with_name("halyard_quality.toml")
CALENDAR_NAME = "Halyard weekdays, no holidays"
WINDOW_ROWS = 60  # the subjects cover the sessions ending on the as-of date
TARGET_DAYS = 20  # the target weights are checked on the last this many of those sessions
MUTE_FOR = dt.timedelta(hours=24)
WEIGHT_CHECKS = tuple(check for check in CHECKS if check != "outliers")
Transport = Callable[[str, bytes], None]
Dataset = Any  # the store's dataset: columns (name -> values), index (ISO strings)


class HalyardSlack:
    """Posts each notice as Markdown to the fund's Slack incoming webhook. Owned by the fund.

    ``transport`` takes (url, body) and raises on failure; the default posts with urllib. A
    failure propagates, and the `Notifier` records it, so the webhook URL never reaches a log.
    """

    def __init__(self, url: str, *, transport: Transport | None = None, name: str = "slack"):
        self._url = url
        self._name = name
        self._transport: Transport = transport or _post

    @property
    def name(self) -> str:
        """The channel's name."""
        return self._name

    def send(self, notice: Notice) -> None:
        """Post ``notice``; raise if the webhook does not accept it."""
        body = json.dumps({"text": render_markdown(notice)}).encode("utf-8")
        self._transport(self._url, body)


def _post(url: str, body: bytes) -> None:
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10.0) as answer:
        if not 200 <= answer.status < 300:
            raise OSError(f"the Slack webhook answered HTTP {answer.status}")


def _dates(data: Dataset) -> list[dt.date]:
    return [dt.date.fromisoformat(text) for text in data.index or []]


def _rows(data: Dataset, rows: Sequence[int], columns: Sequence[str]) -> np.ndarray:
    values = np.array([data.column(name) for name in columns], dtype=float).T
    return values[list(rows)]


def _expiries(store: Any) -> dict[str, dt.date]:
    ref = store.get("ref_contract")
    return {
        code: dt.datetime.strptime(str(int(value)), "%Y%m%d").date()
        for code, value in zip(ref.index or [], ref.column("expiry_yyyymmdd"), strict=True)
    }


def default_as_of(store: Any) -> dt.date:
    """The latest date in the continuous price: the as-of date of a run with no ``--as-of``."""
    return _dates(store.get("cont_px"))[-1]


def window_rows(dates: Sequence[dt.date], as_of: dt.date, rows: int = WINDOW_ROWS) -> list[int]:
    """Row numbers of the ``rows`` dates ending on ``as_of``; refuses an as-of not in the data."""
    if as_of not in dates:
        raise ValueError(f"{as_of} is not a date in the store; the job needs a session's date.")
    end = list(dates).index(as_of)
    return list(range(max(0, end - rows + 1), end + 1))


def build_subjects(store: Any, as_of: dt.date) -> list[tuple[Subject, Sequence[str] | None]]:
    """The four subjects over the window, each with the checks it runs (None for all of them)."""
    cont = store.get("cont_px")
    dates = _dates(cont)
    rows = window_rows(dates, as_of)
    window = [dates[i] for i in rows]
    calendar = as_calendar(None, dates[0], dates[-1], name=CALENDAR_NAME)
    px = store.get("px_contract")
    expiry = _expiries(store)
    live = [code for code in px.columns if expiry[code] >= as_of]
    contracts = Subject(
        "px_contract", window, live, _rows(px, rows, live), "prices", calendar, as_of
    )
    cont_values = _rows(cont, rows, cont.columns)
    cont_table = Table(window, list(cont.columns), cont_values)
    continuous = Subject(
        "cont_px", window, list(cont.columns), cont_values, "prices", calendar, as_of
    )
    ret = store.get("ret_cont")
    ret_rows = [i for i in rows if i >= 1]  # the first date of the store has no return
    returns = Subject(
        "ret_cont",
        [dates[i] for i in ret_rows],
        list(ret.columns),
        np.expm1(_rows(ret, ret_rows, ret.columns)),  # the store's returns are log returns
        "returns",
        calendar,
        as_of,
        prices=cont_table,
    )
    days = window[-TARGET_DAYS:]
    frame = pd.DataFrame(cont.columns, index=pd.to_datetime(dates), dtype=float)
    roots = list(cont.columns)
    weights = np.array(
        [
            [
                halyard_tools.vol_target_weights(frame, day.isoformat()).weights[root]
                for root in roots
            ]
            for day in days
        ],
        dtype=float,
    )
    book = Subject("targets", days, roots, weights, "weights", calendar, as_of)
    return [(contracts, None), (continuous, None), (returns, None), (book, WEIGHT_CHECKS)]


def run_job(store: Any, as_of: dt.date, config: QualityConfig) -> QualityReport:
    """Run every subject's checks and merge the results into one report named ``halyard``."""
    reports = [
        run_checks(subject, checks=checks, config=config)
        for subject, checks in build_subjects(store, as_of)
    ]
    return QualityReport(
        "halyard",
        findings=tuple(found for report in reports for found in report.findings),
        checked=tuple(f"{report.name}/{check}" for report in reports for check in report.checked),
        skipped=tuple(f"{report.name}/{check}" for report in reports for check in report.skipped),
    )


def build_notifier(
    outbox: Path,
    state: Path,
    env: Mapping[str, str],
    *,
    smtp_factory: Any = None,
    transport: Transport | None = None,
    clock: Callable[[], dt.datetime] | None = None,
) -> Notifier:
    """The fund's channels: the outbox always, and email or Slack when configured."""
    channels: list[Channel] = [FileChannel(outbox, name="outbox")]
    secrets: list[str] = []
    password = env.get("HALYARD_SMTP_PASSWORD", "")
    url = env.get("HALYARD_SLACK_WEBHOOK", "")
    secrets.extend(value for value in (password, url) if value)
    if env.get("HALYARD_SMTP_HOST"):
        channels.append(
            EmailChannel(
                env["HALYARD_SMTP_HOST"],
                sender=_need(env, "HALYARD_MAIL_FROM"),
                recipients=_need(env, "HALYARD_MAIL_TO").split(","),
                username=env.get("HALYARD_SMTP_USER", ""),
                password=password,
                smtp_factory=smtp_factory,
            )
        )
    if url:
        channels.append(HalyardSlack(url, transport=transport))
    return Notifier(
        channels,
        minimum=Severity.WARNING,
        mute_repeats_for=MUTE_FOR,
        state=state,
        secrets=secrets,
        clock=clock,
    )


def _need(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, "")
    if not value:
        raise ValueError(f"set {name} to use the email channel, or unset HALYARD_SMTP_HOST")
    return value


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    """Run the job; return 0 when no error-level finding, 1 when there is one, 2 on a bad setup."""
    parser = argparse.ArgumentParser(description="Halyard pre-trade data-quality job")
    parser.add_argument("--outbox", type=Path, default=Path("quality/outbox.jsonl"))
    parser.add_argument("--state", type=Path, default=Path("quality/notifier.json"))
    parser.add_argument("--as-of", type=dt.date.fromisoformat, default=None)
    args = parser.parse_args(argv)
    environment = os.environ if env is None else env
    url = environment.get(halyard_store.URL_VARIABLE, "")
    if not url:
        print(f"set {halyard_store.URL_VARIABLE} to the fund's database", file=sys.stderr)
        return 2
    store = halyard_store.build_store(url)
    as_of = args.as_of or default_as_of(store)
    config = load_config(CONFIG_PATH, QualityConfig)
    report = run_job(store, as_of, config)
    notifier = build_notifier(args.outbox, args.state, environment)
    deliveries: list[Delivery] = notifier.notify(
        report.to_notice(source="halyard_quality", limit=10)
    )
    worst = report.worst.label if report.worst is not None else "none"
    print(
        f"as of {as_of}: {len(report.checked)} checks, {len(report.findings)} finding(s), "
        f"worst {worst}; " + ", ".join(f"{d.channel} {d.status}" for d in deliveries)
    )
    return 0 if report.passed(Severity.ERROR) else 1


if __name__ == "__main__":
    raise SystemExit(main())
