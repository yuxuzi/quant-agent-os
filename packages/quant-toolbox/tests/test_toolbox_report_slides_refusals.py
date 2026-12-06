"""What refuses a deck. A slides layout is never dropped quietly: a format that cannot be a deck
says so by name, before it writes a file. A ``.qmd`` is a deck (Quarto's reveal.js), so it is
written.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_toolbox_report_slides_html import deck_fixture

from quant_toolbox.report import ReportOptions, render_markdown, write_report

DECK = ReportOptions(layout="slides")


@pytest.mark.parametrize("suffix", [".md", ".json", ".xlsx"])
def test_a_deck_is_refused_for_a_format_that_is_not_one_and_no_file_is_made(
    tmp_path: Path, suffix: str
) -> None:
    with pytest.raises(ValueError, match=rf"{suffix} is not one.*\.html or \.pdf"):
        write_report(deck_fixture(), tmp_path / f"deck{suffix}", options=DECK)
    assert not (tmp_path / f"deck{suffix}").exists()


def test_markdown_refuses_a_deck_when_it_is_called_directly() -> None:
    with pytest.raises(ValueError, match=r"\.md is not one"):
        render_markdown(deck_fixture(), options=DECK)


def test_a_deck_is_not_refused_for_html_or_pdf(tmp_path: Path) -> None:
    pytest.importorskip("pygal")
    pytest.importorskip("fpdf")
    html = write_report(deck_fixture(), tmp_path / "deck.html", options=DECK)
    pdf = write_report(deck_fixture(), tmp_path / "deck.pdf", options=DECK)

    assert html.read_text(encoding="utf-8").startswith("<!doctype html>")
    assert pdf.read_bytes().startswith(b"%PDF")
