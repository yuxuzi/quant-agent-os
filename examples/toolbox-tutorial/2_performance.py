"""Chapter 2: performance, its conventions, and whether a Sharpe ratio is skill or luck.

Run from the repository root (see docs/tutorials/toolbox/README.md):

    uv run python examples/toolbox-tutorial/2_performance.py
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from quant_toolbox.data import load_csv
from quant_toolbox.performance import (
    analyze,
    calendar_years,
    deflated_sharpe_ratio,
    max_drawdown,
    minimum_track_record,
    probabilistic_sharpe_ratio,
    rolling_sharpe,
    sharpe_ratio,
)

DATA = Path(__file__).resolve().parents[1] / "analytics-tutorials" / "data"


def main() -> None:
    """Print the flagship's analysis, then compare two managers' monthly records."""
    fund = load_csv(DATA / "flagship.csv")
    flagship, benchmark = fund.column("flagship"), fund.column("benchmark")

    # 1. One function gives every measure, typed and JSON-safe.
    result = analyze(fund.dates, flagship, 252, benchmark=benchmark)
    m, b, s = result.metrics, result.benchmark or {}, result.sharpe_inference
    print(f"as of {result.as_of}, {result.observations} days")
    print(f"  return {m['annualized_return']:.2%}  volatility {m['annualized_volatility']:.2%}")
    print(f"  Sharpe {m['sharpe_ratio']:.2f}  Sortino {m['sortino_ratio']:.2f}")
    print(f"  max drawdown {m['max_drawdown']:.2%}  95% one-day VaR {m['value_at_risk']:.2%}")
    print(
        f"  alpha {b['alpha']:.2%}  beta {b['beta']:.2f}  "
        f"information ratio {b['information_ratio']:.2f}"
    )
    print(f"  up capture {b['up_capture']:.0%}  down capture {b['down_capture']:.0%}")
    print(
        f"  Sharpe standard error {s['standard_error']:.2f}, "
        f"probability it is above zero {s['probabilistic_sharpe_ratio']:.1%}"
    )

    # 2. Every number says how it was computed.
    print("conventions:")
    for name in ("sharpe_ratio", "max_drawdown", "value_at_risk"):
        print(f"  {name}: {result.conventions[name]}")

    # 3. The episodes behind the maximum drawdown, and the calendar years.
    print("worst drawdowns:")
    for episode in result.drawdowns[:3]:
        print(
            f"  {episode.depth:.1%} from {episode.peak} to {episode.trough}, "
            f"recovered {episode.recovered or 'not yet'}"
        )
    years = calendar_years(fund.dates, flagship)
    print("years: " + ", ".join(f"{year} {value:+.1%}" for year, value in years.items()))
    rolling = rolling_sharpe(flagship, 252, 252)
    print(f"rolling one-year Sharpe: from {np.nanmin(rolling):.2f} to {np.nanmax(rolling):.2f}")

    # 4. Undefined is NaN, never a guess.
    print(f"Sharpe of three flat days: {sharpe_ratio([0.0, 0.0, 0.0], 252)}")

    # 5. Two managers: a short brilliant record against a long ordinary one.
    orrin = load_csv(DATA / "orrin_returns.csv").column("orrin")
    monthly = load_csv(DATA / "flagship_monthly.csv").column("flagship")
    print("\nmanager   months  Sharpe  P(SR>0)  months needed  max drawdown")
    for name, series in (("Orrin", orrin), ("Flagship", monthly)):
        print(
            f"{name:<9} {len(series):>6}  {sharpe_ratio(series, 12):>6.2f}  "
            f"{probabilistic_sharpe_ratio(series, 12):>7.1%}  "
            f"{minimum_track_record(series, 12, benchmark_sharpe=0.5):>13.0f}  "
            f"{max_drawdown(series):>12.1%}"
        )

    # 6. The best of many backtests looks good by chance: deflate it for the number of trials.
    for trials in (2, 10, 100):
        deflated = deflated_sharpe_ratio(orrin, 12, trials=trials, trial_sharpe_variance=0.25)
        print(
            f"Orrin, best of {trials:>3} tried strategies: "
            f"deflated Sharpe probability {deflated:.1%}"
        )


if __name__ == "__main__":
    main()
