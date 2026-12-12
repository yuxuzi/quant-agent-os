"""What a quality check reads (`Subject`), what it finds (`Finding`), and the report of a run."""

from __future__ import annotations

import datetime as dt
import hashlib
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np

from quant_toolbox._types import BoolArray, FloatArray
from quant_toolbox.data import STALE_PERIODS, Table
from quant_toolbox.notify import Notice, Severity

Kind = Literal["returns", "prices", "weights"]
KINDS: tuple[Kind, ...] = ("returns", "prices", "weights")
RETURN_BASES = ("simple", "log")
Lifetime = tuple[dt.date | None, dt.date | None]  # first and last expected date


class QualityError(ValueError):
    """Raised when data cannot be checked at all; the message says what to fix."""


@dataclass(frozen=True)
class QualityConfig:
    """The thresholds every check uses. Flat keys, so `data.load_config` reads them from TOML."""

    outlier_mads: float = 10.0  # a value this many median absolute deviations from the median
    # Unchanged prices, or exact zero returns, in a row: this is the daily value. Weekly data needs
    # one less, monthly and quarterly two less (see `_checks._stale_threshold`).
    stale_run: int = 5
    late_periods: float = float(STALE_PERIODS)  # a last date this many periods before the as-of
    percent_like: float = 0.2  # a typical absolute return above this looks like a percentage
    coverage_drop: float = 0.5  # a date with fewer values than this share of the median count
    mismatch_tolerance: float = 1e-6  # absolute difference allowed between two sources
    restatement_tolerance: float = 1e-9  # absolute change allowed between vintages of a value
    split_tolerance: float = 0.05  # a price ratio this close to a split ratio looks like a split
    split_ratios: tuple[float, ...] = (2.0, 3.0, 4.0, 5.0, 10.0, 0.5, 1 / 3, 0.25, 0.2, 0.1)
    max_gross: float = 2.0  # sum of absolute weights allowed on a date
    max_net: float = 1.0  # absolute sum of weights allowed on a date
    max_position: float = math.inf  # largest absolute weight allowed in one column (TOML: inf)
    sum_tolerance: float = 1e-6  # allowed gap between weights' sum and a subject's target_sum
    price_return_tolerance: float = 1e-6  # allowed gap between a return and its prices' change
    return_basis: str = "simple"  # "log" when returns are log changes of the prices
    # Last, so positional arguments to the fields above keep their meaning.
    max_turnover: float = math.inf  # sum of absolute weight changes in one period (TOML: inf)
    # How many periods apart two columns may be and still be one asset under a new id (`id_change`).
    id_change_gap: int = 3

    def __post_init__(self) -> None:
        if math.isnan(self.max_turnover) or self.max_turnover < 0:
            raise QualityError(
                f"max_turnover is a limit of zero or more (inf for none), not {self.max_turnover}."
            )
        if self.id_change_gap < 0:
            raise QualityError(
                f"id_change_gap is a count of periods, zero or more, not {self.id_change_gap}."
            )
        if self.return_basis not in RETURN_BASES:
            raise QualityError(
                f"return_basis is one of {', '.join(RETURN_BASES)}, not {self.return_basis!r}."
            )


@dataclass(frozen=True)
class Subject:
    """A wide table to check, before it becomes a `Table`: dates may repeat or run backwards.

    ``kind`` says what the values are. ``calendar`` (anything `data.as_calendar` reads) and
    ``as_of`` enable the session and lateness checks; ``reference`` (a second source of the same
    figures) and ``prices`` (the prices returns should come from) enable the comparisons.

    ``lifetimes`` gives a column's first and last expected date (a listing, an expiry, a
    liquidation; None for open): values outside it are ignored, a column that ended is late only
    against its end, and coverage counts only live columns. ``late_periods`` sets, per column, how
    many periods late it may publish, over `QualityConfig.late_periods`. ``calendars`` gives a
    column its own market's calendar (anything `data.as_calendar` reads, with a range), so a gap
    on that market's holiday is not missing. ``target_sum`` is what weights must add up to on
    every date: 1.0 for a fully invested book or a benchmark. ``periods_per_year`` (None for
    unknown) scales the percent check to the frequency; see `QualityConfig.percent_like`.
    """

    name: str
    dates: Sequence[dt.date]
    columns: Sequence[str]
    values: FloatArray
    kind: Kind = "returns"
    calendar: object = None
    as_of: dt.date | None = None
    reference: Table | None = None
    prices: Table | None = None
    lifetimes: Mapping[str, Lifetime] = field(default_factory=dict)
    late_periods: Mapping[str, float] = field(default_factory=dict)
    calendars: Mapping[str, object] = field(default_factory=dict)
    target_sum: float | None = None
    # Last, so positional arguments to the fields above keep their meaning. With it, the percent
    # check scales its threshold to this frequency; None keeps `QualityConfig.percent_like`.
    periods_per_year: int | None = None

    def __post_init__(self) -> None:
        if self.periods_per_year is not None and self.periods_per_year < 1:
            raise QualityError(
                f"{self.name}: periods_per_year is the number of returns per year, 1 or more "
                f"(12 monthly, 252 daily), not {self.periods_per_year}."
            )
        if self.kind not in KINDS:
            raise QualityError(f"kind must be one of {', '.join(KINDS)}, not {self.kind!r}.")
        shape = np.shape(self.values)
        if shape != (len(self.dates), len(self.columns)):
            raise QualityError(
                f"{self.name}: values are {shape}, but there are {len(self.dates)} dates and "
                f"{len(self.columns)} columns; a subject needs one row per date."
            )
        named = set(self.lifetimes) | set(self.late_periods) | set(self.calendars)
        unknown = sorted(named - set(self.columns))
        if unknown:
            raise QualityError(
                f"{self.name}: lifetimes, late_periods, or calendars name columns it does not "
                f"have: {', '.join(unknown)}."
            )
        for name, (first, last) in self.lifetimes.items():
            if first is not None and last is not None and last < first:
                raise QualityError(f"{self.name}: {name}'s lifetime ends {last} before {first}.")

    @classmethod
    def from_table(cls, name: str, table: Table, kind: Kind = "returns", **options: Any) -> Subject:
        """A subject from a `Table`; ``options`` are the other fields."""
        return cls(name, list(table.dates), list(table.columns), table.values, kind, **options)

    def live(self, name: str) -> BoolArray:
        """Whether each row lies inside ``name``'s lifetime; every row without one."""
        first, last = self.lifetimes.get(name, (None, None))
        return np.array(
            [
                (first is None or day >= first) and (last is None or day <= last)
                for day in self.dates
            ],
            dtype=bool,
        )

    def column(self, name: str) -> FloatArray:
        """One column's values as floats, NaN outside its lifetime."""
        values = np.asarray(self.values, dtype=np.float64)[:, list(self.columns).index(name)]
        return np.where(self.live(name), values, np.nan) if name in self.lifetimes else values

    def grid(self) -> FloatArray:
        """All values as floats, dates by columns, NaN outside each column's lifetime."""
        if not self.lifetimes:
            return np.asarray(self.values, dtype=np.float64)
        return np.column_stack([self.column(name) for name in self.columns])


@dataclass(frozen=True)
class Finding:
    """One problem: which check found it, how serious it is, where, and in a sentence."""

    message: str
    column: str = ""
    dates: tuple[dt.date, ...] = ()
    count: int = 1
    check: str = ""
    severity: Severity = Severity.WARNING

    def to_dict(self) -> dict[str, Any]:
        """The finding as JSON-safe values."""
        return {
            "check": self.check,
            "severity": self.severity.label,
            "column": self.column,
            "dates": [day.isoformat() for day in self.dates],
            "count": self.count,
            "message": self.message,
        }


Run = Callable[[Subject, QualityConfig], list[Finding]]


@dataclass(frozen=True)
class Check:
    """A named check: what it looks for, its default severity, the kinds of data it reads, and the
    `Subject` attributes it needs (such as ``("reference",)``); without them it is skipped."""

    id: str
    severity: Severity
    run: Run
    kinds: tuple[Kind, ...] = KINDS
    description: str = ""
    needs: tuple[str, ...] = ()
    applies: Callable[[Subject], bool] | None = None  # False skips it, as a missing need does


@dataclass(frozen=True)
class QualityReport:
    """What a run found in one subject. The data itself is never changed by a check."""

    name: str
    findings: tuple[Finding, ...] = ()
    checked: tuple[str, ...] = ()
    skipped: tuple[str, ...] = field(default=())

    @property
    def worst(self) -> Severity | None:
        """The most serious finding's severity, or None when nothing was found."""
        return max((finding.severity for finding in self.findings), default=None)

    def at_least(self, severity: Severity) -> list[Finding]:
        """The findings at or above ``severity``."""
        return [finding for finding in self.findings if finding.severity >= severity]

    def passed(self, fail_at: Severity = Severity.ERROR) -> bool:
        """Whether no finding is at or above ``fail_at``."""
        return not self.at_least(fail_at)

    def to_dict(self) -> dict[str, Any]:
        """The report as JSON-safe values."""
        worst = self.worst
        return {
            "name": self.name,
            "worst": worst.label if worst is not None else None,
            "checked": list(self.checked),
            "skipped": list(self.skipped),
            "findings": [finding.to_dict() for finding in self.findings],
        }

    def to_notice(self, *, source: str = "", link: str = "", limit: int = 10) -> Notice:
        """A notice of this report: its worst severity, and up to ``limit`` findings as facts.

        Its key changes only when the set of problems (check and column) changes, so a
        `Notifier` that mutes repeats alerts once per new problem, not once per run.
        """
        if not self.findings:
            return Notice(
                f"Data quality: {self.name} passed",
                f"{len(self.checked)} checks found nothing.",
                Severity.INFO,
                source,
                link=link,
                key=f"quality:{self.name}:passed",
            )
        problems = sorted({f"{finding.check}/{finding.column}" for finding in self.findings})
        digest = hashlib.sha256("\n".join(problems).encode()).hexdigest()[:12]
        facts = tuple(
            (f"{finding.severity.label} {finding.check}", finding.message)
            for finding in sorted(self.findings, key=lambda found: -found.severity)[:limit]
        )
        more = len(self.findings) - len(facts)
        summary = f"{len(self.findings)} finding(s) from {len(self.checked)} checks." + (
            f" {more} more are in the report." if more > 0 else ""
        )
        return Notice(
            f"Data quality: {len(self.findings)} problem(s) in {self.name}",
            summary,
            self.worst or Severity.WARNING,
            source,
            facts,
            link,
            key=f"quality:{self.name}:{digest}",
        )
