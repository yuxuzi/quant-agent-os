"""How a document splits into slides, in the one helper the HTML and PDF decks share.

The golden checks here cover the built-in reports: a tear sheet and a risk report, split by
block, with the default ``slide_rows`` and with a small one that forces tables to continue. The
footer goes on the last slide only. The renderers' own tests build on this split.
"""

from __future__ import annotations

from dataclasses import replace

from test_toolbox_report_risk import _book, _factor_inputs

from quant_toolbox.data import demo_returns
from quant_toolbox.report import (
    CalloutBlock,
    Column,
    Document,
    GroupBlock,
    ReportOptions,
    TableBlock,
    TextBlock,
    risk_report,
    tear_sheet,
)
from quant_toolbox.report._document import _slides

TEAR_SHEET_SLIDES = [
    "Macro: tear sheet",
    "Headline metrics",
    "Returns by horizon",
    "Monthly returns",
    "Deepest drawdowns",
    "Distribution and Sharpe confidence",
    "Growth of 1",
    "Drawdown from peak",
    "Rolling one-year Sharpe",
    "Data notes and conventions",
]
RISK_REPORT_SLIDES = [
    "Book",
    "Exposure",
    "Exposure by group",
    "Value at risk and expected shortfall",
    "Contribution to risk",
    "Historical stress",
    "Liquidity",
    "Factor risk",
    "Correlation",
]


def _tear_sheet() -> Document:
    table = demo_returns()
    return tear_sheet(table.dates, table.column("Macro"), 252, name="Macro")


def _risk_report() -> Document:
    dates, asset_returns, weights, groups = _book()
    loadings, covariance, specific = _factor_inputs(weights, asset_returns)
    return risk_report(
        weights=weights,
        dates=dates,
        asset_returns=asset_returns,
        periods_per_year=252,
        groups=groups,
        adv={name: 5e6 for name in weights},
        positions={name: 1e6 * weight for name, weight in weights.items()},
        factor_exposures=loadings,
        factor_covariance=covariance,
        specific_variance=specific,
        top=5,
        title="Book",
        subtitle="Demo book",
        disclaimer="For internal use.",
    )


def _headings(document: Document, options: ReportOptions | None = None) -> list[str]:
    return [slide.heading for slide in _slides(document, options)]


def test_a_tear_sheet_is_a_title_slide_then_one_slide_per_block() -> None:
    assert _headings(_tear_sheet()) == TEAR_SHEET_SLIDES


def test_a_tear_sheet_with_short_tables_has_no_continued_slide_at_the_default_rows() -> None:
    headings = _headings(_tear_sheet(), ReportOptions(slide_rows=12))
    assert not any("(continued)" in heading for heading in headings)


def test_a_tear_sheet_at_four_rows_continues_its_long_tables() -> None:
    headings = _headings(_tear_sheet(), ReportOptions(slide_rows=4))

    assert headings == [
        "Macro: tear sheet",
        "Headline metrics",
        "Headline metrics (continued)",
        "Returns by horizon",
        "Monthly returns",
        "Deepest drawdowns",
        "Deepest drawdowns (continued)",
        "Distribution and Sharpe confidence",
        "Distribution and Sharpe confidence (continued)",
        "Distribution and Sharpe confidence (continued)",
        "Growth of 1",
        "Drawdown from peak",
        "Rolling one-year Sharpe",
        "Data notes and conventions",
    ]


def test_the_continued_pieces_of_a_table_carry_its_rows_in_order_and_its_header() -> None:
    document = _tear_sheet()
    original = next(b for b in document.blocks if isinstance(b, TableBlock) and len(b.rows) == 10)
    slides = _slides(document, ReportOptions(slide_rows=4))
    pieces = [
        slide.block
        for slide in slides
        if isinstance(slide.block, TableBlock) and slide.block.title == original.title
    ]

    assert [len(piece.rows) for piece in pieces] == [4, 4, 2]
    assert all(piece.columns == original.columns for piece in pieces)
    assert [row for piece in pieces for row in piece.rows] == original.rows


def test_the_risk_report_is_one_slide_per_section_and_the_footer_is_on_the_last() -> None:
    document = _risk_report()
    slides = _slides(document)

    assert [slide.heading for slide in slides] == RISK_REPORT_SLIDES
    assert [slide.footer for slide in slides] == [""] * (len(slides) - 1) + ["For internal use."]
    assert slides[0].block is None  # the title slide shows no block
    for slide, block in zip(slides[1:], document.blocks, strict=True):
        assert slide.block is block  # each section's own block, not a copy or another one


def test_a_risk_report_at_three_rows_continues_each_table_longer_than_three_rows() -> None:
    headings = _headings(_risk_report(), ReportOptions(slide_rows=3))

    assert headings.count("Historical stress") == 1
    assert headings.count("Historical stress (continued)") == 3  # 12 rows in threes: 4 pieces
    assert headings[0] == "Book"
    assert headings[-1] == "Correlation (continued)"  # 5 rows: 3 and 2


def test_numbered_headings_carry_into_the_continued_pieces() -> None:
    rows = [[str(number), 0.1] for number in range(5)]
    table = TableBlock("Returns", [Column("Period", "text"), Column("Fund")], rows)
    options = ReportOptions(slide_rows=2, numbered=True)
    headings = _headings(Document("Fund", blocks=[table]), options)

    continued = "Table 1. Returns (continued)"
    assert headings == ["Fund", "Table 1. Returns", continued, continued]


def test_a_note_and_the_row_kinds_stay_with_their_rows_when_a_table_is_split() -> None:
    table = TableBlock(
        "Metrics",
        [Column("Metric", "text"), Column("Fund", "number")],
        [["a", 1.0], ["b", 2.0], ["c", 3.0]],
        note="Net of fees.",
        row_kinds=["ratio", "number", "percent"],
    )
    slides = _slides(Document("F", blocks=[table]), ReportOptions(slide_rows=2))
    pieces = [slide.block for slide in slides[1:]]
    assert all(isinstance(piece, TableBlock) for piece in pieces)
    shown = [piece for piece in pieces if isinstance(piece, TableBlock)]

    assert [piece.note for piece in shown] == ["", "Net of fees."]  # the note is on the last piece
    assert [piece.row_kinds for piece in shown] == [["ratio", "number"], ["percent"]]


def test_groups_callouts_text_and_tile_tables_are_never_split() -> None:
    tiles = TableBlock(
        "Headline",
        [Column("Return", "percent"), Column("Volatility", "percent")],
        [[0.1, 0.2], [0.01, -0.01]],
        display="tiles",
    )
    group = GroupBlock("Views", [TextBlock("A", ["one", "two", "three"])], arrange="tabs")
    document = Document(
        "Fund",
        blocks=[tiles, group, CalloutBlock("Data", ["Short."]), TextBlock("Notes", ["x"] * 9)],
    )

    slides = _slides(document, ReportOptions(slide_rows=1))

    assert [slide.heading for slide in slides] == ["Fund", "Headline", "Views", "Data", "Notes"]


def test_the_footer_is_on_the_last_slide_only_and_a_title_slide_can_be_the_last() -> None:
    document = Document(
        "Fund",
        blocks=[TableBlock("T", [Column("A")], [[1.0], [2.0], [3.0]])],
        footer="Past performance is not a guide.",
    )
    slides = _slides(document, ReportOptions(slide_rows=1))

    assert [slide.footer for slide in slides] == ["", "", "", "Past performance is not a guide."]
    piece = TableBlock("T", [Column("A")], [[1.0]])  # one row a piece: equal to the split rows
    assert [slide.block for slide in slides] == [
        None,
        piece,
        replace(piece, rows=[[2.0]]),
        replace(piece, rows=[[3.0]]),
    ]
    empty = _slides(Document("Empty", footer="Only the title."))
    assert [(slide.heading, slide.block, slide.footer) for slide in empty] == [
        ("Empty", None, "Only the title.")
    ]
