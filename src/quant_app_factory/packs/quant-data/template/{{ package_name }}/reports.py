"""The check report: a page a person reads, and a JSON summary a scheduler reads.

The page and the summary carry the findings and the counts. The summary holds no table of values.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from quant_toolbox.report import Column, Document, TableBlock, TextBlock, write_report

from .pipeline import SourceCheck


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
            "findings": found.findings(),
        }
        json_path.write_text(json.dumps(summary, indent=2, default=str) + "\n", "utf-8")
        written.append(json_path)
    return written
