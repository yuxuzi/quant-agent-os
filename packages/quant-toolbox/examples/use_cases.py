"""Eight deterministic, fictional investment-team use cases for Quant Toolbox.

Run from ``packages/quant-toolbox`` with ``uv run --with . python examples/use_cases.py``. The
samples are illustrations only: they are not investment advice and do not represent real funds.
"""

from __future__ import annotations

import datetime as dt

import numpy as np

from quant_toolbox.data import default_calendar
from quant_toolbox.performance import analyze

CASES = (
    ("Hedge fund equity long/short", 0.35, 0.010, 252),
    ("Global macro hedge fund", 0.25, 0.012, 252),
    ("Equity market-neutral / stat arb", 0.05, 0.006, 252),
    ("Credit opportunities fund", 0.45, 0.008, 252),
    ("Private equity NAV marks (quarterly)", 0.70, 0.035, 4),
    ("Venture capital vintage (quarterly)", 0.55, 0.060, 4),
    ("Private real estate fund", 0.30, 0.018, 12),
    ("Endowment / multi-asset portfolio", 0.60, 0.009, 252),
)


def main() -> None:
    """Generate repeatable mock returns and print comparable headline measures."""
    generator = np.random.default_rng(2026)
    count = 1512  # Six synthetic years: enough for 24 quarterly or 72 monthly observations.
    market = generator.normal(0.00025, 0.009, count)
    daily_dates = default_calendar().sessions_from(dt.date(2022, 1, 3), count)

    print("Mock use cases — synthetic data; not real fund results\n")
    for index, (name, beta, volatility, periods_per_year) in enumerate(CASES):
        if periods_per_year == 4:
            # Twenty-four quarterly observations; deliberately not an IRR calculation.
            returns = generator.normal(0.015 + index * 0.002, volatility, 24)
            benchmark = generator.normal(0.02, 0.04, 24)
            dates = [daily_dates[min(i * 63, count - 1)] for i in range(24)]
        elif periods_per_year == 12:
            monthly_market = market[::21][:72]
            returns = beta * monthly_market + generator.normal(0.001, volatility, 72)
            benchmark = monthly_market
            dates = [daily_dates[i * 21] for i in range(72)]
        else:
            returns = beta * market + generator.normal(0.00015 + index * 0.00001, volatility, count)
            benchmark = market
            dates = daily_dates
        result = analyze(dates, returns, periods_per_year, benchmark=benchmark)
        print(
            f"{name}: Sharpe={result.metrics['sharpe_ratio']:.2f}, "
            f"volatility={result.metrics['annualized_volatility']:.1%}, "
            f"max_drawdown={result.metrics['max_drawdown']:.1%}, "
            f"beta={result.benchmark['beta']:.2f}"
        )
    print(
        "\nInterpretation limits: no fees, leverage financing, fund cash flows, "
        "stale-price adjustment,"
    )
    print("or manager-specific conventions are modeled. Private-market IRR is not estimated.")


if __name__ == "__main__":
    main()
