"""Rendering fixes for `quant_toolbox.report`: one test per audit item, read back from the output.

Each test names its audit id. A test that needs an optional extra or a font found on the machine
is skipped when it is absent; the rest run offline everywhere.
"""

from __future__ import annotations

import datetime as dt
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest

from quant_toolbox.report import (
    CalloutBlock,
    ChartBlock,
    Column,
    Document,
    TableBlock,
    TextBlock,
    line_chart,
    render_html,
    render_markdown,
    write_report,
)
from quant_toolbox.report._document import COLOURS, format_cell
from quant_toolbox.report.pdf import FONT_NOTE

DATES = [dt.date(2024, 1, 31), dt.date(2024, 2, 29), dt.date(2024, 3, 31)]


def _contrast(hex_colour: str) -> float:
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    luminance = 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    return 1.05 / (luminance + 0.05)


# audit: A14
def test_a_markdown_line_chart_is_a_table_of_its_series() -> None:
    chart = line_chart(
        "Growth",
        DATES,
        {"Fund": [100.0, 110.0, 99.0], "Index": [100.0, float("nan"), 120.0]},
        percent=False,
    )
    document = Document("Doc", blocks=[chart])
    text = render_markdown(document)
    assert "| Series | Start | End | Low | High |" in text
    assert "| Fund | 100 | 99 | 99 | 110 |" in text
    assert "| Index | 100 | 120 | 100 | 120 |" in text
    assert "Dates 2024-01-31 to 2024-03-31." in text
    assert "The HTML report draws this chart." in text
    assert "A chart: see the HTML report" not in text


# audit: A14
def test_a_markdown_percent_chart_shows_change_and_bar_charts_label_by_series() -> None:
    growth = ChartBlock("Returns", DATES, {"Fund": [0.01, 0.05, 0.03]}, percent=True)
    bars = ChartBlock(
        "Monthly",
        [],
        {"Fund": [0.01, -0.02], "Index": [0.0, 0.03]},
        kind="bar",
        labels=["Jan", "Feb"],
        percent=True,
    )
    text = render_markdown(Document("Doc", blocks=[growth, bars]))
    assert "| Series | Start | End | Change |" in text
    assert "| Fund | 1.00% | 3.00% | 2.00% |" in text
    assert "| Label | Fund | Index |" in text
    assert "| Feb | -2.00% | 3.00% |" in text


# audit: A20
def test_a_number_shows_no_decimals_when_whole_or_large_and_two_when_small() -> None:
    assert format_cell(7, "number") == "7"
    assert format_cell(150.0, "number") == "150"
    assert format_cell(12345.678, "number") == "12,346"
    assert format_cell(0.5, "number") == "0.50"
    assert format_cell(-0.5, "number") == "-0.50"
    assert format_cell(float("nan"), "number") == "n/a"


# audit: A29
def test_the_palette_has_ten_distinct_colours_readable_on_white() -> None:
    assert len(COLOURS) == 10
    assert len(set(COLOURS)) == 10
    for colour in COLOURS:
        assert _contrast(colour) >= 3.0, colour
        assert not all(int(colour[i : i + 2], 16) < 0x50 for i in (1, 3, 5)), colour


def test_a_markdown_document_keeps_its_table_column_counts() -> None:
    chart = line_chart("Growth", DATES, {"A": [1.0, 2.0, 3.0]})
    lines = [
        ln for ln in render_markdown(Document("D", blocks=[chart])).splitlines() if ln[:1] == "|"
    ]
    counts = {line.count("|") for line in lines}
    assert len(counts) == 1


def test_a_chart_block_rejects_a_mismatched_series_length() -> None:
    with pytest.raises(ValueError):
        ChartBlock("x", DATES, {"A": [1.0]})


def test_write_report_still_writes_a_markdown_file(tmp_path: Path) -> None:
    target = write_report(
        Document("D", blocks=[line_chart("G", DATES, {"A": [1.0, 2.0, 3.0]})]), tmp_path / "r.md"
    )
    assert "| Series |" in target.read_text(encoding="utf-8")


class _Html(HTMLParser):
    """Collects the elements an accessibility test reads: headers, captions, and figures."""

    def __init__(self) -> None:
        super().__init__()
        self.headers: list[tuple[str, str | None]] = []  # (text, scope) for each th
        self.first_row_scopes: list[str | None] = []
        self.captions: list[str] = []
        self.figures: list[dict[str, str | None]] = []
        self.figcaptions: list[str] = []
        self._stack: list[str] = []
        self._cell_text: list[str] | None = None
        self._caption: list[str] | None = None
        self._figcaption: list[str] | None = None
        self._in_row = False
        self._in_thead = False
        self._row_cells = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "thead":
            self._in_thead = True
        if tag == "tr":
            self._in_row, self._row_cells = True, 0
        if tag in ("th", "td"):
            self._cell_text = []
            if tag == "th" and values.get("scope") == "col":
                self.headers.append(("", "col"))
            if self._in_row and not self._in_thead:
                self._row_cells += 1
                if self._row_cells == 1:
                    self.first_row_scopes.append(values.get("scope") if tag == "th" else tag)
        if tag == "caption":
            self._caption = []
        if tag == "figure":
            self.figures.append(values)
        if tag == "figcaption":
            self._figcaption = []
        self._stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag == "caption" and self._caption is not None:
            self.captions.append("".join(self._caption).strip())
            self._caption = None
        if tag == "figcaption" and self._figcaption is not None:
            self.figcaptions.append("".join(self._figcaption).strip())
            self._figcaption = None
        if tag == "thead":
            self._in_thead = False
        if tag == "tr":
            self._in_row = False
        if tag in self._stack:
            while self._stack and self._stack.pop() != tag:
                pass

    def handle_data(self, data: str) -> None:
        if self._caption is not None:
            self._caption.append(data)
        if self._figcaption is not None:
            self._figcaption.append(data)


def _parse(html: str) -> _Html:
    parser = _Html()
    parser.feed(html)
    return parser


# audit: A23
def test_a_table_marks_column_headers_and_row_headers() -> None:
    table = TableBlock(
        "Returns",
        [Column("Name", "text"), Column("Return"), Column("Risk")],
        [["Fund", 0.1, 0.2], ["Index", 0.05, 0.12]],
    )
    parsed = _parse(render_html(Document("Doc", blocks=[table])))
    assert [scope for _, scope in parsed.headers] == ["col", "col", "col"]
    assert parsed.first_row_scopes == ["row", "row"]


# audit: A23
def test_a_table_has_its_title_as_a_hidden_caption_and_keeps_the_heading() -> None:
    table = TableBlock("Returns by period", [Column("Name", "text")], [["Fund"]])
    html = render_html(Document("Doc", blocks=[table]))
    parsed = _parse(html)
    assert parsed.captions == ["Returns by period"]
    assert "<h2>Returns by period</h2>" in html
    assert 'class="sr-only"' in html and ".sr-only" in html


# audit: A23
def test_a_chart_is_a_labelled_figure_with_its_note_as_caption() -> None:
    pytest.importorskip("pygal")
    chart = line_chart(
        "Growth of 1",
        DATES,
        {"Fund": [1.0, 1.1, 1.2], "Index & Co": [1.0, 1.0, 1.05]},
        note="Monthly closes.",
    )
    for charts in ("static", "interactive"):
        parsed = _parse(render_html(Document("Doc", blocks=[chart]), charts=charts))
        assert len(parsed.figures) == 1
        figure = parsed.figures[0]
        assert figure["role"] == "img"
        assert figure["aria-label"] == "Growth of 1: Fund, Index & Co"
        assert parsed.figcaptions == ["Monthly closes."]


# audit: A23
def test_a_table_of_contents_links_every_section_above_six_blocks() -> None:
    blocks = [TextBlock(f"Part {n}", ["x"]) for n in range(7)]
    html = render_html(Document("Doc", blocks=blocks))
    for number in range(1, 8):
        assert f'href="#s{number}"' in html and f'id="s{number}"' in html
    few = render_html(Document("Doc", blocks=blocks[:6]))
    assert 'class="toc"' not in few


def test_dark_mode_keeps_callouts_and_gains_readable_and_print_keeps_tables_whole() -> None:
    html = render_html(Document("Doc", blocks=[CalloutBlock("Warn", ["x"]), TextBlock("T", ["y"])]))
    style = re.search(r"<style>(.*?)</style>", html, re.DOTALL)
    assert style is not None
    css = style.group(1)
    dark = css[css.index("prefers-color-scheme: dark") : css.index("@media print")]
    assert "td.gain { color: #4ade80; }" in dark and "td.loss { color: #f87171; }" in dark
    assert ".callout.error { border-color: #f87171; background: #450a0a; }" in dark
    printing = css[css.index("@media print") :]
    assert "table" in printing and "figure" in printing and "break-inside: avoid" in printing


def _workbook(document: Document, tmp_path: Path) -> tuple[Any, zipfile.ZipFile]:
    openpyxl = pytest.importorskip("openpyxl")
    path = write_report(document, tmp_path / "book.xlsx")
    return openpyxl.load_workbook(path), zipfile.ZipFile(path)


# audit: A15
def test_each_chart_gets_a_sheet_with_its_data_and_a_native_chart(tmp_path: Path) -> None:
    growth = line_chart("Growth", DATES, {"Fund": [1.0, 1.5, 2.0]})
    bars = ChartBlock("Monthly", [], {"Fund": [0.1, -0.2]}, kind="bar", labels=["Jan", "Feb"])
    book, archive = _workbook(Document("Doc", blocks=[growth, bars]), tmp_path)
    assert book["01 Growth"]["A2"].value.date() == DATES[0]
    assert book["01 Growth"]["B4"].value == pytest.approx(2.0)
    assert [book["02 Monthly"].cell(row=r, column=1).value for r in (2, 3)] == ["Jan", "Feb"]
    charts = sorted(name for name in archive.namelist() if name.startswith("xl/charts/chart"))
    assert len(charts) == 2
    xml = {name: archive.read(name).decode("utf-8") for name in charts}
    assert any(re.search(r"<(c:)?lineChart>", text) for text in xml.values())
    assert any(re.search(r"<(c:)?barChart>", text) for text in xml.values())


# audit: A17
def test_sheet_names_are_numbered_clean_and_unique(tmp_path: Path) -> None:
    long = "A very long title that will not fit in thirty one characters at all"
    blocks = [
        TextBlock("Fund/Index: [A]?", ["a"]),
        TextBlock("Fund/Index: [A]?", ["b"]),
        TextBlock(long, ["c"]),
        TextBlock("  spaced   out  ", ["d"]),
    ]
    book, _ = _workbook(Document("Doc", blocks=blocks), tmp_path)
    names = book.sheetnames[1:]
    assert names[0] == "01 Fund-Index- -A--"
    assert names[1] == "02 Fund-Index- -A--"  # the place number keeps repeated titles apart
    assert names[2].startswith("03 A very long title") and len(names[2]) <= 31
    assert names[3] == "04 spaced out"
    assert len({name.lower() for name in names}) == len(names)
    assert all(re.match(r"^\d{2} ", name) and "  " not in name for name in names)


# audit: A20
def test_excel_numbers_match_the_html_rule(tmp_path: Path) -> None:
    table = TableBlock(
        "Counts",
        [Column("Positions", "number"), Column("Ratio", "ratio")],
        [[150.0, 0.5], [7, 0.25]],
    )
    book, _ = _workbook(Document("Doc", blocks=[table]), tmp_path)
    sheet = book["01 Counts"]
    assert sheet["A2"].number_format == "#,##0"
    assert sheet["A3"].number_format == "#,##0"
    assert sheet["A3"].value == 7
    assert format_cell(7, "number") == "7"
    assert format_cell(0.5, "number") == "0.50"
    assert sheet["B2"].number_format == "0.00"


UNICODE_FONTS = (
    Path("/Library/Fonts/Arial Unicode.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
    Path("/usr/share/fonts/truetype/arial-unicode/Arial Unicode.ttf"),
)


def _pdf_pages(path: Path) -> list[str]:
    pypdf = pytest.importorskip("pypdf")
    return [page.extract_text() for page in pypdf.PdfReader(str(path)).pages]


# audit: A16
def test_a_pdf_without_a_unicode_font_says_what_it_could_not_show(tmp_path: Path) -> None:
    pytest.importorskip("fpdf")
    from report_scenarios import SCENARIOS

    built = SCENARIOS["unicode_long_names"]()
    assert isinstance(built, Document)
    pages = _pdf_pages(write_report(built, tmp_path / "unicode.pdf"))
    assert FONT_NOTE in pages[0]
    plain = write_report(
        Document("Plain", blocks=[TextBlock("T", ["Just Latin."])]), tmp_path / "p.pdf"
    )
    assert FONT_NOTE not in _pdf_pages(plain)[0]


# audit: A16
def test_a_unicode_font_keeps_the_characters_and_drops_the_note(tmp_path: Path) -> None:
    pytest.importorskip("fpdf")
    from report_scenarios import SCENARIOS

    from quant_toolbox.report.pdf import render_pdf

    font = next((path for path in UNICODE_FONTS if path.is_file()), None)
    if font is None:
        pytest.skip("no Unicode TTF with CJK glyphs is installed on this machine")
    built = SCENARIOS["unicode_long_names"]()
    assert isinstance(built, Document)
    target = tmp_path / "unicode.pdf"
    target.write_bytes(render_pdf(built, font=font))
    text = "\n".join(_pdf_pages(target))
    assert "中文" in text and "équilibré" in text
    assert FONT_NOTE not in text


def test_a_missing_font_file_is_refused_with_its_path(tmp_path: Path) -> None:
    pytest.importorskip("fpdf")
    from quant_toolbox.report.pdf import render_pdf

    with pytest.raises(FileNotFoundError, match="not a file"):
        render_pdf(Document("D"), font=tmp_path / "absent.ttf")


# audit: A22
def test_a_table_of_more_than_eight_columns_goes_on_a_landscape_page(tmp_path: Path) -> None:
    pytest.importorskip("fpdf")
    pypdf = pytest.importorskip("pypdf")
    wide = TableBlock(
        "Wide",
        [Column(f"Column name {number}") for number in range(9)],
        [[0.1 * number for number in range(9)]],
    )
    document = Document(
        "D", blocks=[TextBlock("Intro", ["hello"]), wide, TextBlock("After", ["bye"])]
    )
    reader = pypdf.PdfReader(str(write_report(document, tmp_path / "wide.pdf")))
    shapes = [(float(page.mediabox.width), float(page.mediabox.height)) for page in reader.pages]
    texts = [page.extract_text() for page in reader.pages]
    landscape = [index for index, (w, h) in enumerate(shapes) if w > h]
    assert len(landscape) == 1 and "Column name 8" in texts[landscape[0]]
    assert shapes[-1][0] < shapes[-1][1], "the page after the wide table is portrait again"


# audit: A25
def test_a_text_block_stays_on_one_page_when_it_fits(tmp_path: Path) -> None:
    pytest.importorskip("fpdf")
    pypdf = pytest.importorskip("pypdf")
    filler = TableBlock("Filler", [Column("Name", "text")], [[f"row {n}"] for n in range(48)])
    notes = TextBlock("Notes", [f"note line {number}" for number in range(6)])
    reader = pypdf.PdfReader(
        str(write_report(Document("D", blocks=[filler, notes]), tmp_path / "k.pdf"))
    )
    pages = [page.extract_text() for page in reader.pages]
    holder = [index for index, text in enumerate(pages) if "Notes" in text]
    assert len(holder) == 1
    assert all(f"note line {number}" in pages[holder[0]] for number in range(6))


# audit: A26
def test_the_footer_prints_on_every_page(tmp_path: Path) -> None:
    pytest.importorskip("fpdf")
    blocks = [TextBlock(f"Section {number}", [f"line {number}"] * 12) for number in range(12)]
    footer = "Past performance is not a guide."
    pages = _pdf_pages(
        write_report(Document("D", blocks=blocks, footer=footer), tmp_path / "f.pdf")
    )
    assert len(pages) > 1
    assert all(footer in text for text in pages)
