"""A report as data: titled tables, charts, and text, rendered to Markdown, HTML, or JSON.

Sections return blocks and know nothing about formats, so a firm's own section appears in every
format without extra work. Every value comes from a section's calculation; nothing here computes.
A chart is data until it is written: `render_html` draws it as static SVG (pygal) by default, or
as an interactive plotly chart with ``charts="interactive"``.
"""

from __future__ import annotations

import datetime as dt
import math
import re
from dataclasses import dataclass, field
from html import escape
from typing import Any

from quant_toolbox.report._options import (
    COLOURS,  # noqa: F401  # kept importable from here: the tests and chart code read it
    DEFAULT_ACCENT,
    DEFAULT_FONT,
    ReportOptions,
    logo_data_uri,
)

Cell = float | int | str | None
CHART_MODES = ("static", "interactive", "interactive-cdn")
CALLOUT_LEVELS = ("info", "warning", "error")


@dataclass(frozen=True)
class Column:
    """A table column; ``kind`` is percent, ratio, number, or text."""

    name: str
    kind: str = "percent"


ROW_KINDS = ("percent", "ratio", "number", "text")
TABLE_DISPLAYS = ("table", "tiles")


@dataclass(frozen=True)
class TableBlock:
    """A table of cells, with None shown as n/a.

    ``display="tiles"`` shows the table as headline number tiles in HTML: each column is one tile,
    its name the label, and the first row its value. An optional second row gives a comparison
    (a change, say), coloured by its sign. Any other shape is refused. PDF, Markdown, Excel, and
    JSON show the table itself, so the tiles lose nothing.
    """

    title: str
    columns: list[Column]
    rows: list[list[Cell]]
    note: str = ""
    shade: bool = False  # colour numbers by sign in HTML and PDF: gains green, losses red
    # One kind per row (percent, ratio, number, or text) for the non-text columns, so a row of
    # metrics can show each metric in its own kind. None: every cell takes its column's kind.
    row_kinds: list[str] | None = None
    display: str = "table"  # "table", or "tiles" (headline numbers; see above)

    def __post_init__(self) -> None:
        if self.display not in TABLE_DISPLAYS:
            raise ValueError(
                f"A table's display is one of {', '.join(TABLE_DISPLAYS)}, not {self.display!r}."
            )
        if self.display == "tiles":
            if not self.columns or len(self.rows) not in (1, 2):
                raise ValueError(
                    f"A tile table has one row of values and an optional second row of "
                    f"comparisons, not {len(self.rows)} rows of {len(self.columns)} columns."
                )
            if any(len(row) != len(self.columns) for row in self.rows):
                raise ValueError("Every row of a tile table has one value per tile (column).")
        if self.row_kinds is not None and len(self.row_kinds) != len(self.rows):
            raise ValueError(
                f"row_kinds has {len(self.row_kinds)} kinds for {len(self.rows)} rows; "
                "give one kind per row."
            )
        unknown = sorted({kind for kind in self.row_kinds or () if kind not in ROW_KINDS})
        if unknown:
            raise ValueError(
                f"Unknown row kind(s) {', '.join(map(repr, unknown))}; "
                f"use one of {', '.join(ROW_KINDS)}."
            )


def _cell_kind(block: TableBlock, row_index: int, column: int) -> str:
    """The kind a cell is formatted as: its column's kind, or the row's kind when the table has
    ``row_kinds``. Text columns and the first column (the row labels) keep their column's kind."""
    kind = block.columns[column].kind
    if block.row_kinds is None or column == 0 or kind == "text":
        return kind
    return block.row_kinds[row_index]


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
        return _number(value)
    return f"{value:.2f}"


def _number(value: float) -> str:
    """A count or amount: whole, or 100 and above, shows no decimals; smaller ones show two."""
    if math.isfinite(value) and not (float(value).is_integer() or abs(value) >= 100):
        return f"{value:.2f}"
    return f"{value:,.0f}"


def render_markdown(document: Document, *, options: ReportOptions | None = None) -> str:
    """Return ``document`` as Markdown. Charts are not drawn here; the HTML report has them.

    ``options`` adds a contents list (``toc``) and numbered titles (``numbered``); see
    `ReportOptions`. Without options the text is as it always was.
    """
    titles = _titles(document, bool(options and options.numbered))
    lines = [f"# {document.title}", ""]
    if document.subtitle:
        lines += [document.subtitle, ""]
    if provenance(document):
        lines += [f"_{_md(provenance(document))}_", ""]
    if options is not None and options.toc and document.blocks:
        lines += ["## Contents", ""]
        lines += [f"- [{_md(title)}](#{_anchor(title)})" for title in titles]
        lines += [""]
    for block, title in zip(document.blocks, titles, strict=True):
        lines += [f"## {title}", ""]
        if isinstance(block, CalloutBlock):
            lines += [f"> **{block.level.title()}:** {_md(line)}" for line in block.lines] + [""]
            continue
        if isinstance(block, TableBlock):
            lines.append(_md_header(block.columns))
            lines.append("|" + " --- |" * len(block.columns))
            for row_index, row in enumerate(block.rows):
                cells = [
                    _md(format_cell(value, _cell_kind(block, row_index, number)))
                    for number, value in zip(range(len(block.columns)), row, strict=True)
                ]
                lines.append("| " + " | ".join(cells) + " |")
            lines.append("")
            if block.note:
                lines += [f"_{_md(block.note)}_", ""]
        elif isinstance(block, ChartBlock):
            lines += _markdown_chart(block)
        else:
            lines += [f"- {_md(line)}" for line in block.lines] + [""]
    if document.footer:
        lines += ["---", "", _md(document.footer), ""]
    return "\n".join(lines).rstrip() + "\n"


def _markdown_chart(block: ChartBlock) -> list[str]:
    """A chart as a compact table of its values, with its date range and a pointer to the HTML."""
    if block.kind == "bar":
        columns = [Column("Label", "text")] + [
            Column(name, "percent" if block.percent else "number") for name in block.series
        ]
        rows: list[list[Cell]] = [
            [label, *(values[position] for values in block.series.values())]
            for position, label in enumerate(block.labels)
        ]
        note = ""
    else:
        ends = [block.dates[0], block.dates[-1]] if block.dates else []
        if block.percent:
            columns = [
                Column("Series", "text"),
                Column("Start", "percent"),
                Column("End", "percent"),
                Column("Change", "percent"),
            ]
        else:
            columns = [
                Column("Series", "text"),
                Column("Start", "number"),
                Column("End", "number"),
                Column("Low", "number"),
                Column("High", "number"),
            ]
        rows = []
        for name, values in block.series.items():
            finite = [value for value in values if math.isfinite(value)]
            start = values[0] if values else None
            end = values[-1] if values else None
            if block.percent:
                change = (
                    end - start
                    if start is not None
                    and end is not None
                    and math.isfinite(start)
                    and math.isfinite(end)
                    else None
                )
                rows.append([name, start, end, change])
            else:
                low = min(finite) if finite else None
                high = max(finite) if finite else None
                rows.append([name, start, end, low, high])
        span = f"Dates {ends[0].isoformat()} to {ends[-1].isoformat()}. " if ends else ""
        note = span + ("Change is the end less the start. " if block.percent else "")
    table = TableBlock(block.title, columns, rows, note=note.strip())
    lines = [
        _md_header(table.columns),
        "|" + " --- |" * len(table.columns),
    ]
    for row in table.rows:
        cells = [_md(format_cell(v, c.kind)) for v, c in zip(row, table.columns, strict=True)]
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    if table.note:
        lines += [f"_{_md(table.note)}_", ""]
    lines += ["_The HTML report draws this chart._", ""]
    if block.note:
        lines += [f"_{_md(block.note)}_", ""]
    return lines


def render_html(
    document: Document, *, charts: str = "static", options: ReportOptions | None = None
) -> str:
    """Return ``document`` as one HTML page; every value is escaped.

    ``charts`` is ``static`` (SVG drawn by pygal: the page is self-contained and runs no
    script), ``interactive`` (plotly, with plotly.js inline once, so the page works offline), or
    ``interactive-cdn`` (plotly.js from its CDN: a small file that needs the viewer online).
    A document of more than six blocks opens with a table of contents, and ``options`` (a
    `ReportOptions`) sets the theme, a contents list, and numbered titles.
    """
    if charts not in CHART_MODES:
        raise ValueError(f"charts must be one of {', '.join(CHART_MODES)}, not {charts!r}.")
    drawn = 0
    titles = _titles(document, bool(options and options.numbered))
    parts = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{escape(document.title)}</title>",
        f"<style>{_style(options, _extra_styles(document))}</style></head><body>",
    ]
    if options is not None and options.logo:
        parts.append(f'<img class="logo" alt="" src="{logo_data_uri(options.logo)}">')
    parts.append(f"<h1>{escape(document.title)}</h1>")
    if document.subtitle:
        parts.append(f'<p class="subtitle">{escape(document.subtitle)}</p>')
    if provenance(document):
        parts.append(f'<p class="provenance">{escape(provenance(document))}</p>')
    contents = len(document.blocks) > TOC_THRESHOLD or bool(options and options.toc)
    if contents and document.blocks:
        items = "".join(
            f'<li><a href="#{_section_id(number)}">{escape(title)}</a></li>'
            for number, title in enumerate(titles, 1)
        )
        parts.append(f'<nav class="toc" aria-label="Contents"><ol>{items}</ol></nav>')
    for number, (block, title) in enumerate(zip(document.blocks, titles, strict=True), 1):
        parts.append(f'<section id="{_section_id(number)}"><h2>{escape(title)}</h2>')
        if isinstance(block, CalloutBlock):
            items = "".join(f"<li>{escape(line)}</li>" for line in block.lines)
            parts.append(f'<div class="callout {block.level}" role="note"><ul>{items}</ul></div>')
        elif isinstance(block, TableBlock):
            parts.append(_html_tiles(block) if block.display == "tiles" else _html_table(block))
            if block.note:
                parts.append(f'<p class="note">{escape(block.note)}</p>')
        elif isinstance(block, ChartBlock):
            parts.append(_figure(block, _draw(block, charts, first=drawn == 0, theme=options)))
            drawn += 1
        else:
            items = "".join(f"<li>{escape(line)}</li>" for line in block.lines)
            parts.append(f"<ul>{items}</ul>")
        parts.append("</section>")
    if document.footer:
        parts.append(f"<footer>{escape(document.footer)}</footer>")
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


TOC_THRESHOLD = 6


def _section_id(number: int) -> str:
    return f"s{number}"


def _figure(block: ChartBlock, markup: str) -> str:
    """A chart as a labelled image: its title and series name it, and its note is the caption."""
    names = ", ".join(block.series)
    label = f"{block.title}: {names}" if names else block.title
    caption = f"<figcaption>{escape(block.note)}</figcaption>" if block.note else ""
    return f'<figure role="img" aria-label="{escape(label, quote=True)}">{markup}{caption}</figure>'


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
                    **({"row_kinds": list(block.row_kinds)} if block.row_kinds is not None else {}),
                    **({"display": block.display} if block.display != "table" else {}),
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
    head = "".join(f'<th scope="col">{escape(column.name)}</th>' for column in block.columns)
    rows = []
    for row_index, row in enumerate(block.rows):
        cells = []
        for position, value in zip(range(len(block.columns)), row, strict=True):
            cell = _cell_kind(block, row_index, position)
            kind = "text" if cell == "text" else "num" + _sign(value, block.shade)
            text = escape(format_cell(value, cell))
            if position == 0:
                cells.append(f'<th scope="row" class="{kind}">{text}</th>')
            else:
                cells.append(f'<td class="{kind}">{text}</td>')
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return (
        '<div class="scroll"><table>'
        + f'<caption class="sr-only">{escape(block.title)}</caption>'
        + "<thead><tr>"
        + head
        + "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div>"
    )


def _html_tiles(block: TableBlock) -> str:
    """A tile table: one tile per column, its value large, and its comparison (if any) below,
    coloured by sign."""
    tiles = []
    for position, column in enumerate(block.columns):
        value = _tile_text(block, 0, position)
        compare = ""
        if len(block.rows) == 2:
            shown = block.rows[1][position]
            text = escape(format_cell(shown, _tile_kind(block, 1, position)))
            compare = f'<div class="tile-compare{_sign(shown, True)}">{text}</div>'
        tiles.append(
            f'<div class="tile"><div class="tile-label">{escape(column.name)}</div>'
            f'<div class="tile-value">{value}</div>{compare}</div>'
        )
    return '<div class="tiles">' + "".join(tiles) + "</div>"


def _tile_kind(block: TableBlock, row: int, position: int) -> str:
    """The kind a tile's row is shown as: the row's kind, unless the column is text."""
    kind = block.columns[position].kind
    if block.row_kinds is None or kind == "text":
        return kind
    return block.row_kinds[row]


def _tile_text(block: TableBlock, row: int, position: int) -> str:
    return escape(format_cell(block.rows[row][position], _tile_kind(block, row, position)))


def _sign(value: Cell, shade: bool) -> str:
    """The class that colours a shaded table's number by its sign, or nothing."""
    if not shade or isinstance(value, str) or value is None or not math.isfinite(value):
        return ""
    return " gain" if value > 0 else " loss" if value < 0 else ""


def _draw(block: ChartBlock, charts: str, *, first: bool, theme: ReportOptions | None) -> str:
    if charts == "static":
        from quant_toolbox.report.svg import chart_svg

        return chart_svg(block, theme=theme)
    from quant_toolbox.report.interactive import chart_html

    return chart_html(
        block,
        include_plotlyjs=("cdn" if charts.endswith("cdn") else True) if first else False,
        theme=theme,
    )


def _titles(document: Document, numbered: bool) -> list[str]:
    """Each block's heading: its title, or with ``numbered``, "Table 1." or "Figure 1." before
    it. Only tables and charts are numbered; callouts and text are not."""
    if not numbered:
        return [block.title for block in document.blocks]
    titles: list[str] = []
    tables = figures = 0
    for block in document.blocks:
        if isinstance(block, TableBlock):
            tables += 1
            titles.append(f"Table {tables}. {block.title}")
        elif isinstance(block, ChartBlock):
            figures += 1
            titles.append(f"Figure {figures}. {block.title}")
        else:
            titles.append(block.title)
    return titles


def _anchor(title: str) -> str:
    """The anchor a Markdown renderer gives a heading, as GitHub does it."""
    return re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")


def _extra_styles(document: Document) -> str:
    """The stylesheet a document's own blocks need, added after the default: none for a document
    of plain tables, charts, and text, so its page is the default page."""
    if any(isinstance(block, TableBlock) and block.display == "tiles" for block in document.blocks):
        return _TILE_STYLE
    return ""


def _style(theme: ReportOptions | None, extra: str = "") -> str:
    """The page's stylesheet: the default, then ``extra`` (what the document's blocks need), then
    the logo's rule and the firm's CSS last. With no theme, or the default one, and no ``extra``,
    it is the default, byte for byte."""
    style = _STYLE + extra
    if theme is None:
        return style
    style = style.replace(DEFAULT_ACCENT, theme.accent).replace(DEFAULT_FONT, theme.font)
    if theme.logo:
        style += ".logo { display: block; max-height: 48px; width: auto; margin: 0 0 12px; }\n"
    if theme.css:
        style += theme.css + "\n"
    return style


def _md(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _md_header(columns: list[Column]) -> str:
    """A table's header row; an unnamed column (a blank corner) is ``| |``, as in 1.0.1."""
    return "|" + "|".join(f" {_md(c.name)} " if c.name else " " for c in columns) + "|"


def _plain(value: Cell) -> Cell:
    return None if isinstance(value, float) and not math.isfinite(value) else value


# Added to the page only when a document has tile tables, so other pages stay byte for byte.
_TILE_STYLE = """.tiles { display: flex; flex-wrap: wrap; gap: 12px; margin: 4px 0; }
.tile { flex: 1 1 150px; border: 1px solid #e5e7eb; border-radius: 6px; padding: 10px 12px; }
.tile-label { color: #4b5563; font-size: 12px; } .tile-value { font-size: 22px;
  font-variant-numeric: tabular-nums; } .tile-compare { font-size: 12px; }
.tile-compare.gain { color: #15803d; } .tile-compare.loss { color: #b91c1c; }
@media (prefers-color-scheme: dark) {
  .tile { border-color: #374151; } .tile-label { color: #9ca3af; }
  .tile-compare.gain { color: #4ade80; } .tile-compare.loss { color: #f87171; }
}
"""

_STYLE = """
body { font: 14px/1.5 system-ui, sans-serif; color: #1f2937; background: #fff;
  max-width: 960px; margin: 0 auto; padding: 24px 16px; }
h1 { font-size: 24px; margin: 0 0 4px; } h2 { font-size: 16px; margin: 28px 0 8px; }
.subtitle, .note, .provenance { color: #4b5563; } .provenance { font-size: 12px; }
.callout { border-left: 4px solid #2563eb; background: #eff6ff; padding: 4px 12px; }
.callout.warning { border-color: #d97706; background: #fffbeb; }
.callout.error { border-color: #b91c1c; background: #fef2f2; } .note { font-size: 12px; }
.scroll { overflow-x: auto; } table { border-collapse: collapse; width: 100%; }
caption { caption-side: top; text-align: left; }
th, td { padding: 4px 8px; border-bottom: 1px solid #e5e7eb; text-align: right;
  white-space: nowrap; }
th[scope="row"], td.text { text-align: left; font-weight: normal; }
td.num { font-variant-numeric: tabular-nums; }
td.gain { color: #15803d; } td.loss { color: #b91c1c; }
figure { margin: 0; } figcaption { font-size: 12px; color: #4b5563; }
footer { margin-top: 32px; padding-top: 8px; border-top: 1px solid #e5e7eb; color: #4b5563;
  font-size: 11px; }
.toc { font-size: 13px; margin: 16px 0 0; } .toc ol { margin: 4px 0; padding-left: 20px; }
.toc a { color: #1d4ed8; }
.sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
  overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0; }
svg { width: 100%; height: auto; }
@media (prefers-color-scheme: dark) {
  body { color: #e5e7eb; background: #111827; }
  .subtitle, .note, .provenance, figcaption, footer { color: #9ca3af; }
  th, td, footer { border-color: #374151; } .toc a { color: #93c5fd; }
  .callout { border-color: #60a5fa; background: #172554; }
  .callout.warning { border-color: #fbbf24; background: #422006; }
  .callout.error { border-color: #f87171; background: #450a0a; }
  td.gain { color: #4ade80; } td.loss { color: #f87171; }
  figure text { fill: #e5e7eb !important; }
}
@media print {
  body { max-width: none; }
  section, table, figure, tr, .callout { break-inside: avoid; }
  .toc { break-inside: avoid; }
}
"""
