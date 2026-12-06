"""Write one HTML report with options (headline tiles, a columns group, and a tabs group), the same
document as a deck of slides, and the same document as a Quarto ``.qmd``.

The data is synthetic, from numpy's random generator with a fixed seed. The charts need the
``charts`` extra (pygal), so run the example with it:

    cd packages/quant-toolbox
    uv run --extra charts python examples/report_options.py [output-folder]

The folder (``report_out`` by default, in the current directory, as before) gets ``report.html``,
``deck.html`` (the same document with ``layout="slides"``), ``report.qmd`` with its charts in
``report_files/`` and a ``_brand.yml`` for the theme, and ``report.toml`` with the options in it. A
PDF deck is one more ``write_report`` call to ``deck.pdf``, which needs the ``pdf`` extra. To make
the Quarto formats, run ``quarto render report_out/report.qmd`` (or ``--to typst``); the toolbox
does not run Quarto.
Without the charts extra, the table-only parts of a document still render with numpy alone, but
`render_html` draws a chart with pygal and so raises `MissingExtraError`, naming the extra.
"""

from __future__ import annotations

import datetime as dt
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

from quant_toolbox import performance
from quant_toolbox.data import dump_config
from quant_toolbox.report import (
    Column,
    Document,
    GroupBlock,
    ReportOptions,
    TableBlock,
    equity_curve,
    monthly_table,
    underwater_chart,
    write_report,
)


def build(seed: int = 7) -> tuple[Document, list[dt.date], np.ndarray]:
    """The document, its dates, and its fund returns, from synthetic daily returns."""
    rng = np.random.default_rng(seed)
    start = dt.date(2024, 1, 1)
    days = [start + dt.timedelta(days=offset) for offset in range(504)]
    fund = rng.normal(0.0004, 0.01, len(days))
    index = rng.normal(0.0003, 0.011, len(days))
    metrics = performance.analyze(days, fund, 252, benchmark=index).metrics

    headline = TableBlock(
        "Headline numbers",
        [
            Column("Annualized return", "percent"),
            Column("Annualized volatility", "percent"),
            Column("Sharpe ratio", "ratio"),
            Column("Max drawdown", "percent"),
        ],
        [
            [
                metrics["annualized_return"],
                metrics["annualized_volatility"],
                metrics["sharpe_ratio"],
                metrics["max_drawdown"],
            ]
        ],
        display="tiles",
    )
    growth = GroupBlock(
        "Growth and risk",
        [
            equity_curve(days, {"Fund": fund, "Index": index}, title="Growth of 1"),
            underwater_chart(days, {"Fund": fund}),
        ],
        arrange="columns",
        columns=2,
    )
    views = GroupBlock(
        "Views",
        [
            monthly_table(days, fund, title="Monthly returns"),
            equity_curve(days, {"Fund": fund}, title="Growth of 1, fund only"),
        ],
        arrange="tabs",
    )
    document = Document(
        "Synthetic fund: report options",
        subtitle="Options in code and in report.toml; the data is synthetic",
        blocks=[headline, growth, views],
        footer="Synthetic data for an example. Not a track record.",
        as_of=days[-1],
        sources=("numpy random generator, seed 7",),
        author="quant-toolbox example",
    )
    return document, days, fund


def main(folder: Path) -> Path:
    """Write ``report.html``, ``deck.html``, ``report.qmd``, and ``report.toml`` into ``folder``;
    return the path of the report's HTML."""
    document, _, _ = build()
    options = ReportOptions(
        accent="#0b3d91",
        colours=("#0b3d91", "#c8102e", "#6b7280"),
        numbered=True,
        toc=True,
    )
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.toml").write_text(dump_config(options, "Report options"), encoding="utf-8")
    assert ReportOptions.load(folder / "report.toml") == options  # the file reads back unchanged
    write_report(document, folder / "deck.html", options=replace(options, layout="slides"))
    write_report(document, folder / "report.qmd", options=options)
    return write_report(document, folder / "report.html", options=options)


if __name__ == "__main__":
    target = main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("report_out"))
    print(f"wrote {target}, the deck and report.qmd beside it")
