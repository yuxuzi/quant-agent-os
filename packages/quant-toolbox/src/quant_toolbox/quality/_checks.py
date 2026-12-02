"""The built-in checks, and `run_checks`, which runs them on one subject.

Each check is a plain function of a `Subject` and a `QualityConfig` that returns findings; the
runner fills in its id and severity. A check that does not apply to a subject's kind, or lacks
what it needs (a calendar, an as-of date, a second source), is listed as skipped, never failed.
"""

from __future__ import annotations

import datetime as dt
import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import replace

import numpy as np

from quant_toolbox.data import (
    CalendarError,
    TableError,
    as_calendar,
    configured_calendar,
    infer_frequency,
    period_noun,
    periods_behind,
)
from quant_toolbox.notify import Severity
from quant_toolbox.quality._model import (
    Check,
    Finding,
    QualityConfig,
    QualityError,
    QualityReport,
    Subject,
)


def _duplicate_dates(subject: Subject, config: QualityConfig) -> list[Finding]:
    counts = Counter(subject.dates)
    repeated = sorted(day for day, count in counts.items() if count > 1)
    if not repeated:
        return []
    return [
        Finding(
            f"{subject.name} has {len(repeated)} date(s) on more than one row, the first "
            f"{repeated[0]}; keep one row per date.",
            dates=tuple(repeated),
            count=len(repeated),
        )
    ]


def _unordered_dates(subject: Subject, config: QualityConfig) -> list[Finding]:
    backwards = [
        later
        for earlier, later in zip(subject.dates, subject.dates[1:], strict=False)
        if later < earlier
    ]
    if not backwards:
        return []
    return [
        Finding(
            f"{subject.name}'s dates run backwards {len(backwards)} time(s), first at "
            f"{backwards[0]}; sort the rows by date.",
            dates=tuple(backwards),
            count=len(backwards),
        )
    ]


def _calendar(subject: Subject) -> object:
    return as_calendar(subject.calendar) if subject.calendar is not None else configured_calendar()


def _sessions(subject: Subject) -> tuple[list[dt.date], list[dt.date]] | None:
    """Sessions with no row, and rows on days without a session; None without a calendar."""
    chosen = _calendar(subject)
    if chosen is None:
        return None
    days = sorted(set(subject.dates))
    try:
        sessions = set(chosen.sessions(days[0], days[-1]))  # type: ignore[attr-defined]
    except CalendarError:
        return None
    return sorted(sessions - set(days)), [day for day in days if day not in sessions]


def _off_calendar(subject: Subject, config: QualityConfig) -> list[Finding]:
    found = _sessions(subject)
    if found is None or not found[1]:
        return []
    off = found[1]
    return [
        Finding(
            f"{subject.name} has {len(off)} row(s) on days with no session, the first {off[0]}.",
            dates=tuple(off),
            count=len(off),
        )
    ]


def _missing_sessions(subject: Subject, config: QualityConfig) -> list[Finding]:
    found = _sessions(subject)
    if found is None or not found[0]:
        return []
    missing = found[0]
    return [
        Finding(
            f"{subject.name} has no row for {len(missing)} session(s), the first {missing[0]}.",
            dates=tuple(missing),
            count=len(missing),
        )
    ]


def _late(subject: Subject, config: QualityConfig) -> list[Finding]:
    if subject.as_of is None:
        return []
    days = sorted(set(subject.dates))
    try:
        frequency = infer_frequency(days)
    except TableError:
        return []
    noun = period_noun(frequency.periods_per_year)
    findings = []
    for name in subject.columns:
        values = subject.column(name)
        known = [
            day for day, value in zip(subject.dates, values, strict=True) if np.isfinite(value)
        ]
        if not known:
            continue
        last = max(known)
        behind = periods_behind(last, subject.as_of, frequency)
        if behind > config.late_periods:
            findings.append(
                Finding(
                    f"{name}'s last value is {last}, {behind:g} {noun} period(s) before the "
                    f"as-of date {subject.as_of}.",
                    column=name,
                    dates=(last,),
                )
            )
    return findings


def _percent_units(subject: Subject, config: QualityConfig) -> list[Finding]:
    findings = []
    for name in subject.columns:
        finite = [abs(float(v)) for v in subject.column(name) if np.isfinite(v) and v != 0.0]
        if not finite:
            continue
        typical = statistics.median(finite)
        if typical > config.percent_like:
            findings.append(
                Finding(
                    f"{name}'s returns look like percentages (typical size {typical:g}); "
                    "fractions are expected, 0.01 for 1%.",
                    column=name,
                )
            )
    return findings


CHECKS: dict[str, Check] = {
    check.id: check
    for check in (
        Check(
            "duplicate_dates",
            Severity.ERROR,
            _duplicate_dates,
            description="A date on more than one row.",
        ),
        Check(
            "unordered_dates",
            Severity.ERROR,
            _unordered_dates,
            description="Dates that run backwards.",
        ),
        Check(
            "off_calendar",
            Severity.WARNING,
            _off_calendar,
            description="Rows on days the calendar has no session.",
        ),
        Check(
            "missing_sessions",
            Severity.WARNING,
            _missing_sessions,
            description="Sessions of the calendar with no row.",
        ),
        Check(
            "late",
            Severity.ERROR,
            _late,
            description="A column's last value too many periods before the as-of date.",
        ),
        Check(
            "percent_units",
            Severity.ERROR,
            _percent_units,
            ("returns",),
            description="Returns that look like percentages, not fractions.",
        ),
    )
}


def run_checks(
    subject: Subject,
    *,
    checks: Sequence[str | Check] | None = None,
    config: QualityConfig | None = None,
    severity: Mapping[str, Severity] | None = None,
) -> QualityReport:
    """Run ``checks`` (ids of `CHECKS`, or a firm's own `Check`s; all built-ins by default).

    ``severity`` overrides a check's default severity by id. A check whose kinds exclude the
    subject's kind is listed in the report as skipped. An unknown id is refused.
    """
    chosen = config or QualityConfig()
    overrides = dict(severity or {})
    selected: list[Check] = []
    for item in checks if checks is not None else list(CHECKS):
        if isinstance(item, Check):
            selected.append(item)
        elif item in CHECKS:
            selected.append(CHECKS[item])
        else:
            raise QualityError(f"No check {item!r}; the checks are {', '.join(CHECKS)}.")
    unknown = sorted(set(overrides) - {check.id for check in selected})
    if unknown:
        raise QualityError(f"severity names checks not run: {', '.join(unknown)}.")
    findings: list[Finding] = []
    checked: list[str] = []
    skipped: list[str] = []
    for check in selected:
        if subject.kind not in check.kinds:
            skipped.append(check.id)
            continue
        level = overrides.get(check.id, check.severity)
        findings += [replace(f, check=check.id, severity=level) for f in check.run(subject, chosen)]
        checked.append(check.id)
    return QualityReport(subject.name, tuple(findings), tuple(checked), tuple(skipped))
