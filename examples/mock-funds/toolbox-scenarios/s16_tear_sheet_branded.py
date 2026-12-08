"""IR lead at Pendle Global Macro: a branded tear sheet as HTML, Markdown, and Quarto.

Quirks: a logo file, and a fund name with < & > in it. Every name and number is generated.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
from _harness import Outcome

from quant_toolbox.performance import analyze
from quant_toolbox.report import (
    HEADLINE,
    REPORT_FORMATS,
    TEAR_SHEET_SECTIONS,
    Document,
    ReportOptions,
    TableBlock,
    tear_sheet,
    write_report,
)

NAME = "Pendle <Macro> & Co"
# A 1x1 PNG: the toolbox checks the logo's suffix and that the file exists, then embeds its bytes.
LOGO = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63"
    "f8cfc0f01f0005000201a5f1d6e10000000049454e44ae426082"
)


def _month_ends(count: int) -> list[dt.date]:
    """Month-end dates from July 2018, one per month."""
    days: list[dt.date] = []
    year, month = 2018, 7
    for _ in range(count):
        nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
        days.append(nxt - dt.timedelta(days=1))
        year, month = nxt.year, nxt.month
    return days


def _table(document: Document, title: str) -> TableBlock:
    """The table block with that title; a missing one is a failed scenario, not a silent pass."""
    for block in document.blocks:
        if isinstance(block, TableBlock) and block.title == title:
            return block
    raise LookupError(f"no table titled {title!r} in the tear sheet")


def _num(cell: object) -> float:
    """A table cell that must hold a number."""
    if not isinstance(cell, int | float):
        raise TypeError(f"expected a number in the table, got {cell!r}")
    return float(cell)


def run(out: Path) -> Outcome:
    """Branded tear sheet: headline figures, three formats, refusals."""
    rng = np.random.default_rng(16)
    o = Outcome()
    dates = _month_ends(96)
    fund = rng.normal(0.006, 0.03, 96)
    bench = rng.normal(0.005, 0.04, 96)
    logo = out / "pendle_logo.png"
    logo.write_bytes(LOGO)

    o.finding(
        "no Document.table(title) lookup: _table() above is 7 hand-written lines, and every "
        "report scenario (s16, s17, s20) needs one"
    )
    doc = tear_sheet(
        dates,
        fund,
        12,
        name=NAME,
        benchmark=bench,
        benchmark_name="Index",
        title="Pendle Global Macro: tear sheet",
    )
    analysis = analyze(dates, fund, 12, benchmark=bench)

    # Headline figures: the rows follow HEADLINE's order, each equal to analyze's figure.
    headline = _table(doc, "Headline metrics")
    keys = [key for key in HEADLINE if key in analysis.metrics]
    o.true(
        "headline has one row per standard metric",
        len(headline.rows) == len(keys),
        f"{len(headline.rows)} rows, {len(keys)} metrics",
    )
    for key, row in zip(keys, headline.rows, strict=True):
        o.close(f"headline {key}", _num(row[1]), analysis.metrics[key])
    # Numpy-only check of the geometric annual return (the convention analyze documents).
    growth = float(np.prod(1.0 + fund))
    o.close("annualized_return", analysis.metrics["annualized_return"], growth ** (12 / 96) - 1)

    html = out / "pendle.html"
    md = out / "pendle.md"
    qmd = out / "pendle.qmd"
    options = ReportOptions(logo=str(logo), accent="#0a5c36", toc=True)
    write_report(doc, html, options=options)
    write_report(doc, md, options=ReportOptions(markdown_charts="files"))
    write_report(doc, qmd)
    o.files += [html, md, qmd]
    for path in (html, md, qmd):
        o.true(f"written {path.name}", path.is_file(), str(path.is_file()))
    page = html.read_text(encoding="utf-8")
    o.true("html escapes the fund name", "Pendle &lt;Macro&gt; &amp; Co" in page)
    o.true("html has no raw <Macro> tag", "<Macro>" not in page)
    o.true("logo embedded in html", "data:image/png;base64," in page)
    o.true("headline table in html", "Headline metrics" in page)
    # Chart folders: one per file, named by its suffix, so fund.md and fund.qmd never share.
    md_dir = out / "pendle_md_files"
    qmd_dir = out / "pendle_qmd_files"
    md_svgs = sorted(md_dir.glob("*.svg")) if md_dir.is_dir() else []
    o.true("md chart folder has one svg per chart", len(md_svgs) >= 2, f"{len(md_svgs)} svg")
    o.true("qmd chart folder is its own", qmd_dir.is_dir() and qmd_dir != md_dir)
    qmd_text = qmd.read_text(encoding="utf-8")
    o.true("qmd has YAML front matter", qmd_text.startswith("---"))
    o.true("qmd links its chart folder", "pendle_qmd_files/" in qmd_text)
    o.true("md links its chart folder", "pendle_md_files/" in md.read_text(encoding="utf-8"))

    o.true("section list is the default order", TEAR_SHEET_SECTIONS[0] == "warnings")
    o.true("REPORT_FORMATS names .qmd", ".qmd" in REPORT_FORMATS)

    o.refuses(
        "unknown section",
        lambda: tear_sheet(dates, fund, 12, sections=["bogus"]),
        (ValueError,),
        mentions="bogus",
    )
    o.refuses(
        "interactive charts for qmd",
        lambda: write_report(doc, out / "x.qmd", charts="interactive"),
        (ValueError,),
        mentions="qmd",
    )
    o.refuses(
        "logo that is not a file",
        lambda: write_report(
            doc, out / "y.html", options=ReportOptions(logo=str(out / "none.png"))
        ),
        (ValueError,),
        mentions="none.png",
    )
    return o
