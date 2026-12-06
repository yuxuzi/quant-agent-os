"""Opt-in: render a tear sheet's ``.qmd`` with the ``quarto`` program to HTML, Typst PDF, and
reveal.js, with no edits. It runs only when ``quarto`` is on PATH and ``QUANT_TOOLBOX_QUARTO_SMOKE``
is ``1``; default CI never runs it. The toolbox itself never starts Quarto. This test does, with
``subprocess``, because it checks the program's output."""

from __future__ import annotations

import datetime as dt
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from quant_toolbox.report import ReportOptions, tear_sheet, write_report

QUARTO = shutil.which("quarto")
pytestmark = pytest.mark.skipif(
    QUARTO is None or os.environ.get("QUANT_TOOLBOX_QUARTO_SMOKE") != "1",
    reason="opt-in: needs quarto on PATH and QUANT_TOOLBOX_QUARTO_SMOKE=1",
)
TITLE = 'Fund: "Q1" report'  # a colon and quotes: the front matter must still parse


def _tear_sheet_qmd(folder: Path, options: ReportOptions) -> Path:
    """A tear sheet written as a .qmd in ``folder``, from synthetic returns."""
    pytest.importorskip("pygal")  # the charts extra
    returns = [0.0004 + 0.01 * ((index * 37) % 11 - 5) / 5 for index in range(260)]
    dates = [dt.date(2023, 1, 2) + dt.timedelta(days=index) for index in range(260)]
    document = tear_sheet(dates, returns, 252, name="Smoke fund", title=TITLE)
    return write_report(document, folder / "fund.qmd", options=options)


def _render(qmd: Path, to: str) -> subprocess.CompletedProcess[str]:
    assert QUARTO is not None
    return subprocess.run(
        [QUARTO, "render", qmd.name, "--to", to],
        cwd=qmd.parent,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


def test_a_tear_sheet_renders_to_html(tmp_path: Path) -> None:
    qmd = _tear_sheet_qmd(tmp_path / "html", ReportOptions(numbered=True, toc=True))
    result = _render(qmd, "html")

    assert result.returncode == 0, result.stderr
    page = (qmd.parent / "fund.html").read_text(encoding="utf-8")
    assert "Figure" in page and "<img" in page
    assert "Smoke fund" in page and "Q1" in page  # the title, quotes and all, survived


def test_a_tear_sheet_renders_to_typst_pdf(tmp_path: Path) -> None:
    qmd = _tear_sheet_qmd(tmp_path / "typst", ReportOptions(numbered=True))
    result = _render(qmd, "typst")

    assert result.returncode == 0, result.stderr
    assert (qmd.parent / "fund.pdf").read_bytes().startswith(b"%PDF")


def test_a_tear_sheet_renders_to_a_revealjs_deck(tmp_path: Path) -> None:
    qmd = _tear_sheet_qmd(tmp_path / "deck", ReportOptions(layout="slides", numbered=True))
    result = _render(qmd, "revealjs")

    assert result.returncode == 0, result.stderr
    deck = (qmd.parent / "fund.html").read_text(encoding="utf-8")
    assert "reveal" in deck.lower() and "<img" in deck
