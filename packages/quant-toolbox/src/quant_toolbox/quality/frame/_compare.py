"""`compare`: two tables of the same figures, aligned by date and id, with every cell classified.

Each side is a wide frame (dates by ids) or a long one, which `to_wide` pivots first. The sides are
aligned on the dates and columns they share (after `ids=` renames and `columns=`, `start=`, `end=`
limit them), and each cell on the overlap is one of equal, differ, missing on the left, or missing
on the right. Before the counts, `compare` names the systematic differences (scale, sign, lag,
offset, levels against returns, zeros written for blanks, dates of one period written on different
days, a restated date) and the probable renames of columns, as `quality._causes` tests them. A long
side with a date posted twice keeps its last posting, and the restatement is named.
`normalize=True` applies the scale, sign, and lag causes that explain at least 95% of a column's
cells, and the zeros that are 95% of the cells only the right side fills, and then compares again;
a date a lag moves the right's values past is left out, with a note. Nothing else is applied.

The result is a `Comparison`: `structure` (what is on one side only, before any value is compared),
the causes, per-column and per-date counts, the breaking cells worst first, the aligned frames,
their difference, a mask of the breaks, and a styled view. Nothing here changes the frames it reads.
"""

from __future__ import annotations

import dataclasses
import hashlib
import html
from collections.abc import Callable, Mapping
from typing import Any

import numpy as np

from quant_toolbox._optional import require
from quant_toolbox.data import TableError, infer_frequency
from quant_toolbox.notify import Notice, Severity
from quant_toolbox.quality._causes import (
    APPLIED_SHARE,
    TRANSFORMABLE,
    Cause,
    column_causes,
    renames,
    restatement,
    zeros,
)
from quant_toolbox.quality._compare import (
    DIFFER,
    EQUAL,
    KINDS,
    MISSING_LEFT,
    MISSING_RIGHT,
)
from quant_toolbox.quality._compare import close as core_close
from quant_toolbox.quality._model import QualityError
from quant_toolbox.quality.frame._check import PREVIEW_ROWS, _dates
from quant_toolbox.quality.frame._shape import shape, to_wide

_PURPOSE = "comparing two tables"
_FLAG = "background-color: #f8d7da"
ZERO_NOTE = "a zero against a blank: a vendor writing 0 for missing?"
DATE_MODES = ("exact", "period")
# numpy's isclose defaults, so the tolerance is the familiar one.
DEFAULT_ATOL = 1e-8
DEFAULT_RTOL = 1e-5
_CORRELATION_MIN = 10  # overlapping values a numeric column needs before its correlation is shown
_NAMES_SHOWN = 5  # column names a structure line lists before it says how many more
# The pandas period a frequency's periods per year maps to, for dates="period".
_PERIOD_BY_PER_YEAR = {365: "D", 252: "D", 52: "W", 12: "M", 4: "Q", 1: "Y"}
_PERIOD_NOUNS = {"D": "day", "W": "week", "M": "month", "Q": "quarter", "Y": "year"}
# The start of the structure note that says dates="period" would match dates exact mode cannot.
_PERIOD_HINT = "dates='period' matches"
_EDGE = "left out"  # the start of the note on a date a lag moves the right's values past


@dataclasses.dataclass(frozen=True, eq=False)
class Structure:
    """What is on one side only, before any value is compared.

    ``left_shape`` and ``right_shape`` say what each side was read as (``wide`` or ``long``).
    ``dates_*`` count the dates on each side after ``start``/``end``; the first and last of each
    side are in ``left_span`` and ``right_span``. ``frequency`` is each side's frequency as the
    dates show it. ``overlap_*`` describe the aligned frames: dates and columns both sides have,
    and the share of each side's grid (dates by columns) that the overlap covers. ``dtypes`` lists
    the shared columns whose dtypes differ, as (column, left, right). ``notes`` says what was
    converted or dropped, such as a time of day or a time zone. ``renames`` lists the probable
    renames: a column only on one side whose values equal a column only on the other, as (left,
    right, the share of dates that agree, the dates both have). They are named, never applied.
    """

    left_shape: str
    right_shape: str
    converted: tuple[str, ...]
    columns_left_only: tuple[str, ...]
    columns_right_only: tuple[str, ...]
    columns_both: tuple[str, ...]
    dtypes: tuple[tuple[str, str, str], ...]
    dates_left_only: int
    dates_right_only: int
    dates_both: int
    left_span: tuple[str, str]
    right_span: tuple[str, str]
    frequency: tuple[str, str]
    overlap_dates: int
    overlap_columns: int
    share_left: float
    share_right: float
    notes: tuple[str, ...]
    renames: tuple[tuple[str, str, float, int], ...] = ()

    def lines(self) -> list[str]:
        """The structure as short lines, for a printed or displayed comparison."""
        out = [
            f"left: {self.left_shape}, {_span(self.left_span)}; "
            f"right: {self.right_shape}, {_span(self.right_span)}",
            f"columns: {len(self.columns_both)} on both sides"
            f"{_listed(', only left', self.columns_left_only)}"
            f"{_listed(', only right', self.columns_right_only)}",
            f"dates: {self.dates_both} on both sides, {self.dates_left_only} only left, "
            f"{self.dates_right_only} only right",
            f"overlap: {self.overlap_dates} dates by {self.overlap_columns} columns, "
            f"{self.share_left:.0%} of left's grid and {self.share_right:.0%} of right's",
        ]
        if self.dtypes:
            pairs = ", ".join(f"{name} ({left}, {right})" for name, left, right in self.dtypes)
            out.append(f"dtypes differ: {pairs}")
        out.append(
            f"frequency: left {self.frequency[0] or 'unknown'}, "
            f"right {self.frequency[1] or 'unknown'}"
        )
        for left_name, right_name, share, dates in self.renames:
            out.append(
                f"probable rename: {left_name!r} looks like {right_name!r} "
                f"({share:.0%} of {dates} dates agree); ids= makes the rename"
            )
        out.extend(self.notes)
        return out


@dataclasses.dataclass(frozen=True, eq=False)
class Comparison:
    """The result of `compare`: the structure, the counts, the breaks, and the aligned frames.

    ``columns`` has one row per shared column (worst first): ``overlap`` dates, the counts of
    ``equal``, ``differ``, ``missing_left``, and ``missing_right`` (their sum is ``overlap``),
    and for a numeric column the largest and mean absolute difference and the correlation (shown
    from 10 overlapping values). ``rows`` has the same counts per date. ``breaks`` lists every
    cell that is not equal, differences first and the largest first, with ``date``, ``column``,
    ``left``, ``right``, ``diff`` (right minus left), ``rel_diff``, ``kind``, and ``note``.
    ``left`` and ``right`` are the aligned frames, with the same index and columns; ``diff`` is
    right minus left for numeric columns (blank elsewhere), ``mask`` is True on each break, and
    ``kinds`` holds each cell's kind. ``right`` is the right side as it was compared: with
    ``normalize=True`` it holds the values the applied causes moved, and ``causes`` says which.
    ``causes`` lists every named cause (a `Cause`, with ``applied`` True for those normalize
    applied), in column order, with a restatement last.
    """

    structure: Structure
    columns: Any
    rows: Any
    breaks: Any
    left: Any
    right: Any
    diff: Any
    mask: Any
    kinds: Any
    causes: tuple[Cause, ...] = ()

    def headline(self) -> str:
        """One line: cells that agree, the causes named (one per kind and text, however many
        columns show it), the breaks, and their columns. With no cell on both sides, it says
        what is missing: an ``ids=`` rename, or ``dates='period'``."""
        values = self.kinds.to_numpy()
        cells = int(values.size)
        if cells == 0:
            return "no cells on both sides: nothing to compare" + self._missing()
        agree = int((values == EQUAL).sum())
        breaks = cells - agree
        broken_columns = int(self.mask.any(axis=0).sum())
        parts = [f"{agree:,} of {cells:,} cells agree"]
        if self.causes:
            parts.append(_plural(len(_grouped(self.causes)), "cause"))
        parts.append(f"{_plural(breaks, 'break')} in {_plural(broken_columns, 'column')}")
        return "; ".join(parts)

    def _missing(self) -> str:
        """What would give the sides cells in common, for a headline with none."""
        hints = []
        structure = self.structure
        if not structure.columns_both:
            if structure.renames:
                hints.append(
                    "no column on both sides, and "
                    f"{_plural(len(structure.renames), 'probable rename')} (see the structure); "
                    "ids= makes them"
                )
            else:
                hints.append("no column on both sides; ids= renames columns to match")
        if structure.dates_both == 0 and any(_PERIOD_HINT in note for note in structure.notes):
            hints.append("no date on both sides, but dates='period' matches them")
        return "".join(f"; {hint}" for hint in hints)

    def cause_lines(self) -> list[str]:
        """Each named cause as a short line: where it is, what it is, the share it explains, and
        whether it was applied. A cause found in several columns is one line that counts them."""
        out = []
        for (_kind, text), group in _grouped(self.causes).items():
            first = group[0]
            if first.column is None:
                where = "all columns"
            elif len(group) == 1:
                where = repr(first.column)
            else:
                where = f"{len(group)} columns ({_names([str(c.column) for c in group])})"
            low, high = min(c.share for c in group), max(c.share for c in group)
            share = f"{low:.0%}" if f"{low:.0%}" == f"{high:.0%}" else f"{low:.0%} to {high:.0%}"
            if all(c.applied for c in group):
                mark = "applied"
            elif first.kind in (*TRANSFORMABLE, "zeros") and low >= APPLIED_SHARE:
                mark = "named; normalize=True applies it"
            else:
                mark = "named, not applied"
            out.append(f"{where}: {text} ({share} explained; {mark})")
        return out

    def to_notice(
        self, *, name: str = "compare", source: str = "", link: str = "", limit: int = 10
    ) -> Notice:
        """A notice of this comparison: its headline, and up to ``limit`` facts: the breaking
        columns first, then each cause once (with the columns it is found in), then the columns on
        one side only. A comparison that agrees is an info notice; anything else a warning.

        Its key changes only when the causes, the breaking columns, or the columns on one side
        only change, so a `Notifier` that mutes repeats alerts once per new problem.
        """
        broken = self.mask.any(axis=0)
        counts = self.mask.sum(axis=0)
        broken_names = [str(column) for column in self.mask.columns[broken.to_numpy()]]
        one_side = (*self.structure.columns_left_only, *self.structure.columns_right_only)
        if not self.causes and not broken_names and not one_side:
            return Notice(
                f"Comparison of {name} agrees",
                self.headline(),
                Severity.INFO,
                source,
                link=link,
                key=f"compare:{name}:agrees",
            )
        problems = sorted(
            {f"cause:{cause.kind}/{cause.column}" for cause in self.causes}
            | {f"break:{column}" for column in broken_names}
            | {f"one-side:{column}" for column in one_side}
        )
        digest = hashlib.sha256("\n".join(problems).encode()).hexdigest()[:12]
        facts = [
            (f"breaks in {column}", f"{int(counts[column])} cell(s) differ or are blank")
            for column in broken_names
        ]
        groups = _grouped(self.causes)
        for (kind, text), group in groups.items():
            columns = [str(cause.column) for cause in group if cause.column is not None]
            where = f" ({len(columns)} columns)" if len(columns) > 1 else ""
            facts.append((f"cause {kind}", text + where))
        facts += [("only one side", column) for column in one_side]
        shown = tuple(facts[:limit])
        more = len(facts) - len(shown)
        summary = self.headline() + (f". {more} more are in the comparison." if more > 0 else "")
        return Notice(
            f"Comparison of {name}: {len(groups)} cause(s), {len(broken_names)} column(s) "
            "with breaks",
            summary,
            Severity.WARNING,
            source,
            shown,
            link,
            key=f"compare:{name}:{digest}",
        )

    def style(self) -> Any:
        """The left frame with each breaking cell coloured, and the right value in a tooltip."""
        pd = require("pandas", purpose=_PURPOSE)
        colour = pd.DataFrame(
            np.where(self.mask.to_numpy(), _FLAG, ""),
            index=self.left.index,
            columns=self.left.columns,
        )
        right = self.right.astype(object)
        tips = right.where(self.right.notna(), "").astype(str)
        styler = self.left.style.apply(lambda _frame: colour, axis=None)
        return styler.set_tooltips(tips)

    def __repr__(self) -> str:
        parts = [self.headline(), *self.structure.lines()]
        if self.causes:
            parts.extend(["", "Causes:", *(f"  {line}" for line in self.cause_lines())])
        parts.extend(["", "Columns, worst first:"])
        parts.append(self.columns.head(PREVIEW_ROWS).to_string())
        parts.append("")
        parts.append("Breaks, worst first:")
        parts.append(self.breaks.head(PREVIEW_ROWS).to_string() if len(self.breaks) else "none")
        return "\n".join(parts)

    def _repr_html_(self) -> str:
        lines = "<br>".join(html.escape(line) for line in self.structure.lines())
        breaks = (
            self.breaks.head(PREVIEW_ROWS)._repr_html_()
            if len(self.breaks)
            else "<p>No breaks.</p>"
        )
        causes = ""
        if self.causes:
            listed = "<br>".join(html.escape(line) for line in self.cause_lines())
            causes = f"<p>Causes</p><p>{listed}</p>"
        return (
            f"<p><b>{html.escape(self.headline())}</b></p><p>{lines}</p>{causes}"
            f"<p>Columns, worst first</p>{self.columns.head(PREVIEW_ROWS)._repr_html_()}"
            f"<p>Breaks, worst first</p>{breaks}"
        )


class IdRules:
    """Name rules for ``compare(ids=...)``: each returns a function from a column name to the
    name it is compared by. A plain mapping of names works too."""

    def strip_suffix(self, suffix: str) -> Callable[[str], str]:
        """Remove ``suffix`` from the end of each name that has it, such as " US Equity"."""
        if not isinstance(suffix, str) or not suffix:
            raise QualityError("strip_suffix needs the text to remove, such as ' US Equity'.")

        def rule(name: str) -> str:
            return name[: -len(suffix)] if name.endswith(suffix) else name

        return rule

    def upper(self) -> Callable[[str], str]:
        """Each name in capitals, so 'aapl.o' and 'AAPL.O' are one id."""
        return str.upper

    def chain(self, *rules: Callable[[str], str]) -> Callable[[str], str]:
        """The rules applied one after another, to each name."""
        if not rules:
            raise QualityError("chain needs at least one rule, such as qf.ids.strip_suffix(...).")

        def rule(name: str) -> str:
            for step in rules:
                name = step(name)
            return name

        return rule


ids = IdRules()


def compare(
    left: Any,
    right: Any,
    *,
    value: str | None = None,
    dates: str = "exact",
    ids: Mapping[str, str] | Callable[[str], str] | None = None,
    columns: list[str] | tuple[str, ...] | None = None,
    start: Any = None,
    end: Any = None,
    atol: float | Mapping[str, float] = DEFAULT_ATOL,
    rtol: float | Mapping[str, float] = DEFAULT_RTOL,
    normalize: bool = False,
) -> Comparison:
    """Compare two tables of the same figures: align them, name the causes, then classify every
    shared cell.

    Each side is wide (dates by ids) or long (one row per date and id). A long side is pivoted
    with `to_wide` for ``value``, which is required when it has several value columns. A wide
    side passes through. ``dates="exact"`` matches dates as they are; ``"period"`` matches them
    by the coarser side's frequency (a month-start and a month-end are one month), and refuses a
    period with two rows on one side. ``ids`` renames the columns of both sides, by a mapping or a
    function (see `qf.ids`); ``columns`` limits the comparison to the names given, after the
    renames; ``start`` and ``end`` limit the dates. A cell is equal when both sides are blank, or
    when ``abs(right - left) <= atol + rtol * abs(left)`` (numpy's `isclose` rule); ``atol`` and
    ``rtol`` may be mappings by column. Text columns compare as text.

    The causes are named on the values both sides have: a scale (percent against fractions), a
    sign flip, a lag or lead of one period, a constant offset, levels against returns, and a
    restated date; probable renames of columns are named too. With ``normalize=True``, the scale,
    sign, and lag causes that explain at least 95% of a column's cells are applied to the right
    side, and the cells are compared again; offsets, levels, restatements, and renames are only
    named. The frames are not changed.
    """
    pd = require("pandas", purpose=_PURPOSE)
    if dates not in DATE_MODES:
        raise QualityError(f"dates must be one of {', '.join(DATE_MODES)}, not {dates!r}.")
    left_wide, left_read, left_notes, left_restated = _wide(pd, left, "left", value)
    right_wide, right_read, right_notes, right_restated = _wide(pd, right, "right", value)
    left_wide = _rename(pd, left_wide, ids, "left")
    right_wide = _rename(pd, right_wide, ids, "right")
    left_wide = _window(pd, left_wide, start, end)
    right_wide = _window(pd, right_wide, start, end)
    left_frequency = _frequency(left_wide.index)
    right_frequency = _frequency(right_wide.index)
    dated: list[Cause] = []
    period_notes: tuple[str, ...] = ()
    if dates == "period":
        left_days, right_days = left_wide.index, right_wide.index
        left_wide, right_wide = _periods(pd, left_wide, right_wide, left_frequency, right_frequency)
        dated = _dated(left_wide.index, right_wide.index, left_days, right_days)
    else:
        period_notes = _period_hint(
            pd, left_wide.index, right_wide.index, left_frequency, right_frequency
        )
    overlap_dates = left_wide.index.intersection(right_wide.index).sort_values()
    shared = [name for name in left_wide.columns if name in set(right_wide.columns)]
    if columns is not None:
        shared = _chosen(columns, shared, left_wide.columns, right_wide.columns)
    tolerance = (
        _tolerances(atol, shared, DEFAULT_ATOL, "atol"),
        _tolerances(rtol, shared, DEFAULT_RTOL, "rtol"),
    )
    left_aligned = left_wide.loc[overlap_dates, shared]
    right_aligned = right_wide.loc[overlap_dates, shared]
    numeric = [
        _numeric(pd, left_aligned[name]) and _numeric(pd, right_aligned[name]) for name in shared
    ]
    lf = _floats(pd, left_aligned)
    rf = _floats(pd, right_aligned)

    # The causes, named on the values both sides have, before the counts are final.
    numbered = [j for j, ok in enumerate(numeric) if ok]
    numeric_names = [shared[j] for j in numbered]
    next_values, previous_values, edges = _neighbours(pd, right_wide, overlap_dates, numeric_names)
    found, moves = column_causes(
        lf[:, numbered],
        rf[:, numbered],
        next_values,
        previous_values,
        [tolerance[0][j] for j in numbered],
        [tolerance[1][j] for j in numbered],
        numeric_names,
    )
    causes = [*dated, *found]
    found_renames = _renames(pd, left_wide, right_wide, overlap_dates, columns, atol, rtol)

    # The moves, then the zeros, are applied to the values each cause would leave.
    moved_right = right_aligned.copy()
    edge = np.zeros(len(overlap_dates), dtype=bool)
    for name, (move, values) in moves.items():
        moved_right[name] = values
        if move.shift != "none":
            column = lf[:, shared.index(name)]
            edge |= edges[move.shift] & ~np.isnan(column)
    moved_floats = _floats(pd, moved_right)
    keep = ~edge
    zero_cause, zero_cells = zeros(lf[keep][:, numbered], moved_floats[keep][:, numbered])
    if zero_cause is not None:
        causes.append(zero_cause)
    normalize_zeros = normalize and zero_cause is not None and zero_cause.share >= APPLIED_SHARE
    notes = left_notes + right_notes + period_notes
    if normalize and moves:
        right_aligned = moved_right
        if edge.any():
            days = ", ".join(str(day)[:10] for day in overlap_dates[edge][:3])
            notes += (
                f"{_EDGE}: {days}, where the applied lag moves the right's values past its own "
                "dates, so there is no right value to compare",
            )
            overlap_dates = overlap_dates[keep]
            left_aligned = left_aligned.loc[keep]
            right_aligned = right_aligned.loc[keep]
            lf = lf[keep]
    if normalize_zeros:
        right_aligned = right_aligned.copy()
        blanked = np.zeros((len(overlap_dates), len(shared)), dtype=bool)
        blanked[:, numbered] = zero_cells  # both on the rows kept
        for j in numbered:
            if blanked[:, j].any():
                column = right_aligned[shared[j]].astype(float)
                column[blanked[:, j]] = np.nan
                right_aligned[shared[j]] = column
    rf = _floats(pd, right_aligned)
    kinds = _classify(pd, left_aligned, right_aligned, lf, rf, numeric, tolerance)
    posted = _posted(left_restated, "left") + _posted(right_restated, "right")
    causes += posted
    if not posted:
        both = ~np.isnan(lf) & ~np.isnan(rf)
        frame_level = restatement(kinds == DIFFER, overlap_dates, both)
        if frame_level is not None:
            causes.append(frame_level)
    applied = (
        {(name, kind) for name, (move, _values) in moves.items() for kind in move.kinds}
        if normalize
        else set()
    )
    causes = [_applied(cause, applied, normalize_zeros) for cause in causes]
    diff = np.where(np.array(numeric, dtype=bool)[None, :], rf - lf, np.nan)
    structure = _structure(
        pd,
        left_wide,
        right_wide,
        left_read,
        right_read,
        overlap_dates,
        shared,
        (left_frequency, right_frequency),
        notes,
        converted=tuple(
            side for side, read in (("left", left_read), ("right", right_read)) if read == "long"
        ),
        value=value,
        renames=found_renames,
    )
    kind_frame = pd.DataFrame(kinds, index=overlap_dates, columns=shared)
    mask = pd.DataFrame(kinds != EQUAL, index=overlap_dates, columns=shared)
    diff_frame = pd.DataFrame(diff, index=overlap_dates, columns=shared)
    columns_table = _column_table(pd, kinds, lf, rf, numeric, overlap_dates, shared)
    rows_table = _row_table(pd, kinds, overlap_dates)
    breaks = _breaks(pd, kinds, left_aligned, right_aligned, lf, rf, diff, overlap_dates, shared)
    return Comparison(
        structure=structure,
        columns=columns_table,
        rows=rows_table,
        breaks=breaks,
        left=left_aligned,
        right=right_aligned,
        diff=diff_frame,
        mask=mask,
        kinds=kind_frame,
        causes=tuple(causes),
    )


def _neighbours(
    pd: Any, right: Any, overlap: Any, names: list[str]
) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    """The right side's values one date later and one earlier in its own dates, on the overlap:
    dates by names, NaN where the right side has no such date. A lag is read from these. The
    edges say, per overlap date, where the right side has no later date (``lag``) or no earlier
    one (``lead``), so a lag there has no value to bring."""
    ordered = right.sort_index()
    rows = len(overlap)
    position = ordered.index.get_indexer(overlap)
    edges = {
        "none": np.zeros(rows, dtype=bool),
        "lag": position + 1 >= len(ordered),
        "lead": position - 1 < 0,
    }
    if not names:
        empty = np.empty((rows, 0))
        return empty, empty, edges
    values = _floats(pd, ordered[names])

    def take(index: np.ndarray) -> np.ndarray:
        valid = (index >= 0) & (index < len(ordered))
        out = np.full((rows, len(names)), np.nan)
        out[valid] = values[index[valid]]
        return out

    return take(position + 1), take(position - 1), edges


def _dated(left: Any, right: Any, left_days: Any, right_days: Any) -> list[Cause]:
    """A ``dates`` cause, when dates='period' matched periods whose dates differ on the two sides
    (a month-start against a month-end): named and applied, since the period mode applied it."""
    matched = left.intersection(right)
    if not len(matched):
        return []
    same = len(left_days.intersection(right_days))
    differ = len(matched) - same
    if differ <= 0:
        return []
    first = matched.sort_values()[0]
    left_day = str(left_days[list(left).index(first)])[:10]
    right_day = str(right_days[list(right).index(first)])[:10]
    noun = _PERIOD_NOUNS.get(str(getattr(first, "freqstr", "M"))[:1], "period")
    text = (
        f"the sides date the same {noun} on different days (left {left_day}, right "
        f"{right_day}): compared by {noun}"
    )
    return [Cause("dates", None, differ / len(matched), text, applied=True)]


def _period_hint(
    pd: Any, left: Any, right: Any, left_freq: tuple[str, int], right_freq: tuple[str, int]
) -> tuple[str, ...]:
    """A structure note when dates='period' would match more than half the coarser side's dates
    that exact dates leave apart, such as month-starts against month-ends."""
    per_year = [count for _name, count in (left_freq, right_freq) if count]
    alias = _PERIOD_BY_PER_YEAR.get(min(per_year)) if per_year else None
    if alias is None or alias == "D" or not len(left) or not len(right):
        return ()
    left_periods = left.to_period(alias)
    right_periods = right.to_period(alias)
    if left_periods.has_duplicates or right_periods.has_duplicates:
        return ()
    by_period = len(left_periods.intersection(right_periods))
    exact = len(left.intersection(right))
    if by_period - exact <= 0.5 * min(len(left), len(right)):
        return ()
    noun = _PERIOD_NOUNS[alias]
    return (
        f"{_PERIOD_HINT} {by_period} {noun}s that exact dates do not ({exact} dates match "
        f"exactly): the sides date the same {noun} on different days",
    )


def _posted(restated: tuple[tuple[str, int, int, str], ...], side: str) -> list[Cause]:
    """A restatement cause for each date a long side posted twice; the posting kept is compared,
    so it is applied by `compare` itself."""
    out = []
    for day, count, changed, rule in restated:
        kept = "first" if rule == "first" else "last"
        text = (
            f"the {side} posts {day} twice for {count} id(s), {changed} of them changed: its "
            f"{kept} posting (a restatement) is compared"
        )
        out.append(Cause("restatement", None, changed / count if count else 0.0, text, True))
    return out


def _applied(cause: Cause, applied: set[tuple[str, str]], zeros_applied: bool) -> Cause:
    """The cause with ``applied`` set: a column's move by normalize, or the zeros it blanked."""
    if cause.column is not None:
        return dataclasses.replace(cause, applied=(cause.column, cause.kind) in applied)
    if cause.kind == "zeros":
        return dataclasses.replace(cause, applied=zeros_applied)
    return cause


def _renames(
    pd: Any,
    left: Any,
    right: Any,
    overlap: Any,
    columns: Any,
    atol: float | Mapping[str, float],
    rtol: float | Mapping[str, float],
) -> tuple[tuple[str, str, float, int], ...]:
    """The probable renames between the columns only one side has, on the dates in the overlap.
    A column the caller limited with ``columns=`` is considered only when it is named there."""
    chosen = None if columns is None else set(columns)
    right_names = set(right.columns)
    left_names = set(left.columns)

    def only(frame: Any, other: set[str]) -> list[str]:
        return [
            name
            for name in frame.columns
            if name not in other
            and (chosen is None or name in chosen)
            and _numeric(pd, frame[name])
        ]

    left_only = only(left, right_names)
    right_only = only(right, left_names)
    if not left_only or not right_only:
        return ()
    left_values = _floats(pd, left.loc[overlap, left_only])
    right_values = _floats(pd, right.loc[overlap, right_only])
    later, earlier, _edges = _neighbours(pd, right, overlap, right_only)
    atol_left = [_tolerances(atol, [name], DEFAULT_ATOL, "atol")[0] for name in left_only]
    rtol_left = [_tolerances(rtol, [name], DEFAULT_RTOL, "rtol")[0] for name in left_only]
    return renames(
        left_values, right_values, left_only, right_only, atol_left, rtol_left, later, earlier
    )


def _wide(
    pd: Any, frame: Any, side: str, value: str | None
) -> tuple[Any, str, tuple[str, ...], tuple[tuple[str, int, int, str], ...]]:
    """One side as a wide frame with dates as its index, the shape it was read as, its notes, and
    its restated dates. A long side with a (date, id) posted twice keeps the last posting; a side
    `to_wide` made says in its ``attrs`` which dates it restated, and by which rule."""
    if not isinstance(frame, pd.DataFrame):
        raise TypeError(
            f"compare reads two pandas DataFrames; the {side} is {type(frame).__name__}."
        )
    if not all(isinstance(name, str) for name in frame.columns):
        raise QualityError(f"Column names must be text; rename the {side}'s columns to compare it.")
    if not frame.columns.is_unique:
        raise QualityError(f"The {side}'s column names repeat; rename them before comparing.")
    if isinstance(frame.index, pd.DatetimeIndex) and any(
        _numeric(pd, series) for _name, series in frame.items()
    ):
        # Dates as the index and numbers as columns: already wide; text columns compare as text.
        wide, read = frame, "wide"
    else:
        reading = shape(frame)
        if reading.kind == "long":
            if value is None and len(reading.values) > 1:
                names = ", ".join(repr(name) for name in reading.values)
                raise QualityError(
                    f"The {side} is long with several value columns ({names}); pass value= to "
                    "choose the one to compare."
                )
            wide, read = to_wide(frame, value=value, duplicates="last"), "long"
        elif reading.kind == "wide":
            wide = frame
            if reading.date is not None and reading.date in frame.columns:
                wide = frame.set_index(reading.date)
            read = "wide"
        else:
            raise QualityError(
                f"compare needs a wide or long table; the {side} is {reading.kind}: "
                f"{reading.reason}."
            )
    attrs = wide.attrs if read == "long" else frame.attrs
    rule = str(attrs.get("duplicates", "last"))
    restated = tuple(
        (str(item["date"]), int(item["ids"]), int(item["changed"]), rule)
        for item in attrs.get("restated", ())
    )
    wide, notes = _date_index(pd, wide, side)
    return wide, read, notes, restated


def _date_index(pd: Any, frame: Any, side: str) -> tuple[Any, tuple[str, ...]]:
    """The frame with its index as dates, one row a date; a time of day or a time zone is dropped
    and named, a repeated date is refused by name."""
    notes: list[str] = []
    index = frame.index
    if isinstance(index, pd.DatetimeIndex):
        if index.tz is not None:
            notes.append(f"The {side} is in time zone {index.tz}; it is compared by its date.")
            index = index.tz_localize(None)
        if (index != index.normalize()).any():
            notes.append(f"The {side} has times of day; it is compared by its date.")
        dates = index.normalize()
    else:
        dates = pd.DatetimeIndex(_dates(pd, index))
    if dates.has_duplicates:
        repeated = list(dates[dates.duplicated()].unique()[:3])
        names = ", ".join(str(day.date()) for day in repeated)
        raise QualityError(
            f"The {side} has a date on more than one row ({names}); keep one row per date, with "
            "to_wide(..., duplicates='last') for a restatement."
        )
    return frame.set_axis(dates, axis=0), tuple(notes)


def _rename(pd: Any, frame: Any, ids: Any, side: str) -> Any:
    """The frame with its columns renamed by ``ids``, a mapping or a function, and no two alike."""
    if ids is None:
        return frame
    if isinstance(ids, Mapping):
        rule: Callable[[str], str] = lambda name: str(ids.get(name, name))  # noqa: E731
    elif callable(ids):
        rule = ids
    else:
        raise TypeError(
            "ids= is a mapping of names or a function of a name, such as qf.ids.strip_suffix(...)."
        )
    names = [rule(name) for name in frame.columns]
    if not all(isinstance(name, str) for name in names):
        raise QualityError("ids= must return text for every column name.")
    seen: dict[str, str] = {}
    for old, new in zip(frame.columns, names, strict=True):
        if new in seen:
            raise QualityError(
                f"ids= renames two columns of the {side} to {new!r} ({seen[new]!r} and {old!r}); "
                "map them apart."
            )
        seen[new] = old
    return frame.set_axis(names, axis=1)


def _window(pd: Any, frame: Any, start: Any, end: Any) -> Any:
    """The rows from ``start`` to ``end``, both inclusive, when either is given."""
    if start is None and end is None:
        return frame
    keep = np.ones(len(frame), dtype=bool)
    if start is not None:
        keep &= frame.index >= pd.Timestamp(start)
    if end is not None:
        keep &= frame.index <= pd.Timestamp(end)
    return frame.loc[keep]


def _frequency(index: Any) -> tuple[str, int]:
    """The frequency the dates show, as (its name, periods per year); ('', 0) when unknown."""
    try:
        found = infer_frequency([day for day in index.date])
    except TableError:
        return "", 0
    return found.name or f"{found.periods_per_year} a year", found.periods_per_year


def _periods(
    pd: Any, left: Any, right: Any, left_freq: tuple[str, int], right_freq: tuple[str, int]
) -> tuple[Any, Any]:
    """Both sides' dates as periods of the coarser side's frequency, so one month is one row."""
    per_year = [count for _name, count in (left_freq, right_freq) if count]
    if not per_year:
        raise QualityError(
            "dates='period' needs at least two dates on a side, to read its frequency."
        )
    coarse = min(per_year)
    alias = _PERIOD_BY_PER_YEAR.get(coarse)
    if alias is None:
        raise QualityError(
            f"dates='period' has no period for a frequency of {coarse} a year; use dates='exact'."
        )
    return _to_periods(pd, left, alias, "left"), _to_periods(pd, right, alias, "right")


def _to_periods(pd: Any, frame: Any, alias: str, side: str) -> Any:
    """The frame indexed by periods, refusing two rows in one period on the same side."""
    periods = frame.index.to_period(alias)
    if periods.has_duplicates:
        repeated = periods[periods.duplicated()][0]
        raise QualityError(
            f"The {side} has two rows in the period {repeated}; compare with dates='exact', or "
            "keep one row for that period."
        )
    return frame.set_axis(periods, axis=0)


def _chosen(columns: Any, shared: list[str], left_names: Any, right_names: Any) -> list[str]:
    """The shared columns the caller named; a name on neither side is refused."""
    wanted = list(columns)
    for name in wanted:
        if name not in left_names and name not in right_names:
            raise QualityError(f"No column {name!r} on either side, after ids=.")
    return [name for name in shared if name in wanted]


def _tolerances(value: Any, names: list[str], default: float, label: str) -> list[float]:
    """The tolerance for each shared column: one number for all, or a mapping by column."""
    if isinstance(value, Mapping):
        values = [float(value.get(name, default)) for name in names]
    else:
        values = [float(value)] * len(names)
    if any(not (item >= 0) for item in values):
        raise QualityError(f"{label} must be zero or more; got {value!r}.")
    return values


def _numeric(pd: Any, series: Any) -> bool:
    """Whether a column holds numbers (not truth values, not text)."""
    return bool(pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series))


def _floats(pd: Any, frame: Any) -> np.ndarray:
    """Every column as floats, text that is not a number as NaN: the matrix the counts read."""
    if not len(frame.columns):
        return np.empty((len(frame.index), 0))
    columns = [
        pd.to_numeric(series, errors="coerce").to_numpy(dtype=float, na_value=np.nan)
        for _name, series in frame.items()
    ]
    return np.column_stack(columns)


def _classify(
    pd: Any,
    left: Any,
    right: Any,
    lf: np.ndarray,
    rf: np.ndarray,
    numeric: list[bool],
    tolerance: tuple[list[float], list[float]],
) -> np.ndarray:
    """Each cell's kind, as an array of the kind names, rows by columns."""
    atol, rtol = tolerance
    rows = len(left.index)
    out = np.empty((rows, len(numeric)), dtype=object)
    for j, name in enumerate(left.columns):
        left_blank = left[name].isna().to_numpy()
        right_blank = right[name].isna().to_numpy()
        if numeric[j]:
            close = core_close(lf[:, j], rf[:, j], atol[j], rtol[j])
        else:
            lo = left[name].astype(object).to_numpy()
            ro = right[name].astype(object).to_numpy()
            close = np.array(
                [
                    bool(a == b) if not (x or y) else False
                    for a, b, x, y in zip(lo, ro, left_blank, right_blank, strict=True)
                ],
                dtype=bool,
            ).reshape(rows)
        out[:, j] = np.select(
            [left_blank & right_blank, left_blank, right_blank, close],
            [EQUAL, MISSING_LEFT, MISSING_RIGHT, EQUAL],
            default=DIFFER,
        )
    return out


def _column_table(
    pd: Any,
    kinds: np.ndarray,
    lf: np.ndarray,
    rf: np.ndarray,
    numeric: list[bool],
    rows: Any,
    shared: list[str],
) -> Any:
    """One row per shared column, the worst first (most breaks)."""
    records: list[dict[str, Any]] = []
    for j, name in enumerate(shared):
        record: dict[str, Any] = {"column": name, "overlap": len(rows)}
        for code in KINDS:
            record[code] = int((kinds[:, j] == code).sum())
        record["max_abs_diff"] = np.nan
        record["mean_abs_diff"] = np.nan
        record["correlation"] = np.nan
        if numeric[j]:
            both = ~np.isnan(lf[:, j]) & ~np.isnan(rf[:, j])
            if both.any():
                gap = np.abs(rf[both, j] - lf[both, j])
                record["max_abs_diff"] = float(gap.max())
                record["mean_abs_diff"] = float(gap.mean())
            if both.sum() >= _CORRELATION_MIN:
                with np.errstate(all="ignore"):
                    found = np.corrcoef(lf[both, j], rf[both, j])[0, 1]
                record["correlation"] = float(found) if np.isfinite(found) else np.nan
        records.append(record)
    columns = ["column", "overlap", *KINDS, "max_abs_diff", "mean_abs_diff", "correlation"]
    table = pd.DataFrame(records, columns=columns)
    breaking = table[DIFFER] + table[MISSING_LEFT] + table[MISSING_RIGHT]
    order = np.argsort(-breaking.to_numpy(), kind="stable")
    return table.iloc[order].set_index("column")


def _row_table(pd: Any, kinds: np.ndarray, rows: Any) -> Any:
    """One row per overlapping date, with the counts of each kind across the columns."""
    table = pd.DataFrame(
        {code: (kinds == code).sum(axis=1) for code in KINDS},
        index=rows,
        columns=list(KINDS),
    )
    table.index.name = "date"
    return table


def _breaks(
    pd: Any,
    kinds: np.ndarray,
    left: Any,
    right: Any,
    lf: np.ndarray,
    rf: np.ndarray,
    diff: np.ndarray,
    rows: Any,
    shared: list[str],
) -> Any:
    """Every cell that is not equal, differences first and the largest first, as a long frame."""
    columns_out = ["date", "column", "left", "right", "diff", "rel_diff", "kind", "note"]
    if not kinds.size:
        return pd.DataFrame(columns=columns_out)
    rix, cix = np.nonzero(kinds != EQUAL)
    kind = kinds[rix, cix].astype(object)
    gap = diff[rix, cix]
    left_raw = left.to_numpy(dtype=object)
    right_raw = right.to_numpy(dtype=object)
    with np.errstate(divide="ignore", invalid="ignore"):
        relative = gap / np.abs(lf[rix, cix])
    left_zero = lf[rix, cix] == 0
    right_zero = rf[rix, cix] == 0
    zero_other = np.where(
        kind == MISSING_LEFT, right_zero, np.where(kind == MISSING_RIGHT, left_zero, False)
    )
    notes = np.where(zero_other, ZERO_NOTE, "")
    rank = np.where(kind == DIFFER, 0, 1)
    size = np.where(np.isnan(gap), np.inf, -np.abs(gap))
    order = np.lexsort((size, rank))
    frame = pd.DataFrame(
        {
            "date": np.asarray(rows)[rix][order],
            "column": np.asarray(shared, dtype=object)[cix][order],
            "left": left_raw[rix, cix][order],
            "right": right_raw[rix, cix][order],
            "diff": gap[order],
            "rel_diff": relative[order],
            "kind": kind[order],
            "note": notes[order],
        },
        columns=columns_out,
    )
    return frame.reset_index(drop=True)


def _structure(
    pd: Any,
    left: Any,
    right: Any,
    left_read: str,
    right_read: str,
    overlap: Any,
    shared: list[str],
    frequency: tuple[tuple[str, int], tuple[str, int]],
    notes: tuple[str, ...],
    *,
    converted: tuple[str, ...],
    value: str | None,
    renames: tuple[tuple[str, str, float, int], ...] = (),
) -> Structure:
    """What is on one side only, the overlap, and the shapes, before any value is compared."""
    left_names = list(left.columns)
    right_names = list(right.columns)
    both = tuple(name for name in left_names if name in set(right_names))
    dtypes = tuple(
        (name, str(left[name].dtype), str(right[name].dtype))
        for name in both
        if str(left[name].dtype) != str(right[name].dtype)
    )
    left_dates = left.index
    right_dates = right.index
    grid = max(len(left_dates) * len(left_names), 1)
    right_grid = max(len(right_dates) * len(right_names), 1)
    covered = len(overlap) * len(shared)
    texts = list(notes)
    if converted:
        sides = " and ".join(converted)
        texts.append(f"The {sides} was converted from long with to_wide, value={value!r}.")
    return Structure(
        left_shape=left_read,
        right_shape=right_read,
        converted=converted,
        columns_left_only=tuple(name for name in left_names if name not in set(right_names)),
        columns_right_only=tuple(name for name in right_names if name not in set(left_names)),
        columns_both=both,
        dtypes=dtypes,
        dates_left_only=len(left_dates.difference(right_dates)),
        dates_right_only=len(right_dates.difference(left_dates)),
        dates_both=len(left_dates.intersection(right_dates)),
        left_span=_span_of(left_dates),
        right_span=_span_of(right_dates),
        frequency=(frequency[0][0], frequency[1][0]),
        overlap_dates=len(overlap),
        overlap_columns=len(shared),
        share_left=covered / grid,
        share_right=covered / right_grid,
        notes=tuple(texts),
        renames=renames,
    )


def _grouped(causes: tuple[Cause, ...]) -> dict[tuple[str, str], list[Cause]]:
    """The causes by kind and text, in the order first named: one lag in 60 columns is one."""
    groups: dict[tuple[str, str], list[Cause]] = {}
    for cause in causes:
        groups.setdefault((cause.kind, cause.text), []).append(cause)
    return groups


def _names(names: list[str]) -> str:
    """A few names, then how many more."""
    shown = ", ".join(names[:3])
    return shown + (f", and {len(names) - 3} more" if len(names) > 3 else "")


def _plural(count: int, word: str) -> str:
    """'1 break', '2 breaks', with the count in thousands' separators."""
    return f"{count:,} {word}" if count == 1 else f"{count:,} {word}s"


def _span_of(index: Any) -> tuple[str, str]:
    """The first and last date of an index, as text; empty when there are none."""
    if not len(index):
        return "", ""
    return str(index[0])[:10], str(index[-1])[:10]


def _span(span: tuple[str, str]) -> str:
    """'2026-01-05 to 2026-01-30', or 'no dates'."""
    first, last = span
    return f"{first} to {last}" if first else "no dates"


def _listed(prefix: str, names: tuple[str, ...]) -> str:
    """A structure list: the names, a few shown, then how many more; empty for none."""
    if not names:
        return ""
    shown = ", ".join(repr(name) for name in names[:_NAMES_SHOWN])
    more = f" and {len(names) - _NAMES_SHOWN} more" if len(names) > _NAMES_SHOWN else ""
    return f"{prefix} {shown}{more}"
