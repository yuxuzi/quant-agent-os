"""PDF slides: ``layout="slides"`` writes one landscape 16:9 page per slide of the shared split,
with the title slide first and the footer on the last page only. Page sizes are read from the
MediaBox.
"""

from __future__ import annotations

import re
import zlib
from pathlib import Path

import pytest
from test_toolbox_report_slides import _risk_report, _tear_sheet
from test_toolbox_report_slides_html import deck_fixture

from quant_toolbox.report import Document, ReportOptions, write_report
from quant_toolbox.report._document import _slides

DECK = ReportOptions(layout="slides")
SLIDE_POINTS = (13.333 * 72, 7.5 * 72)  # 959.976 by 540: 13.333 by 7.5 inches
TOLERANCE = 0.1


def _render(document: Document, options: ReportOptions = DECK) -> bytes:
    from quant_toolbox.report.pdf import render_pdf

    return render_pdf(document, options=options)


def _page_boxes(data: bytes) -> set[tuple[float, float]]:
    """The MediaBox of each page, as (width, height) in points. fpdf2 writes one box in the page
    tree that every page inherits, so this is the set of distinct boxes the file declares."""
    boxes = set()
    for match in re.finditer(rb"/MediaBox\s*\[([^\]]*)\]", data):
        left, bottom, right, top = (float(value) for value in match.group(1).split())
        boxes.add((round(right - left, 2), round(top - bottom, 2)))
    return boxes


def _page_count(data: bytes) -> int:
    """The number of page objects (the page tree's ``/Count`` is the same figure)."""
    return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", data))


def _pdf_text(data: bytes) -> str:
    """The text of a PDF's content streams, which fpdf2 compresses, with PDF's escapes undone."""
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", data, re.DOTALL)
    text = "\n".join(zlib.decompress(stream).decode("latin-1") for stream in streams)
    return text.replace("\\(", "(").replace("\\)", ")")


@pytest.mark.parametrize(
    ("document", "name"),
    [(deck_fixture(), "fixture"), (_tear_sheet(), "tear sheet"), (_risk_report(), "risk report")],
)
def test_a_deck_has_one_page_per_slide_and_each_page_is_a_16_9_landscape(
    document: Document, name: str
) -> None:
    pytest.importorskip("fpdf")
    data = _render(document)
    slides = len(_slides(document, DECK))

    assert data.startswith(b"%PDF"), name
    assert _page_count(data) == slides, name
    boxes = _page_boxes(data)
    assert len(boxes) == 1, name  # every page inherits the one box
    ((width, height),) = boxes
    assert abs(width - SLIDE_POINTS[0]) < TOLERANCE, name
    assert abs(height - SLIDE_POINTS[1]) < TOLERANCE, name
    assert width > height, name


def test_the_slides_page_size_ignores_the_page_option() -> None:
    pytest.importorskip("fpdf")
    letter = _render(deck_fixture(), ReportOptions(layout="slides", page="letter"))
    a4 = _render(deck_fixture(), ReportOptions(layout="slides", page="a4"))

    assert _page_boxes(letter) == _page_boxes(a4)
    ((width, _),) = _page_boxes(letter)
    assert abs(width - SLIDE_POINTS[0]) < TOLERANCE


def test_a_deck_carries_its_titles_and_the_continued_heading_and_one_footer() -> None:
    pytest.importorskip("fpdf")
    text = _pdf_text(_render(deck_fixture()))

    assert "Synthetic fund" in text and "A deck for the golden page" in text
    assert "Returns by month (continued)" in text
    assert "Growth and years" in text and "Views" in text
    assert text.count("Synthetic data. Not a track record.") == 1  # the last page only


def test_the_footer_is_drawn_on_the_last_page_only() -> None:
    pytest.importorskip("fpdf")
    data = _render(deck_fixture())
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", data, re.DOTALL)
    texts = [zlib.decompress(stream).decode("latin-1") for stream in streams]
    holding = [index for index, text in enumerate(texts) if "Not a track record" in text]

    assert len(holding) == 1
    assert holding[0] == max(i for i, text in enumerate(texts) if "Tj" in text or "TJ" in text)


def test_a_deck_of_the_tear_sheet_carries_its_titles_and_no_contents_list() -> None:
    pytest.importorskip("fpdf")
    text = _pdf_text(_render(_tear_sheet(), ReportOptions(layout="slides", toc=True)))

    assert "Growth of 1" in text and "Data notes and conventions" in text
    assert "Contents" not in text  # contents do not apply to slides


def test_numbered_headings_apply_to_the_pdf_deck() -> None:
    pytest.importorskip("fpdf")
    text = _pdf_text(_render(deck_fixture(), ReportOptions(layout="slides", numbered=True)))

    assert "Table 1. Returns by month (continued)" in text


def test_write_report_writes_a_pdf_deck(tmp_path: Path) -> None:
    pytest.importorskip("fpdf")
    path = write_report(deck_fixture(), tmp_path / "out" / "deck.pdf", options=DECK)

    data = path.read_bytes()
    assert data.startswith(b"%PDF")
    assert _page_count(data) == len(_slides(deck_fixture(), DECK))
    ((width, _),) = _page_boxes(data)
    assert abs(width - SLIDE_POINTS[0]) < TOLERANCE


def test_an_empty_group_slide_draws_its_heading_and_nothing_else() -> None:
    pytest.importorskip("fpdf")
    from quant_toolbox.report import GroupBlock

    data = _render(Document("Empty group", blocks=[GroupBlock("Nothing yet", [])]))

    assert _page_count(data) == 2  # the title slide and the group's slide
    assert "Nothing yet" in _pdf_text(data)


def test_a_grouped_table_and_chart_keep_their_numbered_headings() -> None:
    pytest.importorskip("fpdf")
    import datetime as dt

    from quant_toolbox.report import Column, GroupBlock, TableBlock, line_chart

    dates = [dt.date(2024, 1, 31), dt.date(2024, 2, 29)]
    table = TableBlock("Returns", [Column("Period", "text"), Column("Fund")], [["1 year", 0.1]])
    chart = line_chart("Growth", dates, {"Fund": [1.0, 1.1]})
    document = Document("Numbered", blocks=[GroupBlock("Pair", [table, chart], columns=2)])
    text = _pdf_text(_render(document, ReportOptions(layout="slides", numbered=True)))

    assert "Table 1. Returns" in text and "Figure 1. Growth" in text
    assert "Pair" in text  # the group's own heading still shows on its slide


def test_a_nested_group_takes_one_cell_and_keeps_its_own_arrangement() -> None:
    pytest.importorskip("fpdf")
    from quant_toolbox.report import GroupBlock, TextBlock

    inner = GroupBlock(
        "Views", [TextBlock("Notes", ["First."]), TextBlock("More", ["Second."])], columns=2
    )
    outer = GroupBlock("Outer", [inner, TextBlock("Side", ["Third."])], columns=2)
    data = _render(Document("Nested", blocks=[outer]))

    assert _page_count(data) == 2
    ((notes_x, notes_y),) = _text_positions(data, "Notes")
    ((more_x, more_y),) = _text_positions(data, "More")
    ((views_x, _),) = _text_positions(data, "Views")
    ((side_x, _),) = _text_positions(data, "Side")
    assert notes_y == more_y and more_x > notes_x  # two columns inside the nested cell
    assert views_x == notes_x  # the nested group starts at its cell's left edge
    assert side_x > more_x  # the outer group's second cell lies beyond the nested one


def _text_positions(data: bytes, text: str) -> list[tuple[float, float]]:
    """Where each drawn copy of ``text`` starts, as (x, y) in points from the page's bottom-left."""
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", data, re.DOTALL)
    found = []
    for stream in streams:
        body = zlib.decompress(stream).decode("latin-1")
        for match in re.finditer(
            r"([\d.]+) ([\d.]+) Td[^()]*\(" + re.escape(text) + r"\) Tj", body
        ):
            found.append((float(match.group(1)), float(match.group(2))))
    return found


def test_a_nested_group_with_many_rows_shares_its_cell_and_stays_on_one_page() -> None:
    pytest.importorskip("fpdf")
    import datetime as dt

    from quant_toolbox.report import GroupBlock, TextBlock, line_chart

    dates = [dt.date(2024, 1, 31), dt.date(2024, 2, 29)]
    charts = [line_chart(f"Item {n}", dates, {"Fund": [1.0, 1.0 + n / 10]}) for n in range(6)]
    outer = GroupBlock(
        "Outer", [GroupBlock("Views", charts, arrange="tabs"), TextBlock("Side", ["Third."])]
    )
    data = _render(Document("Many rows", blocks=[outer]))

    assert _page_count(data) == 2  # the title slide and one slide: nothing spills to a third page
    (_, last_y) = _text_positions(data, "Item 5")[0]
    bottom_margin = 10 * 72 / 25.4  # the slide's bottom margin, in points
    assert bottom_margin <= last_y <= SLIDE_POINTS[1] - bottom_margin
