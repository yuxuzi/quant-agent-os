"""A report as data: titled tables, charts, and text, rendered to Markdown, HTML, or JSON.

Sections return blocks and know nothing about formats, so a firm's own section appears in every
format without extra work. Every value comes from a section's calculation; nothing here computes.
A chart is data until it is written: `render_html` draws it as static SVG (pygal) by default, or
as an interactive plotly chart with ``charts="interactive"``.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field
from html import escape
from typing import Any

Cell = float | int | str | None
COLOURS = ("#2563eb", "#dc2626", "#16a34a", "#9333ea", "#ea580c", "#0891b2")
CHART_MODES = ("static", "interactive", "interactive-cdn")
CALLOUT_LEVELS = ("info", "warning", "error")


@dataclass(frozen=True)
class Column:
    """A table column; ``kind`` is percent, ratio, number, or text."""

    name: str
    kind: str = "percent"


@dataclass(frozen=True)
class TableBlock:
    """A table of cells, with None shown as n/a."""

    title: str
    columns: list[Column]
    rows: list[list[Cell]]
    note: str = ""
    shade: bool = False  # colour numbers by sign in HTML and PDF: gains green, losses red


@dataclass(frozen=True)
class ChartBlock:
    """Series to draw: lines over ``dates`` (NaN leaves a gap), or bars over ``labels``.

    ``kind`` is ``line`` (the default) or ``bar``. A bar chart names its categories in
    ``labels``, one value per label in each series, and leaves ``dates`` empty.
    """

    title: str
    dates: list[dt.date]
    series: dict[str, list[float]]
    note: str = ""
    kind: str = "line"
    labels: list[str] = field(default_factory=list)
    percent: bool = False  # format the values as percentages

    def __post_init__(self) -> None:
        if self.kind not in {"line", "bar"}:
            raise ValueError(f"A chart is a line or a bar chart, not {self.kind!r}.")
        width = len(self.labels) if self.kind == "bar" else len(self.dates)
        for name, values in self.series.items():
            if len(values) != width:
                raise ValueError(f"Series {name!r} has {len(values)} values for {width} points.")


@dataclass(frozen=True)
class TextBlock:
    """A short titled list of statements."""

    title: str
    lines: list[str]


@dataclass(frozen=True)
class CalloutBlock:
    """Statements a reader must see before the numbers: a data warning, say. ``level`` is info,
    warning, or error."""

    title: str
    lines: list[str]
    level: str = "warning"

    def __post_init__(self) -> None:
        if self.level not in CALLOUT_LEVELS:
            raise ValueError(
                f"A callout's level is one of {', '.join(CALLOUT_LEVELS)}, not {self.level!r}."
            )


Block = TableBlock | ChartBlock | TextBlock | CalloutBlock


@dataclass(frozen=True)
class Document:
    """A rendered report's content; ``footer`` (a disclaimer, say) is shown after every block.

    ``as_of`` (the date the figures stand for) and ``sources`` (where they came from) are shown
    under the title in every format, so a reader knows what the numbers are before reading them.
    """

    title: str
    subtitle: str = ""
    blocks: list[Block] = field(default_factory=list)
    footer: str = ""
    as_of: dt.date | None = None
    sources: tuple[str, ...] = ()


def provenance(document: Document) -> str:
    """The as-of date and sources as one line, or empty text when the document has neither."""
    parts = []
    if document.as_of is not None:
        parts.append(f"As of {document.as_of.isoformat()}")
    if document.sources:
        parts.append(f"Sources: {', '.join(document.sources)}")
    return ". ".join(parts) + ("." if parts else "")


def format_cell(value: Cell, kind: str) -> str:
    """Return a cell as text: None and NaN are n/a, and text columns are left as they are."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    if isinstance(value, str) or kind == "text":
        return str(value)
    if kind == "percent":
        return f"{value:.2%}"
    if kind == "number":
        return f"{value:,.0f}"
    return f"{value:.2f}"


def render_markdown(document: Document) -> str:
    """Return ``document`` as Markdown. Charts are not drawn here; the HTML report has them."""
    lines = [f"# {document.title}", ""]
    if document.subtitle:
        lines += [document.subtitle, ""]
    if provenance(document):
        lines += [f"_{_md(provenance(document))}_", ""]
    for block in document.blocks:
        lines += [f"## {block.title}", ""]
        if isinstance(block, CalloutBlock):
            lines += [f"> **{block.level.title()}:** {_md(line)}" for line in block.lines] + [""]
            continue
        if isinstance(block, TableBlock):
            lines.append("| " + " | ".join(_md(c.name) for c in block.columns) + " |")
            lines.append("|" + " --- |" * len(block.columns))
            for row in block.rows:
                cells = [
                    _md(format_cell(value, column.kind))
                    for value, column in zip(row, block.columns, strict=True)
                ]
                lines.append("| " + " | ".join(cells) + " |")
            lines.append("")
            if block.note:
                lines += [f"_{_md(block.note)}_", ""]
        elif isinstance(block, ChartBlock):
            lines += ["_A chart: see the HTML report._", ""]
        else:
            lines += [f"- {_md(line)}" for line in block.lines] + [""]
    if document.footer:
        lines += ["---", "", _md(document.footer), ""]
    return "\n".join(lines).rstrip() + "\n"


def render_html(document: Document, *, charts: str = "static") -> str:
    """Return ``document`` as one HTML page; every value is escaped.

    ``charts`` is ``static`` (SVG drawn by pygal: the page is self-contained and runs no
    script), ``interactive`` (plotly, with plotly.js inline once, so the page works offline), or
    ``interactive-cdn`` (plotly.js from its CDN: a small file that needs the viewer online).
    """
    if charts not in CHART_MODES:
        raise ValueError(f"charts must be one of {', '.join(CHART_MODES)}, not {charts!r}.")
    drawn = 0
    parts = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{escape(document.title)}</title>",
        f"<style>{_STYLE}</style></head><body>",
        f"<h1>{escape(document.title)}</h1>",
    ]
    if document.subtitle:
        parts.append(f'<p class="subtitle">{escape(document.subtitle)}</p>')
    if provenance(document):
        parts.append(f'<p class="provenance">{escape(provenance(document))}</p>')
    for block in document.blocks:
        parts.append(f"<section><h2>{escape(block.title)}</h2>")
        if isinstance(block, CalloutBlock):
            items = "".join(f"<li>{escape(line)}</li>" for line in block.lines)
            parts.append(f'<div class="callout {block.level}" role="note"><ul>{items}</ul></div>')
        elif isinstance(block, TableBlock):
            parts.append(_html_table(block))
            if block.note:
                parts.append(f'<p class="note">{escape(block.note)}</p>')
        elif isinstance(block, ChartBlock):
            parts.append(_draw(block, charts, first=drawn == 0))
            drawn += 1
            if block.note:
                parts.append(f'<p class="note">{escape(block.note)}</p>')
        else:
            items = "".join(f"<li>{escape(line)}</li>" for line in block.lines)
            parts.append(f"<ul>{items}</ul>")
        parts.append("</section>")
    if document.footer:
        parts.append(f"<footer>{escape(document.footer)}</footer>")
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


def to_dict(document: Document) -> dict[str, Any]:
    """Return ``document`` as plain data for JSON, with NaN as None."""
    blocks: list[dict[str, Any]] = []
    for block in document.blocks:
        if isinstance(block, TableBlock):
            blocks.append(
                {
                    "type": "table",
                    "title": block.title,
                    "columns": [column.name for column in block.columns],
                    "rows": [[_plain(value) for value in row] for row in block.rows],
                    "note": block.note,
                    **({"shade": True} if block.shade else {}),
                }
            )
        elif isinstance(block, ChartBlock):
            chart: dict[str, Any] = {
                "type": "chart",
                "title": block.title,
                "dates": [day.isoformat() for day in block.dates],
                "series": {
                    name: [_plain(value) for value in values]
                    for name, values in block.series.items()
                },
            }
            if block.kind == "bar":
                chart |= {"kind": "bar", "labels": block.labels}
            blocks.append(chart)
        elif isinstance(block, CalloutBlock):
            blocks.append(
                {
                    "type": "callout",
                    "title": block.title,
                    "level": block.level,
                    "lines": block.lines,
                }
            )
        else:
            blocks.append({"type": "text", "title": block.title, "lines": block.lines})
    plain: dict[str, Any] = {"title": document.title, "subtitle": document.subtitle}
    if document.as_of is not None:
        plain["as_of"] = document.as_of.isoformat()
    if document.sources:
        plain["sources"] = list(document.sources)
    plain["blocks"] = blocks
    return plain | ({"footer": document.footer} if document.footer else {})


def _html_table(block: TableBlock) -> str:
    head = "".join(f"<th>{escape(column.name)}</th>" for column in block.columns)
    rows = []
    for row in block.rows:
        cells = []
        for value, column in zip(row, block.columns, strict=True):
            kind = "text" if column.kind == "text" else "num" + _sign(value, block.shade)
            cells.append(f'<td class="{kind}">{escape(format_cell(value, column.kind))}</td>')
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return (
        '<div class="scroll"><table><thead><tr>'
        + head
        + "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div>"
    )


def _sign(value: Cell, shade: bool) -> str:
    """The class that colours a shaded table's number by its sign, or nothing."""
    if not shade or isinstance(value, str) or value is None or not math.isfinite(value):
        return ""
    return " gain" if value > 0 else " loss" if value < 0 else ""


def _draw(block: ChartBlock, charts: str, *, first: bool) -> str:
    if charts == "static":
        from quant_toolbox.report.svg import chart_svg

        return chart_svg(block)
    from quant_toolbox.report.interactive import chart_html

    return chart_html(
        block, include_plotlyjs=("cdn" if charts.endswith("cdn") else True) if first else False
    )


def _md(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _plain(value: Cell) -> Cell:
    return None if isinstance(value, float) and not math.isfinite(value) else value


_STYLE = """
body { font: 14px/1.5 system-ui, sans-serif; color: #1f2937; background: #fff;
  max-width: 960px; margin: 0 auto; padding: 24px 16px; }
h1 { font-size: 24px; margin: 0 0 4px; } h2 { font-size: 16px; margin: 28px 0 8px; }
.subtitle, .note, .provenance { color: #4b5563; } .provenance { font-size: 12px; }
.callout { border-left: 4px solid #2563eb; background: #eff6ff; padding: 4px 12px; }
.callout.warning { border-color: #d97706; background: #fffbeb; }
.callout.error { border-color: #b91c1c; background: #fef2f2; } .note { font-size: 12px; }
.scroll { overflow-x: auto; } table { border-collapse: collapse; width: 100%; }
th, td { padding: 4px 8px; border-bottom: 1px solid #e5e7eb; text-align: right;
  white-space: nowrap; }
th:first-child, td.text { text-align: left; } td.num { font-variant-numeric: tabular-nums; }
td.gain { color: #15803d; } td.loss { color: #b91c1c; }
footer { margin-top: 32px; padding-top: 8px; border-top: 1px solid #e5e7eb; color: #4b5563;
  font-size: 11px; }
svg { width: 100%; height: auto; }
@media print { body { max-width: none; } section { break-inside: avoid; } }
"""
