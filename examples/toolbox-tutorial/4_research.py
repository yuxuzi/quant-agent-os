"""Chapter 4: does a signal carry information, does it survive costs, and does the choice hold up?

Run from the repository root (see docs/tutorials/toolbox/README.md):

    uv run python examples/toolbox-tutorial/4_research.py
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from quant_toolbox.data import load_csv
from quant_toolbox.performance import annualized_return, max_drawdown, sharpe_ratio
from quant_toolbox.research import (
    BacktestResult,
    cost_drag,
    ic_summary,
    long_short_weights,
    prices_from_returns,
    quantile_returns,
    rebalance_dates,
    run_backtest,
    signal_autocorrelation,
    walk_forward_splits,
)

DATA = Path(__file__).resolve().parents[1] / "analytics-tutorials" / "data"


def main() -> None:
    """Print the signal's information, its backtests at a cost, and a walk-forward choice."""
    scores = load_csv(DATA / "signal_scores.csv")
    universe = load_csv(DATA / "universe_returns.csv")

    # Prices have one more row than returns (row 0 is the close before the first day), so the
    # signal gets a missing first row to line up: row i is known at the close of price row i.
    prices = prices_from_returns(universe.values)
    signal = np.vstack([np.full((1, len(scores.columns)), np.nan), scores.values])
    print(f"{len(scores.columns)} stocks, {len(scores.dates)} days, prices {prices.shape}")

    # 1. Information: rank IC by horizon, with Newey-West t-statistics for overlapping returns.
    print("horizon  rank IC  t-stat  IC IR")
    for horizon in (1, 5, 21, 63):
        ic = ic_summary(signal, prices, horizon=horizon)
        print(
            f"  {horizon:>3}d  {ic['mean_rank_ic']:>7.4f}  "
            f"{ic['rank_ic_t_stat']:>6.2f}  {ic['rank_ic_ir']:>5.2f}"
        )
    by_quintile = np.nanmean(quantile_returns(signal, prices), axis=0) * 252
    print("quintile returns a year, low to high: " + "  ".join(f"{q:+.1%}" for q in by_quintile))
    print(
        f"signal autocorrelation {signal_autocorrelation(signal):.2f}: most daily change is noise"
    )

    # 2. Backtests, long the top fifth and short the bottom, traded a day after the signal.
    weights = long_short_weights(signal)
    flags = {
        f: np.concatenate([[False], rebalance_dates(scores.dates, f)]) for f in ("W", "M", "Q")
    }
    runs: dict[str, BacktestResult] = {
        "0 bp daily": run_backtest(prices, weights, cost_bps=0.0),
        "10 bp daily": run_backtest(prices, weights, cost_bps=10.0),
    }
    for name, flag in flags.items():
        runs[f"10 bp {name}"] = run_backtest(prices, weights, cost_bps=10.0, rebalance_on=flag)
    runs["10 bp every 63 bars"] = run_backtest(prices, weights, cost_bps=10.0, rebalance_every=63)
    print("\nrun                  net/yr  Sharpe  max DD  turnover  break-even")
    for name, result in runs.items():
        drag = cost_drag(result, 252)
        print(
            f"  {name:<19} {annualized_return(result.net, 252):>6.1%}  "
            f"{sharpe_ratio(result.net, 252):>6.2f}  {max_drawdown(result.net):>6.1%}  "
            f"{drag.annual_turnover:>7.1f}x  {drag.break_even_bps:>7.1f} bp"
        )

    # 3. The honest test: choose the frequency on past data only, then measure it on what follows.
    candidates = {name: runs[f"10 bp {name}"].net for name in ("daily", "W", "M", "Q")}
    unseen: list[float] = []
    print("\nwalk-forward: choose on two years, trade the next six months")
    for train, test in walk_forward_splits(len(prices), train=504, test=126):
        chosen = max(candidates, key=lambda name: sharpe_ratio(candidates[name][train], 252))
        unseen.extend(candidates[chosen][test])
        print(
            f"  bars {train.start}-{train.stop - 1} chose {chosen:<5} -> next {len(test)} bars "
            f"Sharpe {sharpe_ratio(candidates[chosen][test], 252):+.2f}"
        )
    print(f"out-of-sample Sharpe of the chosen rule: {sharpe_ratio(np.array(unseen), 252):.2f}")


if __name__ == "__main__":
    main()
