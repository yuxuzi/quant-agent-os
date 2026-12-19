"""`check_dataset`: loop 1's scan and dry run on a served dataset (1.1 plan, H2).

A scan checks a dataset as it is served and drafts rules for it: the structural fixes on, each
semantic or lossy fix proposed with its evidence and left off (`quant_toolbox.quality.frame.draft`
decides which is which). A dry run applies rules passed as text to a copy and judges them by a
gate that is a conjunction: the findings the rules' fixes target are gone, no new finding appears,
every changed cell is in the change list, every other cell is identical, and the rows reconcile.

Nothing is applied for the client. The tool is read-only, and rules change what is served only when
the user saves them and names the file in the mapping (its ``quality`` key). The client sees at most
`SHOWN` flagged or changed cells per check, never whole columns.
"""

from __future__ import annotations

import dataclasses
import math
from typing import Any, Literal

from pydantic import BaseModel, Field

from quant_agent_os.data import Dataset

ALSO_TARGETS = {
    "scale": ("percent_units",),
    "clip": ("outliers",),
    "keep_last_repeat": ("duplicate_dates",),
}
"""Fixes a draft never turns on, and the checks whose findings they are meant to remove."""
SHOWN = 20
"""The most findings, flagged dates, and changed cells a check shows; the counts are complete."""
DATES_SHOWN = 5
"""The most dates each finding lists."""
GATE_CHECKS = ("targeted_findings_gone", "no_new_findings", "changes_listed", "rows_reconcile")
"""``changes_listed``: every cell that differs is listed, so every other cell is identical."""


class CheckRequest(BaseModel):
    """A dataset to scan, and draft rules to try on it."""

    dataset: str = Field(min_length=1, description="A dataset id from list_datasets")
    kind: Literal["returns", "prices", "weights"] = Field(
        default="returns", description="What the dataset holds, which decides the checks"
    )
    rules: str | None = Field(
        default=None,
        max_length=20_000,
        description="Rules as TOML text, such as a draft this tool returned: tried on a copy, "
        "never saved",
    )


class FindingRow(BaseModel):
    """One finding: its check, severity, column, the first few dates, and what it means."""

    check: str
    severity: str
    column: str
    dates: list[str] = Field(description=f"At most {DATES_SHOWN}; count has them all")
    count: int
    message: str


class ProposalRow(BaseModel):
    """A semantic or lossy fix the draft leaves off, with the finding that is its evidence."""

    fix: str
    fix_class: Literal["semantic", "lossy"]
    check: str
    column: str
    evidence: str


class ChangeRow(BaseModel):
    """One changed or dropped cell."""

    fix: str
    date: str
    column: str
    before: float | None
    after: float | None
    dropped: bool


class DryRun(BaseModel):
    """What the rules did to a copy, and whether the gate passes."""

    gate: Literal["pass", "fail"]
    gate_checks: dict[str, bool]
    reasons: list[str]
    findings_after: list[FindingRow]
    findings_after_total: int
    cells_changed: int
    rows_dropped: int
    changes: list[ChangeRow] = Field(description=f"At most {SHOWN}; cells_changed counts them all")


class DatasetCheck(BaseModel):
    """A served dataset's findings, a draft of its rules, and a dry run of the rules given."""

    dataset: str
    kind: str
    rows: int
    columns: int
    findings: list[FindingRow] = Field(description=f"At most {SHOWN}; findings_total counts all")
    findings_total: int
    draft: str = Field(description="Rules as TOML, structural fixes on; the user saves them")
    proposals: list[ProposalRow] = Field(description="Fixes left off, each with its evidence")
    unanswered: list[str] = Field(description="Checks whose findings no fix answers")
    dry_run: DryRun | None = Field(description="Present when rules were given")
    statement: str


def check_dataset(table: Dataset, params: CheckRequest) -> DatasetCheck:
    """Scan ``table`` as served and draft its rules; with ``params.rules``, dry-run them."""
    from quant_toolbox.quality import QualityError
    from quant_toolbox.quality import frame as qf

    frame = _frame(table)
    try:
        report = qf.check(frame, kind=params.kind)
        drafted = qf.draft(report, kind=params.kind)
        dry = None if params.rules is None else _dry_run(qf, frame, report, params.rules)
    except QualityError as error:
        raise ValueError(str(error)) from error
    findings = _findings(report)
    statement = (
        f"{len(findings)} findings in {table.id} ({table.rows} rows, {len(table.columns)} "
        f"columns), checked as {params.kind}; {len(drafted.rules.fix_steps)} structural fixes on "
        f"in the draft, {len(drafted.proposals)} semantic or lossy fixes proposed and left off."
    )
    if dry is not None:
        statement += f" The rules given change {dry.cells_changed} cells; the gate is {dry.gate}."
    return DatasetCheck(
        dataset=table.id,
        kind=params.kind,
        rows=table.rows,
        columns=len(table.columns),
        findings=findings[:SHOWN],
        findings_total=len(findings),
        draft=drafted.rules.to_text(),
        proposals=[
            ProposalRow(
                fix=item.fix,
                fix_class=item.fix_class,  # type: ignore[arg-type]  # draft proposes only these
                check=item.check,
                column=item.column,
                evidence=item.evidence,
            )
            for item in drafted.proposals[:SHOWN]
        ],
        unanswered=list(drafted.unanswered),
        dry_run=dry,
        statement=statement,
    )


def _frame(table: Dataset) -> Any:
    """``table`` as a DataFrame of dates by columns, rows as served: repeats and order kept."""
    import pandas as pd

    dates = table.dates
    if dates is None:
        raise ValueError(
            f"Dataset '{table.id}' has no dates; check_dataset checks one row per date and one "
            "column per series."
        )
    index = pd.DatetimeIndex([pd.Timestamp(day) for day in dates], name=table.index_name or "date")
    return pd.DataFrame(
        {name: [float(value) for value in values] for name, values in table.columns.items()},
        index=index,
    )


def _findings(report: Any) -> list[FindingRow]:
    rows = []
    for item in report.findings.to_dict("records"):
        dates = [str(day)[:10] for day in item["dates"] or []]
        rows.append(
            FindingRow(
                check=str(item["check"]),
                severity=str(item["severity"]),
                column=str(item["column"] or ""),
                dates=dates[:DATES_SHOWN],
                count=int(item["count"]),
                message=str(item["message"]),
            )
        )
    return rows


def _dry_run(qf: Any, frame: Any, before: Any, text: str) -> DryRun:
    rules = qf.Rules.from_text(text, where="the rules given")
    run = qf.run(frame, rules)
    after_frame = run.frame
    checks_only = dataclasses.replace(rules, fix_steps=())
    after = qf.run(after_frame, checks_only).report
    changes = run.fixed.changes if run.fixed is not None else None
    records = [] if changes is None else changes.to_dict("records")
    fixes = {step.id for step in rules.fix_steps}
    targeted = {check for check, fix in qf.ANSWERS.items() if fix in fixes}
    targeted |= {check for fix, checks in ALSO_TARGETS.items() if fix in fixes for check in checks}
    found_before = {(f.check, f.column) for f in _findings(before)}
    found_after = _findings(after)
    columns = len(frame.columns)
    dropped_cells = [row for row in records if row["dropped"]]
    changed = {(_day(row["date"]), str(row["column"])) for row in records if not row["dropped"]}
    rows_dropped = len(frame) - len(after_frame)
    differing = _differing(frame, after_frame)
    left_dates = {_day(day) for day in frame.index} - {_day(day) for day in after_frame.index}
    gate_checks = {
        "targeted_findings_gone": not any(f.check in targeted for f in found_after),
        "no_new_findings": {(f.check, f.column) for f in found_after} <= found_before,
        "changes_listed": differing <= changed and list(frame.columns) == list(after_frame.columns),
        "rows_reconcile": rows_dropped * columns == len(dropped_cells)
        and left_dates <= {_day(row["date"]) for row in dropped_cells},
    }
    reasons = [
        _REASONS[name].format(
            targeted=", ".join(sorted(targeted)) or "none",
            new=", ".join(
                sorted(
                    f"{f.check} {f.column}".strip()
                    for f in found_after
                    if (f.check, f.column) not in found_before
                )
            ),
            unlisted=len(differing - changed),
        )
        for name, ok in gate_checks.items()
        if not ok
    ]
    return DryRun(
        gate="pass" if all(gate_checks.values()) else "fail",
        gate_checks=gate_checks,
        reasons=reasons,
        findings_after=found_after[:SHOWN],
        findings_after_total=len(found_after),
        cells_changed=len(records) - len(dropped_cells),
        rows_dropped=rows_dropped,
        changes=[_change(row) for row in records[:SHOWN]],
    )


_REASONS = {
    "targeted_findings_gone": "Findings of the checks the fixes target ({targeted}) remain.",
    "no_new_findings": "The fixes made new findings: {new}.",
    "changes_listed": "{unlisted} cells differ but are not in the change list.",
    "rows_reconcile": "The rows dropped do not match the rows listed as dropped.",
}


def _day(value: Any) -> str:
    return str(value)[:10]


def _differing(before: Any, after: Any) -> set[tuple[str, str]]:
    """Cells on dates that appear once on each side whose values differ (blanks are equal)."""
    once_before = before.index[~before.index.duplicated(keep=False)]
    once_after = after.index[~after.index.duplicated(keep=False)]
    shared = once_before.intersection(once_after)
    cells: set[tuple[str, str]] = set()
    for column in before.columns:
        if column not in after.columns:
            cells.update((_day(day), str(column)) for day in shared)
            continue
        for day in shared:
            left, right = before.at[day, column], after.at[day, column]
            if not (left == right or (_blank(left) and _blank(right))):
                cells.add((_day(day), str(column)))
    return cells


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def _change(row: dict[str, Any]) -> ChangeRow:
    def number(value: Any) -> float | None:
        return None if _blank(value) else float(value)

    return ChangeRow(
        fix=str(row["fix"]),
        date=_day(row["date"]),
        column=str(row["column"]),
        before=number(row["before"]),
        after=number(row["after"]),
        dropped=bool(row["dropped"]),
    )
