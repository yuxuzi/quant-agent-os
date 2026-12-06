"""Tile tables: headline numbers as tiles in HTML, the table everywhere else, and tile shapes that
are refused by name."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_toolbox_report_golden import _normalise

from quant_toolbox.report import (
    Column,
    Document,
    TableBlock,
    render_html,
    render_markdown,
    to_dict,
    write_report,
)

GOLDEN = Path(__file__).parent / "golden" / "reports"


def tiles() -> TableBlock:
    """Three headline tiles, the first two with a comparison: the second negative, the third
    missing."""
    return TableBlock(
        "Headline",
        [Column("Return"), Column("Volatility"), Column("Max drawdown")],
        [[0.1234, 0.056, -0.2], [0.0123, -0.004, None]],
        display="tiles",
        row_kinds=["percent", "percent"],
    )


def test_a_tile_table_has_one_or_two_rows_of_one_value_per_tile() -> None:
    TableBlock("One", [Column("A")], [[1.0]], display="tiles")
    TableBlock("Two", [Column("A")], [[1.0], [0.1]], display="tiles")

    with pytest.raises(ValueError, match="one row of values"):
        TableBlock("Three", [Column("A")], [[1.0], [0.1], [0.2]], display="tiles")
    with pytest.raises(ValueError, match="one row of values"):
        TableBlock("None", [Column("A")], [], display="tiles")
    with pytest.raises(ValueError, match="one value per tile"):
        TableBlock("Wide", [Column("A"), Column("B")], [[1.0]], display="tiles")
    with pytest.raises(ValueError, match="display is one of table, tiles"):
        TableBlock("Odd", [Column("A")], [[1.0]], display="cards")


def test_html_draws_tiles_with_comparisons_coloured_by_sign() -> None:
    html = render_html(Document("Fund", blocks=[tiles()]))

    assert '<div class="tiles">' in html
    assert '<div class="tile-label">Return</div><div class="tile-value">12.34%</div>' in html
    assert '<div class="tile-compare gain">1.23%</div>' in html
    assert '<div class="tile-compare loss">-0.40%</div>' in html
    assert '<div class="tile-compare">n/a</div>' in html  # a missing comparison
    assert "<table" not in html  # the tiles stand in for the table
    assert ".tile-compare.loss" in html  # the tile style rides along only with tiles


def test_a_tile_table_without_a_comparison_has_no_comparison_line() -> None:
    block = TableBlock("Headline", [Column("Return")], [[0.1]], display="tiles")
    html = render_html(Document("Fund", blocks=[block]))

    assert 'class="tile-compare' not in html


def test_markdown_pdf_and_excel_show_the_table_and_json_says_so() -> None:
    document = Document("Fund", blocks=[tiles()])
    markdown = render_markdown(document)

    assert "| Return | Volatility | Max drawdown |" in markdown
    assert "| 12.34% | 5.60% | -20.00% |" in markdown
    data = to_dict(document)["blocks"][0]
    assert data["display"] == "tiles"
    assert data["rows"] == [[0.1234, 0.056, -0.2], [0.0123, -0.004, None]]
    plain = to_dict(Document("Fund", blocks=[TableBlock("T", [Column("A")], [[1.0]])]))
    assert "display" not in plain["blocks"][0]
    json.dumps(data)


def test_pdf_and_excel_write_a_tile_table(tmp_path: Path) -> None:
    pytest.importorskip("fpdf")
    pytest.importorskip("openpyxl")
    document = Document("Fund", blocks=[tiles()])

    assert write_report(document, tmp_path / "f.pdf").read_bytes().startswith(b"%PDF")
    assert write_report(document, tmp_path / "f.xlsx").stat().st_size > 0


def test_a_page_without_tiles_has_no_tile_style() -> None:
    html = render_html(Document("Fund", blocks=[TableBlock("T", [Column("A")], [[1.0]])]))

    assert ".tiles {" not in html


def test_the_tiles_page_is_unchanged() -> None:
    html = render_html(Document("Fund", blocks=[tiles()]))

    assert _normalise(html) == (GOLDEN / "tiles.html").read_text(encoding="utf-8")


def test_the_tile_style_is_one_block_of_css_with_no_script() -> None:
    html = render_html(Document("Fund", blocks=[tiles()]))

    assert "<script" not in html
    assert re.search(r"\.tile-value \{", html)
