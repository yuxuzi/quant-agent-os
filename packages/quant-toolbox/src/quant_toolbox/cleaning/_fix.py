"""`fix`: apply a plan to a raw table and return a new table with every change it made."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from quant_toolbox.cleaning._cells import normalize_cell
from quant_toolbox.cleaning._check import OPS, Fix
from quant_toolbox.cleaning._table import CleaningError, RawTable

READ_OPTIONS = ("day_first", "percent", "comma_decimal", "assume_offset")


@dataclass(frozen=True)
class Change:
    """One change: source line, column (None for a whole row), before, after, and the step."""

    line: int
    column: str | None
    before: str
    after: str
    op: str


def _check_step(step: Fix, raw: RawTable) -> None:
    if step.op not in OPS:
        raise CleaningError(f"Unknown step {step.op!r}; steps are {', '.join(OPS)}.")
    if step.column is not None and step.column not in raw.columns:
        raise CleaningError(
            f"Step {step.op!r} names column {step.column!r}, which the table lacks."
        )
    if step.decision and step.params.get(step.decision) is None:
        raise CleaningError(
            f"Step {step.op!r} on {step.column} needs a choice first: set {step.decision!r} in its "
            "params, or disable the step."
        )


def fix(raw: RawTable, plan: Sequence[Fix]) -> tuple[RawTable, list[Change]]:
    """Apply the enabled steps of ``plan`` in `OPS` order; ``raw`` itself is never changed.

    Returns the new table and each change: every cell rewritten and every row dropped, with its
    source line. Sorting moves rows without changing a cell, so it is recorded once.
    """
    enabled = [step for step in plan if step.enabled]
    for step in enabled:
        _check_step(step, raw)
    steps = sorted(enabled, key=lambda step: OPS.index(step.op))
    columns = list(raw.columns)
    rows = [list(row) for row in raw.rows]
    lines = list(raw.lines)
    changes: list[Change] = []
    for step in steps:
        at = columns.index(step.column) if step.column is not None else None
        only = set(step.lines)
        if step.op in ("normalize", "set_missing") and at is not None:
            options = {
                key: step.params[key] for key in READ_OPTIONS if step.params.get(key) is not None
            }
            for line, row in zip(lines, rows, strict=True):
                if only and line not in only:
                    continue
                before = row[at]
                if step.op == "set_missing":
                    after: str | None = ""
                else:
                    after = normalize_cell(before, str(step.params.get("kind", "text")), **options)
                if after is not None and after != before:
                    row[at] = after
                    changes.append(Change(line, step.column, before, after, step.op))
        elif step.op == "drop_duplicates":
            seen: set[tuple[str, ...]] = set()
            kept = []
            for line, row in zip(lines, rows, strict=True):
                if tuple(row) in seen:
                    changes.append(Change(line, None, ",".join(row), "", step.op))
                else:
                    seen.add(tuple(row))
                    kept.append((line, row))
            lines, rows = [line for line, _ in kept], [row for _, row in kept]
        elif step.op == "keep_last" and at is not None:
            last = {row[at]: line for line, row in zip(lines, rows, strict=True)}
            kept = []
            for line, row in zip(lines, rows, strict=True):
                if last[row[at]] == line:
                    kept.append((line, row))
                else:
                    changes.append(Change(line, None, ",".join(row), "", step.op))
            lines, rows = [line for line, _ in kept], [row for _, row in kept]
        elif step.op == "sort" and at is not None:
            order = sorted(
                range(len(rows)),
                key=lambda index: normalize_cell(rows[index][at], "date") or "￿",
            )
            if order != list(range(len(rows))):
                changes.append(Change(0, step.column, "", "rows sorted by date", step.op))
            lines, rows = [lines[i] for i in order], [rows[i] for i in order]
    fixed = RawTable(tuple(columns), tuple(tuple(row) for row in rows), tuple(lines), raw.source)
    return fixed, changes
