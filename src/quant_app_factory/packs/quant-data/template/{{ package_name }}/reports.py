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

from .pipeline import PairRun, RunResult, SourceCheck, SourceRun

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


def pair_document(item: PairRun, title: str) -> Document:
    """The comparison page of one pair: the structure, the causes, the columns, and the breaks."""
    counts = item.counts()
    if item.comparison is None:
        return Document(
            title=title,
            subtitle=f"Pair {item.name}",
            blocks=[TextBlock("Refused", [str(item.refused)])],
        )
    comparison = item.comparison
    summary = [
        comparison.headline() + ".",
        f"Normalized: {'yes' if item.normalize else 'no'}. Status: {item.status}.",
    ]
    blocks: list[Any] = [TextBlock("Summary", summary + comparison.structure.lines())]
    causes = comparison.cause_lines()
    blocks.append(TextBlock("Causes", causes if causes else ["None named."]))
    column_rows: list[list[str | int | float | None]] = [
        [
            str(name),
            str(row["overlap"]),
            str(row["differ"]),
            str(row["missing_left"]),
            str(row["missing_right"]),
        ]
        for name, row in comparison.columns.iterrows()
    ]
    blocks.append(
        TableBlock(
            "Columns, worst first",
            columns=[
                Column("Column"),
                Column("Overlap"),
                Column("Differ"),
                Column("Missing left"),
                Column("Missing right"),
            ],
            rows=column_rows,
        )
    )
    if counts["breaks"]:
        break_rows: list[list[str | int | float | None]] = [
            [
                str(row["date"]),
                str(row["column"]),
                str(row["left"]),
                str(row["right"]),
                str(row["kind"]),
            ]
            for _, row in comparison.breaks.head(PREVIEW).iterrows()
        ]
        blocks.append(
            TableBlock(
                f"First {min(PREVIEW, counts['breaks'])} of {counts['breaks']} breaks",
                columns=[
                    Column("Date"),
                    Column("Column"),
                    Column("Left"),
                    Column("Right"),
                    Column("Kind"),
                ],
                rows=break_rows,
            )
        )
    else:
        blocks.append(TextBlock("Breaks", ["None: every compared cell agrees."]))
    return Document(title=title, subtitle=f"Pair {item.name}", blocks=blocks)


PREVIEW = 20  # the breaks a comparison page lists first


def _pairs_table(pairs: tuple[PairRun, ...]) -> TableBlock:
    rows: list[list[str | int | float | None]] = []
    for item in pairs:
        counts = item.counts()
        rows.append(
            [
                item.name,
                item.status,
                str(len(item.comparison.causes)) if item.comparison is not None else "",
                str(counts["breaks"]),
                str(counts["columns_with_breaks"]),
                f"{item.name}.html",
            ]
        )
    columns = [
        Column("Pair"),
        Column("Status"),
        Column("Causes"),
        Column("Breaks"),
        Column("Columns with breaks"),
        Column("Page"),
    ]
    return TableBlock("Compared pairs", columns=columns, rows=rows)


def index_document(result: RunResult, generated: str) -> Document:
    """The index page: one row per source, its status and counts, and the page for each."""
    lines = [
        f"Run at {generated}. Exit code {result.exit_code}: 0 clean, 1 a finding at error "
        "severity, 2 a source refused.",
    ]
    blocks: list[Any] = [TextBlock("Summary", lines), _run_table(result)]
    if result.pairs:
        blocks.append(_pairs_table(result.pairs))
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


def pair_summary(item: PairRun) -> dict[str, Any]:
    """A pair's summary: counts, status, the dates setting, and each named cause's kind, column,
    and share. ``normalize`` is True when the causes were applied to the counts.

    No message and no value: a cause's text and the cells' values stay in the page.
    """
    if item.comparison is None:
        return {
            "pair": item.name,
            "status": "refused",
            "normalize": item.normalize,
            "dates": item.dates,
        }
    structure = item.comparison.structure
    return {
        "pair": item.name,
        "left": item.left,
        "right": item.right,
        "status": item.status,
        "normalize": item.normalize,  # True when normalize applied: the flag, or the pair's setting
        "dates": item.dates,
        "period_hint": item.period_hint(),  # dates = "period" would compare the cells exact misses
        "counts": item.counts(),
        "structure": {
            "columns_left_only": len(structure.columns_left_only),
            "columns_right_only": len(structure.columns_right_only),
            "dates_left_only": structure.dates_left_only,
            "dates_right_only": structure.dates_right_only,
        },
        "causes": [
            {
                "kind": cause.kind,
                "column": "" if cause.column is None else str(cause.column),
                "share": round(cause.share, 4),
                "applied": cause.applied,
            }
            for cause in item.comparison.causes
        ],
        "page": f"{item.name}.html",
    }


def summary_document(result: RunResult, generated: str) -> dict[str, Any]:
    """The JSON summary of a run: the exit code, and each source's and pair's status and counts."""
    return {
        "generated_at": generated,
        "exit_code": result.exit_code,
        "sources": [_summary_source(item) for item in result.sources],
        "pairs": [pair_summary(item) for item in result.pairs],
    }


def write_pair_page(item: PairRun, html: Path) -> Path:
    """Write one comparison's page to ``html``; return the path written."""
    return write_report(pair_document(item, f"Comparison: {item.name}"), html)


def write_pair_summary(item: PairRun, json_path: Path) -> Path:
    """Write one comparison's JSON summary (no data values) to ``json_path``."""
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(pair_summary(item), indent=2, default=str) + "\n", "utf-8")
    return json_path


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
    for pair in result.pairs:
        document = pair_document(pair, f"Comparison: {pair.name}")
        written.append(write_report(document, folder / f"{pair.name}.html"))
    written.append(write_report(index_document(result, stamp), folder / INDEX))
    summary = folder / SUMMARY
    summary.write_text(
        json.dumps(summary_document(result, stamp), indent=2, default=str) + "\n", "utf-8"
    )
    written.append(summary)
    return written
