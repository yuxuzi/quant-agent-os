"""Checks on returns before any metric runs. Each returns warnings as plain sentences."""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence

import numpy as np

from quant_toolbox._ids import ID_GAP, SAME_VALUE, id_pairs
from quant_toolbox._splits import split_factor
from quant_toolbox._types import FloatArray
from quant_toolbox.data._calendar import (
    CalendarError,
    as_calendar,
    configured_calendar,
    session_gaps,
)
from quant_toolbox.data._tables import Table

MIN_OBSERVATIONS = 12  # below this, a metric of a return series is unreliable
PERCENT_LIKE = 0.2  # a typical return above this is more likely a percent than a fraction
# The highest annualized volatility taken for a real series (crypto and levered names reach about
# 150%); a fund filed in percent shows 100 times its own, so 2% or more is caught.
PLAUSIBLE_VOLATILITY = 2.0
MEDIAN_ABSOLUTE = 0.6745  # median of |x| for a normal x with unit standard deviation
OUTLIER = 0.5  # a per-bar move beyond this is unusual
# A return this many robust standard deviations (1.4826 median absolute deviations) from its
# series' median is far outside its own history: across the census's 50 funds, Student-t tails
# reach 30, while a value filed 100 times too large reaches 50 or more.
OUTLIER_MADS = 40.0
NORMAL_MAD = 1.4826  # standard deviations per median absolute deviation, for a normal series
# A first-order autocorrelation above this, over at least MIN_SMOOTHING returns, is smoothing:
# appraised funds in the census show 0.48 to 0.63, and market returns about 0.
SMOOTHED = 0.4
MIN_SMOOTHING = 24
# A return whose growth, 1 + r, is within this share of a split ratio's 1/k or k is that split
# (census round 1.1d, R-6): the same classifier `quality` uses, at its tighter tolerance.
SPLIT_TOLERANCE = 0.03
# A positive series whose median is above this, and whose first-order autocorrelation is above
# LEVEL_AUTOCORRELATION, is a level (a NAV or a price) rather than percent units (census R-1).
LEVEL_MEDIAN = 0.5
LEVEL_AUTOCORRELATION = 0.9


def short_sample(name: str, count: int, minimum: int = MIN_OBSERVATIONS) -> list[str]:
    """A warning when ``count`` observations are too few to rely on, else nothing."""
    if count >= minimum:
        return []
    return [f"Only {count} observations for {name}; results are unreliable below {minimum}."]


def percent_threshold(periods_per_year: int | None = None, base: float = PERCENT_LIKE) -> float:
    """The typical size above which returns look like percentages, at this frequency.

    With None, ``base`` (`PERCENT_LIKE`, 0.2). With a frequency, the smaller of ``base`` and the
    typical absolute return of a series with `PLAUSIBLE_VOLATILITY` (200% a year): about 0.085
    daily (252), 0.071 at 365, and 0.187 weekly. Monthly and quarterly data keep ``base``.
    """
    if periods_per_year is None:
        return base
    if periods_per_year < 1:
        raise ValueError(
            f"periods_per_year is the number of returns per year, 1 or more (12 monthly, 252 "
            f"daily), not {periods_per_year}."
        )
    plausible = MEDIAN_ABSOLUTE * PLAUSIBLE_VOLATILITY / math.sqrt(periods_per_year)
    return min(base, plausible)


def percent_like(
    name: str, values: Sequence[float], *, periods_per_year: int | None = None
) -> list[str]:
    """A warning when returns look like percentages, or levels, else nothing.

    The threshold is `percent_threshold`: a typical size above 0.2 (`PERCENT_LIKE`) with None,
    and with ``periods_per_year`` no more than a series with 200% annualized volatility shows
    (about 0.085 daily). A positive series near 100 that is autocorrelated, as a NAV is, is named
    as levels instead (`LEVEL_MEDIAN`, `LEVEL_AUTOCORRELATION`). A ``periods_per_year`` below 1
    is a ValueError.
    """
    threshold = percent_threshold(periods_per_year)
    ordered = [float(value) for value in values if np.isfinite(value)]
    if not ordered:
        return []
    typical = statistics.median(abs(value) for value in ordered)
    if typical <= threshold:
        return []
    if (
        typical > LEVEL_MEDIAN
        and min(ordered) > 0.0
        and _autocorrelation(ordered) > LEVEL_AUTOCORRELATION
    ):
        return [
            f"The values of {name} look like levels (a NAV or a price, near {typical:g}), not "
            "returns; convert them with pct_change, since the tools expect fractions."
        ]
    return [
        f"Returns of {name} look like percentages (typical size {typical:g}); the tools expect "
        "fractions, 0.01 for 1%, and these results would be wrong if so."
    ]


def _autocorrelation(values: list[float]) -> float:
    """The first-order autocorrelation of ``values`` in order, or 0 when it cannot be measured."""
    if len(values) < 3:
        return 0.0
    earlier, later = np.asarray(values[:-1]), np.asarray(values[1:])
    if np.std(earlier) == 0.0 or np.std(later) == 0.0:
        return 0.0
    return float(np.corrcoef(earlier, later)[0, 1])


def unusual_returns(
    name: str,
    values: Sequence[float] | FloatArray,
    dates: Sequence[object] | None = None,
    *,
    mads: float = OUTLIER_MADS,
) -> list[str]:
    """Warnings about returns a metric would take at face value: each a plain sentence.

    A loss of 100% or more (a total loss, or a mistyped value); returns more than ``mads`` robust
    standard deviations from the series' median (`OUTLIER_MADS`, 40); and smoothing, a
    first-order autocorrelation above `SMOOTHED` (0.4) over `MIN_SMOOTHING` (24) returns or more,
    which understates volatility and drawdown. ``dates``, one per value, name where each is.
    """
    series = np.asarray(values, dtype=np.float64)
    finite = np.isfinite(series)
    if not finite.any():
        return []

    def where(row: int) -> str:
        return f" on {dates[row]}" if dates is not None else f" at row {row}"

    notes = []
    losses = np.flatnonzero(finite & (series <= -1.0))
    if losses.size:
        first = int(losses[0])
        notes.append(
            f"{name} loses {-series[first]:.0%}{where(first)}, a total loss: check it is real "
            "and not mistyped, and end the series there, since nothing is left to compound."
        )
    rest = finite & (series > -1.0)
    known = series[rest]
    centre = float(np.median(known)) if known.size else 0.0
    spread = NORMAL_MAD * float(np.median(np.abs(known - centre))) if known.size else 0.0
    if spread > 0.0:
        score = np.zeros_like(series)
        score[rest] = np.abs(series[rest] - centre) / spread
        far = np.flatnonzero(score > mads)
        if far.size:
            worst = int(far[np.argmax(score[far])])
            count = (
                f"{name} has {far.size} return(s) more than {mads:g} robust standard deviations "
                "from its median"
            )
            split = [
                (int(row), found)
                for row in far
                if (found := split_factor(1.0 + float(series[row]), SPLIT_TOLERANCE)) is not None
            ]
            if split:
                row, (ratio, _reverse) = split[0]
                notes.append(
                    f"{count}; {series[row]:.2%}{where(row)} is the size of an unadjusted "
                    f"{ratio}-for-1 split (or 1-for-{ratio} reverse split): check the corporate "
                    "actions."
                )
            else:
                notes.append(
                    f"{count}, the largest {series[worst]:.2%}{where(worst)}: check each is real "
                    "and not mistyped (a value 100 times too large is a percent among fractions)."
                )
    pairs = rest[:-1] & rest[1:]
    if int(pairs.sum()) >= MIN_SMOOTHING:
        earlier, later = series[:-1][pairs], series[1:][pairs]
        if np.std(earlier) > 0.0 and np.std(later) > 0.0:
            correlation = float(np.corrcoef(earlier, later)[0, 1])
            if correlation > SMOOTHED:
                notes.append(
                    f"{name} has a first-order autocorrelation of {correlation:.2f}: returns this "
                    "smooth (appraised values, or stale prices) understate volatility and "
                    "drawdown."
                )
    return notes


def return_notes(table: Table, outlier: float = OUTLIER, *, calendar: object = None) -> list[str]:
    """Gaps inside each column's history, unusual returns, and late starts or early ends.

    Unusual returns are `unusual_returns`' (total losses, values far outside the column's own
    history, smoothing), and moves beyond ``outlier`` (`OUTLIER`, 50%) in one bar.

    With a ``calendar`` (anything `as_calendar` reads, with a range), or else the one the fund
    configured, it also notes rows dated on days that are not sessions, and sessions with no row.
    Without either, no calendar is checked, since plain weekdays would flag every holiday.
    """
    notes = []
    spans: dict[str, tuple[int, int]] = {}
    for name in table.columns:
        known = np.flatnonzero(np.isfinite(table.column(name)))
        if known.size:
            spans[name] = (int(known[0]), int(known[-1]))
    chains = _id_chains(table, spans)
    chained = {name for chain in chains for name in chain}
    for name in table.columns:
        values = table.column(name)
        known = np.flatnonzero(np.isfinite(values))
        if known.size == 0:
            notes.append(f"{name} has no returns.")
            continue
        gaps = int((~np.isfinite(values[known[0] : known[-1] + 1])).sum())
        if gaps:
            notes.append(
                f"{name} has {gaps} missing returns inside its history, left out of compounding."
            )
        notes.extend(unusual_returns(name, values, table.dates))
        large = int((np.abs(values[known]) > outlier).sum())
        if large:
            notes.append(
                f"{name} has {large} moves beyond {outlier:.0%} in one bar. Check they are real, "
                "and that returns_unit is right."
            )
        if name in chained:
            continue  # its start or end is the chain's one note, below
        if known[0] > 0:
            notes.append(
                f"{name} starts {table.dates[int(known[0])]}, after the file's first date."
            )
        if known[-1] < len(values) - 1:
            notes.append(f"{name} ends {table.dates[int(known[-1])]}, before the as-of date.")
    notes.extend(f"{' -> '.join(chain)}: one asset whose identifier changed." for chain in chains)
    chosen = as_calendar(calendar) if calendar is not None else configured_calendar()
    if chosen is None:
        return notes
    try:
        missing, off = session_gaps(table, chosen)
    except CalendarError:
        notes.append(
            f"The dates run outside the days {chosen.name} knows ({chosen.first} to "
            f"{chosen.last}); sessions were not checked."
        )
        return notes
    if off:
        notes.append(
            f"{len(off)} row(s) dated on a day {chosen.name} has no session, the first {off[0]}."
        )
    if missing:
        notes.append(
            f"{len(missing)} session(s) of {chosen.name} have no row, the first {missing[0]}."
        )
    return notes


def _id_chains(table: Table, spans: Mapping[str, tuple[int, int]]) -> list[list[str]]:
    """Each run of ids that one asset carries, in order: a column that ends where another starts.

    The pairing is `quality`'s rule (`_ids.id_pairs`), counted in the table's rows. A column that
    is one id of a chain is named once for the chain, not once for each id.
    """

    def agree(old: str, new: str, start: int, end: int) -> bool:
        first = table.column(old)[start : end + 1]
        second = table.column(new)[start : end + 1]
        both = np.isfinite(first) & np.isfinite(second)
        return bool(np.all(np.abs(first[both] - second[both]) <= SAME_VALUE))

    pairs = id_pairs(spans, ID_GAP, agree)
    nxt = {old: new for old, new, _, _ in pairs}
    earlier = {new for _, new, _, _ in pairs}
    chains = []
    for name in table.columns:
        if name in nxt and name not in earlier:
            chain = [name]
            while chain[-1] in nxt:
                chain.append(nxt[chain[-1]])
            chains.append(chain)
    return chains
