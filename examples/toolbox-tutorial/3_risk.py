"""Chapter 3: what drives a book's risk, how it would have done in past crises, and a what-if.

Run from the repository root (see docs/tutorials/toolbox/README.md):

    uv run python examples/toolbox-tutorial/3_risk.py
"""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

from quant_toolbox.data import load_csv
from quant_toolbox.risk import (
    correlation_summary,
    euler_contributions,
    ewma_covariance,
    expected_shortfall_contributions,
    exposures,
    factor_exposures,
    historical_stress,
    liquidity,
    pv01,
    style_regression,
    volatility_contributions,
)

DATA = Path(__file__).resolve().parents[1] / "analytics-tutorials" / "data"
EQUITY = ("us_large", "us_tech", "europe", "japan", "em")


def book_weights() -> dict[str, float]:
    """Today's weight per sleeve, as the risk system exports it."""
    with (DATA / "book_weights.csv").open(newline="", encoding="utf-8") as handle:
        return {row["sleeve"]: float(row["weight"]) for row in csv.DictReader(handle)}


def main() -> None:
    """Print the book's risk, its factors, its stress windows, a what-if, and its liquidity."""
    weights = book_weights()
    assets = load_csv(DATA / "book_assets.csv")
    factors = load_csv(DATA / "book_factors.csv")
    history = {name: assets.column(name).tolist() for name in assets.columns}
    vector = np.array([weights[name] for name in assets.columns])

    # 1. Concentration: how many positions the book really has.
    book = exposures(vector)
    print(
        f"gross {book.gross:.0%}, {book.positions} sleeves, "
        f"effective {book.effective_positions:.1f}"
    )

    # 2. Euler contributions: each sleeve's share of the book's volatility. They add up to 100%.
    risk = volatility_contributions(weights, history, 252)
    equity_weight = sum(weights[name] for name in EQUITY)
    equity_risk = sum(risk.contributions[name].percent or 0.0 for name in EQUITY)
    print(
        f"volatility {risk.volatility:.2%}, diversification ratio {risk.diversification_ratio:.2f}"
    )
    print(f"equity sleeves: {equity_weight:.0%} of capital, {equity_risk:.0%} of risk")
    print("sleeve       weight  share of risk")
    for name, part in sorted(risk.contributions.items(), key=lambda kv: -(kv[1].percent or 0)):
        print(f"  {name:<10} {part.weight:>6.0%}  {part.percent or 0:>12.1%}")

    # 3. The same split, with recent days weighted more, and in the tail instead of the middle.
    recent = euler_contributions(assets.columns, vector, ewma_covariance(assets.values, 252))
    tail = expected_shortfall_contributions(vector, assets.values)
    print(
        f"EWMA volatility {recent.volatility:.2%}; us_tech: "
        f"{recent.contributions['us_tech'].percent or 0:.1%} of EWMA risk, "
        f"{tail[assets.columns.index('us_tech')] / tail.sum():.1%} of expected shortfall"
    )

    # 4. Factors: what the book is exposed to, and how much of its variance they explain.
    breakdown = factor_exposures(
        weights, history, {f: factors.column(f).tolist() for f in factors.columns}
    )
    print("factor exposures: " + ", ".join(f"{f} {v:+.2f}" for f, v in breakdown.exposures.items()))
    print(f"  factors explain {breakdown.r_squared or 0:.1%} of the book's variance")

    # 5. Style regression of the fund's own returns, with Newey-West t-statistics.
    fund = load_csv(DATA / "flagship.csv")
    style = style_regression(
        fund.column("flagship"), {f: factors.column(f).tolist() for f in factors.columns}, 252
    )
    print(
        f"flagship style: alpha {style.alpha:.2%} a year (t {style.alpha_t_stat:.2f}), "
        f"R2 {style.r_squared:.2f}"
    )
    print(
        "  betas: "
        + ", ".join(f"{f} {b:+.2f} (t {style.t_stats[f]:.1f})" for f, b in style.betas.items())
    )

    # 6. Today's book over the named crisis windows its history covers.
    stress = historical_stress(vector, assets.dates, assets.values)
    print("historical stress:")
    for name, loss in stress.items():
        if loss is not None:
            print(f"  {name:<26} {loss:+.2%}")

    # 7. A what-if before anyone trades: move six points from us_tech into trend.
    proposed = dict(weights, us_tech=weights["us_tech"] - 0.06, trend=weights["trend"] + 0.06)
    after = volatility_contributions(proposed, history, 252)
    covid = historical_stress(
        np.array([proposed[name] for name in assets.columns]), assets.dates, assets.values
    )["COVID crash (2020)"]
    print(
        f"what-if: volatility {risk.volatility:.2%} -> {after.volatility:.2%}, "
        f"COVID crash {stress['COVID crash (2020)'] or 0:+.2%} -> {covid or 0:+.2%}"
    )

    # 8. Correlation, liquidity, and rates: the rest of a risk committee's questions.
    corr = correlation_summary(history)
    if corr.highest and corr.lowest:
        print(
            f"average correlation {corr.average:.2f}; highest {corr.highest[0]}/{corr.highest[1]} "
            f"{corr.highest[2]:.2f}; lowest {corr.lowest[0]}/{corr.lowest[1]} {corr.lowest[2]:.2f}"
        )
    aum = 500e6  # a fictional $500m fund, and each sleeve's average daily volume traded
    positions = {name: weight * aum for name, weight in weights.items()}
    adv = {
        "us_large": 5e9,
        "us_tech": 2e9,
        "europe": 8e8,
        "japan": 6e8,
        "em": 1e8,
        "treasuries": 2e10,
        "ig_credit": 3e8,
        "hy_credit": 4e7,
        "gold": 1e9,
        "trend": 5e8,
    }
    liquid = liquidity(positions, adv, participation=0.2)
    print(
        "liquidity: "
        + ", ".join(f"{bucket} {share:.0%}" for bucket, share in liquid.buckets.items() if share)
    )
    bond = pv01(
        [0.5, 1.0, 1.5, 2.0],
        [2.0, 2.0, 2.0, 102.0],
        [0.5, 1.0, 2.0, 5.0],
        [0.042, 0.040, 0.038, 0.037],
    )
    print(f"a two-year 4% bond per 100 face: PV01 {bond:.4f}")


if __name__ == "__main__":
    main()
