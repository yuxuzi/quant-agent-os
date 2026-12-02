"""Corvane's morning data-quality job: check the fund's datasets, then tell the people who must act.

Run each morning after the load into Snowflake, with the business date the feed should be at:

    CORVANE_SQL_URL=estate://<dir> uv run python site/corvane_quality.py --as-of 2026-06-04 \
        --vendor-dir <dir>/s3/corvane-raw/raw/vendor-benchmark --outbox <dir>/outbox

The job reads the datasets through the store, the corporate actions and countries from the
curated tables, and the vendor's benchmark constituent files from S3 (here, a local mirror). It
checks prices, returns, benchmark and fund holdings with the toolbox's checks and the fund's own
(a market's closures, excluded holdings, the mandate caps, the benchmark sum), explains the
findings that corporate actions account for, and sends one notice. The notice goes to the file
outbox and, when CORVANE_DISCORD_WEBHOOK is set, to the fund's Discord channel. A repeat of the
same problems is muted for 20 hours, using a state file in the outbox.

`assess` is a pure function of `Inputs`, so the tests run it on planted data without a database.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import pandera.pandas as pa
from pandera.typing import Series

from quant_toolbox.data import Table, as_calendar, load_config
from quant_toolbox.notify import FileChannel, Notifier, Severity, render_markdown
from quant_toolbox.notify._notice import Notice
from quant_toolbox.quality import (
    Check,
    Finding,
    Kind,
    QualityConfig,
    QualityError,
    QualityReport,
    Subject,
    run_checks,
)
from quant_toolbox.quality.pandera import schema_check

SITE = Path(__file__).resolve().parent
if str(SITE) not in sys.path:
    sys.path.insert(0, str(SITE))

from corvane_store import CorvaneDatasetStore, connect  # noqa: E402

CONFIG = SITE / "corvane_quality.toml"
DISCORD_LIMIT = 2000  # Discord rejects a message longer than this many characters
MUTE_FOR = dt.timedelta(hours=20)
WEIGHT_TOLERANCE = 1e-12
SUM_TOLERANCE = 1e-6

# The fund's market closures, by country: the JP market was shut on these weekdays while the US
# and European books traded. The rows exist (other markets traded), so the JP cells are missing.
CLOSURES: dict[str, frozenset[dt.date]] = {
    "JP": frozenset(
        dt.date.fromisoformat(day)
        for day in (
            "2026-02-11",
            "2026-03-20",
            "2026-04-29",
            "2026-05-04",
            "2026-05-05",
            "2026-05-06",
        )
    )
}
CASH = "CASH_USD"
EXPLAINED_BY_ACTION = frozenset({"split_like", "price_return_mismatch"})
DELISTING = "CASH_MERGER"


# ===== pandera mandate models ====================================================================

SECURITY_COLUMNS = r"^(?!date$).+"  # every column but the date: one weight per security


class LongOnly(pa.DataFrameModel):
    """A long-only holding with no cap: no weight is negative or above the whole portfolio."""

    weights: Series[float] = pa.Field(
        alias=SECURITY_COLUMNS, regex=True, ge=-WEIGHT_TOLERANCE, le=1.0 + WEIGHT_TOLERANCE
    )

    class Config:
        """The frame is not coerced; a security's column is checked cell by cell."""

        strict = False
        coerce = False


class CappedAt7(pa.DataFrameModel):
    """The pension mandate and the LCC composite: no position above 7%."""

    weights: Series[float] = pa.Field(
        alias=SECURITY_COLUMNS,
        regex=True,
        ge=-WEIGHT_TOLERANCE,
        le=0.07 + WEIGHT_TOLERANCE,
    )

    class Config:
        """The frame is not coerced; a security's column is checked cell by cell."""

        strict = False
        coerce = False


class CappedAt5(pa.DataFrameModel):
    """The sovereign fund's mandate: no position above 5%."""

    weights: Series[float] = pa.Field(
        alias=SECURITY_COLUMNS,
        regex=True,
        ge=-WEIGHT_TOLERANCE,
        le=0.05 + WEIGHT_TOLERANCE,
    )

    class Config:
        """The frame is not coerced; a security's column is checked cell by cell."""

        strict = False
        coerce = False


class BenchmarkWeights(pa.DataFrameModel):
    """A benchmark's weight in each security on each date: none negative."""

    weights: Series[float] = pa.Field(
        alias=SECURITY_COLUMNS, regex=True, ge=-WEIGHT_TOLERANCE, le=1.0 + WEIGHT_TOLERANCE
    )

    class Config:
        """The frame is not coerced; a security's column is checked cell by cell."""

        strict = False
        coerce = False


def weights_sum_to_one() -> Check:
    """Each date's weights sum to one (cash included). Row-level, so one finding names the dates.

    A row-level pandera check would be reported once per security column, so the sum is a check
    of the fund's own: one finding with its dates and the total it found.
    """

    def run(subject: Subject, config: QualityConfig) -> list[Finding]:
        totals = np.nansum(np.asarray(subject.values, dtype=np.float64), axis=1)
        rows = [row for row in range(len(totals)) if abs(totals[row] - 1.0) > SUM_TOLERANCE]
        if not rows:
            return []
        return [
            Finding(
                f"{subject.name}'s weights sum to {totals[rows[0]]:.6f} on {len(rows)} date(s), "
                f"the first on {subject.dates[rows[0]]}; the weights should sum to one.",
                dates=tuple(subject.dates[row] for row in rows),
                count=len(rows),
            )
        ]

    return Check(
        "weights_sum_to_one",
        Severity.ERROR,
        run,
        ("weights",),
        "Weights that do not sum to one on a date.",
    )


def as_schema(model: type[pa.DataFrameModel]) -> Any:
    """The model as the schema `schema_check` takes: its ``validate`` has more arguments."""
    return model


# ===== the fund's own checks =====================================================================


def missing_outside_closures(country_of: Mapping[str, str]) -> Check:
    """A missing value between a security's first and last value, unless its market was closed.

    The toolbox's `missing_values` has no calendar, so it reports every JP security on the six JP
    closures. This check reads each security's country and skips the closures of that market.
    """

    def run(subject: Subject, config: QualityConfig) -> list[Finding]:
        findings: list[Finding] = []
        for name in subject.columns:
            closed = CLOSURES.get(country_of.get(name, ""), frozenset())
            finite = np.isfinite(subject.column(name))
            if not finite.any():
                continue
            first = int(np.argmax(finite))
            last = len(finite) - 1 - int(np.argmax(finite[::-1]))
            holes = [
                row
                for row in range(first, last + 1)
                if not finite[row] and subject.dates[row] not in closed
            ]
            if holes:
                findings.append(
                    Finding(
                        f"{name} has {len(holes)} missing value(s) that its market was open for, "
                        f"the first on {subject.dates[holes[0]]}.",
                        column=name,
                        dates=tuple(subject.dates[row] for row in holes),
                        count=len(holes),
                    )
                )
        return findings

    return Check(
        "missing_outside_closures",
        Severity.WARNING,
        run,
        ("prices", "returns"),
        "A missing value on a day the security's market was open.",
    )


def excluded_holdings(excluded: frozenset[str]) -> Check:
    """A position in a security the account's mandate excludes (tobacco, for two accounts)."""

    def run(subject: Subject, config: QualityConfig) -> list[Finding]:
        findings: list[Finding] = []
        for name in subject.columns:
            if name not in excluded:
                continue
            values = subject.column(name)
            rows = [row for row in range(len(values)) if values[row] > WEIGHT_TOLERANCE]
            if rows:
                findings.append(
                    Finding(
                        f"{name} is held on {len(rows)} date(s) although the account excludes "
                        f"it, the first on {subject.dates[rows[0]]}.",
                        column=name,
                        dates=tuple(subject.dates[row] for row in rows),
                        count=len(rows),
                    )
                )
        return findings

    return Check(
        "excluded_holdings",
        Severity.ERROR,
        run,
        ("weights",),
        "A holding in a security the account's mandate excludes.",
    )


# ===== inputs ====================================================================================

HOLDINGS: dict[str, tuple[type[pa.DataFrameModel], str | None]] = {
    "weights_lcc": (CappedAt7, None),
    "weights_sma_pen_a": (CappedAt7, None),
    "weights_sma_fnd_b": (LongOnly, "mandate_flags_sma_fnd_b"),
    "weights_sma_swf_c": (CappedAt5, "mandate_flags_sma_swf_c"),
    "weights_gq": (LongOnly, None),
}
BENCHMARKS: dict[str, str] = {
    "bench_w_bm_us300": "BM_US300",
    "bench_w_bm_global200": "BM_GLOBAL200",
}
PRICE_CHECKS: tuple[str | Check, ...] = (
    "duplicate_dates",
    "unordered_dates",
    "off_calendar",
    "missing_sessions",
    "late",
    "nonpositive_prices",
    "split_like",
    "stale_values",
    "constant_column",
    "coverage_drop",
)
RETURN_CHECKS: tuple[str | Check, ...] = (
    "duplicate_dates",
    "unordered_dates",
    "off_calendar",
    "missing_sessions",
    "late",
    "percent_units",
    "stale_values",
    "outliers",
    "constant_column",
    "coverage_drop",
    "price_return_mismatch",
)
BENCH_CHECKS: tuple[str | Check, ...] = (
    "duplicate_dates",
    "unordered_dates",
    "off_calendar",
    "missing_sessions",
    "late",
    "percent_units",
    "outliers",
    "coverage_drop",
)
FX_CHECKS: tuple[str | Check, ...] = (
    "duplicate_dates",
    "unordered_dates",
    "late",
    "percent_units",
    "outliers",
)
WEIGHT_CHECKS: tuple[str | Check, ...] = (
    "duplicate_dates",
    "unordered_dates",
    "off_calendar",
    "missing_sessions",
    "late",
    "missing_values",
    "constant_column",
    "coverage_drop",
    "leverage",
)


@dataclass(frozen=True)
class Inputs:
    """Everything the job reads, as tables: the datasets, the vendor's files, and the facts used.

    ``actions`` are (security, date, action type) from the corporate-actions table; ``country_of``
    maps a security to its market; ``excluded`` maps a holding dataset to the securities its
    account excludes.
    """

    prices: Table
    returns: Table
    bench_returns: Table
    fx_returns: Table
    holdings: dict[str, Table]
    benchmarks: dict[str, Table]
    vendor: dict[str, Table]
    excluded: dict[str, frozenset[str]]
    country_of: dict[str, str]
    actions: tuple[tuple[str, dt.date, str], ...]


@dataclass(frozen=True)
class Assessment:
    """The job's report, and how many findings the corporate actions explained."""

    report: QualityReport
    explained: int


def _calendar_subject(
    name: str, table: Table, kind: Kind, as_of: dt.date, **options: Any
) -> Subject:
    calendar = as_calendar(first=table.dates[0], last=table.dates[-1])
    return Subject.from_table(name, table, kind, calendar=calendar, as_of=as_of, **options)


def plan(inputs: Inputs, as_of: dt.date) -> list[tuple[Subject, Sequence[str | Check]]]:
    """Each subject with the checks it gets. Benchmarks and holdings add the fund's own."""
    country_of = inputs.country_of
    gaps = missing_outside_closures(country_of)
    plan: list[tuple[Subject, Sequence[str | Check]]] = [
        (_calendar_subject("prices", inputs.prices, "prices", as_of), [*PRICE_CHECKS, gaps]),
        (
            _calendar_subject("returns", inputs.returns, "returns", as_of, prices=inputs.prices),
            [*RETURN_CHECKS, gaps],
        ),
        (
            _calendar_subject("bench_returns", inputs.bench_returns, "returns", as_of),
            BENCH_CHECKS,
        ),
        (
            _calendar_subject("fx_returns", inputs.fx_returns, "returns", as_of),
            FX_CHECKS,
        ),
    ]
    for dataset, (model, excluded_flags) in HOLDINGS.items():
        checks: list[str | Check] = [
            *WEIGHT_CHECKS,
            schema_check(as_schema(model), id="position_limits"),
        ]
        if excluded_flags is not None:
            checks.append(excluded_holdings(inputs.excluded[dataset]))
        plan.append(
            (_calendar_subject(dataset, inputs.holdings[dataset], "weights", as_of), checks)
        )
    for dataset in BENCHMARKS:
        plan.append(
            (
                _calendar_subject(
                    dataset,
                    inputs.benchmarks[dataset],
                    "weights",
                    as_of,
                    reference=inputs.vendor[dataset],
                ),
                [
                    *WEIGHT_CHECKS,
                    "source_mismatch",
                    weights_sum_to_one(),
                    schema_check(as_schema(BenchmarkWeights), id="benchmark_no_short"),
                ],
            )
        )
    return plan


def explain(
    findings: Sequence[Finding], actions: Sequence[tuple[str, dt.date, str]], as_of: dt.date
) -> tuple[list[Finding], int]:
    """Drop the findings that a corporate action on the same security and date accounts for.

    A split or spin-off shows in the raw close and in a return-to-price mismatch on its ex-date:
    the prices are raw by design, so those are expected. A delisting ends a security's prices,
    so its late value is expected once the delisting date has passed. Anything else is kept.
    """
    on_action = {(security, day) for security, day, _ in actions}
    delisted = {security for security, day, kind in actions if kind == DELISTING and day <= as_of}
    kept: list[Finding] = []
    explained = 0
    for finding in findings:
        if finding.check in EXPLAINED_BY_ACTION and finding.column:
            days = [day for day in finding.dates if (finding.column, day) not in on_action]
            explained += len(finding.dates) - len(days)
            if not days:
                continue
            if len(days) != len(finding.dates):
                finding = replace(finding, dates=tuple(days), count=len(days))
        elif finding.check == "late" and finding.column in delisted:
            explained += 1
            continue
        kept.append(finding)
    return kept, explained


def assess(inputs: Inputs, as_of: dt.date, config: QualityConfig) -> Assessment:
    """Run every check on every subject, explain what the corporate actions account for."""
    findings: list[Finding] = []
    checked: list[str] = []
    skipped: list[str] = []
    for subject, checks in plan(inputs, as_of):
        report = run_checks(subject, checks=checks, config=config)
        findings += [
            replace(finding, message=f"{subject.name}: {finding.message}")
            for finding in report.findings
        ]
        checked += [f"{subject.name}/{check}" for check in report.checked]
        skipped += [f"{subject.name}/{check}" for check in report.skipped]
    kept, explained = explain(findings, inputs.actions, as_of)
    report = QualityReport("corvane-morning", tuple(kept), tuple(checked), tuple(skipped))
    return Assessment(report, explained)


# ===== reading the estate ========================================================================


def _table(store: Any, dataset: str, drop: Sequence[str] = ()) -> Table:
    """A dataset from the store as a `Table`, without the columns named in ``drop``."""
    data = store.get(dataset)
    if not data.index:
        raise QualityError(f"Dataset {dataset} has no dates; the job cannot check it.")
    names = [name for name in data.columns if name not in drop]
    dates = [dt.date.fromisoformat(value) for value in data.index]
    values = np.array([data.columns[name] for name in names], dtype=np.float64).T
    return Table(dates, names, values)


def read_vendor(directory: Path, benchmark: str) -> Table:
    """The vendor's constituent weights for ``benchmark``, one row per rebalance date.

    The vendor files are percentages to eight decimals, written on each rebalance date, with one
    row per benchmark and security. A security absent from a date has weight zero.
    """
    files = sorted(directory.glob("constituents_*.csv"))
    if not files:
        raise QualityError(f"No vendor constituent files in {directory}; the job needs them.")
    by_day: dict[dt.date, dict[str, float]] = {}
    for path in files:
        day = dt.datetime.strptime(path.stem.removeprefix("constituents_"), "%Y%m%d").date()
        weights = by_day.setdefault(day, {})
        with path.open(newline="", encoding="utf-8") as handle:
            for record in csv.DictReader(handle):
                if record["benchmark_id"] == benchmark:
                    weights[record["security_id"]] = float(record["weight_pct"]) / 100.0
    days = sorted(by_day)
    securities = sorted({name for weights in by_day.values() for name in weights})
    matrix = np.zeros((len(days), len(securities)), dtype=np.float64)
    for row, day in enumerate(days):
        for column, name in enumerate(securities):
            matrix[row, column] = by_day[day].get(name, 0.0)
    return Table(days, securities, matrix)


def load_inputs(connection: Any, vendor_dir: Path) -> Inputs:
    """Read the estate into `Inputs`: the store's datasets, the curated facts, the vendor files."""
    store = CorvaneDatasetStore(connection)
    prices = _table(store, "px_close_local")
    actions = tuple(
        (str(sid), dt.date.fromisoformat(str(day)[:10]), str(kind))
        for sid, day, kind in connection.fetch(
            "SELECT SECURITY_ID, EX_DATE, ACTION_TYPE FROM CORVANE.CURATED.CORP_ACTIONS"
        )
    )
    country_of = {
        str(sid): str(country)
        for sid, country in connection.fetch(
            "SELECT SECURITY_ID, COUNTRY FROM CORVANE.CURATED.SECURITY_MASTER"
        )
    }
    excluded: dict[str, frozenset[str]] = {}
    for dataset, (_, flags) in HOLDINGS.items():
        if flags is not None:
            flagged = store.get(flags)
            names = flagged.index or []
            excluded[dataset] = frozenset(
                name for name, flag in zip(names, flagged.columns["excluded"], strict=True) if flag
            )
    return Inputs(
        prices=prices,
        returns=_table(store, "px_ret_local", drop=[CASH]),
        bench_returns=_table(store, "bench_ret"),
        fx_returns=_table(store, "fx_ret", drop=["USD"]),
        holdings={dataset: _table(store, dataset) for dataset in HOLDINGS},
        benchmarks={dataset: _table(store, dataset) for dataset in BENCHMARKS},
        vendor={
            dataset: read_vendor(vendor_dir, benchmark) for dataset, benchmark in BENCHMARKS.items()
        },
        excluded=excluded,
        country_of=country_of,
        actions=actions,
    )


# ===== notifying =================================================================================

Transport = Callable[[str, bytes], None]


def _post(url: str, body: bytes) -> None:
    """POST a JSON body to a webhook and read the reply. The only place the network is used."""
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        response.read()


class DiscordWebhook:
    """The fund's Discord channel: a notice as one message. Owned by the fund, not shipped.

    ``transport`` posts (url, body); it defaults to a `urllib` POST, and tests pass their own.
    Discord rejects a message over 2000 characters, so the text is cut to that.
    """

    def __init__(self, url: str, *, name: str = "discord", transport: Transport = _post) -> None:
        self._url = url
        self._name = name
        self._transport = transport

    @property
    def name(self) -> str:
        """The channel's name, shown in each delivery."""
        return self._name

    def send(self, notice: Notice) -> None:
        """Post ``notice`` as Markdown text, or raise what the transport raised."""
        content = render_markdown(notice)[:DISCORD_LIMIT]
        self._transport(self._url, json.dumps({"content": content}).encode("utf-8"))


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    transport: Transport | None = None,
) -> int:
    """Run the morning job. Returns 0 when the job ran; a failed channel is reported, not raised."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--as-of", required=True, type=dt.date.fromisoformat)
    parser.add_argument("--vendor-dir", required=True, type=Path)
    parser.add_argument("--outbox", required=True, type=Path)
    args = parser.parse_args(argv)
    env = dict(os.environ if environ is None else environ)

    connection = connect(env)
    inputs = load_inputs(connection, args.vendor_dir)
    config = load_config(CONFIG, QualityConfig)
    assessment = assess(inputs, args.as_of, config)
    notice = assessment.report.to_notice(source="corvane morning data-quality job", limit=10)

    channels: list[Any] = [FileChannel(args.outbox / "notices.jsonl")]
    url = env.get("CORVANE_DISCORD_WEBHOOK", "")
    if url:
        channels.append(DiscordWebhook(url, transport=transport or _post))
    notifier = Notifier(
        channels,
        minimum=Severity.WARNING,
        mute_repeats_for=MUTE_FOR,
        state=args.outbox / "notifier-state.json",
        secrets=[url] if url else [],
    )
    deliveries = notifier.notify(notice)
    print(f"{len(assessment.report.findings)} finding(s); {assessment.explained} explained")
    for delivery in deliveries:
        suffix = f" ({delivery.error})" if delivery.error else ""
        print(f"{delivery.channel}: {delivery.status}{suffix}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
