"""`fix`: a new DataFrame with the chosen fixes applied, and a record of every change it made.

Each fix has a class, decided in code (`FIXES`). Structural fixes (sort the dates, drop a row that
repeats an earlier one) always run. Semantic fixes (percent to decimal, sign, scale) and lossy
fixes (fill, clip, drop flagged rows) run only when named in ``allow``. The input frame is never
changed: the fixes work on a copy, and `Fixed.changes` lists each changed cell with its value
before and after. A cell-level fix can be limited to the cells a `FrameReport` flags (``on=``).
"""

from __future__ import annotations

import datetime as dt
import html
import math
import warnings
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from quant_toolbox._optional import require
from quant_toolbox._zeros import closure_rows
from quant_toolbox.data import TableError, merge_identifiers, percent_value
from quant_toolbox.quality._checks import id_change_pair, split_factor
from quant_toolbox.quality._model import QualityConfig, QualityError
from quant_toolbox.quality.frame._check import FrameReport, _dates, _numbers

_PURPOSE = "a fix on a DataFrame"
_CLASSES = ("structural", "semantic", "lossy")
FIXES: dict[str, str] = {
    "sort_dates": "structural",
    "drop_repeated_rows": "structural",
    "keep_last_repeat": "structural",
    "drop_summary_rows": "structural",
    "percent_text": "structural",
    "percent_to_decimal": "semantic",
    "flip_sign": "semantic",
    "scale": "semantic",
    "join_ids": "semantic",
    "adjust_split": "semantic",
    "ffill": "lossy",
    "clip": "lossy",
    "drop_flagged_rows": "lossy",
    "zeros_to_missing": "lossy",
    "stale_to_missing": "lossy",
}
# Fixes that read the frame as text, before any cell is read as a number: they come first.
_TEXT_FIXES = frozenset({"drop_summary_rows", "percent_text"})
# Index labels a spreadsheet's summary row carries, compared without case or spaces at the ends.
_SUMMARY_LABELS = frozenset({"total", "sum", "average", "mean", "subtotal", "grand total"})
_CELL_FIXES = frozenset({"percent_to_decimal", "flip_sign", "scale", "ffill", "clip"})
# Fixes that act only on the cells one check names (the report's findings of that check), so they
# need the report, and a flag from another check never moves them.
_NAMED_FIXES: dict[str, tuple[str, ...]] = {
    "zeros_to_missing": ("zeros_for_missing",),
    "adjust_split": ("split_like",),
    "stale_to_missing": ("stale_values",),
}
_NEEDS_REPORT: dict[str, str] = {
    "drop_flagged_rows": "the qf.check report whose rows to drop",
    "zeros_to_missing": "the qf.check report whose flagged zeros become blank",
    "adjust_split": "the qf.check report whose split bars are adjusted",
    "stale_to_missing": "the qf.check report whose stale runs become blank",
}
_DEFAULT_CONFIG = QualityConfig()  # the split test a check runs with, unless its config says more
_OPTIONS: dict[str, tuple[str, ...]] = {
    "scale": ("factor",),
    "ffill": ("limit",),
    "clip": ("lower", "upper"),
    "join_ids": ("successors",),
}
_CHANGE_COLUMNS = ["fix", "date", "column", "before", "after", "dropped"]
_HTML_LIMIT = 20


def _plural(count: int, noun: str) -> str:
    """``count`` and ``noun``, pluralised when it is not one."""
    return f"{count} {noun}" + ("" if count == 1 else "s")


def _allowed(allow: Any) -> set[str]:
    """The classes named in ``allow``; anything else is refused by name."""
    for item in allow:
        if item not in _CLASSES:
            raise QualityError(
                f"allow names {item!r}, which is not a fix class; the classes are "
                f"{', '.join(_CLASSES)} (the fix ids are not allowed, only their classes)."
            )
    return set(allow)


def _number(value: Any, name: str) -> float:
    """``value`` as a finite float; a bool, a string, or a non-finite number is refused."""
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, float, np.number)):
        raise QualityError(f"{name} must be a number, not {value!r}.")
    if not math.isfinite(float(value)):
        raise QualityError(f"{name} must be finite, not {value!r}.")
    return float(value)


def _check_options(fixes: tuple[str, ...], options: dict[str, Any]) -> dict[str, Any]:
    """The options the given fixes use, validated; an option no given fix uses is refused."""
    accepted = sorted({option for names in _OPTIONS.values() for option in names})
    used = {option for name in fixes for option in _OPTIONS.get(name, ())}
    refused = sorted(set(options) - used)
    if refused:
        raise QualityError(
            f"fix option(s) {', '.join(refused)} not used by the given fixes "
            f"({', '.join(fixes)}); the fix options are {', '.join(accepted)}, each for the fix "
            "that uses it."
        )
    checked: dict[str, Any] = {}
    if "scale" in fixes:
        if "factor" not in options:
            raise QualityError("scale needs factor=, the number to multiply each value by.")
        checked["factor"] = _number(options["factor"], "factor")
    if "ffill" in fixes and "limit" in options:
        limit = options["limit"]
        if isinstance(limit, (bool, np.bool_)) or not isinstance(limit, (int, np.integer)):
            raise QualityError(f"limit must be a whole number of cells, not {limit!r}.")
        if limit < 1:
            raise QualityError(f"limit must be 1 or more, not {limit}.")
        checked["limit"] = int(limit)
    if "join_ids" in fixes and "successors" in options:
        checked["successors"] = _successors(options["successors"])
    if "clip" in fixes:
        if "lower" not in options and "upper" not in options:
            raise QualityError("clip needs lower=, upper=, or both.")
        for bound in ("lower", "upper"):
            if bound in options:
                checked[bound] = _number(options[bound], bound)
        if "lower" in checked and "upper" in checked and checked["lower"] > checked["upper"]:
            raise QualityError(
                f"clip's lower ({checked['lower']}) is above its upper ({checked['upper']})."
            )
    return checked


def _successors(value: Any) -> tuple[tuple[str, str], ...]:
    """``successors`` as (old id, new id) pairs; a mapping of old to new text, nothing else."""
    if not isinstance(value, Mapping) or not all(
        isinstance(old, str) and isinstance(new, str) for old, new in value.items()
    ):
        raise QualityError(
            f"successors is a dict of old id to new id, both text, such as "
            f"{{'OLD001': 'OLD001N'}}, not {value!r}."
        )
    return tuple((str(old), str(new)) for old, new in value.items())


def _join_pairs(checked: dict[str, Any], on: FrameReport | None) -> list[tuple[str, str]]:
    """The (old, new) id pairs join_ids joins: the successors given, else the on= report's."""
    if "successors" in checked:
        return list(checked["successors"])
    if on is not None and not isinstance(on, FrameReport):
        raise QualityError(f"on must be the FrameReport from qf.check, not {type(on).__name__}.")
    if on is None:
        raise QualityError(
            "join_ids needs successors= (a dict of old id to new id) or on=, the qf.check report "
            "whose id_change findings name the pairs."
        )
    pairs: list[tuple[str, str]] = []
    for item in on.report.findings:
        if item.check == "id_change":
            pair = id_change_pair(item.message)
            if pair is None:
                raise QualityError(f"cannot read the id pair in {item.message!r}.")
            pairs.append(pair)
    if not pairs:
        warnings.warn(
            "on= names no id_change pair, so join_ids changes nothing; pass successors= to name "
            "the pairs.",
            stacklevel=4,  # _join_pairs, _apply, fix or run, then the caller
        )
    return pairs


def _cells(mask: NDArray[np.bool_], work: _Working) -> NDArray[np.bool_]:
    """``mask`` (laid out as the input frame) for the rows and columns the work holds now."""
    return np.asarray(mask[np.ix_(work.rows, work.origin)], dtype=bool)


def _named_mask(pd: Any, frame: Any, on: FrameReport, checks: tuple[str, ...]) -> NDArray[np.bool_]:
    """The cells that the report's findings of ``checks`` flag, laid out as the input frame."""
    _mask_array(pd, frame, on)  # refuses a report that is not of this frame
    marks = np.zeros(frame.shape, dtype=bool)
    position = {str(column): number for number, column in enumerate(frame.columns)}
    rows: dict[dt.date, list[int]] = {}
    for number, day in enumerate(_dates(pd, frame.index, frame.shape[1])):
        rows.setdefault(day, []).append(number)
    for item in on.report.findings:
        if item.check not in checks or item.column not in position:
            continue
        for day in item.dates:
            for row in rows.get(day, []):
                marks[row, position[item.column]] = True
    return marks


def _mask_array(pd: Any, frame: Any, on: Any) -> NDArray[np.bool_]:
    """``on.mask`` as booleans, once it is known to have the frame's shape, index and columns."""
    if not isinstance(on, FrameReport):
        raise QualityError(f"on must be the FrameReport from qf.check, not {type(on).__name__}.")
    mask = on.mask
    if (
        not isinstance(mask, pd.DataFrame)
        or tuple(mask.shape) != tuple(frame.shape)
        or not mask.index.equals(frame.index)
        or not mask.columns.equals(frame.columns)
    ):
        shape = getattr(mask, "shape", type(mask).__name__)
        raise QualityError(
            f"on.mask must have the frame's shape {tuple(frame.shape)}, index, and columns, "
            f"not {shape}; pass the report of qf.check on this frame."
        )
    return np.asarray(mask.to_numpy(dtype=bool))


@dataclass
class _Working:
    """The frame being fixed: its values, its index labels, and where each row and column came from.

    ``origin`` is each current column's position in the input frame, so a report's flags (which
    are laid out as the input) line up with columns a join has removed or kept.
    """

    values: NDArray[np.float64]
    labels: Any
    rows: NDArray[np.intp]
    columns: Any
    days: NDArray[Any]  # each row's date, as `check` reads it, for sorting
    origin: NDArray[np.intp]


def _differs(before: NDArray[np.float64], after: NDArray[np.float64]) -> NDArray[np.bool_]:
    """Cells whose values differ, where two NaNs are the same."""
    same = np.asarray((before == after) | (np.isnan(before) & np.isnan(after)), dtype=bool)
    return ~same


def _log_cells(
    changes: list[dict[str, Any]],
    fix: str,
    work: _Working,
    changed: NDArray[np.bool_],
    before: NDArray[np.float64],
    after: NDArray[np.float64],
) -> None:
    """One change record per changed cell."""
    for row, column in zip(*np.nonzero(changed), strict=True):
        changes.append(
            {
                "fix": fix,
                "date": work.labels[row],
                "column": work.columns[column],
                "before": float(before[row, column]),
                "after": float(after[row, column]),
                "dropped": False,
            }
        )


def _cell_fix(
    pd: Any,
    fix: str,
    work: _Working,
    options: dict[str, Any],
    selected: NDArray[np.bool_],
    changes: list[dict[str, Any]],
) -> None:
    """Apply one cell-level fix to the cells ``selected`` allows, and log what changed."""
    old = work.values
    if fix == "percent_to_decimal":
        new = old / 100.0
    elif fix == "flip_sign":
        new = -old
    elif fix == "scale":
        new = old * options["factor"]
    elif fix == "stale_to_missing":
        # A stale run's cells on their own asset are blanked, never the whole date; a zero on a
        # market closure (`_zeros.closure_rows`) is real data, so it stays (T-8).
        shut = closure_rows(old == 0.0)
        new = np.where(shut[:, None] & (old == 0.0), old, np.nan)
    elif fix == "zeros_to_missing":
        new = np.where(old == 0.0, np.nan, old)
    elif fix == "adjust_split":
        # A split bar's adjusted return: (1 + r) x k - 1 for a k-for-1 split, (1 + r) / k - 1 for a
        # reverse split. A cell that is not a split by this test is left as it is.
        new = old.copy()
        for row, column in np.argwhere(selected & np.isfinite(old)):
            growth = 1.0 + float(old[row, column])
            found = split_factor(growth, _DEFAULT_CONFIG)
            if found is not None:
                ratio, reverse = found
                new[row, column] = growth / ratio - 1.0 if reverse else growth * ratio - 1.0
    elif fix == "clip":
        lower = options.get("lower", -np.inf)
        upper = options.get("upper", np.inf)
        new = np.clip(old, lower, upper)
    else:  # ffill: fill a run of missing values up to the limit, then keep flagged NaNs only
        filled = pd.DataFrame(old).ffill(limit=options.get("limit", 1)).to_numpy(dtype=np.float64)
        new = filled
        selected = selected & np.isnan(old)
    changed = selected & _differs(old, new)
    _log_cells(changes, fix, work, changed, old, new)
    work.values = np.where(changed, new, old)


def _text_phase(
    pd: Any, frame: Any, names: tuple[str, ...], changes: list[dict[str, Any]]
) -> tuple[Any, NDArray[np.intp], int]:
    """The leading text fixes, run on the frame as it is: before any cell is read as a number.

    Returns the frame (still text where no fix changed it), the input row each of its rows came
    from, and how many rows were dropped.
    """
    current = frame
    rows = np.arange(len(frame.index))
    dropped = 0
    for name in names:
        if name == "drop_summary_rows":
            drop = np.array(
                [
                    isinstance(label, str) and label.strip().lower() in _SUMMARY_LABELS
                    for label in current.index
                ],
                dtype=bool,
            )
            for row in np.flatnonzero(drop):
                for position, column in enumerate(current.columns):
                    changes.append(
                        {
                            "fix": name,
                            "date": current.index[row],
                            "column": column,
                            "before": current.iloc[row, position],
                            "after": float("nan"),
                            "dropped": True,
                        }
                    )
            dropped += int(drop.sum())
            keep = np.flatnonzero(~drop)
            current = current.iloc[keep]
            rows = rows[keep]
        else:  # percent_text: a text cell that is percent text becomes its fraction
            cells = current.to_numpy(dtype=object, copy=True)
            for row, position in np.ndindex(cells.shape):
                cell = cells[row, position]
                fraction = percent_value(cell) if isinstance(cell, str) else None
                if fraction is not None:
                    changes.append(
                        {
                            "fix": name,
                            "date": current.index[row],
                            "column": current.columns[position],
                            "before": cell,
                            "after": fraction,
                            "dropped": False,
                        }
                    )
                    cells[row, position] = fraction
            current = pd.DataFrame(cells, index=current.index, columns=current.columns)
    return current, rows, dropped


def _join(
    pd: Any, work: _Working, pairs: list[tuple[str, str]], changes: list[dict[str, Any]]
) -> None:
    """Move each old id's values into its new id, drop the old columns, and log the moved cells."""
    names = [str(column) for column in work.columns]
    try:
        kept, merged = merge_identifiers(
            names, _dates(pd, work.labels, len(names)), work.values, pairs
        )
    except TableError as problem:
        raise QualityError(str(problem)) from problem
    positions = [names.index(name) for name in kept]
    before = work.values[:, positions]
    moved = np.isnan(before) & np.isfinite(merged)
    work.columns = [work.columns[position] for position in positions]
    _log_cells(changes, "join_ids", work, moved, before, merged)
    work.values = merged
    work.origin = work.origin[positions]


def _drop_rows(
    work: _Working, fix: str, drop: NDArray[np.bool_], changes: list[dict[str, Any]]
) -> int:
    """Remove the rows ``drop`` flags, logging one change per column of each removed row."""
    for row in np.flatnonzero(drop):
        for column in range(work.values.shape[1]):
            changes.append(
                {
                    "fix": fix,
                    "date": work.labels[row],
                    "column": work.columns[column],
                    "before": float(work.values[row, column]),
                    "after": float("nan"),
                    "dropped": True,
                }
            )
    keep = ~drop
    work.values = work.values[keep]
    work.labels = work.labels[keep]
    work.rows = work.rows[keep]
    work.days = work.days[keep]
    return int(np.count_nonzero(drop))


def _repeated_rows(work: _Working) -> NDArray[np.bool_]:
    """Rows whose date and every value repeat an earlier row (NaN equals NaN)."""
    seen: dict[Any, set[tuple[float | None, ...]]] = {}
    drop = np.zeros(len(work.labels), dtype=bool)
    for position, label in enumerate(work.labels):
        key = tuple(None if np.isnan(value) else float(value) for value in work.values[position])
        bucket = seen.setdefault(label, set())
        if key in bucket:
            drop[position] = True
        else:
            bucket.add(key)
    return drop


def _restated_rows(pd: Any, work: _Working) -> NDArray[np.bool_]:
    """Rows whose date repeats a later row: each date keeps its last row, the restatement."""
    days = _dates(pd, work.labels, len(work.columns))
    last: dict[Any, int] = {}
    for position, day in enumerate(days):
        last[day] = position
    return np.array([last[day] != position for position, day in enumerate(days)], dtype=bool)


def _sort_rows(work: _Working) -> int:
    """Sort the rows by date (as `check` reads it, not the text), stably; returns how many moved."""
    order = np.argsort(work.days, kind="stable")
    moved = int(np.count_nonzero(order != np.arange(len(order))))
    work.values = work.values[order]
    work.labels = work.labels[order]
    work.rows = work.rows[order]
    work.days = work.days[order]
    return moved


@dataclass(frozen=True, eq=False)
class Fixed:
    """What `fix` returned: the fixed frame, every change it made, and the counts.

    ``changes`` has one row per changed cell (fix, date, column, before, after, dropped). A dropped
    row has one row per column, with after NaN and ``dropped`` True. A sort changes no cell; the
    rows it moved are counted in ``moved``. ``applied`` is the fix ids, in the order they ran.
    """

    frame: Any
    changes: Any
    applied: tuple[str, ...]
    moved: int
    dropped: int

    def headline(self) -> str:
        """One line: the cells changed and the rows dropped or moved, by which fixes."""
        changes = self.changes
        cells = int((~changes["dropped"].astype(bool)).sum()) if len(changes) else 0
        headline = f"{_plural(cells, 'cell')} changed"
        if self.dropped:
            headline += f", {_plural(self.dropped, 'row')} dropped"
        if self.moved:
            headline += f", {_plural(self.moved, 'row')} moved"
        return headline + f" by {', '.join(self.applied)}"

    def _repr_html_(self) -> str:
        """The headline and the first changes as an HTML table, for a notebook to display."""
        changes = self.changes
        headline = self.headline()
        if len(changes):
            table = changes.head(_HTML_LIMIT).to_html(index=False)
        else:
            table = "<p>Nothing changed.</p>"
        return f"<p><strong>{html.escape(headline)}</strong></p>\n{table}"


def fix(
    frame: Any,
    *fixes: str,
    on: FrameReport | None = None,
    allow: tuple[str, ...] = (),
    **options: Any,
) -> Fixed:
    """Apply ``fixes`` to ``frame`` (a DataFrame: dates as its index, one column per asset).

    They run in the order given.

    A semantic fix runs only if its class is in ``allow``, and so does a lossy one: pass
    ``allow=("lossy",)``. ``on`` is the `FrameReport` of `check`: a cell-level fix then changes only
    the cells it flags, and ``drop_flagged_rows`` (which requires it) drops the rows it flags.
    Options are keywords: ``factor`` (scale), ``limit`` (ffill, default 1), ``lower`` and ``upper``
    (clip), ``successors`` (join_ids, a dict of old id to new id). An option no given fix uses is
    refused. ``keep_last_repeat`` keeps the last row of each repeated date (the restatement) and
    lists the earlier rows it drops. The frame is never changed; the result is a new float frame
    with the input's attrs.
    """
    return _apply(frame, fixes, on=on, allow=allow, options=options)


def _apply(
    frame: Any,
    fixes: tuple[str, ...],
    *,
    on: FrameReport | None,
    allow: tuple[str, ...],
    options: dict[str, Any],
) -> Fixed:
    """`fix`'s work, called by `fix` and by `run`: warnings name the caller of that public call.

    The warnings use a stack level of 3 from here: this function, the public call, then its caller.
    """
    pd = require("pandas", purpose=_PURPOSE)
    if not isinstance(frame, pd.DataFrame):
        raise TypeError(f"fix reads a pandas DataFrame, not {type(frame).__name__}.")
    if not fixes:
        raise QualityError(f"fix needs at least one fix id; the fix ids are {', '.join(FIXES)}.")
    for name in fixes:
        if name not in FIXES:
            raise QualityError(f"unknown fix {name!r}; the fix ids are {', '.join(FIXES)}.")
    allowed = _allowed(allow)
    for name in fixes:
        fix_class = FIXES[name]
        if fix_class != "structural" and fix_class not in allowed:
            raise QualityError(
                f"{name} is a {fix_class} fix, off until allowed; pass "
                f"allow=({fix_class!r},) to run it."
            )
    checked = _check_options(fixes, options)
    for name in fixes:
        if name in _NEEDS_REPORT and on is None:
            raise QualityError(f"{name} needs on=, {_NEEDS_REPORT[name]}.")
    marks = None
    if on is not None and any(name in _CELL_FIXES or name == "drop_flagged_rows" for name in fixes):
        marks = _mask_array(pd, frame, on)
        if not marks.any():
            warnings.warn(
                f"on= flags no cell, so {', '.join(fixes)} changes only what a structural fix "
                "does; check the report has the findings the fix is meant for.",
                stacklevel=3,
            )
    join_pairs = _join_pairs(checked, on) if "join_ids" in fixes else []
    text_count = 0
    while text_count < len(fixes) and fixes[text_count] in _TEXT_FIXES:
        text_count += 1
    late = [name for name in fixes[text_count:] if name in _TEXT_FIXES]
    if late:
        raise QualityError(
            f"{late[0]} reads the frame as text, so it must come before the fixes that read "
            "numbers; give it first."
        )
    changes: list[dict[str, Any]] = []
    current, rows, dropped = _text_phase(pd, frame, fixes[:text_count], changes)
    values = _numbers(current, str(frame.attrs.get("name", "frame")), "fix")
    days = (
        np.array(_dates(pd, current.index, current.shape[1]), dtype=object)
        if "sort_dates" in fixes
        else np.arange(len(current.index))
    )

    work = _Working(
        values=np.array(values, dtype=np.float64),
        labels=current.index,
        rows=rows,
        columns=current.columns,
        days=days,
        origin=np.arange(frame.shape[1]),
    )
    moved = 0
    for name in fixes[text_count:]:
        if name == "sort_dates":
            moved += _sort_rows(work)
        elif name == "drop_repeated_rows":
            dropped += _drop_rows(work, name, _repeated_rows(work), changes)
        elif name == "keep_last_repeat":
            dropped += _drop_rows(work, name, _restated_rows(pd, work), changes)
        elif name == "drop_flagged_rows":
            assert marks is not None  # on was required above
            flagged = np.asarray(marks[work.rows].any(axis=1), dtype=bool)
            dropped += _drop_rows(work, name, flagged, changes)
        elif name in _NAMED_FIXES:
            assert on is not None  # the report was required above
            selected = _cells(_named_mask(pd, frame, on, _NAMED_FIXES[name]), work)
            if not selected.any():
                warnings.warn(
                    f"on= flags no cell that {name} acts on; check the report has the findings "
                    f"({', '.join(_NAMED_FIXES[name])}) the fix is meant for.",
                    stacklevel=3,
                )
            _cell_fix(pd, name, work, checked, selected, changes)
        elif name == "join_ids":
            _join(pd, work, join_pairs, changes)
        else:
            selected = (
                np.ones(work.values.shape, dtype=bool) if marks is None else _cells(marks, work)
            )
            _cell_fix(pd, name, work, checked, selected, changes)

    result = pd.DataFrame(work.values, index=work.labels, columns=work.columns)
    result.attrs = dict(frame.attrs)
    return Fixed(
        frame=result,
        changes=pd.DataFrame(changes, columns=_CHANGE_COLUMNS),
        applied=tuple(fixes),
        moved=moved,
        dropped=dropped,
    )
