"""HTML slides: ``layout="slides"`` draws the same document as a deck of 16:9 sections, with no
script in static mode, one plotly.js bundle however the charts nest, and one slide per page in
print. The golden page is ``tests/golden/reports/slides.static.html``.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from test_toolbox_report_golden import _normalise

from quant_toolbox.report import (
    CalloutBlock,
    ChartBlock,
    Column,
    Document,
    GroupBlock,
    ReportOptions,
    TableBlock,
    TextBlock,
    bar_chart,
    line_chart,
    render_html,
)
from quant_toolbox.report._document import _slides

GOLDEN = Path(__file__).parent / "golden" / "reports"
DATES = [dt.date(2024, 1, 31), dt.date(2024, 2, 29), dt.date(2024, 3, 29)]
DECK = ReportOptions(layout="slides")


def deck_fixture() -> Document:
    """A small document with every block a deck must show: a title slide's fields, a table long
    enough to continue at the default twelve rows, a columns group of two charts, a tabs group
    holding a chart, a callout, and text. The footer is on the last slide only."""
    returns = TableBlock(
        "Returns by month",
        [Column("Month", "text"), Column("Fund"), Column("Index")],
        [[f"Month {n:02d}", 0.001 * n, -0.0005 * n] for n in range(1, 15)],
        note="Net of fees.",
        shade=True,
    )
    growth = GroupBlock(
        "Growth and years",
        [
            line_chart(
                "Growth of 1", DATES, {"Fund": [1.0, 1.02, 1.05], "Index": [1.0, 1.01, 1.03]}
            ),
            bar_chart("Calendar years", ["2023"], {"Fund": [0.1]}, percent=True),
        ],
        arrange="columns",
    )
    views = GroupBlock(
        "Views",
        [
            TextBlock("Notes", ["First statement."]),
            line_chart("Drawdown", DATES, {"Fund": [0.0, -0.01, -0.02]}),
        ],
        arrange="tabs",
    )
    return Document(
        "Synthetic fund",
        subtitle="A deck for the golden page",
        blocks=[returns, growth, views, CalloutBlock("Data", ["One day is missing."])],
        footer="Synthetic data. Not a track record.",
        as_of=dt.date(2024, 3, 29),
        sources=("Synthetic generator",),
        author="Quant team",
    )


def _slide_sections(html: str) -> list[str]:
    """Each slide's markup, in order, from its section's start to the next slide's."""
    return html.split('<section class="slide')[1:]


def test_a_static_deck_is_the_golden_page() -> None:
    pytest.importorskip("pygal")
    text = render_html(deck_fixture(), options=DECK)

    assert _normalise(text) == (GOLDEN / "slides.static.html").read_text(encoding="utf-8")


def test_a_static_deck_runs_no_script() -> None:
    pytest.importorskip("pygal")
    assert "<script" not in render_html(deck_fixture(), options=DECK)


def test_each_slide_is_a_section_and_the_footer_is_on_the_last_one_only() -> None:
    pytest.importorskip("pygal")
    document = deck_fixture()
    html = render_html(document, options=DECK)
    sections = _slide_sections(html)

    assert len(sections) == len(_slides(document, DECK)) == 6  # title, two table pieces, 3 blocks
    assert html.count("<footer>") == 1
    assert "<footer>" in sections[-1] and "<footer>" not in "".join(sections[:-1])


def test_the_title_slide_carries_the_title_subtitle_provenance_and_no_block() -> None:
    pytest.importorskip("pygal")
    html = render_html(deck_fixture(), options=DECK)
    title = _slide_sections(html)[0]

    assert "<h1>Synthetic fund</h1>" in title
    assert '<p class="subtitle">A deck for the golden page</p>' in title
    assert "By Quant team. As of 2024-03-29. Sources: Synthetic generator." in title
    assert "<table" not in title and "<h2>" not in title


def test_a_long_table_continues_with_its_header_repeated_and_its_note_last() -> None:
    pytest.importorskip("pygal")
    html = render_html(deck_fixture(), options=DECK)
    sections = _slide_sections(html)

    assert "<h2>Returns by month</h2>" in sections[1]
    assert "<h2>Returns by month (continued)</h2>" in sections[2]
    assert sections[2].count("<thead>") == 1  # the header repeats
    assert "Net of fees." not in sections[1] and "Net of fees." in sections[2]
    assert "Month 14" in sections[2] and "Month 14" not in sections[1]


def test_the_deck_is_sized_for_print_one_slide_to_a_page() -> None:
    pytest.importorskip("pygal")
    html = render_html(deck_fixture(), options=DECK)

    assert "@page { size: 13.333in 7.5in; margin: 0 }" in html
    assert "break-after: page" in html
    assert "scroll-snap-type: y mandatory" in html


def test_the_theme_reaches_a_deck_and_its_logo_is_on_the_title_slide() -> None:
    pytest.importorskip("pygal")
    logo = Path(__file__).parent / "golden" / "reports" / "logo.svg"
    options = ReportOptions(
        layout="slides", accent="#0b3d91", font="Georgia, serif", logo=str(logo)
    )
    html = render_html(deck_fixture(), options=options)
    title = _slide_sections(html)[0]

    style = html[html.index("<style>") : html.index("</style>")]
    assert "#0b3d91" in style and "Georgia, serif" in style
    assert "#2563eb" not in style  # the default accent is replaced in the page's stylesheet
    assert title.count('<img class="logo"') == 1 and html.count('<img class="logo"') == 1


def test_the_contents_list_does_not_apply_to_a_deck() -> None:
    pytest.importorskip("pygal")
    contents = ReportOptions(layout="slides", toc=True)

    assert '<nav class="toc"' not in render_html(deck_fixture(), options=contents)


def test_numbered_headings_apply_to_a_deck() -> None:
    pytest.importorskip("pygal")
    html = render_html(deck_fixture(), options=ReportOptions(layout="slides", numbered=True))

    assert "<h2>Table 1. Returns by month</h2>" in html
    assert "<h2>Table 1. Returns by month (continued)</h2>" in html


def test_a_static_slide_chart_is_drawn_at_slide_size() -> None:
    pytest.importorskip("pygal")
    html = render_html(deck_fixture(), options=DECK)

    assert 'viewBox="0 0 1000 440"' in html  # the full-width chart on a slide
    assert 'viewBox="0 0 560 440"' in html  # a chart in one of two columns on a slide
    assert 'viewBox="0 0 720 320"' not in html  # the page size is not used on a slide


def test_an_interactive_deck_has_one_plotly_bundle_however_the_charts_nest() -> None:
    pytest.importorskip("plotly")
    html = render_html(deck_fixture(), charts="interactive", options=DECK)

    assert html.count("plotly.js v") == 1


def test_plotly_leaves_its_title_off_a_slide_and_keeps_the_page_without_one() -> None:
    pytest.importorskip("plotly")
    block = line_chart("Growth of 1", DATES, {"Fund": [1.0, 1.02, 1.05]})
    deck = render_html(Document("Fund", blocks=[block]), charts="interactive", options=DECK)
    page = render_html(Document("Fund", blocks=[block]), charts="interactive")

    assert '"title":{"text":"Growth of 1"}' not in deck
    assert '"title":{"text":"Growth of 1"}' in page


def test_a_chart_in_a_three_column_slide_group_is_narrower_than_in_two() -> None:
    pytest.importorskip("pygal")
    dates = [dt.date(2024, 1, 31), dt.date(2024, 2, 29)]

    def chart(title: str) -> ChartBlock:
        return line_chart(title, dates, {"Fund": [1.0, 1.1]})

    three = GroupBlock("Three", [chart("A"), chart("B"), chart("C")], columns=3)
    two = GroupBlock("Two", [chart("D"), chart("E")], columns=2)
    html3 = render_html(Document("Three", blocks=[three]), options=DECK)
    html2 = render_html(Document("Two", blocks=[two]), options=DECK)

    assert 'viewBox="0 0 322 440"' in html3  # each of three cells: (1000 - 2 * 16) // 3
    assert 'viewBox="0 0 560 440"' in html2  # two columns keep the deck's column width


def test_a_chart_in_a_columns_group_nested_in_another_is_as_wide_as_its_parent_cell() -> None:
    pytest.importorskip("pygal")
    dates = [dt.date(2024, 1, 31), dt.date(2024, 2, 29)]

    def chart(title: str) -> ChartBlock:
        return line_chart(title, dates, {"Fund": [1.0, 1.1]})

    inner = GroupBlock("Inner", [chart("A"), chart("B")], columns=2)
    nested = Document("Nested", blocks=[GroupBlock("Outer", [inner, chart("C")], columns=2)])
    html = render_html(nested, options=DECK)

    assert 'viewBox="0 0 272 440"' in html  # (560 - 16) // 2: half of the outer cell
    assert 'viewBox="0 0 560 440"' in html  # the chart directly in the outer cell keeps 560
    assert 'viewBox="0 0 1000 440"' not in html  # a nested chart is not the full slide width
