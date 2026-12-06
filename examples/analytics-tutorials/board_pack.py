"""Harwick Vale's quarterly board pack: the flagship's tear sheet and the book's risk report,
in the firm's house style, as a web page, a PDF, and a slide deck.

Tutorial 6 asks an AI coding assistant to write a script like this one; this is the reference
answer to compare with. It computes everything with Quant Toolbox on the files in `data/`, the
same library the analytics tools use, and writes only into the folder it is given:

    uv run python examples/analytics-tutorials/board_pack.py [FOLDER]   # default: ./board-pack

The house style is `brand/report.toml` in the folder you run it from, as tutorial 6 copies it into
the desk, or this folder's `brand/report.toml` when there is none.

It needs the toolbox's `charts` and `pdf` extras, which the tutorials' setup installs (the
`analytics` extra brings `charts`).
"""

from __future__ import annotations

import csv
import dataclasses
import sys
from pathlib import Path

from quant_toolbox.data import load_csv
from quant_toolbox.report import ReportOptions, risk_report, tear_sheet, write_report

HERE = Path(__file__).parent
DATA = HERE / "data"
GROUPS = {
    "us_large": "Equity",
    "us_tech": "Equity",
    "europe": "Equity",
    "japan": "Equity",
    "em": "Equity",
    "treasuries": "Rates",
    "ig_credit": "Credit",
    "hy_credit": "Credit",
    "gold": "Real assets",
    "trend": "Diversifiers",
}
AUTHOR = "Harwick Vale Capital, Risk and Performance"
DISCLAIMER = "Fictional fund and generated data, for a tutorial. Not a track record or advice."


def weights() -> dict[str, float]:
    """Today's book, one row per sleeve, as the risk system exports it."""
    with (DATA / "book_weights.csv").open(newline="", encoding="utf-8") as handle:
        return {row["sleeve"]: float(row["weight"]) for row in csv.DictReader(handle)}


def house_style() -> Path:
    """The house style in the current folder, as tutorial 6 copies it, or Harwick Vale's."""
    local = Path("brand") / "report.toml"
    return local if local.is_file() else HERE / "brand" / "report.toml"


def main(folder: Path) -> list[Path]:
    """Write the pack into folder and return the files written."""
    options = ReportOptions.load(house_style())
    fund = load_csv(DATA / "flagship.csv")
    sheet = tear_sheet(
        fund.dates,
        fund.column("flagship"),
        252,
        name="Harwick Vale Flagship",
        benchmark=fund.column("benchmark"),
        benchmark_name="60/40 benchmark",
        title="Harwick Vale Flagship: quarterly review",
        sections=("tiles", "warnings", "returns", "benchmark", "equity", "drawdowns", "monthly"),
    )
    sheet = dataclasses.replace(sheet, author=AUTHOR, footer=DISCLAIMER)

    assets = load_csv(DATA / "book_assets.csv")
    risk = risk_report(
        weights=weights(),
        dates=assets.dates,
        asset_returns={name: assets.column(name) for name in assets.columns},
        periods_per_year=252,
        groups=GROUPS,
        title="Harwick Vale Flagship: risk",
        subtitle="Today's book over the history of its sleeves",
        disclaimer=DISCLAIMER,
    )
    risk = dataclasses.replace(risk, author=AUTHOR)

    deck = dataclasses.replace(options, layout="slides")
    return [
        write_report(sheet, folder / "tear_sheet.html", options=options),
        write_report(sheet, folder / "tear_sheet.pdf", options=options),
        write_report(risk, folder / "risk_report.html", options=options),
        write_report(sheet, folder / "board_deck.html", options=deck),
        write_report(sheet, folder / "board_deck.pdf", options=deck),
    ]


if __name__ == "__main__":
    for path in main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("board-pack")):
        print(f"wrote {path}")
