"""PDF reports: a `Document` drawn on A4 by fpdf2 (the ``pdf`` extra), charts and tables as vectors.

fpdf2 is pure Python. Importing this module never fails; rendering without fpdf2 raises
`quant_toolbox.MissingExtraError`, naming the extra to install. Charts are drawn here from a
`ChartBlock`'s data, not from pygal's SVG, whose styling fpdf2 cannot read.

Text is in the PDF's built-in Helvetica unless ``font`` names a Unicode TTF, which is then used for
all text. Without one, a character outside Latin-1 is replaced (a dash or quote by its plain form,
anything else by ``?``), and the first page says so. A table of more than eight columns goes on a
landscape page. The footer is printed on every page.

``layout="slides"`` makes a deck: a title slide, then one landscape 16:9 page per slide of the
shared split (`_slides`), each with its heading. A group's blocks sit side by side in its columns,
each under its own heading. The footer is on the last page only.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from quant_toolbox._optional import require
from quant_toolbox.report._document import (
    Block,
    CalloutBlock,
    ChartBlock,
    Document,
    GroupBlock,
    TableBlock,
    TextBlock,
    _cell_kind,
    _named,
    _slides,
    _titles,
    _walk,
    flatten,
    format_cell,
    provenance,
    to_dict,
)
from quant_toolbox.report._options import COLOURS, ReportOptions, logo_data_uri

WIDTH = 190.0  # A4 portrait, less 10 mm margins, in mm
CHART_HEIGHT = 70.0
WIDE_COLUMNS = 8  # a table with more columns than this goes on a landscape page
SLIDE_WIDTH = 13.333 * 25.4  # a slide is 13.333 by 7.5 inches, in mm: 16:9
SLIDE_HEIGHT = 7.5 * 25.4
SLIDE_GAP = 6.0  # between the columns of a slide, and between its rows, in mm
SLIDE_HEADING = 20.0  # pt
SLIDE_TABLE = 10.0  # pt: a table on a slide is larger than on a page
FONT_NOTE = "Some characters could not be shown in this PDF; pass font= a Unicode TTF."
_FAMILY = "ReportFont"
_TEXT = (31, 41, 55)
_MUTED = (75, 85, 99)
_RULE = (209, 213, 219)
_GRID = (229, 231, 235)
_GAIN = (21, 128, 61)
_LOSS = (185, 28, 28)
_PADDING = 0.8  # table cell padding, in mm
# Minus, en and em dashes, curly quotes, an ellipsis, and a no-break space, as Latin-1 text.
_PLAIN = str.maketrans(
    {
        0x2212: "-",
        0x2013: "-",
        0x2014: "-",
        0x2018: "'",
        0x2019: "'",
        0x201C: '"',
        0x201D: '"',
        0x2026: "...",
        0x00A0: " ",
    }
)


def render_pdf(
    document: Document, *, font: Path | None = None, options: ReportOptions | None = None
) -> bytes:
    """Return ``document`` as a PDF: title, subtitle, then each block in order.

    ``font`` is a Unicode TTF (one with the glyphs the text needs) used for all text. Without it
    the built-in Latin-1 font is used, and a character it cannot show is replaced, with a note on
    the first page. ``options`` (a `ReportOptions`) sets the page size, the series colours, the
    accent (the title's colour), the logo, a contents list, and numbered titles.
    """
    fpdf = require("fpdf", extra="pdf", purpose="writing PDF reports")
    if font is not None and not font.is_file():
        raise FileNotFoundError(f"The PDF font {str(font)!r} is not a file; pass a Unicode TTF.")
    if options is not None and options.layout == "slides":
        return _render_deck(fpdf, document, font=font, options=options)
    document = flatten(document)
    colours = tuple(options.colours) if options is not None else COLOURS
    page = options.page if options is not None else "a4"
    titles = _titles(document, bool(options and options.numbered))
    report = _report_class(fpdf)(footer=document.footer, unicode=font is not None, page=page)
    _add_fonts(report, font)
    report.set_title(report.clean(document.title))
    report.set_creator("quant-toolbox")
    report.add_page()
    if options is not None and options.logo:
        logo_data_uri(options.logo)  # refuses a missing or non-image logo, naming it
        report.image(options.logo, x=report.l_margin, y=report.t_margin, h=12)
        report.set_y(report.t_margin + 14)
    report.set_text_color(*(_rgb(options.accent) if options is not None else _TEXT))
    report.set_font(report.family, "B", 16)
    report.multi_cell(report.epw, 8, report.clean(document.title), new_x="LMARGIN", new_y="NEXT")
    report.set_text_color(*_TEXT)
    if document.subtitle:
        _note(report, document.subtitle, size=9)
    if provenance(document):
        _note(report, provenance(document), size=8)
    if options is not None and options.toc and document.blocks:
        _note(report, "Contents", size=9)
        for title in titles:
            _note(report, title, size=8.5)
    if report.lost_characters(document):
        _note(report, FONT_NOTE, size=8)
    for block, title in zip(document.blocks, titles, strict=True):
        _block(fpdf, report, block, title, colours)
    return bytes(report.output())


def _add_fonts(report: Any, font: Path | None) -> None:
    """Register ``font`` (a Unicode TTF) as the report's regular and bold face, if one is given."""
    if font is not None:
        report.add_font(_FAMILY, "", fname=str(font))
        report.add_font(_FAMILY, "B", fname=str(font))


def _render_deck(
    fpdf: Any, document: Document, *, font: Path | None, options: ReportOptions
) -> bytes:
    """``document`` as a deck: one 16:9 page per slide, the footer on the last page only."""
    colours = tuple(options.colours)
    report = _report_class(fpdf)(footer="", unicode=font is not None, page="a4", slide=True)
    _add_fonts(report, font)
    report.set_title(report.clean(document.title))
    report.set_creator("quant-toolbox")
    font_note = report.lost_characters(document)
    names = _named(list(_walk(document.blocks)), options.numbered)
    for slide in _slides(document, options):
        report.add_page()
        if slide.block is None:
            _title_slide(report, document, options, font_note=font_note)
        else:
            report.set_xy(report.l_margin, report.t_margin)
            report.set_text_color(*_TEXT)
            report.set_font(report.family, "B", SLIDE_HEADING)
            report.multi_cell(
                report.epw, 9, report.clean(slide.heading), new_x="LMARGIN", new_y="NEXT"
            )
            report.ln(3)
            _deck_body(fpdf, report, slide.block, slide.path, colours, names)
        if slide.footer:
            report.draw_footer(slide.footer)
    return bytes(report.output())


def _title_slide(
    report: Any, document: Document, options: ReportOptions, *, font_note: bool
) -> None:
    """The title slide: the logo, the title in the accent colour, a subtitle, and provenance."""
    if options.logo:
        logo_data_uri(options.logo)  # refuses a missing or non-image logo, naming it
        report.image(options.logo, x=report.l_margin, y=report.t_margin, h=14)
    report.set_y(70)
    report.set_text_color(*_rgb(options.accent))
    report.set_font(report.family, "B", 30)
    report.multi_cell(report.epw, 12, report.clean(document.title), new_x="LMARGIN", new_y="NEXT")
    report.set_text_color(*_TEXT)
    if document.subtitle:
        _note(report, document.subtitle, size=16)
    if provenance(document):
        _note(report, provenance(document), size=11)
    if font_note:
        _note(report, FONT_NOTE, size=8)


def _deck_body(
    fpdf: Any,
    pdf: Any,
    block: Block,
    path: tuple[int, ...],
    colours: tuple[str, ...],
    names: dict[tuple[int, ...], str],
) -> None:
    """A slide's body under its heading. A block takes the page's width and height. A group lays
    its blocks out in its columns, each under its own heading, and a tabs group stacks them. The
    headings are the names of `_named`, so a numbered table keeps its number."""
    top = pdf.get_y()
    bottom = pdf.h - pdf.b_margin
    if isinstance(block, GroupBlock):
        end = _deck_group(
            fpdf,
            pdf,
            block,
            path,
            colours,
            names,
            left=pdf.l_margin,
            width=pdf.epw,
            top=top,
            bottom=bottom,
        )
    else:
        room = max(bottom - top, 30.0) - 6.0  # a note's line below a chart
        pdf.set_xy(pdf.l_margin, top)
        _deck_block(fpdf, pdf, block, colours, left=pdf.l_margin, width=pdf.epw, height=room)
        end = max(top, pdf.get_y())
    pdf.set_y(end + SLIDE_GAP)


def _deck_group(
    fpdf: Any,
    pdf: Any,
    group: GroupBlock,
    path: tuple[int, ...],
    colours: tuple[str, ...],
    names: dict[tuple[int, ...], str],
    *,
    left: float,
    width: float,
    top: float,
    bottom: float,
    nested: bool = False,
) -> float:
    """``group``'s blocks in the box from ``top`` to ``bottom``, and the bottom the last row
    reaches. Columns take ``group.columns`` to a row; tabs stack one to a row. Each block has its
    heading, and a group inside takes one cell and is laid out in its own way. A group with no
    blocks draws nothing, so its heading is the only thing on its slide."""
    if not group.blocks:
        return top
    cols = group.columns if group.arrange == "columns" else 1
    rows = -(-len(group.blocks) // cols)  # a ceiling: the rows the blocks need
    span = (width - SLIDE_GAP * (cols - 1)) / cols
    # A slide's rows are at least 30 mm; a nested group's rows share its cell, however small.
    floor = 0.0 if nested else 30.0
    row_height = max((bottom - top - SLIDE_GAP * (rows - 1)) / rows, floor)
    row_top = top
    row_bottom = top
    for row in range(rows):
        row_bottom = row_top
        for col in range(cols):
            index = row * cols + col
            if index >= len(group.blocks):
                break
            child = group.blocks[index]
            child_path = (*path, index)
            cell_left = left + col * (span + SLIDE_GAP)
            pdf.set_xy(cell_left, row_top)
            pdf.set_font(pdf.family, "B", 11)
            pdf.set_text_color(*_TEXT)
            pdf.cell(span, 7, pdf.clean(names[child_path]), new_x="LEFT", new_y="NEXT")
            if isinstance(child, GroupBlock):
                cell_end = _deck_group(
                    fpdf,
                    pdf,
                    child,
                    child_path,
                    colours,
                    names,
                    left=cell_left,
                    width=span,
                    top=pdf.get_y(),
                    bottom=row_top + row_height,
                    nested=True,
                )
            else:
                room = row_height - 7.0 - 6.0  # a note's line below a chart
                _deck_block(fpdf, pdf, child, colours, left=cell_left, width=span, height=room)
                cell_end = pdf.get_y()
            row_bottom = max(row_bottom, cell_end)
        row_top = row_bottom + SLIDE_GAP
    return row_bottom


def _deck_block(
    fpdf: Any,
    pdf: Any,
    block: Block,
    colours: tuple[str, ...],
    *,
    left: float,
    width: float,
    height: float,
) -> None:
    """``block`` in the box at ``left``, ``width`` wide: a chart ``height`` tall, a table at its
    natural height, and text and callouts as lines. Its note goes under it."""
    if isinstance(block, CalloutBlock):
        pdf.set_font(pdf.family, "B", 10)
        for line in block.lines:
            pdf.set_x(left)
            text = pdf.clean(f"{block.level.title()}: {line}")
            pdf.multi_cell(width, 5.2, text, new_x="LEFT", new_y="NEXT")
    elif isinstance(block, TableBlock):
        _table(fpdf, pdf, block, size=SLIDE_TABLE, left=left, width=width)
    elif isinstance(block, ChartBlock):
        _chart(pdf, block, colours, left=left, box_width=width, box_height=height)
    elif isinstance(block, TextBlock):
        pdf.set_font(pdf.family, "", 10)
        for line in block.lines:
            pdf.set_x(left)
            pdf.multi_cell(width, 5.2, pdf.clean(f"- {line}"), new_x="LEFT", new_y="NEXT")
    if isinstance(block, TableBlock | ChartBlock) and block.note:
        _note(pdf, block.note, left=left, width=width)


def write_pdf(
    document: Document,
    path: Path,
    *,
    font: Path | None = None,
    options: ReportOptions | None = None,
) -> Path:
    """Write ``document`` to ``path`` as a PDF (with ``font`` and ``options`` as in `render_pdf`),
    and return the path."""
    path.write_bytes(render_pdf(document, font=font, options=options))
    return path


_PAGE_FORMATS = {"a4": "A4", "letter": "Letter"}


def _report_class(fpdf: Any) -> Any:
    """The fpdf2 document class with the footer hook. fpdf2 is imported by the caller, so this
    module imports without it."""

    class Report(fpdf.FPDF):  # type: ignore[misc]  # fpdf2 is untyped here: a runtime import
        def __init__(
            self, *, footer: str, unicode: bool, page: str = "a4", slide: bool = False
        ) -> None:
            if slide:
                # fpdf2 swaps the sides of a landscape format, so the short side comes first
                super().__init__(orientation="L", unit="mm", format=(SLIDE_HEIGHT, SLIDE_WIDTH))
            else:
                super().__init__(orientation="P", unit="mm", format=_PAGE_FORMATS[page])
            self.footer_text = footer
            self.family = _FAMILY if unicode else "helvetica"
            self.unicode = unicode
            self.orientation = "L" if slide else "P"
            self.set_margins(10, 12, 10)
            self.set_auto_page_break(True, margin=20 if footer or slide else 12)

        def clean(self, text: str) -> str:
            """``text`` as this document prints it: whole with a Unicode font, else in Latin-1."""
            if self.unicode:
                return text
            return text.translate(_PLAIN).encode("latin-1", "replace").decode("latin-1")

        def lost_characters(self, document: Document) -> bool:
            """True when a character would be replaced, because no Unicode font is in use."""
            if self.unicode:
                return False
            return any(_outside_latin1(text) for text in _strings(to_dict(document)))

        def footer(self) -> None:
            """Print the document's footer on every page."""
            if not self.footer_text:
                return
            self.draw_footer(self.footer_text)

        def draw_footer(self, text: str) -> None:
            """Print ``text`` in the footer's place at the foot of the current page. The automatic
            break is off while it prints: the footer sits below the break line by design."""
            self.set_auto_page_break(False)
            self.set_y(-16)
            self.set_font(self.family, "", 7.5)
            self.set_text_color(*_MUTED)
            self.multi_cell(self.epw, 3.5, self.clean(text), new_x="LMARGIN")
            self.set_auto_page_break(True, margin=self.b_margin)

    return Report


def _strings(value: Any) -> list[str]:
    """Every string in plain data: keys and values, at any depth."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for key, item in value.items() for text in (*_strings(key), *_strings(item))]
    if isinstance(value, list | tuple):
        return [text for item in value for text in _strings(item)]
    return []


def _outside_latin1(text: str) -> bool:
    try:
        text.translate(_PLAIN).encode("latin-1")
    except UnicodeEncodeError:
        return True
    return False


def _block(fpdf: Any, pdf: Any, block: Block, title: str, colours: tuple[str, ...]) -> None:
    wide = isinstance(block, TableBlock) and len(block.columns) > WIDE_COLUMNS
    wanted = "L" if wide else "P"
    if wanted != pdf.orientation:
        pdf.add_page(orientation=wanted)
        pdf.orientation = wanted
    if isinstance(block, CalloutBlock | TextBlock):
        room = _keep_together_height(fpdf, pdf, block)
    else:
        room = CHART_HEIGHT + 14 if isinstance(block, ChartBlock) else 24
    if room <= pdf.h - pdf.t_margin - pdf.b_margin and pdf.will_page_break(room):
        pdf.add_page(orientation=pdf.orientation)
    pdf.ln(3)
    pdf.set_text_color(*_TEXT)
    pdf.set_font(pdf.family, "B", 11)
    pdf.cell(pdf.epw, 7, pdf.clean(title), new_x="LMARGIN", new_y="NEXT")
    if isinstance(block, CalloutBlock):
        pdf.set_font(pdf.family, "B", 8.5)
        for line in block.lines:
            text = pdf.clean(f"{block.level.title()}: {line}")
            pdf.multi_cell(pdf.epw, 4.5, text, new_x="LMARGIN", new_y="NEXT")
    elif isinstance(block, TableBlock):
        _table(fpdf, pdf, block)
    elif isinstance(block, ChartBlock):
        _chart(pdf, block, colours)
    elif isinstance(block, TextBlock):
        pdf.set_font(pdf.family, "", 8.5)
        for line in block.lines:
            pdf.multi_cell(pdf.epw, 4.5, pdf.clean(f"- {line}"), new_x="LMARGIN", new_y="NEXT")
    if isinstance(block, TableBlock | ChartBlock) and block.note:
        _note(pdf, block.note)


def _keep_together_height(fpdf: Any, pdf: Any, block: CalloutBlock | TextBlock) -> float:
    """The height a text or callout block takes, title included, so it can stay on one page."""
    pdf.set_font(pdf.family, "B", 11)
    height = 3.0 + 7.0
    if isinstance(block, CalloutBlock):
        pdf.set_font(pdf.family, "B", 8.5)
        texts = [pdf.clean(f"{block.level.title()}: {line}") for line in block.lines]
    else:
        pdf.set_font(pdf.family, "", 8.5)
        texts = [pdf.clean(f"- {line}") for line in block.lines]
    for text in texts:
        height += float(
            pdf.multi_cell(
                pdf.epw,
                4.5,
                text,
                dry_run=True,
                output=fpdf.enums.MethodReturnValue.HEIGHT,
            )
        )
    return height


def _table(
    fpdf: Any,
    pdf: Any,
    block: TableBlock,
    *,
    size: float = 8.0,
    left: float | None = None,
    width: float | None = None,
) -> None:
    """``block`` as a table at ``left`` (the margin by default) and ``width`` (the text width by
    default). ``size`` is the font size, unless the table is wide and its headers need less."""
    if not block.columns:
        _note(pdf, "No rows.", left=left, width=width)
        return
    span = pdf.epw if width is None else width
    text = [column.kind == "text" for column in block.columns]
    weights = [2.2 if is_text else 1.0 for is_text in text]
    widths = [span * weight / sum(weights) for weight in weights]
    if len(block.columns) > WIDE_COLUMNS:
        size = _header_size(pdf, block, widths)
    pdf.set_font(pdf.family, "", size)
    pdf.set_draw_color(*_RULE)
    pdf.set_line_width(0.2)
    if left is not None:
        pdf.set_x(left)
    with pdf.table(
        width=span,
        col_widths=weights,
        text_align=["LEFT" if is_text else "RIGHT" for is_text in text],
        borders_layout="HORIZONTAL_LINES",
        headings_style=fpdf.FontFace(emphasis="BOLD", fill_color=(243, 244, 246)),
        line_height=4.6 * size / 8.0,
        padding=_PADDING,
    ) as table:
        table.row([pdf.clean(column.name) for column in block.columns])
        for row_index, values in enumerate(block.rows):
            row = table.row()
            for number, (value, column) in enumerate(zip(values, block.columns, strict=True)):
                cell = _cell_kind(block, row_index, number)
                colour = _sign_colour(value) if block.shade and column.kind != "text" else None
                style = fpdf.FontFace(color=colour) if colour else None
                row.cell(pdf.clean(format_cell(value, cell)), style=style)


def _header_size(pdf: Any, block: TableBlock, widths: list[float]) -> float:
    """The largest font size, down to 5 pt, at which every header word fits its column."""
    size = 8.0
    while size > 5.0:
        pdf.set_font(pdf.family, "B", size)
        fits = all(
            pdf.get_string_width(word) <= width - 2 * _PADDING - 0.4
            for column, width in zip(block.columns, widths, strict=True)
            for word in pdf.clean(column.name).split()
        )
        if fits:
            return size
        size -= 0.5
    return 5.0


def _chart(
    pdf: Any,
    block: ChartBlock,
    colours: tuple[str, ...],
    *,
    left: float | None = None,
    box_width: float | None = None,
    box_height: float = CHART_HEIGHT,
) -> None:
    """Draw ``block`` in a box at ``left``, ``box_width`` wide and ``box_height`` tall (the text
    width and the page's chart height by default): axes, a light grid, the series, and a legend."""
    left = pdf.l_margin if left is None else left
    box_w = pdf.epw if box_width is None else box_width
    top = pdf.get_y() + 1
    x0, y0, width, height = left + 16, top + 2, box_w - 18, box_height - 16
    points = [value for values in block.series.values() for value in values if math.isfinite(value)]
    pdf.set_font(pdf.family, "", 7)
    pdf.set_text_color(*_MUTED)
    if not points:
        pdf.set_xy(x0, y0 + height / 2)
        pdf.cell(width, 4, "No data to draw.", align="C")
        pdf.set_y(top + box_height)
        return
    low, high = min(points), max(points)
    if block.kind == "bar":
        low, high = min(low, 0.0), max(high, 0.0)
    if high == low:
        low, high = low - 1.0, high + 1.0
    span = high - low

    def y_of(value: float) -> float:
        return float(y0 + height - (value - low) / span * height)

    pdf.set_line_width(0.15)
    for step in range(5):
        value = low + span * step / 4
        pdf.set_draw_color(*_GRID)
        pdf.line(x0, y_of(value), x0 + width, y_of(value))
        pdf.set_xy(left, y_of(value) - 2)
        pdf.cell(15, 4, _tick(value, span, block.percent), align="R")
    if block.kind == "bar":
        _bars(pdf, block, x0, y0, width, height, y_of, colours)
    else:
        _lines(pdf, block, x0, y0, width, height, y_of, colours)
    _legend(pdf, list(block.series), x0, y0 + height + 7, colours, right=left + box_w)
    pdf.set_y(top + box_height)
    pdf.set_text_color(*_TEXT)


def _lines(
    pdf: Any,
    block: ChartBlock,
    x0: float,
    y0: float,
    width: float,
    height: float,
    y_of: Any,
    colours: tuple[str, ...],
) -> None:
    count = len(block.dates)
    step = width / max(count - 1, 1)
    pdf.set_line_width(0.35)
    for index, values in enumerate(block.series.values()):
        pdf.set_draw_color(*_rgb(colours[index % len(colours)]))
        run: list[tuple[float, float]] = []
        for position, value in enumerate([*values, math.nan]):  # NaN ends the last run
            if math.isfinite(value):
                run.append((x0 + position * step, y_of(value)))
                continue
            if len(run) > 1:
                pdf.polyline(run)
            run = []
    for position in sorted({0, (count - 1) // 2, count - 1}):
        pdf.set_xy(x0 + position * step - 12, y0 + height + 1)
        pdf.cell(24, 4, block.dates[position].isoformat(), align="C")


def _bars(
    pdf: Any,
    block: ChartBlock,
    x0: float,
    y0: float,
    width: float,
    height: float,
    y_of: Any,
    colours: tuple[str, ...],
) -> None:
    group = width / max(len(block.labels), 1)
    bar = group * 0.8 / max(len(block.series), 1)
    for index, values in enumerate(block.series.values()):
        pdf.set_fill_color(*_rgb(colours[index % len(colours)]))
        for position, value in enumerate(values):
            if math.isfinite(value):
                top, bottom = sorted((y_of(value), y_of(0.0)))
                x = x0 + position * group + group * 0.1 + index * bar
                pdf.rect(x, top, bar, max(bottom - top, 0.1), style="F")
    pdf.set_draw_color(*_MUTED)
    pdf.line(x0, y_of(0.0), x0 + width, y_of(0.0))
    for position, name in enumerate(block.labels):
        pdf.set_xy(x0 + position * group, y0 + height + 1)
        pdf.cell(group, 4, pdf.clean(name)[:14], align="C")


def _legend(
    pdf: Any,
    names: list[str],
    x: float,
    y: float,
    colours: tuple[str, ...],
    *,
    right: float | None = None,
) -> None:
    """A legend in one row from ``x``, stopping at ``right`` (the text width's end by default)."""
    end = pdf.l_margin + pdf.epw if right is None else right
    pdf.set_line_width(0.8)
    for index, name in enumerate(names):
        label = pdf.clean(name)
        room = 8 + pdf.get_string_width(label) + 4
        if x + room > end:
            break
        pdf.set_draw_color(*_rgb(colours[index % len(colours)]))
        pdf.line(x, y + 2, x + 6, y + 2)
        pdf.set_xy(x + 7, y)
        pdf.cell(room - 7, 4, label)
        x += room


def _note(
    pdf: Any,
    text: str,
    *,
    size: float = 7.5,
    left: float | None = None,
    width: float | None = None,
) -> None:
    """A small muted note at the margin, or in a box at ``left``, ``width`` wide, on a slide."""
    pdf.set_font(pdf.family, "", size)
    pdf.set_text_color(*_MUTED)
    if left is None:
        pdf.multi_cell(pdf.epw, size * 0.5, pdf.clean(text), new_x="LMARGIN", new_y="NEXT")
    else:
        pdf.set_x(left)
        pdf.multi_cell(width or pdf.epw, size * 0.5, pdf.clean(text), new_x="LEFT", new_y="NEXT")
    pdf.set_text_color(*_TEXT)


def _sign_colour(value: object) -> tuple[int, int, int] | None:
    if not isinstance(value, int | float) or not math.isfinite(value) or value == 0:
        return None
    return _GAIN if value > 0 else _LOSS


def _tick(value: float, span: float, percent: bool) -> str:
    if percent:
        return f"{value:.1%}" if span < 0.2 else f"{value:.0%}"
    return f"{value:,.0f}" if span >= 100 else f"{value:,.2f}"


def _rgb(colour: str) -> tuple[int, int, int]:
    return int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16)
