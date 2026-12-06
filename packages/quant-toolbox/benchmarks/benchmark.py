"""Opt-in, dependency-light benchmarks for representative Quant Toolbox workloads.

Run from ``packages/quant-toolbox`` with::

    uv run --with . python benchmarks/benchmark.py

Timings are local observations, not pass/fail thresholds. Compare runs on the same machine,
Python/NumPy versions, and arguments. This script does not measure peak memory.
"""

from __future__ import annotations

import argparse
import datetime as dt
import platform
import statistics
import time
from collections.abc import Callable

import numpy as np

from quant_toolbox.data import default_calendar
from quant_toolbox.performance import analyze, rolling_volatility
from quant_toolbox.report import render_markdown, tear_sheet
from quant_toolbox.research import run_backtest
from quant_toolbox.risk import euler_contributions


def _measure(operation: Callable[[], object], repeats: int) -> tuple[float, float]:
    """Warm up once, then return median and minimum wall-clock seconds."""
    operation()
    timings: list[float] = []
    for _ in range(repeats):
        start = time.perf_counter()
        operation()
        timings.append(time.perf_counter() - start)
    return statistics.median(timings), min(timings)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bars", type=int, default=2_500, help="Number of observations (default: 2500)."
    )
    parser.add_argument("--assets", type=int, default=40, help="Number of assets (default: 40).")
    parser.add_argument("--repeats", type=int, default=5, help="Timed repetitions (default: 5).")
    args = parser.parse_args()
    if args.bars < 2 or args.assets < 1 or args.repeats < 1:
        parser.error("--bars must be >= 2; --assets and --repeats must be >= 1.")

    rng = np.random.default_rng(2026)
    asset_returns = rng.normal(0.0002, 0.01, (args.bars, args.assets))
    weights = rng.normal(0.0, 1.0 / args.assets, args.assets)
    daily_returns = asset_returns @ weights
    prices = 100.0 * np.cumprod(1.0 + asset_returns, axis=0)
    target_weights = np.broadcast_to(weights, prices.shape).copy()
    dates = default_calendar().sessions_from(dt.date(2010, 1, 4), args.bars)
    report_dates = dates[: min(args.bars, 1_500)]
    report_returns = daily_returns[: len(report_dates)]
    report_document = tear_sheet(report_dates, report_returns, 252)
    covariance = np.atleast_2d(np.cov(asset_returns, rowvar=False, ddof=1)) * 252
    asset_names = [f"asset_{index:03d}" for index in range(args.assets)]

    workloads: tuple[tuple[str, Callable[[], object], str], ...] = (
        ("performance.analyze", lambda: analyze(dates, daily_returns, 252), f"{args.bars} returns"),
        (
            "performance.rolling_volatility",
            lambda: rolling_volatility(daily_returns, min(252, args.bars), 252),
            f"{args.bars} returns; window={min(252, args.bars)}",
        ),
        (
            "risk.euler_contributions",
            lambda: euler_contributions(asset_names, weights, covariance),
            f"{args.bars} bars x {args.assets} assets",
        ),
        (
            "research.run_backtest",
            lambda: run_backtest(prices, target_weights, cost_bps=5.0),
            f"{args.bars} bars x {args.assets} assets",
        ),
        (
            "report.render_markdown",
            lambda: render_markdown(report_document),
            f"tear sheet; {len(report_dates)} dated returns",
        ),
    )

    print(f"Python {platform.python_version()} | NumPy {np.__version__}")
    print(f"seed=2026 | bars={args.bars} | assets={args.assets} | repeats={args.repeats}")
    print("Warm-up: one call per workload; timings: median and best of timed repetitions.")
    print("No peak-memory measurement; arrays are generated once and reused across repetitions.\n")
    for name, operation, workload in workloads:
        median, best = _measure(operation, args.repeats)
        print(f"{name}: median={median:.6f}s best={best:.6f}s | {workload}")


if __name__ == "__main__":
    main()
