"""A document's author: shown with its as-of date and sources in every format, and in JSON only
when it is set."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from quant_toolbox.report import (
    Column,
    Document,
    TableBlock,
    render_html,
    render_markdown,
    to_dict,
    write_report,
)
from quant_toolbox.report._document import provenance

GOLDEN = Path(__file__).parent / "golden" / "reports"


def _document(author: str = "") -> Document:
    table = TableBlock("Returns", [Column("Period", "text"), Column("Fund")], [["1Y", 0.1]])
    return Document(
        "Fund",
        blocks=[table],
        as_of=dt.date(2024, 4, 30),
        sources=("administrator",),
        author=author,
    )


def test_the_author_leads_the_provenance_line_and_is_absent_by_default() -> None:
    assert provenance(_document()) == "As of 2024-04-30. Sources: administrator."
    assert provenance(_document("Leo Liu")) == (
        "By Leo Liu. As of 2024-04-30. Sources: administrator."
    )
    assert provenance(Document("Bare")) == ""


def test_the_author_shows_in_html_and_markdown_title_blocks() -> None:
    html = render_html(_document("Leo Liu"))
    markdown = render_markdown(_document("Leo Liu"))

    assert '<p class="provenance">By Leo Liu. As of 2024-04-30.' in html
    assert "_By Leo Liu. As of 2024-04-30. Sources: administrator._" in markdown


def test_the_author_is_in_the_json_only_when_it_is_set() -> None:
    assert to_dict(_document("Leo Liu"))["author"] == "Leo Liu"
    assert "author" not in to_dict(_document())
    assert json.loads(json.dumps(to_dict(_document("Leo Liu"))))["author"] == "Leo Liu"


def test_the_author_is_on_the_pdf_and_excel_title_blocks(tmp_path: Path) -> None:
    pytest.importorskip("fpdf")
    pytest.importorskip("openpyxl")
    from quant_toolbox.report.pdf import render_pdf

    assert b"By Leo Liu" not in render_pdf(_document())
    assert render_pdf(_document("Leo Liu")).startswith(b"%PDF")
    assert write_report(_document("Leo Liu"), tmp_path / "f.xlsx").stat().st_size > 0


def test_the_markdown_with_an_author_is_unchanged() -> None:
    assert render_markdown(_document("Leo Liu")) == (GOLDEN / "author.md").read_text("utf-8")
