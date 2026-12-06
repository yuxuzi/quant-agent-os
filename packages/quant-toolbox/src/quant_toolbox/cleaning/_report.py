"""The analysis report of a `Check`: headline counts, issues, column profiles, and the plan."""

from __future__ import annotations

from typing import TYPE_CHECKING

from quant_toolbox.report import Block, CalloutBlock, Column, Document, TableBlock, TextBlock

if TYPE_CHECKING:
    from quant_toolbox.cleaning._check import Check

ISSUES_SHOWN = 50  # issue rows in the table; the JSON holds every one


def check_document(found: Check) -> Document:
    """A report of ``found``, for `report.write_report` (HTML, Markdown, PDF, Excel, JSON)."""
    counts = found.counts()
    tiles = TableBlock(
        "Summary",
        [Column(name, "number") for name in ("Rows", "Columns", "Errors", "Warnings", "Notes")],
        [[found.rows, len(found.columns), counts["error"], counts["warning"], counts["info"]]],
        display="tiles",
    )
    blocks: list[Block] = [tiles]
    errors = [issue.message for issue in found.issues if issue.severity == "error"]
    if errors:
        blocks.append(CalloutBlock("Fix before use", errors[:10], "error"))
    elif not found.issues:
        blocks.append(
            CalloutBlock("No issues", ["Every column reads as one kind, in one form."], "info")
        )
    profile = TableBlock(
        "Columns",
        [
            Column("Column", "text"),
            Column("Kind", "text"),
            Column("Count", "number"),
            Column("Missing", "number"),
            Column("Distinct", "number"),
            Column("Mean", "number"),
            Column("Median", "number"),
            Column("Std", "number"),
            Column("Min", "text"),
            Column("Max", "text"),
            Column("Outliers", "number"),
            Column("Unreadable", "number"),
            Column("Formats", "text"),
        ],
        [
            [
                c.name,
                c.kind,
                c.count,
                c.missing,
                c.distinct,
                c.mean,
                c.median,
                c.std,
                None
                if c.minimum is None
                else f"{c.minimum:g}"
                if isinstance(c.minimum, float)
                else c.minimum,
                None
                if c.maximum is None
                else f"{c.maximum:g}"
                if isinstance(c.maximum, float)
                else c.maximum,
                len(c.outliers),
                len(c.unreadable),
                ", ".join(f"{form} {count}" for form, count in c.formats.items()),
            ]
            for c in found.columns
        ],
        note="Statistics are over the cells that read as numbers; outliers are more than 10 median "
        "absolute deviations from the median.",
    )
    issues = TableBlock(
        "Issues",
        [
            Column("Severity", "text"),
            Column("Code", "text"),
            Column("Column", "text"),
            Column("Finding", "text"),
        ],
        [
            [i.severity, i.code, i.column or "(table)", i.message]
            for i in found.issues[:ISSUES_SHOWN]
        ],
        note=""
        if len(found.issues) <= ISSUES_SHOWN
        else f"The first {ISSUES_SHOWN} of {len(found.issues)}; the JSON report has every one.",
    )
    plan = TableBlock(
        "Suggested plan",
        [
            Column("Step", "text"),
            Column("Column", "text"),
            Column("On", "text"),
            Column("Why", "text"),
        ],
        [
            [
                step.op,
                step.column or "(table)",
                "needs " + step.decision
                if step.decision and step.params.get(step.decision) is None
                else "yes"
                if step.enabled
                else "off: review",
                step.reason,
            ]
            for step in found.plan
        ],
        note="Steps that lose information are off until you turn them on; edit the plan's JSON, "
        "then fix. The original is never changed.",
    )
    if found.issues:
        blocks.append(issues)
    blocks.append(profile)
    if found.plan:
        blocks.append(plan)
    else:
        blocks.append(TextBlock("Suggested plan", ["Nothing to fix."]))
    return Document(
        title="Data check",
        subtitle=f"{found.source or 'table'}: {found.rows} rows, {len(found.columns)} columns",
        blocks=blocks,
        sources=(f"sha256 {found.fingerprint[:12]}",),
    )
