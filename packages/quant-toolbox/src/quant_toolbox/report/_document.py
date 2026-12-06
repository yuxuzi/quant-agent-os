"""A report as data: titled tables, charts, and text, rendered to Markdown, HTML, or JSON.

Sections return blocks and know nothing about formats, so a firm's own section appears in every
format without extra work. Every value comes from a section's calculation; nothing here computes.
A chart is data until it is written: `render_html` draws it as static SVG (pygal) by default, or
as an interactive plotly chart with ``charts="interactive"``.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import re
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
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


@dataclass(frozen=True)
class GroupBlock:
    """Blocks shown side by side (``arrange="columns"``, ``columns`` wide) or as tabs (one tab per
    block, labelled by its title). A group may sit in a group, once: a group inside a group cannot
    hold a group."""

    title: str
    blocks: list[Block]
    arrange: str = "columns"
    columns: int = 2

    def __post_init__(self) -> None:
        if self.arrange not in GROUP_ARRANGEMENTS:
            raise ValueError(
                f"A group is arranged as {' or '.join(GROUP_ARRANGEMENTS)}, not {self.arrange!r}."
            )
        if isinstance(self.columns, bool) or not isinstance(self.columns, int) or self.columns < 1:
            raise ValueError(
                f"A group's columns is a whole number of at least 1, not {self.columns!r}."
            )
        for child in self.blocks:
            if isinstance(child, GroupBlock) and any(
                isinstance(g, GroupBlock) for g in child.blocks
            ):
                raise ValueError(
                    f"Groups nest once: {child.title!r} sits in {self.title!r} and holds a group, "
                    "which is one level too deep."
                )


Block = TableBlock | ChartBlock | TextBlock | CalloutBlock | GroupBlock

GROUP_ARRANGEMENTS = ("columns", "tabs")


@dataclass(frozen=True)
class _Node:
    """A block at its place in a document: its path of indexes, and how it is drawn in context."""

    path: tuple[int, ...]
    block: Block
    in_group: bool  # inside any group: plotly fits its container
    narrow: bool  # inside a columns group: a chart is drawn at the column's width
    cells: tuple[int, ...] = ()  # the columns of each columns group above, outermost first


def _walk(
    blocks: list[Block],
    prefix: tuple[int, ...] = (),
    *,
    in_group: bool = False,
    narrow: bool = False,
    cells: tuple[int, ...] = (),
) -> Iterator[_Node]:
    """Every block in reading order, groups before their blocks: the one walk the renderers and
    `flatten` share, so the first chart is the same chart everywhere."""
    for index, block in enumerate(blocks):
        path = (*prefix, index)
        yield _Node(path, block, in_group, narrow, cells)
        if isinstance(block, GroupBlock):
            yield from _walk(
                block.blocks,
                path,
                in_group=True,
                narrow=narrow or block.arrange == "columns",
                cells=(*cells, block.columns) if block.arrange == "columns" else cells,
            )


def flatten(document: Document) -> Document:
    """``document`` with every group replaced by its blocks, for a format that cannot draw a
    group. Columns and tabs both become a sequence of blocks, each title prefixed "Group — Child"
    so the group's title is kept; an untitled group adds no prefix. Nothing else changes, so a
    document with no groups comes back with the same blocks."""
    return replace(document, blocks=_flatten_blocks(document.blocks))


def _flatten_blocks(blocks: list[Block]) -> list[Block]:
    flat: list[Block] = []
    for block in blocks:
        if not isinstance(block, GroupBlock):
            flat.append(block)
            continue
        for leaf in _flatten_blocks(block.blocks):
            title = f"{block.title} \u2014 {leaf.title}" if block.title else leaf.title
            flat.append(replace(leaf, title=title))
    return flat


@dataclass(frozen=True)
class Document:
    """A rendered report's content; ``footer`` (a disclaimer, say) is shown after every block.

    ``as_of`` (the date the figures stand for) and ``sources`` (where they came from) are shown
    under the title in every format, so a reader knows what the numbers are before reading them.
    ``author`` (who prepared the report) is shown there too, first, when it is set.
    """

    title: str
    subtitle: str = ""
    blocks: list[Block] = field(default_factory=list)
    footer: str = ""
    as_of: dt.date | None = None
    sources: tuple[str, ...] = ()
    author: str = ""


def provenance(document: Document) -> str:
    """The author, as-of date, and sources as one line; empty text when there are none."""
    parts = []
    if document.author:
        parts.append(f"By {document.author}")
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
    `ReportOptions`. Without options the text is as it always was. Chart files
    (``markdown_charts="files"``) are written by `write_report`, which names them, so this
    function refuses that option rather than link files it does not write.
    """
    if options is not None and (options.markdown_charts == "files" or options.flavour == "quarto"):
        raise ValueError(
            "markdown_charts='files' and flavour='quarto' write chart files beside the text: use "
            "write_report, which writes them, rather than render_markdown, which returns text only."
        )
    return _markdown(document, options, None)


def _charts_in_order(document: Document) -> list[ChartBlock]:
    """The charts of ``document`` in reading order, as the flat Markdown shows them: the same
    order `_markdown` and the chart files use, so the nth chart is the nth file."""
    return [block for block in flatten(document).blocks if isinstance(block, ChartBlock)]


def _markdown(
    document: Document, options: ReportOptions | None, chart_urls: list[str] | None
) -> str:
    """The Markdown text. ``chart_urls`` lists each chart's link in reading order, or is None: a
    chart is then a pointer to the HTML report, as it always was."""
    _refuse_deck(options, ".md")
    document = flatten(document)
    urls = iter(chart_urls) if chart_urls is not None else None
    titles = _titles(document, bool(options and options.numbered))
    lines = [f"# {_heading(document.title)}", ""]
    if document.subtitle:
        lines += [_md(document.subtitle), ""]
    if provenance(document):
        lines += [f"_{_md(provenance(document))}_", ""]
    if options is not None and options.toc and document.blocks:
        lines += ["## Contents", ""]
        lines += [f"- [{_md(title)}](#{_anchor(title)})" for title in titles]
        lines += [""]
    for block, title in zip(document.blocks, titles, strict=True):
        lines += [f"## {_heading(title)}", ""]
        if isinstance(block, CalloutBlock):
            lines += [f"> **{block.level.title()}:** {_md(line)}" for line in block.lines] + [""]
            continue
        if isinstance(block, TableBlock):
            lines += _table_lines(block)
            lines.append("")
            if block.note:
                lines += [f"_{_md(block.note)}_", ""]
        elif isinstance(block, ChartBlock):
            lines += _markdown_chart(block, None if urls is None else next(urls))
        elif isinstance(block, TextBlock):
            lines += [f"- {_md(line)}" for line in block.lines] + [""]
    if document.footer:
        lines += ["---", "", _md(document.footer), ""]
    return "\n".join(lines).rstrip() + "\n"


def _chart_table(block: ChartBlock) -> TableBlock:
    """A chart's values as a table: each series' start, end, and range, or each bar's value, with
    the date range as its note."""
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
    return TableBlock(block.title, columns, rows, note=note.strip())


def _markdown_chart(block: ChartBlock, url: str | None) -> list[str]:
    """A chart as a compact table of its values, with its date range, then the chart: a link to
    its file (``url``), or else a pointer to the HTML report."""
    table = _chart_table(block)
    lines = _table_lines(table)
    lines.append("")
    if table.note:
        lines += [f"_{_md(table.note)}_", ""]
    if url is None:
        lines += ["_The HTML report draws this chart._", ""]
    else:
        lines += [f"![{_alt(block.title)}]({url})", ""]
    if block.note:
        lines += [f"_{_md(block.note)}_", ""]
    return lines


def _table_lines(block: TableBlock) -> list[str]:
    """A table as Markdown pipe-table lines: its header, its rule, and one line a row."""
    lines = [_md_header(block.columns), "|" + " --- |" * len(block.columns)]
    for row_index, row in enumerate(block.rows):
        cells = [
            _md(format_cell(value, _cell_kind(block, row_index, number)))
            for number, value in zip(range(len(block.columns)), row, strict=True)
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return lines


_QUARTO_CALLOUTS = {"info": "note", "warning": "warning", "error": "important"}


@dataclass
class _QuartoContext:
    """What one Quarto document needs while it is written: its options, each heading's text, the
    chart files still to link (in reading order), and the labels used so far."""

    options: ReportOptions
    names: dict[tuple[int, ...], str]
    charts: Iterator[str]
    labels: set[str] = field(default_factory=set)
    count: int = 0

    @property
    def numbered(self) -> bool:
        return self.options.numbered

    @property
    def deck(self) -> bool:
        return self.options.layout == "slides"


def _quarto_text(
    document: Document, options: ReportOptions, urls: list[str], *, brand: str | None = None
) -> str:
    """``document`` as Quarto Markdown (a ``.qmd``): YAML front matter, then the blocks in Markdown
    with Quarto's callouts, columns, tab sets, and numbered cross-references. Each chart links a
    file from ``urls`` (in reading order), so the text has no executable cell. A slide deck is
    split as `_slides` splits it, each slide headed by ``##``. ``brand`` is the path of the theme
    file, when there is one, which the front matter names."""
    context = _QuartoContext(
        options=options,
        names=_named(list(_walk(document.blocks)), options.numbered),
        charts=iter(urls),
    )
    parts: list[list[str]] = [_quarto_front(document, options, brand)]
    sources = [f"_Sources: {_md(', '.join(document.sources))}._"] if document.sources else []
    if context.deck:
        # Text before the first "##" would be an untitled slide, so in a deck the sources go on
        # the last slide, just before its footer. A deck with no blocks has no such slide: its
        # sources and footer follow the front matter, on the title slide.
        shown = [slide for slide in _slides(document, options) if slide.block is not None]
        for number, slide in enumerate(shown):
            assert slide.block is not None  # the title slide is not in shown
            parts.append([f"## {_heading(slide.heading)}"])
            if isinstance(slide.block, GroupBlock):
                parts.append(_quarto_group(slide.block, slide.path, 2, context))
            else:
                parts.append(_quarto_leaf(slide.block, slide.path, context, captioned=False))
            if number == len(shown) - 1:
                parts.append(sources)
            if slide.footer:
                parts.append([_md(slide.footer)])
        if not shown:
            parts += [sources, [_md(document.footer)] if document.footer else []]
    else:
        parts.append(sources)
        for index, block in enumerate(document.blocks):
            parts.append(_quarto_block(block, (index,), 2, context, own_title=True))
        if document.footer:
            parts.append([_md(document.footer)])
    return "\n".join(_stack(parts)) + "\n"


def _quarto_front(document: Document, options: ReportOptions, brand: str | None) -> list[str]:
    """The YAML front matter: the title, subtitle, date, and author, the output format, and the
    theme file when there is one. Every string is JSON-quoted, which is valid YAML, so a colon or
    a quote in a title still parses."""
    lines = ["---", f"title: {_yaml(_escape_markup(document.title))}"]
    if document.subtitle:
        lines.append(f"subtitle: {_yaml(_escape_markup(document.subtitle))}")
    if document.as_of is not None:
        lines.append(f"date: {_yaml(document.as_of.isoformat())}")
    if document.author:
        lines.append(f"author: {_yaml(_escape_markup(document.author))}")
    if options.layout == "slides":
        lines.append("format: revealjs")
    elif options.toc:
        lines += ["format:", "  html:", "    toc: true"]
    else:
        lines.append("format: html")
    if brand is not None:
        lines.append(f"brand: {_yaml(brand)}")
    return [*lines, "---"]


def _quarto_block(
    block: Block, path: tuple[int, ...], level: int, context: _QuartoContext, *, own_title: bool
) -> list[str]:
    """A block at heading ``level``. ``own_title`` is False where the heading is the thing a
    reader sees first and must stay: a tab's label, or a slide's heading. Otherwise a numbered
    table or chart takes its title as its caption, and a callout takes it as its title."""
    if isinstance(block, GroupBlock):
        heading = [f"{'#' * level} {_heading(block.title)}"]
        return _stack([heading, _quarto_group(block, path, level, context)])
    captioned = own_title and context.numbered and not context.deck and _is_numbered(block)
    titled = own_title and (captioned or isinstance(block, CalloutBlock))
    heading = [] if titled else [f"{'#' * level} {_heading(context.names[path])}"]
    leaf = _quarto_leaf(block, path, context, captioned=captioned, own_title=own_title)
    return _stack([heading, leaf])


def _quarto_leaf(
    block: Block,
    path: tuple[int, ...],
    context: _QuartoContext,
    *,
    captioned: bool,
    own_title: bool = False,
) -> list[str]:
    """A block's own content, without its heading. ``captioned`` makes a table or chart take its
    title as a caption, with a label that Quarto numbers. A callout takes its title only when it
    has no heading of its own (``own_title``); otherwise Quarto's own label for its level shows."""
    if isinstance(block, CalloutBlock):
        style = _QUARTO_CALLOUTS[block.level]
        if own_title and _MARKUP.search(block.title):
            # Quarto reads a title attribute as raw HTML, so a title with markup is the callout
            # body's first heading instead, where its text is escaped like any other.
            return [
                f"::: {{.callout-{style}}}",
                f"## {_heading(block.title)}",
                *[f"- {_md(line)}" for line in block.lines],
                ":::",
            ]
        title = f' title="{_attr(block.title)}"' if own_title and block.title else ""
        return [
            f"::: {{.callout-{style}{title}}}",
            *[f"- {_md(line)}" for line in block.lines],
            ":::",
        ]
    if isinstance(block, TableBlock):
        lines = _table_lines(block)
        if captioned:
            label = _label(context, "tbl", block.title)
            lines += ["", f": {_md(block.title)} {{#tbl-{label}}}"]
        if block.note:
            lines += ["", f"_{_md(block.note)}_"]
        return lines
    if isinstance(block, ChartBlock):
        url = next(context.charts)
        table = _chart_table(block)
        lines = _table_lines(table)
        if table.note:
            lines += ["", f"_{_md(table.note)}_"]
        if captioned:
            label = _label(context, "fig", block.title)
            lines += ["", f"![{_alt(block.title)}]({url}){{#fig-{label}}}"]
        else:  # alternative text only: no caption, since the heading already shows the title
            lines += ["", f'![]({url}){{fig-alt="{_attr(block.title)}"}}']
        if block.note:
            lines += ["", f"_{_md(block.note)}_"]
        return lines
    assert isinstance(block, TextBlock)  # a group is never a leaf
    return [f"- {_md(line)}" for line in block.lines]


def _quarto_group(
    group: GroupBlock, path: tuple[int, ...], level: int, context: _QuartoContext
) -> list[str]:
    """A group's blocks: side by side in Quarto's column divs, ``group.columns`` to a row, or as
    tabs (a panel tab set, whose tabs are the children's headings one level down)."""
    children = group.blocks
    if group.arrange == "tabs":
        tabs = [
            _quarto_block(child, (*path, index), level + 1, context, own_title=False)
            for index, child in enumerate(children)
        ]
        return _stack([["::: {.panel-tabset}"], *tabs, [":::"]])
    rows = []
    for start in range(0, len(children), group.columns):
        indexes = range(start, min(start + group.columns, len(children)))
        width = 100 // len(indexes)
        cells = [
            _stack(
                [
                    [f'::: {{.column width="{width}%"}}'],
                    _quarto_block(
                        children[index], (*path, index), level + 1, context, own_title=True
                    ),
                    [":::"],
                ]
            )
            for index in indexes
        ]
        rows.append(_stack([[":::: {.columns}"], *cells, ["::::"]]))
    return _stack(rows)


def _is_numbered(block: Block) -> bool:
    """Whether a block is numbered as a table or a figure: a chart, or a table that is not tiles."""
    return isinstance(block, ChartBlock) or (
        isinstance(block, TableBlock) and block.display != "tiles"
    )


def _label(context: _QuartoContext, kind: str, title: str) -> str:
    """A unique cross-reference label for a table (``tbl``) or figure (``fig``), from its title."""
    context.count += 1
    base = _slug(title) or f"{kind}-{context.count}"
    label, number = base, 2
    while f"{kind}-{label}" in context.labels:
        label, number = f"{base}-{number}", number + 1
    context.labels.add(f"{kind}-{label}")
    return label


def _stack(parts: list[list[str]]) -> list[str]:
    """The non-empty parts, one after another, with a blank line between each pair."""
    lines: list[str] = []
    for part in parts:
        if part:
            if lines:
                lines.append("")
            lines.extend(part)
    return lines


def _heading(text: str) -> str:
    """A title as a heading: one line, with its markup escaped."""
    return _escape_markup(" ".join(text.split()))


def _attr(text: str) -> str:
    """A title as a quoted attribute value: double quotes become single ones, so it stays one
    quoted string."""
    return " ".join(text.replace('"', "'").replace("\\", "/").split())


def _yaml(text: str) -> str:
    """A string as YAML: JSON-quoted, which YAML reads as the same double-quoted string."""
    return json.dumps(text, ensure_ascii=False)


def render_html(
    document: Document, *, charts: str = "static", options: ReportOptions | None = None
) -> str:
    """Return ``document`` as one HTML page; every value is escaped.

    ``charts`` is ``static`` (SVG drawn by pygal: the page is self-contained and runs no
    script), ``interactive`` (plotly, with plotly.js inline once, so the page works offline), or
    ``interactive-cdn`` (plotly.js from its CDN: a small file that needs the viewer online).
    A document of more than six blocks opens with a table of contents, and ``options`` (a
    `ReportOptions`) sets the theme, a contents list, and numbered titles. Groups draw as columns
    or as tabs whose inactive panels are hidden without script; plotly.js is inline once, in the
    first chart in reading order, wherever it sits.
    """
    if charts not in CHART_MODES:
        raise ValueError(f"charts must be one of {', '.join(CHART_MODES)}, not {charts!r}.")
    nodes = list(_walk(document.blocks))
    deck = options is not None and options.layout == "slides"
    page = _Page(
        charts=charts,
        theme=options,
        names=_named(nodes, bool(options and options.numbered)),
        nodes={node.path: node for node in nodes},
        first_chart=next((node.path for node in nodes if isinstance(node.block, ChartBlock)), None),
        slide=deck,
    )
    if options is not None and deck:
        return _deck_html(document, page, options)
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
            f'<li><a href="#{_section_id(number)}">{escape(page.names[(number - 1,)])}</a></li>'
            for number in range(1, len(document.blocks) + 1)
        )
        parts.append(f'<nav class="toc" aria-label="Contents"><ol>{items}</ol></nav>')
    for number, block in enumerate(document.blocks, 1):
        parts.append(_section(block, number, page))
    if document.footer:
        parts.append(f"<footer>{escape(document.footer)}</footer>")
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


def _deck_html(document: Document, page: _Page, options: ReportOptions) -> str:
    """``document`` as a deck: a title slide, then one section per slide of `_slides`, with its
    footer on the last. The page runs no script: CSS scroll-snap moves from slide to slide, and
    printing gives one slide per page."""
    parts = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{escape(document.title)}</title>",
        f"<style>{_style(options, _extra_styles(document) + _SLIDE_STYLE)}</style></head><body>",
        '<main class="deck">',
    ]
    for number, slide in enumerate(_slides(document, options)):
        if slide.block is None:
            classes, content = "slide title-slide", _title_slide_html(document, options)
        else:
            classes = "slide"
            if isinstance(slide.block, GroupBlock):
                body = _group_html(slide.block, slide.path, page)
            else:
                body = _body(slide.block, slide.path, page)
            content = f"<h2>{escape(slide.heading)}</h2>{body}"
        footer = f"<footer>{escape(slide.footer)}</footer>" if slide.footer else ""
        parts.append(
            f'<section class="{classes}" id="s{number}"><div class="slide-box">'
            f"{content}{footer}</div></section>"
        )
    parts += ["</main>", "</body></html>"]
    return "\n".join(parts) + "\n"


def _title_slide_html(document: Document, options: ReportOptions) -> str:
    """The title slide's content: the logo, the title, the subtitle, and the provenance line."""
    parts = []
    if options.logo:
        parts.append(f'<img class="logo" alt="" src="{logo_data_uri(options.logo)}">')
    parts.append(f"<h1>{escape(document.title)}</h1>")
    if document.subtitle:
        parts.append(f'<p class="subtitle">{escape(document.subtitle)}</p>')
    if provenance(document):
        parts.append(f'<p class="provenance">{escape(provenance(document))}</p>')
    return "".join(parts)


def _refuse_deck(options: ReportOptions | None, suffix: str) -> None:
    """Refuse ``layout="slides"`` for a format that cannot be a deck, not drop it quietly."""
    if options is not None and options.layout == "slides":
        raise ValueError(
            f"layout='slides' makes a deck, and {suffix} is not one: write the slides as .html "
            "or .pdf, or as .qmd for Quarto's reveal.js."
        )


@dataclass(frozen=True)
class _Page:
    """What the HTML renderer needs about the whole page, in one place."""

    charts: str
    theme: ReportOptions | None
    names: dict[tuple[int, ...], str]  # each block's heading, by its place in the document
    nodes: dict[tuple[int, ...], _Node]
    first_chart: tuple[int, ...] | None  # the chart that carries plotly.js, in reading order
    slide: bool = False  # a deck: charts are drawn at slide size, and plotly has no title


def _section(block: Block, number: int, page: _Page) -> str:
    path = (number - 1,)
    if isinstance(block, GroupBlock):
        heading = f"<h2>{escape(block.title)}</h2>"
        body = _group_html(block, path, page)
    else:
        heading = f"<h2>{escape(page.names[path])}</h2>"
        body = _body(block, path, page)
    return "\n".join([f'<section id="{_section_id(number)}">{heading}', body, "</section>"])


def _body(block: Block, path: tuple[int, ...], page: _Page) -> str:
    """A leaf block's content, without its heading."""
    if isinstance(block, CalloutBlock):
        items = "".join(f"<li>{escape(line)}</li>" for line in block.lines)
        return f'<div class="callout {block.level}" role="note"><ul>{items}</ul></div>'
    if isinstance(block, TableBlock):
        table = _html_tiles(block) if block.display == "tiles" else _html_table(block)
        if not block.note:
            return table
        return table + "\n" + f'<p class="note">{escape(block.note)}</p>'
    if isinstance(block, ChartBlock):
        node = page.nodes[path]
        drawn = _draw(
            block,
            page.charts,
            first=path == page.first_chart,
            theme=page.theme,
            in_group=node.in_group,
            narrow=node.narrow,
            slide=page.slide,
            cells=node.cells,
        )
        return _figure(block, drawn)
    assert isinstance(block, TextBlock)  # a group is never a leaf: _walk yields its blocks
    items = "".join(f"<li>{escape(line)}</li>" for line in block.lines)
    return f"<ul>{items}</ul>"


def _group_html(group: GroupBlock, path: tuple[int, ...], page: _Page) -> str:
    """A group's markup: its blocks in columns, or as tabs whose panels CSS shows one at a time."""
    if group.arrange == "columns":
        cells = []
        for index, child in enumerate(group.blocks):
            child_path = (*path, index)
            content = _content(child, child_path, page)
            cells.append(
                f'<div class="cell"><h3>{escape(page.names[child_path])}</h3>{content}</div>'
            )
        style = f"grid-template-columns: repeat({group.columns}, minmax(0, 1fr))"
        return f'<div class="cols" style="{style}">' + "".join(cells) + "</div>"
    gid = _gid(path)
    inputs, labels, panels = [], [], []
    for index, child in enumerate(group.blocks):
        child_path = (*path, index)
        checked = " checked" if index == 0 else ""
        inputs.append(
            f'<input type="radio" name="{gid}" id="{gid}-{index}" class="tab-input"{checked}>'
        )
        labels.append(f'<label for="{gid}-{index}">{escape(page.names[child_path])}</label>')
        panels.append(
            f'<div class="tab-panel" id="{gid}-p{index}">{_content(child, child_path, page)}</div>'
        )
    return (
        '<div class="tabs">'
        + "".join(inputs)
        + '<div class="tab-bar">'
        + "".join(labels)
        + '</div><div class="tab-panels">'
        + "".join(panels)
        + "</div></div>"
    )


def _content(block: Block, path: tuple[int, ...], page: _Page) -> str:
    if isinstance(block, GroupBlock):
        return _group_html(block, path, page)
    return _body(block, path, page)


def _gid(path: tuple[int, ...]) -> str:
    """The id a group's markup and its tab CSS share."""
    return "g" + "-".join(str(index) for index in path)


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
    plain: dict[str, Any] = {"title": document.title, "subtitle": document.subtitle}
    if document.as_of is not None:
        plain["as_of"] = document.as_of.isoformat()
    if document.sources:
        plain["sources"] = list(document.sources)
    if document.author:
        plain["author"] = document.author
    plain["blocks"] = [_plain_block(block) for block in document.blocks]
    return plain | ({"footer": document.footer} if document.footer else {})


def _plain_block(block: Block) -> dict[str, Any]:
    if isinstance(block, GroupBlock):
        return {
            "type": "group",
            "title": block.title,
            "arrange": block.arrange,
            "columns": block.columns,
            "blocks": [_plain_block(child) for child in block.blocks],
        }
    if isinstance(block, TableBlock):
        return {
            "type": "table",
            "title": block.title,
            "columns": [column.name for column in block.columns],
            "rows": [[_plain(value) for value in row] for row in block.rows],
            "note": block.note,
            **({"shade": True} if block.shade else {}),
            **({"row_kinds": list(block.row_kinds)} if block.row_kinds is not None else {}),
            **({"display": block.display} if block.display != "table" else {}),
        }
    if isinstance(block, ChartBlock):
        chart: dict[str, Any] = {
            "type": "chart",
            "title": block.title,
            "dates": [day.isoformat() for day in block.dates],
            "series": {
                name: [_plain(value) for value in values] for name, values in block.series.items()
            },
        }
        if block.kind == "bar":
            chart |= {"kind": "bar", "labels": block.labels}
        return chart
    if isinstance(block, CalloutBlock):
        return {"type": "callout", "title": block.title, "level": block.level, "lines": block.lines}
    return {"type": "text", "title": block.title, "lines": block.lines}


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


def _draw(
    block: ChartBlock,
    charts: str,
    *,
    first: bool,
    theme: ReportOptions | None,
    in_group: bool = False,
    narrow: bool = False,
    slide: bool = False,
    cells: tuple[int, ...] = (),
) -> str:
    """A chart's markup. ``in_group`` makes plotly fit its container; ``narrow`` (a column) draws
    pygal at the column's width, so its labels keep their size. On a ``slide`` a chart is drawn
    at slide size, and plotly leaves its title off, since the slide's heading shows it. A chart
    in a cell of a slide's columns groups is as wide as its innermost cell (`_slide_cell_width`)."""
    include = ("cdn" if charts.endswith("cdn") else True) if first else False
    if charts == "static":
        from quant_toolbox.report.svg import (
            COLUMN_WIDTH,
            SLIDE_HEIGHT,
            SLIDE_WIDTH,
            WIDTH,
            chart_svg,
        )

        if slide:
            width = _slide_cell_width(cells) if narrow else SLIDE_WIDTH
            return chart_svg(block, theme=theme, width=width, height=SLIDE_HEIGHT)
        return chart_svg(block, theme=theme, width=COLUMN_WIDTH if narrow else WIDTH)
    from quant_toolbox.report.interactive import SLIDE_HEIGHT, _chart_html, chart_html

    if slide:
        return _chart_html(
            block,
            include_plotlyjs=include,
            theme=theme,
            responsive=True,
            height=SLIDE_HEIGHT,
            title=False,
        )
    return chart_html(block, include_plotlyjs=include, theme=theme, responsive=in_group)


SLIDE_CELL_GAP = 16  # between the cells of a slide's columns, as the page's column style sets it


def _slide_cell_width(cells: tuple[int, ...]) -> int:
    """A static chart's width in its innermost cell, given the columns of each columns group around
    it, outermost first. The outermost cell of a slide is the deck's `SLIDE_COLUMN_WIDTH` for two
    columns or fewer, and otherwise shares the slide's width less the gaps. A cell inside another
    cell shares that cell's width less the gaps, so a nested chart is narrower than one in a
    single group."""
    from quant_toolbox.report.svg import SLIDE_COLUMN_WIDTH, SLIDE_WIDTH

    width = SLIDE_WIDTH
    for depth, columns in enumerate(cells):
        if depth == 0 and columns <= 2:
            width = SLIDE_COLUMN_WIDTH
        else:
            width = (width - SLIDE_CELL_GAP * (columns - 1)) // columns
    return width


def _named(nodes: list[_Node], numbered: bool) -> dict[tuple[int, ...], str]:
    """Each node's heading by its place: a group's title, or a block's title with, when
    ``numbered``, "Table 1." or "Figure 1." before it. Callouts, text, and tile tables (headline
    numbers, not a table to cite) are not numbered."""
    names: dict[tuple[int, ...], str] = {}
    tables = figures = 0
    for node in nodes:
        block = node.block
        if isinstance(block, TableBlock) and numbered and block.display != "tiles":
            tables += 1
            names[node.path] = f"Table {tables}. {block.title}"
        elif isinstance(block, ChartBlock) and numbered:
            figures += 1
            names[node.path] = f"Figure {figures}. {block.title}"
        else:
            names[node.path] = block.title
    return names


def _titles(document: Document, numbered: bool) -> list[str]:
    """Each top-level block's heading, for a flat document (its groups already flattened)."""
    names = _named(list(_walk(document.blocks)), numbered)
    return [names[(index,)] for index in range(len(document.blocks))]


@dataclass(frozen=True)
class _Slide:
    """One slide of a deck: its heading, the block it shows (None on the title slide), the place of
    that block in the document (the key of its names and charts), and its footer, which only the
    last slide carries."""

    heading: str
    block: Block | None
    path: tuple[int, ...]
    footer: str = ""


def _slides(document: Document, options: ReportOptions | None = None) -> list[_Slide]:
    """The slides of ``document``, in order, shared by the HTML and PDF decks.

    The first is the title slide: its heading is the title, and it shows no block. Each top-level
    block is one slide, and so is each group. A table of more rows than ``options.slide_rows``
    continues on the next slide, headed "(continued)", with its header repeated and its note on the
    last piece only. A tile table (at most two rows) is never split. The footer is on the last slide
    only. ``options.numbered`` numbers the headings as it does elsewhere; contents do not apply.
    """
    if options is None:
        options = ReportOptions()
    names = _named(list(_walk(document.blocks)), options.numbered)
    slides = [_Slide(document.title, None, ())]
    for index, block in enumerate(document.blocks):
        path = (index,)
        name = names[path]
        if (
            isinstance(block, TableBlock)
            and block.display == "table"
            and len(block.rows) > options.slide_rows
        ):
            for piece, start in enumerate(range(0, len(block.rows), options.slide_rows)):
                stop = min(start + options.slide_rows, len(block.rows))
                heading = name if piece == 0 else f"{name} (continued)"
                shown = _table_piece(block, start, stop, last=stop == len(block.rows))
                slides.append(_Slide(heading, shown, path))
        else:
            slides.append(_Slide(name, block, path))
    if document.footer:
        slides[-1] = replace(slides[-1], footer=document.footer)
    return slides


def _table_piece(block: TableBlock, start: int, stop: int, *, last: bool) -> TableBlock:
    """Rows ``start`` to ``stop`` of ``block`` as a table of their own. Its note is on the last
    piece only, so a note is not repeated on each slide of a long table."""
    kinds = None if block.row_kinds is None else block.row_kinds[start:stop]
    return replace(
        block, rows=block.rows[start:stop], row_kinds=kinds, note=block.note if last else ""
    )


def _anchor(title: str) -> str:
    """The anchor a Markdown renderer gives a heading, as GitHub does it."""
    return re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")


def _extra_styles(document: Document) -> str:
    """The stylesheet a document's own blocks need, added after the default: none for a document
    of plain tables, charts, and text, so its page is the default page."""
    nodes = list(_walk(document.blocks))
    parts = []
    if any(isinstance(n.block, TableBlock) and n.block.display == "tiles" for n in nodes):
        parts.append(_TILE_STYLE)
    if any(isinstance(n.block, GroupBlock) and n.block.arrange == "columns" for n in nodes):
        parts.append(_COLUMN_STYLE)
    tabs = [n for n in nodes if isinstance(n.block, GroupBlock) and n.block.arrange == "tabs"]
    if tabs:
        parts.append(_TAB_STYLE)
        for node in tabs:
            gid = _gid(node.path)
            for index in range(len(node.block.blocks)):  # type: ignore[union-attr]
                parts.append(
                    f'#{gid}-{index}:checked ~ .tab-bar label[for="{gid}-{index}"] '
                    "{ font-weight: 600; color: #111827; border-bottom-color: #2563eb; }\n"
                    f"#{gid}-{index}:checked ~ .tab-panels > #{gid}-p{index} "
                    "{ visibility: visible; height: auto; overflow: visible; }\n"
                )
    return "".join(parts)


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


_MARKUP = re.compile(r"[\\<>&\[\]]")


def _escape_markup(text: str) -> str:
    """``text`` with each backslash, ``<``, ``>``, ``&``, ``[``, and ``]`` backslash-escaped, so
    Pandoc (Quarto) reads it as the characters themselves: never raw HTML, an entity, or a link or
    image such as ``[x](javascript:...)`` or ``![a](http://...)``. The renderer's own links and
    image references are written after this, never through it."""
    return _MARKUP.sub(lambda match: "\\" + match.group(0), text)


def _md(text: str) -> str:
    """Text for a Markdown table cell or line: one line, with pipes and markup escaped."""
    return _escape_markup(text).replace("|", "\\|").replace("\n", " ")


def _alt(text: str) -> str:
    """Text for a Markdown image's alternative text: escaped as any text is, brackets included."""
    return _md(text)


def _slug(text: str) -> str:
    """A title as a file-name or label part: lower case, letters and digits joined by hyphens."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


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
# Groups: columns collapse to one column on a narrow screen; tabs hide inactive panels with
# visibility, height, and overflow, never display: none, so a chart in a hidden tab still measures
# its real width. The per-tab rules that show the checked tab are added by _extra_styles.
_COLUMN_STYLE = """.cols { display: grid; gap: 16px; align-items: start; } .cell { min-width: 0; }
@media (max-width: 720px) { .cols { grid-template-columns: 1fr !important; } }
"""
_TAB_STYLE = """.tabs { position: relative; margin: 8px 0; }
.tab-input { position: absolute; opacity: 0; width: 1px; height: 1px; pointer-events: none; }
.tab-bar { display: flex; flex-wrap: wrap; gap: 4px; border-bottom: 1px solid #e5e7eb; }
.tab-bar label { padding: 4px 10px; cursor: pointer; color: #4b5563;
  border-bottom: 2px solid transparent; margin-bottom: -1px; }
.tab-panel { visibility: hidden; height: 0; overflow: hidden; }
@media print { .tab-panel { visibility: visible; height: auto; overflow: visible; } }
"""

_STYLE = """.tiles { display: flex; flex-wrap: wrap; gap: 12px; margin: 4px 0; }
.tile { flex: 1 1 150px; border: 1px solid #e5e7eb; border-radius: 6px; padding: 10px 12px; }
.tile-label { color: #4b5563; font-size: 12px; } .tile-value { font-size: 22px;
  font-variant-numeric: tabular-nums; } .tile-compare { font-size: 12px; }
.tile-compare.gain { color: #15803d; } .tile-compare.loss { color: #b91c1c; }
@media (prefers-color-scheme: dark) {
  .tile { border-color: #374151; } .tile-label { color: #9ca3af; }
  .tile-compare.gain { color: #4ade80; } .tile-compare.loss { color: #f87171; }
}
"""

# A deck: each slide fills the screen, its content box is 16:9 and centred, and the page
# scroll-snaps from slide to slide with no script. A print gives one slide per page, 13.333 by 7.5
# inches, when the slide fits a page. A slide taller than a page (a tab group prints all its tabs)
# continues onto the next page rather than being cut off, so nothing is lost in print.
_SLIDE_STYLE = """@page { size: 13.333in 7.5in; margin: 0 }
html { scroll-snap-type: y mandatory; }
body { max-width: none; margin: 0; padding: 0; }
.slide { height: 100vh; scroll-snap-align: start; display: flex; align-items: center;
  justify-content: center; }
.slide-box { box-sizing: border-box; width: min(100vw, 177.78vh); aspect-ratio: 16 / 9;
  padding: 3.5vh 3.5vw; overflow: auto; font-size: 16px; }
.slide h2 { font-size: 26px; margin: 0 0 14px; }
.title-slide .slide-box { display: flex; flex-direction: column; justify-content: center; }
.title-slide h1 { font-size: 44px; margin: 0 0 12px; } .title-slide .subtitle { font-size: 20px; }
.slide th, .slide td { font-size: 15px; padding: 5px 10px; }
.slide .note, .slide figcaption, .slide .callout { font-size: 14px; }
.slide svg { width: 100%; height: auto; max-height: 62vh; }
.slide footer { margin-top: 16px; }
@media print {
  html { scroll-snap-type: none; }
  .slide { display: block; height: auto; width: 13.333in; break-inside: auto;
    break-after: page; page-break-after: always; }
  .slide:last-child { break-after: auto; page-break-after: auto; }
  .slide-box { width: 13.333in; height: auto; min-height: 7.5in; aspect-ratio: auto;
    padding: 0.4in 0.5in; box-sizing: border-box; overflow: visible; }
  .slide svg { max-height: 5.4in; }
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
