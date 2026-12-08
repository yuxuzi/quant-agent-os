"""Marketing at Quarrybank Income: a monthly factsheet and a risk report, as PDF and slides.

Quirks: monthly data, and a letter page (not the A4 default). Every name and number is generated.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
from _harness import Outcome

from quant_toolbox.report import (
    FACTSHEET_SECTIONS,
    RISK_REPORT_SECTIONS,
    Document,
    ReportOptions,
    TableBlock,
    factsheet,
    risk_report,
    write_report,
)
from quant_toolbox.report.pdf import write_pdf
from quant_toolbox.risk import volatility_contributions


def _month_ends(count: int) -> list[dt.date]:
    """Month-end dates, one per month, from January 2020."""
    days: list[dt.date] = []
    year, month = 2020, 1
    for _ in range(count):
        nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
        days.append(nxt - dt.timedelta(days=1))
        year, month = nxt.year, nxt.month
    return days


def _num(cell: object) -> float:
    """A table cell that must hold a number."""
    if not isinstance(cell, int | float):
        raise TypeError(f"expected a number in the table, got {cell!r}")
    return float(cell)


def _component_table(document: Document) -> TableBlock:
    """The Euler contribution table: the one with a 'Component' column."""
    for block in document.blocks:
        if isinstance(block, TableBlock) and any(c.name == "Component" for c in block.columns):
            return block
    raise LookupError("no contribution table in the risk report")


def run(out: Path) -> Outcome:
    """Factsheet and risk report as PDF (A4 and letter) and slides, with refusals."""
    rng = np.random.default_rng(17)
    o = Outcome()
    dates = _month_ends(60)
    fund = rng.normal(0.004, 0.02, 60)
    bench = rng.normal(0.003, 0.025, 60)

    sheet = factsheet(
        dates,
        fund,
        12,
        name="Quarrybank Income",
        benchmark=bench,
        benchmark_name="Gilts",
        weights={"Gilt 2030": 0.6, "Corp A": 0.3, "Cash": 0.1},
        groups={"Gilt 2030": "Gov", "Corp A": "Corp", "Cash": "Cash"},
        disclaimer="For professional investors only.",
    )
    letter = out / "factsheet_letter.pdf"
    a4 = out / "factsheet_a4.pdf"
    write_pdf(sheet, letter, options=ReportOptions(page="letter"))
    write_pdf(sheet, a4)
    o.files += [letter, a4]
    head = letter.read_bytes()
    o.true("factsheet PDF starts with %PDF", head.startswith(b"%PDF"), repr(head[:8]))
    o.true("letter page size in MediaBox", b"MediaBox [0 0 612 792]" in head)
    a4_head = a4.read_bytes()
    # A4 is 595.28 x 841.89 points in fpdf2, not 595 x 842.
    o.true("default page is A4", b"MediaBox [0 0 595.28 841.89]" in a4_head)

    # Risk report: a long/short book, daily returns, portfolio volatility checked by numpy.
    assets = ["Equity", "Rates", "Credit", "Macro"]
    weights = {"Equity": 0.5, "Rates": -0.3, "Credit": 0.4, "Macro": 0.1}
    days = [dt.date(2024, 1, 1) + dt.timedelta(days=i) for i in range(260)]
    returns = {name: rng.normal(0.0, 0.01 * (k + 1), 260) for k, name in enumerate(assets)}
    report = risk_report(
        weights=weights,
        dates=days,
        asset_returns={k: list(v) for k, v in returns.items()},
        periods_per_year=252,
        groups={"Equity": "Eq", "Rates": "Fixed", "Credit": "Fixed", "Macro": "Eq"},
    )
    matrix = np.column_stack([returns[name] for name in assets])
    w = np.array([weights[name] for name in assets])
    cov = np.cov(matrix, ddof=1, rowvar=False) * 252
    want_vol = float(np.sqrt(w @ cov @ w))
    breakdown = volatility_contributions(weights, {k: list(v) for k, v in returns.items()}, 252)
    o.close("risk volatility", breakdown.volatility, want_vol)
    component = _component_table(report)
    col = [c.name for c in component.columns].index("Component")
    total = sum(_num(row[col]) for row in component.rows)
    o.close("components sum to volatility in the report", total, want_vol)

    deck = out / "deck.pdf"
    write_report(report, deck, options=ReportOptions(layout="slides"))
    o.true("slides PDF starts with %PDF", deck.read_bytes().startswith(b"%PDF"))
    o.files.append(deck)

    o.true("sections are named", len(FACTSHEET_SECTIONS) > 0 and len(RISK_REPORT_SECTIONS) > 0)
    o.refuses(
        "page a3",
        lambda: write_pdf(sheet, out / "a3.pdf", options=ReportOptions(page="a3")),
        (ValueError,),
        mentions="page",
    )
    o.refuses(
        "unknown factsheet section",
        lambda: factsheet(dates, fund, 12, sections=["nope"]),
        (ValueError,),
        mentions="nope",
    )
    o.refuses(
        "unknown risk section",
        lambda: risk_report(
            weights=weights,
            dates=days,
            asset_returns={k: list(v) for k, v in returns.items()},
            periods_per_year=252,
            sections=["nope"],
        ),
        (ValueError,),
        mentions="nope",
    )
    return o
