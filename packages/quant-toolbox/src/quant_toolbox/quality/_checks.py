"""The built-in checks, and `run_checks`, which runs them on one subject.

Each check is a plain function of a `Subject` and a `QualityConfig` that returns findings; the
runner fills in its id and severity. A check that does not apply to a subject's kind, or lacks
what it needs (a calendar, an as-of date, a second source), is listed as skipped, never failed.
"""

from __future__ import annotations

import datetime as dt
import math
import re
import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import replace

import numpy as np

from quant_toolbox._ids import SAME_VALUE, id_pairs
from quant_toolbox._levels import looks_like_levels
from quant_toolbox._splits import split_factor as _split_factor
from quant_toolbox._types import FloatArray
from quant_toolbox._zeros import SCATTERED_SHARE, closure_rows, rounding_zeros
from quant_toolbox.data import (
    OUTLIER_MADS,
    CalendarError,
    TableError,
    as_calendar,
    configured_calendar,
    infer_frequency,
    percent_threshold,
    period_noun,
    periods_behind,
)
from quant_toolbox.notify import Severity
from quant_toolbox.quality._causes import column_causes
from quant_toolbox.quality._compare import EQUAL, cell_kinds, neighbours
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
            f'{repeated[0]}; keep one row per date: qf.fix(frame, "keep_last_repeat") keeps the '
            "last row of each, the restatement (drop_repeated_rows drops exact repeats only).",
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


def _has_calendar(subject: Subject) -> bool:
    return _calendar(subject) is not None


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
        end = subject.lifetimes.get(name, (None, None))[1]
        due = end if end is not None and end < subject.as_of else subject.as_of
        behind = periods_behind(last, due, frequency)
        if behind > subject.late_periods.get(name, config.late_periods):
            against = "its end" if due != subject.as_of else "the as-of date"
            findings.append(
                Finding(
                    f"{name}'s last value is {last}, {behind:g} {noun} period(s) before "
                    f"{against} {due}.",
                    column=name,
                    dates=(last,),
                )
            )
    return findings


def _percent_units(subject: Subject, config: QualityConfig) -> list[Finding]:
    findings = []
    threshold = percent_threshold(subject.periods_per_year, config.percent_like)
    for name in subject.columns:
        values = [float(v) for v in subject.column(name) if np.isfinite(v)]
        finite = [abs(value) for value in values if value != 0.0]
        if not finite:
            continue
        typical = statistics.median(finite)
        if typical > threshold:
            if looks_like_levels(values, typical):
                # A NAV or a price, near 100 and smooth, is a level: a percent check is the wrong
                # reading of it (census 1.1d, T-14).
                findings.append(
                    Finding(
                        f"{name} looks like levels (a NAV or a price, near {typical:g}), not "
                        "returns: convert with frame.pct_change(), since the checks expect "
                        "fractions.",
                        column=name,
                    )
                )
                continue
            findings.append(
                Finding(
                    f"{name}'s returns look like percentages (typical size {typical:g}); "
                    "fractions are expected, 0.01 for 1%. If these are scores or signals rather "
                    "than returns, leave percent_units out: qf.check(frame, ...) with the checks "
                    "you want.",
                    column=name,
                )
            )
    return findings


NORMAL_MAD = 1.4826  # standard deviations per median absolute deviation, for a normal series
# A return of exactly -100% (within this) is a total loss; below it, a simple return cannot be
# (census 1.1d, T-11): it is a mistyped value.
TOTAL_LOSS_TOLERANCE = 1e-9
LEVERAGE_TOLERANCE = 1e-12  # float noise allowed above a leverage limit
MIN_OUTLIER_VALUES = 10  # fewer finite values than this and a column's MAD is not used
SHARED_EDGE_COLUMNS = 3  # this many columns starting late (or ending early) together, and
SHARED_EDGE_SHARE = 1 / 3  # this share of the frame, is a panel's shape, not one asset's problem


def _grid(subject: Subject) -> FloatArray:
    return subject.grid()


def _runs(flags: Sequence[bool]) -> list[tuple[int, int]]:
    """Each maximal run of True flags, as (first index, length)."""
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for index, flag in enumerate([*flags, False]):
        if flag and start is None:
            start = index
        elif not flag and start is not None:
            runs.append((start, index - start))
            start = None
    return runs


def _missing_values(subject: Subject, config: QualityConfig) -> list[Finding]:
    findings = []
    for name in subject.columns:
        finite = np.isfinite(subject.column(name))
        if not finite.any():
            continue
        first = int(np.argmax(finite))
        last = len(finite) - 1 - int(np.argmax(finite[::-1]))
        holes = [row for row in range(first, last + 1) if not finite[row]]
        if holes and name in subject.calendars:  # a gap on the market's holiday is not missing
            sessions = _column_sessions(subject, name)
            holes = [row for row in holes if subject.dates[row] in sessions]
        if holes:
            findings.append(
                Finding(
                    f"{name} has {len(holes)} missing value(s) between its first and last value, "
                    f"the first on {subject.dates[holes[0]]}.",
                    column=name,
                    dates=tuple(subject.dates[row] for row in holes),
                    count=len(holes),
                )
            )
    return findings


def _column_sessions(subject: Subject, name: str) -> set[dt.date]:
    """The sessions of ``name``'s own calendar over the subject's dates."""
    chosen = as_calendar(subject.calendars[name])
    days = sorted(set(subject.dates))
    try:
        return set(chosen.sessions(days[0], days[-1]))
    except CalendarError as problem:
        raise QualityError(f"{name}'s calendar does not cover the dates: {problem}") from None


def _stale_threshold(config: QualityConfig, periods_per_year: int | None) -> int:
    """The run of unchanged values that is stale at this frequency.

    ``config.stale_run`` is the daily value. Weekly data needs one fewer (4 at the default), monthly
    and quarterly two fewer (3): a month or a quarter has far fewer periods, so a shorter run is
    as long a silence. With no frequency, the daily value holds.
    """
    if periods_per_year is None or periods_per_year > 52:
        return config.stale_run
    if periods_per_year > 12:
        return max(1, config.stale_run - 1)
    return max(1, config.stale_run - 2)


def _stale_values(subject: Subject, config: QualityConfig) -> list[Finding]:
    threshold = _stale_threshold(config, subject.periods_per_year)
    findings = []
    for name in subject.columns:
        values = subject.column(name)
        if subject.kind == "prices":
            # Row t repeats row t-1; a run of k repeats is k + 1 equal prices in a row.
            repeats = [
                index > 0
                and bool(np.isfinite(values[index]))
                and bool(np.isfinite(values[index - 1]))
                and bool(values[index] == values[index - 1])
                for index in range(len(values))
            ]
            runs = [(start - 1, length + 1) for start, length in _runs(repeats)]
        else:
            zeros = [bool(np.isfinite(value) and value == 0.0) for value in values]
            runs = _runs(zeros)
        long_runs = [run for run in runs if run[1] >= threshold]
        if not long_runs:
            continue
        start, _ = long_runs[0]
        longest = max(length for _, length in long_runs)
        first_run = [subject.dates[row] for row in range(start, start + long_runs[0][1])]
        if subject.kind == "prices":
            text = (
                f"{name} repeats the same price for {longest} rows in a row, from "
                f"{first_run[0]}; check whether the feed was stale."
            )
        else:
            text = (
                f"{name} has {longest} zero returns in a row, from {first_run[0]}; check whether "
                "prices were carried forward."
            )
        findings.append(Finding(text, column=name, dates=tuple(first_run), count=longest))
    return findings


def _zeros_for_missing(subject: Subject, config: QualityConfig) -> list[Finding]:
    """Exact zero returns that rounding does not explain: a missing value written as 0.

    A zero on a date that is a market closure (`_zeros.closure_rows`: every asset zero, or a
    quarter of at least three) is real data. So is a run of zeros as long as a stale run, which
    `stale_values` names. The rest is flagged as `carried_forward` flags scattered zeros: more than
    `SCATTERED_SHARE` of the column's values, and more than three times what rounding would give.
    """
    if not subject.columns:
        return []
    values = {name: subject.column(name) for name in subject.columns}
    zero = {name: np.isfinite(values[name]) & (values[name] == 0.0) for name in subject.columns}
    closed = closure_rows(np.column_stack([zero[name] for name in subject.columns]))
    threshold = _stale_threshold(config, subject.periods_per_year)
    findings = []
    for name in subject.columns:
        stale = np.zeros(len(subject.dates), dtype=bool)
        for start, length in _runs(zero[name]):
            if length >= threshold:
                stale[start : start + length] = True
        scattered = zero[name] & ~closed & ~stale
        count = int(scattered.sum())
        finite = [float(value) for value in values[name] if np.isfinite(value)]
        if count < 2 or count <= SCATTERED_SHARE * len(finite):
            continue
        if count <= 3.0 * rounding_zeros(finite) + 2.0:
            continue
        rows = [int(row) for row in np.flatnonzero(scattered)]
        findings.append(
            Finding(
                f"{name} has {count} exact zeros on dates when the other assets are not zero, the "
                f"first on {subject.dates[rows[0]]}: a missing value written as 0? Blank them.",
                column=name,
                dates=tuple(subject.dates[row] for row in rows),
                count=count,
            )
        )
    return findings


def _outliers(subject: Subject, config: QualityConfig) -> list[Finding]:
    """Values far from their column's median; an outlying loss of 100% or more is its own finding.

    The advice depends on how far out the furthest other value is: within `OUTLIER_MADS` robust
    standard deviations, where fat tails reach, a real move; beyond it, a real jump or a mistyped
    value (a percent among fractions), which distance alone cannot tell apart.
    """
    findings = []
    for name in subject.columns:
        values = subject.column(name)
        finite = np.isfinite(values)
        if int(finite.sum()) < MIN_OUTLIER_VALUES:
            continue
        centre = float(np.median(values[finite]))
        mad = float(np.median(np.abs(values[finite] - centre)))
        if mad == 0.0:
            continue
        score = np.zeros_like(values)
        score[finite] = np.abs(values[finite] - centre) / mad
        far = score > config.outlier_mads
        total = far & finite & (np.abs(values + 1.0) <= TOTAL_LOSS_TOLERANCE)
        below = far & finite & (values < -1.0 - TOTAL_LOSS_TOLERANCE)
        losses = [int(row) for row in np.flatnonzero(total)]
        mistyped = [int(row) for row in np.flatnonzero(below)]
        rows = [int(row) for row in np.flatnonzero(far & ~(total | below))]
        if losses:
            findings.append(
                Finding(
                    f"{name} loses {-values[losses[0]]:.0%} on {subject.dates[losses[0]]}, a total "
                    "loss (a delisting or a default): check it is real, and end the series there, "
                    "since nothing is left to compound.",
                    column=name,
                    dates=tuple(subject.dates[row] for row in losses),
                    count=len(losses),
                )
            )
        if mistyped:
            findings.append(
                Finding(
                    f"{name} returns {values[mistyped[0]]:.1%} on {subject.dates[mistyped[0]]}: "
                    "cannot lose more than 100%: a typo, such as a value 100 times too large? "
                    "Check it against the source before compounding.",
                    column=name,
                    dates=tuple(subject.dates[row] for row in mistyped),
                    count=len(mistyped),
                )
            )
        if rows:
            furthest = float(np.max(score[np.asarray(rows)])) / NORMAL_MAD
            if furthest > OUTLIER_MADS:
                advice = (
                    f"the furthest is {furthest:.0f} robust standard deviations out, further "
                    "than fat tails usually reach: check whether each is a real move (a jump: a "
                    "default, a trial readout, a deal) or a mistyped value (a percent among "
                    "fractions)."
                )
            else:
                advice = (
                    f"the furthest is {furthest:.0f} robust standard deviations out, within what "
                    "fat tails reach: check each is a real move (a crash, a default, a deal)."
                )
            split = [row for row in rows if _split_ratio(1.0 + float(values[row]), config)]
            if split and subject.kind == "returns":
                advice += (
                    f" {len(split)} of them, the first on {subject.dates[split[0]]} "
                    f"({values[split[0]]:+.1%}), are the size of a split (a 2-for-1 split left "
                    "unadjusted reads as -50%): check the corporate actions."
                )
            findings.append(
                Finding(
                    f"{name} has {len(rows)} value(s) more than {config.outlier_mads:g} median "
                    f"absolute deviations from its median, the first on {subject.dates[rows[0]]}; "
                    + advice,
                    column=name,
                    dates=tuple(subject.dates[row] for row in rows),
                    count=len(rows),
                )
            )
    return findings


def _constant_column(subject: Subject, config: QualityConfig) -> list[Finding]:
    findings = []
    for name in subject.columns:
        values = subject.column(name)
        rows = [int(row) for row in np.flatnonzero(np.isfinite(values))]
        if len(rows) < 2 or not np.all(values[rows] == values[rows[0]]):
            continue
        findings.append(
            Finding(
                f"{name} is {values[rows[0]]:g} on all {len(rows)} rows with a value, so it may "
                "be a placeholder, not live data.",
                column=name,
                dates=tuple(subject.dates[row] for row in rows),
                count=len(rows),
            )
        )
    return findings


def _coverage_drop(subject: Subject, config: QualityConfig) -> list[Finding]:
    if len(subject.columns) < 2:
        return []
    counts = np.isfinite(_grid(subject)).sum(axis=1)
    if subject.lifetimes:  # the columns alive on each date are the expected count
        expected = np.column_stack([subject.live(name) for name in subject.columns]).sum(axis=1)
        against = "the columns alive on that date"
    else:
        expected = np.full(len(counts), float(np.median(counts)))
        against = f"the median of {float(np.median(counts)):g} values"
    rows = [int(row) for row in np.flatnonzero(counts < config.coverage_drop * expected)]
    if not rows:
        return []
    return [
        Finding(
            f"{len(rows)} date(s) have fewer than {config.coverage_drop:g} times {against}, "
            f"the first on {subject.dates[rows[0]]}.",
            dates=tuple(subject.dates[row] for row in rows),
            count=len(rows),
        )
    ]


def _nonpositive_prices(subject: Subject, config: QualityConfig) -> list[Finding]:
    findings = []
    for name in subject.columns:
        values = subject.column(name)
        rows = [int(row) for row in np.flatnonzero(np.isfinite(values) & (values <= 0.0))]
        if rows:
            findings.append(
                Finding(
                    f"{name} has {len(rows)} price(s) at or below zero, the first on "
                    f"{subject.dates[rows[0]]}; prices must be positive.",
                    column=name,
                    dates=tuple(subject.dates[row] for row in rows),
                    count=len(rows),
                )
            )
    return findings


def split_factor(growth: float, config: QualityConfig) -> tuple[int, bool] | None:
    """The split that a one-period growth factor (1 + r) is the size of, or None.

    (k, False) is a k-for-1 split left unadjusted, whose growth is 1/k; (k, True) is a 1-for-k
    reverse split, whose growth is k. Each is within ``split_tolerance`` of the ratio, relatively.
    """
    return _split_factor(growth, config.split_tolerance)


def _outlying(values: FloatArray, config: QualityConfig) -> np.ndarray:
    """The rows more than ``outlier_mads`` median absolute deviations from the column's median."""
    far = np.zeros(values.shape, dtype=bool)
    finite = np.isfinite(values)
    if int(finite.sum()) < MIN_OUTLIER_VALUES:
        return far
    centre = float(np.median(values[finite]))
    mad = float(np.median(np.abs(values[finite] - centre)))
    if mad == 0.0:
        return far
    score = np.zeros_like(values)
    score[finite] = np.abs(values[finite] - centre) / mad
    return np.asarray(score > config.outlier_mads, dtype=bool)


def _split_returns(subject: Subject, config: QualityConfig) -> list[Finding]:
    """A return whose growth is a split's size, and an outlier against its column.

    A split left unadjusted shows as a return of about -50% (a 2-for-1), or about +900% (a 1-for-10
    reverse split). The bar is named with its ratio, so a fix can adjust it.
    """
    findings = []
    for name in subject.columns:
        values = subject.column(name)
        rows: list[int] = []
        sizes: list[tuple[int, bool]] = []
        for row in np.flatnonzero(_outlying(values, config)):
            found = split_factor(1.0 + float(values[row]), config)
            if found is not None:
                rows.append(int(row))
                sizes.append(found)
        if not rows:
            continue
        ratio, reverse = sizes[0]
        first = float(values[rows[0]])
        size = (
            f"a 1-for-{ratio} reverse split"
            if reverse
            else f"the size of an unadjusted {ratio}-for-1 split"
        )
        shown = f"{first:+.1%}" if abs(first) < 5.0 else f"{first:+.0%}"
        more = f"; {len(rows)} such bars in all" if len(rows) > 1 else ""
        findings.append(
            Finding(
                f"{name} on {subject.dates[rows[0]]}: {shown}, {size}{more}; check the corporate "
                "actions and adjust the bar.",
                column=name,
                dates=tuple(subject.dates[row] for row in rows),
                count=len(rows),
            )
        )
    return findings


def _split_like(subject: Subject, config: QualityConfig) -> list[Finding]:
    if subject.kind == "returns":
        return _split_returns(subject, config)
    findings = []
    for name in subject.columns:
        values = subject.column(name)
        rows: list[int] = []
        ratios: list[float] = []
        for row in range(1, len(values)):
            before, after = values[row - 1], values[row]
            if not (np.isfinite(before) and np.isfinite(after)) or before <= 0.0:
                continue
            ratio = float(after / before)
            if _split_ratio(ratio, config):
                rows.append(row)
                ratios.append(ratio)
        if rows:
            findings.append(
                Finding(
                    f"{name} moves by a factor near a split ratio on {len(rows)} date(s), the "
                    f"first on {subject.dates[rows[0]]} (x{ratios[0]:.3g}); check for an "
                    "unadjusted split.",
                    column=name,
                    dates=tuple(subject.dates[row] for row in rows),
                    count=len(rows),
                )
            )
    return findings


def _split_ratio(ratio: float, config: QualityConfig) -> bool:
    return any(
        abs(ratio - split) <= config.split_tolerance * split for split in config.split_ratios
    )


def _before(values: FloatArray, row: int) -> float:
    """The last finite positive value before ``row``."""
    earlier = values[:row]
    return float(earlier[np.isfinite(earlier) & (earlier > 0.0)][-1])


def _price_jumps(subject: Subject, config: QualityConfig) -> list[Finding]:
    findings = []
    for name in subject.columns:
        values = subject.column(name)
        rows: list[int] = []
        changes: list[float] = []  # log moves, per square root of the rows they took
        previous: float | None = None
        changed_at = 0  # the row the price last changed, so a catch-up after a gap is scaled
        for row, value in enumerate(values):
            if not np.isfinite(value) or value <= 0.0:
                continue
            if previous is not None:
                move = math.log(value / previous)
                rows.append(row)
                changes.append(move / math.sqrt(row - changed_at) if move else 0.0)
                if move:
                    changed_at = row
            else:
                changed_at = row
            previous = float(value)
        if len(changes) < MIN_OUTLIER_VALUES:
            continue
        moves = np.asarray(changes)
        centre = float(np.median(moves))
        mad = float(np.median(np.abs(moves - centre)))
        if mad == 0.0:
            continue
        jumps = [
            rows[index]
            for index in np.flatnonzero(np.abs(moves - centre) / mad > config.outlier_mads)
            if not _split_ratio(float(values[rows[index]] / _before(values, rows[index])), config)
        ]
        if jumps:
            findings.append(
                Finding(
                    f"{name} jumps more than {config.outlier_mads:g} median absolute deviations "
                    f"of its moves on {len(jumps)} date(s), the first on "
                    f"{subject.dates[jumps[0]]}; check it is a real move and not a mistyped "
                    "price.",
                    column=name,
                    dates=tuple(subject.dates[row] for row in jumps),
                    count=len(jumps),
                )
            )
    return findings


def _position_limit(subject: Subject, config: QualityConfig) -> list[Finding]:
    if not math.isfinite(config.max_position):
        return []
    findings = []
    for name in subject.columns:
        values = subject.column(name)
        rows = [
            int(row)
            for row in np.flatnonzero(
                np.isfinite(values) & (np.abs(values) > config.max_position + LEVERAGE_TOLERANCE)
            )
        ]
        if rows:
            findings.append(
                Finding(
                    f"{name}'s weight is beyond {config.max_position:g} on {len(rows)} date(s), "
                    f"the first on {subject.dates[rows[0]]} ({values[rows[0]]:g}).",
                    column=name,
                    dates=tuple(subject.dates[row] for row in rows),
                    count=len(rows),
                )
            )
    return findings


def _turnover(subject: Subject, config: QualityConfig) -> list[Finding]:
    if not math.isfinite(config.max_turnover) or len(subject.dates) < 2:
        return []
    grid = _grid(subject)
    weights = np.where(np.isfinite(grid), grid, 0.0)  # a missing weight counts as zero
    moves = np.abs(np.diff(weights, axis=0))
    totals = moves.sum(axis=1)
    rows = [int(row) for row in np.flatnonzero(totals > config.max_turnover + LEVERAGE_TOLERANCE)]
    if not rows:
        return []
    first = rows[0]
    order = np.argsort(-moves[first])[:3]
    movers = ", ".join(
        f"{subject.columns[int(column)]} {moves[first, int(column)]:.0%}"
        for column in order
        if moves[first, int(column)] > 0
    )
    return [
        Finding(
            f"Turnover is above {config.max_turnover:g} on {len(rows)} date(s), the first on "
            f"{subject.dates[first + 1]} ({totals[first]:.0%}; most moved: {movers}).",
            dates=tuple(subject.dates[row + 1] for row in rows),
            count=len(rows),
        )
    ]


def _weights_sum(subject: Subject, config: QualityConfig) -> list[Finding]:
    target = subject.target_sum
    if target is None:
        return []
    grid = _grid(subject)
    sums = np.where(np.isfinite(grid), grid, 0.0).sum(axis=1)
    rows = [int(row) for row in np.flatnonzero(np.abs(sums - target) > config.sum_tolerance)]
    if not rows:
        return []
    return [
        Finding(
            f"The weights do not add up to {target:g} on {len(rows)} date(s), the first on "
            f"{subject.dates[rows[0]]} ({sums[rows[0]]:.6g}).",
            dates=tuple(subject.dates[row] for row in rows),
            count=len(rows),
        )
    ]


def _leverage(subject: Subject, config: QualityConfig) -> list[Finding]:
    weights = _grid(subject)
    weights = np.where(np.isfinite(weights), weights, 0.0)  # a missing weight counts as zero
    gross = np.abs(weights).sum(axis=1)
    net = np.abs(weights.sum(axis=1))
    findings = []
    for label, measure, limit in (
        ("gross exposure (sum of absolute weights)", gross, config.max_gross),
        ("net exposure (absolute sum of weights)", net, config.max_net),
    ):
        rows = [int(row) for row in np.flatnonzero(measure > limit + LEVERAGE_TOLERANCE)]
        if rows:
            findings.append(
                Finding(
                    f"{len(rows)} date(s) have {label} above {limit:g}, the first on "
                    f"{subject.dates[rows[0]]}.",
                    dates=tuple(subject.dates[row] for row in rows),
                    count=len(rows),
                )
            )
    return findings


def _source_mismatch(subject: Subject, config: QualityConfig) -> list[Finding]:
    """A column that differs from the reference source on a date both have, by more than
    ``mismatch_tolerance`` in absolute terms, with the cause `compare` would name for it, if any.

    The cell rule and the cause tests are the compare core's (`quality._compare`, `quality._causes`)
    with ``rtol=0``, so a finding is the same as before those were shared.
    """
    reference = subject.reference
    if reference is None:
        return []
    findings = []
    for name in subject.columns:
        if name not in reference.columns:
            findings.append(Finding(f"{name} is missing from the reference source.", column=name))
    for name in reference.columns:
        if name not in subject.columns:
            findings.append(Finding(f"{name} is missing from {subject.name}.", column=name))
    values = _grid(subject)
    other = np.asarray(reference.values, dtype=np.float64)
    row_of = {day: index for index, day in enumerate(reference.dates)}
    tolerance = config.mismatch_tolerance
    shared = [row for row, day in enumerate(subject.dates) if day in row_of]
    shared_dates = [subject.dates[row] for row in shared]
    reference_rows = [row_of[day] for day in shared_dates]
    for name in subject.columns:
        if name not in reference.columns:
            continue
        own_col = list(subject.columns).index(name)
        their_col = reference.columns.index(name)
        mine = values[shared, own_col]
        theirs = other[reference_rows, their_col]
        kinds = cell_kinds(mine, theirs, atol=tolerance, rtol=0.0)
        breaking = np.flatnonzero(kinds != EQUAL)
        if not len(breaking):
            continue
        rows = [shared[int(index)] for index in breaking]
        sentence = (
            f"{name} differs from the reference source on {len(rows)} date(s), the first "
            f"on {subject.dates[rows[0]]}; the sources may differ by more than "
            f"{tolerance:g}."
        )
        later, earlier = neighbours(reference.dates, other, shared_dates)
        causes, _moves = column_causes(
            mine.reshape(-1, 1),
            theirs.reshape(-1, 1),
            later[:, [their_col]],
            earlier[:, [their_col]],
            [tolerance],
            [0.0],
            [name],
        )
        if causes:
            sentence += " Named cause: " + "; ".join(cause.text for cause in causes) + "."
        findings.append(
            Finding(
                sentence,
                column=name,
                dates=tuple(subject.dates[row] for row in rows),
                count=len(rows),
            )
        )
    return findings


def _price_return_mismatch(subject: Subject, config: QualityConfig) -> list[Finding]:
    prices = subject.prices
    if prices is None:
        return []
    price_values = np.asarray(prices.values, dtype=np.float64)
    returns = _grid(subject)
    row_of: dict[dt.date, int] = {}
    for row, day in enumerate(subject.dates):
        row_of.setdefault(day, row)
    findings = []
    for name in subject.columns:
        if name not in prices.columns:
            continue
        own_col = list(subject.columns).index(name)
        price_col = prices.columns.index(name)
        rows: list[int] = []
        for index in range(1, len(prices.dates)):
            found = row_of.get(prices.dates[index])
            if found is None:
                continue
            row = found
            now, before = price_values[index, price_col], price_values[index - 1, price_col]
            reported = returns[row, own_col]
            if not (np.isfinite(now) and np.isfinite(before) and np.isfinite(reported)):
                continue
            if before == 0.0:
                continue
            change = math.log(now / before) if config.return_basis == "log" else now / before - 1.0
            if not math.isfinite(change):
                continue
            if abs(reported - change) > config.price_return_tolerance:
                rows.append(row)
        if rows:
            findings.append(
                Finding(
                    f"{name}'s return on {subject.dates[rows[0]]} differs from the change in its "
                    f"prices by more than {config.price_return_tolerance:g}; check the return "
                    "and the prices.",
                    column=name,
                    dates=tuple(subject.dates[row] for row in rows),
                    count=len(rows),
                )
            )
    return findings


# A last return this low is a total loss: the blanks after it are a delisting, not missing data.
DELISTING_RETURN = -0.99
DUPLICATE_MIN_CELLS = 10  # fewer shared cells and two equal columns may match by chance


def _periods(count: int) -> str:
    return f"{count} period" + ("" if count == 1 else "s")


def _edges(subject: Subject) -> dict[str, tuple[dt.date, dt.date]]:
    """Each column's first and last date with a finite value; an all-blank column is left out."""
    edges: dict[str, tuple[dt.date, dt.date]] = {}
    for name in subject.columns:
        finite = np.isfinite(subject.column(name))
        if not finite.any():
            continue
        days = [day for day, ok in zip(subject.dates, finite, strict=True) if ok]
        edges[name] = (min(days), max(days))
    return edges


def _exceptions(findings: list[Finding], subject: Subject) -> list[Finding]:
    """``findings``, unless so many columns share the edge that it is the frame's shape.

    Futures contracts start and expire in turn, and a panel of managers often has a last month
    some have not reported yet. When at least `SHARED_EDGE_COLUMNS` columns, and at least
    `SHARED_EDGE_SHARE` of the frame, start late (or end early), that is how the data is made, not
    one asset's problem: `lifetimes` and `late_periods` check such a panel column by column.
    """
    shared = len(findings) >= max(SHARED_EDGE_COLUMNS, SHARED_EDGE_SHARE * len(subject.columns))
    return [] if shared else findings


def _early_end(subject: Subject, config: QualityConfig) -> list[Finding]:
    """A column whose last value is before the last date while another column still has values."""
    edges = _edges(subject)
    if not edges:
        return []
    last_day = max(subject.dates)
    renamed = {old for old, _, _, _ in _id_pairs(subject, config)}  # `id_change` names these
    findings = []
    for name, (_, last) in edges.items():
        if name in subject.lifetimes or last >= last_day:  # a declared end is `late`'s business
            continue
        if name in renamed:
            continue
        if max(end for other, (_, end) in edges.items() if other != name) <= last:
            continue
        blanks = sorted({day for day in subject.dates if last < day <= last_day})
        count = len(blanks)
        if count <= subject.late_periods.get(name, -1.0):  # a publisher allowed this late
            continue
        column = subject.column(name)
        last_value = next(
            value
            for day, value in zip(subject.dates, column, strict=True)
            if day == last and np.isfinite(value)
        )
        if subject.kind == "returns" and last_value <= DELISTING_RETURN:
            message = (
                f"{name} ends {last}, {_periods(count)} before the last date, after a -100% return "
                "(a delisting); the blanks after it are not missing data."
            )
        elif count == 1:
            message = f"{name} ends {last}; its last period is blank: reported late?"
        else:
            message = (
                f"{name} ends {last}, {_periods(count)} before the last date: an exit, a default, "
                "or a delisting?"
            )
        findings.append(Finding(message, column=name, dates=tuple(blanks), count=count))
    return _exceptions(findings, subject)


def _late_start(subject: Subject, config: QualityConfig) -> list[Finding]:
    """A column whose first value is after the first date while another column has values."""
    edges = _edges(subject)
    if not edges:
        return []
    first_day = min(subject.dates)
    renamed = {new for _, new, _, _ in _id_pairs(subject, config)}  # `id_change` names these
    findings = []
    for name, (first, _) in edges.items():
        if name in subject.lifetimes or first <= first_day:  # a declared start: `late`'s business
            continue
        if name in renamed:
            continue
        if min(start for other, (start, _) in edges.items() if other != name) >= first:
            continue
        blanks = sorted({day for day in subject.dates if first_day <= day < first})
        count = len(blanks)
        findings.append(
            Finding(
                f"{name} starts {first}, {_periods(count)} after the first date: a late listing, "
                "or an identifier that changed?",
                column=name,
                dates=tuple(blanks),
                count=count,
            )
        )
    return _exceptions(findings, subject)


def _duplicate_column(subject: Subject, config: QualityConfig) -> list[Finding]:
    """A column equal, cell for cell, to an earlier one with the same blanks.

    Columns are grouped by their blanks and values, so the comparison is linear in the columns.
    A repeat that pandas renamed ``X.1`` is named even with few shared cells.
    """
    groups: dict[tuple[bytes, bytes], list[str]] = {}
    columns: dict[str, FloatArray] = {}
    for name in subject.columns:
        values = subject.column(name)
        finite = np.isfinite(values)
        if not finite.any():
            continue
        columns[name] = values
        key = (finite.tobytes(), (values[finite] + 0.0).tobytes())
        groups.setdefault(key, []).append(name)
    findings = []
    for members in groups.values():
        for later in members[1:]:
            named = later.endswith(".1") and later[:-2] in members
            if not named and int(np.isfinite(columns[later]).sum()) < DUPLICATE_MIN_CELLS:
                continue
            base = later[:-2] if named else members[0]
            findings.append(
                Finding(f"{later} repeats {base} cell for cell: a column filed twice", column=later)
            )
    return findings


def id_change_message(old: str, new: str, last: dt.date, first: dt.date) -> str:
    """The `id_change` finding's sentence; `id_change_pair` reads the pair back from it."""
    return (
        f"{old} ends {last} and {new} starts {first}: one asset whose identifier changed? "
        f'Join them with qf.fix(frame, "join_ids", on=report, allow=("semantic",)).'
    )


_ID_CHANGE_SENTENCE = re.compile(
    r"(?P<old>.+?) ends \d{4}-\d{2}-\d{2} and (?P<new>.+?) starts \d{4}-\d{2}-\d{2}: one asset "
    r"whose identifier changed\? Join them with qf\.fix\(frame, \"join_ids\", on=report, "
    r"allow=\(\"semantic\",\)\)\."
)


def id_change_pair(message: str) -> tuple[str, str] | None:
    """The (old, new) ids an `id_change` finding names, or None when the text is not one."""
    match = _ID_CHANGE_SENTENCE.fullmatch(message)
    return None if match is None else (match.group("old"), match.group("new"))


def _agree(subject: Subject, old: str, new: str, start: dt.date, end: dt.date) -> bool:
    """Whether two columns agree on every date from ``start`` to ``end`` where both have a value."""
    rows = [row for row, day in enumerate(subject.dates) if start <= day <= end]
    first, second = subject.column(old)[rows], subject.column(new)[rows]
    both = np.isfinite(first) & np.isfinite(second)
    return bool(np.all(np.abs(first[both] - second[both]) <= SAME_VALUE))


def _id_pairs(subject: Subject, config: QualityConfig) -> list[tuple[str, str, dt.date, dt.date]]:
    """Columns that are one asset under two ids: (old, new, the old's last date, the new's first).

    The rule is `_ids.id_pairs`'s, counted in the dates' periods. A column with a declared lifetime
    is left out: its start and end are `late`'s business. A signal's warm-up, the leading periods
    blank in every column, is not a gap: a new id's first value is counted from the end of it
    (census 1.1d, T-4), so a trailing-return signal's ticker change joins.
    """
    edges = {name: span for name, span in _edges(subject).items() if name not in subject.lifetimes}
    days = sorted(set(subject.dates))
    index = {day: number for number, day in enumerate(days)}
    spans = {name: (index[first], index[last]) for name, (first, last) in edges.items()}
    warm_up = min((first for first, _ in spans.values()), default=0)
    shifted = {name: (first - warm_up, last) for name, (first, last) in spans.items()}

    def agree(old: str, new: str, start: int, end: int) -> bool:
        return _agree(subject, old, new, days[start + warm_up], days[end])

    return [
        (old, new, days[last], days[first + warm_up])
        for old, new, last, first in id_pairs(shifted, config.id_change_gap, agree)
    ]


def _id_change(subject: Subject, config: QualityConfig) -> list[Finding]:
    """One asset under two ids: a column ends where another starts, with little or no overlap."""
    return [
        Finding(id_change_message(old, new, last, first), column=old, dates=(last,), count=1)
        for old, new, last, first in _id_pairs(subject, config)
    ]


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
            applies=_has_calendar,
        ),
        Check(
            "missing_sessions",
            Severity.WARNING,
            _missing_sessions,
            description="Sessions of the calendar with no row.",
            applies=_has_calendar,
        ),
        Check(
            "late",
            Severity.ERROR,
            _late,
            description="A column's last value too many periods before the as-of date.",
            needs=("as_of",),
        ),
        Check(
            "percent_units",
            Severity.ERROR,
            _percent_units,
            ("returns",),
            description="Returns that look like percentages, not fractions.",
        ),
        Check(
            "missing_values",
            Severity.WARNING,
            _missing_values,
            description="Missing values between a column's first and last value.",
        ),
        Check(
            "stale_values",
            Severity.WARNING,
            _stale_values,
            ("returns", "prices"),
            description="A run of unchanged prices, or of exact zero returns.",
        ),
        Check(
            "zeros_for_missing",
            Severity.WARNING,
            _zeros_for_missing,
            ("returns",),
            description="Exact zero returns beyond rounding and market closures: missing as 0.",
        ),
        Check(
            "outliers",
            Severity.WARNING,
            _outliers,
            ("returns",),
            description="Values far from the median, in median absolute deviations.",
        ),
        Check(
            "constant_column",
            Severity.WARNING,
            _constant_column,
            description="A column whose every value is the same.",
        ),
        Check(
            "coverage_drop",
            Severity.WARNING,
            _coverage_drop,
            description="Dates with far fewer values than the usual number across columns.",
        ),
        Check(
            "nonpositive_prices",
            Severity.ERROR,
            _nonpositive_prices,
            ("prices",),
            description="Prices at or below zero.",
        ),
        Check(
            "split_like",
            Severity.WARNING,
            _split_like,
            ("prices", "returns"),
            description="A price, or a return, that is the size of a split ratio.",
        ),
        Check(
            "price_jumps",
            Severity.WARNING,
            _price_jumps,
            ("prices",),
            description="Price moves far outside the usual, other than split ratios.",
        ),
        Check(
            "position_limit",
            Severity.ERROR,
            _position_limit,
            ("weights",),
            description="A weight beyond max_position in one column.",
        ),
        Check(
            "turnover",
            Severity.WARNING,
            _turnover,
            ("weights",),
            description="Weights that change by more than max_turnover in one period.",
        ),
        Check(
            "weights_sum",
            Severity.ERROR,
            _weights_sum,
            ("weights",),
            description="Weights that do not add up to the subject's target_sum.",
            needs=("target_sum",),
        ),
        Check(
            "leverage",
            Severity.ERROR,
            _leverage,
            ("weights",),
            description="Gross or net exposure above the configured limits.",
        ),
        Check(
            "source_mismatch",
            Severity.ERROR,
            _source_mismatch,
            description="Values that differ from a second source, or columns only one has.",
            needs=("reference",),
        ),
        Check(
            "price_return_mismatch",
            Severity.ERROR,
            _price_return_mismatch,
            ("returns",),
            description="Returns that differ from the change in the prices they come from.",
            needs=("prices",),
        ),
        Check(
            "early_end",
            Severity.WARNING,
            _early_end,
            description="A column that ends before the last date while another still has values.",
        ),
        Check(
            "late_start",
            Severity.WARNING,
            _late_start,
            description="A column that starts after the first date while another has values.",
        ),
        Check(
            "duplicate_column",
            Severity.ERROR,
            _duplicate_column,
            description="A column equal, cell for cell, to another (or named like X.1 for X).",
        ),
        Check(
            "id_change",
            Severity.WARNING,
            _id_change,
            description="Two columns that are one asset under two ids: one ends as another starts.",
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
    subject's kind, or whose ``needs`` are missing from the subject, is listed as skipped. An
    unknown id is refused.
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
        if (
            subject.kind not in check.kinds
            or any(getattr(subject, need) is None for need in check.needs)
            or (check.applies is not None and not check.applies(subject))
        ):
            skipped.append(check.id)
            continue
        level = overrides.get(check.id, check.severity)
        findings += [replace(f, check=check.id, severity=level) for f in check.run(subject, chosen)]
        checked.append(check.id)
    return QualityReport(subject.name, tuple(findings), tuple(checked), tuple(skipped))
