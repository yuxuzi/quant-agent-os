"""The reports: a page a person reads, and a JSON summary a scheduler reads.

`check` writes one source's page. `run` writes the index page, one page per source, and the JSON
summary of every source. The pages carry the findings with their messages. The JSON summary carries
no free text and no data values: each finding is its check, severity, column, count, and first and
last date, so it can be posted to a chat channel or a ticket as it is.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from quant_toolbox.report import Column, Document, TableBlock, TextBlock, write_report

from .pipeline import RunResult, SourceCheck, SourceRun

INDEX = "index.html"
SUMMARY = "summary.json"


def check_document(found: SourceCheck, title: str) -> Document:
    """The report document for one source's check."""
    counts = found.counts()
    summary = [
        f"{found.rows} rows and {found.columns} columns, from delivery {found.delivery}, "
        f"version {found.version}.",
    ]
    if found.shape == "long":
        summary.append("Converted from long: one row per date and id, pivoted to dates by ids.")
    summary += [
        f"Rules: {found.rules}.",
        f"Findings: {counts['error']} error, {counts['warning']} warning, {counts['info']} info.",
    ]
    blocks: list[Any] = [TextBlock("Summary", summary)]
    findings = found.findings()
    if findings:
        rows: list[list[str | int | float | None]] = [
            [
                str(item["check"]),
                str(item["severity"]),
                "" if item["column"] is None else str(item["column"]),
                str(item["count"]),
                str(item["message"]),
            ]
            for item in findings
        ]
        columns = [
            Column("Check"),
            Column("Severity"),
            Column("Column"),
            Column("Count"),
            Column("Message"),
        ]
        blocks.append(TableBlock("Findings", columns=columns, rows=rows))
    else:
        blocks.append(TextBlock("Findings", ["None: no check flagged anything."]))
    return Document(title=title, subtitle=f"Source {found.source}", blocks=blocks)


def summary_findings(found: SourceCheck) -> list[dict[str, Any]]:
    """Each finding for a JSON summary: no message, and the first and last date only."""
    listed: list[dict[str, Any]] = []
    for item in found.findings():
        raw = item["dates"]
        days = [str(day) for day in raw] if isinstance(raw, list | tuple) else []
        listed.append(
            {
                "check": str(item["check"]),
                "severity": str(item["severity"]),
                "column": str(item["column"] or ""),
                "count": int(item["count"]),
                "first_date": days[0] if days else None,
                "last_date": days[-1] if days else None,
            }
        )
    return listed


def write_check_report(
    found: SourceCheck, *, html: Path | None, json_path: Path | None
) -> list[Path]:
    """Write the HTML page and/or the JSON summary; return the paths written."""
    written: list[Path] = []
    if html is not None:
        document = check_document(found, f"Data check: {found.source}")
        written.append(write_report(document, html))
    if json_path is not None:
        json_path.parent.mkdir(parents=True, exist_ok=True)
        summary = {
            "source": found.source,
            "delivery": found.delivery,
            "version": found.version,
            "rows": found.rows,
            "columns": found.columns,
            "shape": found.shape,
            "rules": found.rules,
            "counts": found.counts(),
            "findings": summary_findings(found),
        }
        json_path.write_text(json.dumps(summary, indent=2, default=str) + "\n", "utf-8")
        written.append(json_path)
    return written


def _worst(found: SourceCheck) -> str:
    """The first finding, worst first, as the index shows it; "none" when nothing was flagged."""
    findings = found.findings()
    if not findings:
        return "none"
    item = findings[0]
    return f"{item['check']} ({item['severity']}, {item['column'] or 'all columns'})"


def _run_table(result: RunResult) -> TableBlock:
    rows: list[list[str | int | float | None]] = []
    for item in result.sources:
        if item.check is None:
            rows.append([item.source, "refused", "", "", "", "", "", ""])
            continue
        counts = item.check.counts()
        rows.append(
            [
                item.source,
                item.status,
                f"{item.check.delivery} v{item.check.version}"
                + (" (promoted by run)" if item.promoted else ""),
                str(counts["error"]),
                str(counts["warning"]),
                str(counts["info"]),
                _worst(item.check),
                f"{item.source}.html",
            ]
        )
    columns = [
        Column("Source"),
        Column("Status"),
        Column("Checked version"),
        Column("Error"),
        Column("Warning"),
        Column("Info"),
        Column("Worst finding"),
        Column("Page"),
    ]
    return TableBlock("Checked sources", columns=columns, rows=rows)


def index_document(result: RunResult, generated: str) -> Document:
    """The index page: one row per source, its status and counts, and the page for each."""
    lines = [
        f"Run at {generated}. Exit code {result.exit_code}: 0 clean, 1 a finding at error "
        "severity, 2 a source refused.",
    ]
    blocks: list[Any] = [TextBlock("Summary", lines), _run_table(result)]
    refused = [item for item in result.sources if item.check is None]
    if refused:
        blocks.append(
            TextBlock(
                "Refused",
                [f"{item.source}: {item.refused}" for item in refused],
            )
        )
    return Document(title="Data checks", subtitle=f"Sources: {len(result.sources)}", blocks=blocks)


def _summary_source(item: SourceRun) -> dict[str, Any]:
    if item.check is None:
        return {"source": item.source, "status": "refused", "reason": item.refused}
    found = item.check
    return {
        "source": item.source,
        "status": item.status,
        "delivery": found.delivery,
        "version": found.version,
        "promoted": item.promoted,
        "note": item.note,
        "rows": found.rows,
        "columns": found.columns,
        "shape": found.shape,
        "rules": found.rules,
        "counts": found.counts(),
        "findings": summary_findings(found),
        "page": f"{item.source}.html",
    }


def summary_document(result: RunResult, generated: str) -> dict[str, Any]:
    """The JSON summary of a run: the exit code, and each source's status, counts, and findings."""
    return {
        "generated_at": generated,
        "exit_code": result.exit_code,
        "sources": [_summary_source(item) for item in result.sources],
    }


def write_run_reports(
    result: RunResult, folder: Path, *, now: dt.datetime | None = None
) -> list[Path]:
    """Write the index page, a page per checked source, and the JSON summary into ``folder``."""
    stamp = (now or dt.datetime.now(dt.UTC)).isoformat(timespec="seconds")
    folder.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for item in result.sources:
        if item.check is not None:
            document = check_document(item.check, f"Data check: {item.source}")
            written.append(write_report(document, folder / f"{item.source}.html"))
    written.append(write_report(index_document(result, stamp), folder / INDEX))
    summary = folder / SUMMARY
    summary.write_text(
        json.dumps(summary_document(result, stamp), indent=2, default=str) + "\n", "utf-8"
    )
    written.append(summary)
    return written
