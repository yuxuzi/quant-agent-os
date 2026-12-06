"""Chapter 6: reports as data, written to every format in a house style.

Run from the repository root (see docs/tutorials/toolbox/README.md):

    uv run python examples/toolbox-tutorial/6_reports.py [FOLDER]

FOLDER defaults to ./toolbox-tutorial-out.
"""

from __future__ import annotations

import csv
import dataclasses
import sys
from pathlib import Path

import numpy as np

from quant_toolbox.data import load_csv
from quant_toolbox.report import (
    CalloutBlock,
    Document,
    GroupBlock,
    ReportOptions,
    TextBlock,
    contribution_table,
    equity_curve,
    factsheet,
    risk_report,
    stress_table,
    tear_sheet,
    write_report,
)
from quant_toolbox.risk import historical_stress, simulated_returns, volatility_contributions

EXAMPLES = Path(__file__).resolve().parents[1] / "analytics-tutorials"
DATA = EXAMPLES / "data"
DISCLAIMER = "Fictional fund and generated data, for a tutorial. Not a track record or advice."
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


def book_weights() -> dict[str, float]:
    """Today's weight per sleeve, as the risk system exports it."""
    with (DATA / "book_weights.csv").open(newline="", encoding="utf-8") as handle:
        return {row["sleeve"]: float(row["weight"]) for row in csv.DictReader(handle)}


def committee_memo(weights: dict[str, float], proposed: dict[str, float]) -> Document:
    """A report of our own: the sections we choose, our words labelled as interpretation."""
    assets = load_csv(DATA / "book_assets.csv")
    history = {name: assets.column(name).tolist() for name in assets.columns}

    def vector(book: dict[str, float]) -> np.ndarray:
        return np.array([book[name] for name in assets.columns])

    now = volatility_contributions(weights, history, 252)
    after = volatility_contributions(proposed, history, 252)
    return Document(
        "Proposal: six points from us_tech to trend",
        subtitle="For the risk committee",
        as_of=assets.dates[-1],
        sources=("book_assets.csv", "book_weights.csv"),
        author="Risk and Performance",
        footer=DISCLAIMER,
        blocks=[
            CalloutBlock(
                "Interpretation",
                [
                    f"Volatility falls from {now.volatility:.2%} to {after.volatility:.2%}.",
                    "The equity sleeves still carry most of the risk after the change.",
                ],
                level="info",
            ),
            equity_curve(
                assets.dates,
                {
                    "Today": simulated_returns(vector(weights), assets.values),
                    "Proposed": simulated_returns(vector(proposed), assets.values),
                },
                title="Both books over the sleeves' history",
            ),
            GroupBlock(
                "Risk today and proposed",
                [
                    contribution_table(now, top=5, title="Today"),
                    contribution_table(after, top=5, title="Proposed"),
                ],
                arrange="columns",
            ),
            stress_table(
                historical_stress(vector(proposed), assets.dates, assets.values),
                title="Proposed book in past crises",
            ),
            TextBlock("Not modelled", ["Trading costs of the change, and the sleeves' own fees."]),
        ],
    )


def main(out: Path) -> None:
    """Write the tear sheet, factsheet, risk report, memo, and deck into ``out``."""
    out.mkdir(parents=True, exist_ok=True)
    house = ReportOptions.load(EXAMPLES / "brand" / "report.toml")
    deck = dataclasses.replace(house, layout="slides")
    weights = book_weights()
    fund = load_csv(DATA / "flagship.csv")
    assets = load_csv(DATA / "book_assets.csv")

    sheet = tear_sheet(
        fund.dates,
        fund.column("flagship"),
        252,
        name="Harwick Vale Flagship",
        benchmark=fund.column("benchmark"),
        benchmark_name="60/40 benchmark",
    )
    monthly = factsheet(
        fund.dates,
        fund.column("flagship"),
        252,
        name="Harwick Vale Flagship",
        benchmark=fund.column("benchmark"),
        facts={"Strategy": "Multi-asset", "Launch": "2018-01-02", "Currency": "USD"},
        weights=weights,
        groups=GROUPS,
        disclaimer=DISCLAIMER,
    )
    risk = risk_report(
        weights=weights,
        dates=assets.dates,
        asset_returns={name: assets.column(name) for name in assets.columns},
        periods_per_year=252,
        groups=GROUPS,
        disclaimer=DISCLAIMER,
    )
    proposed = dict(weights, us_tech=weights["us_tech"] - 0.06, trend=weights["trend"] + 0.06)
    memo = committee_memo(weights, proposed)

    written = [
        [
            write_report(sheet, out / "tear_sheet.html", options=house),
            write_report(sheet, out / "tear_sheet.pdf", options=house),
            write_report(sheet, out / "tear_sheet.json"),  # the data; options do not change it
        ],
        [write_report(monthly, out / "factsheet.html", options=house)],
        [
            write_report(risk, out / "risk_report.html", options=house),
            write_report(risk, out / "risk_report.xlsx"),
        ],
        [
            write_report(memo, out / "memo.html", options=house),
            write_report(memo, out / "memo.md", options=house),
            write_report(memo, out / "memo_deck.html", options=deck),
            write_report(memo, out / "memo_deck.pdf", options=deck),
        ],
    ]
    for paths in written:
        print("wrote " + ", ".join(path.name for path in paths))
    print("tear sheet sections: " + ", ".join(block.title for block in sheet.blocks))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("toolbox-tutorial-out"))
