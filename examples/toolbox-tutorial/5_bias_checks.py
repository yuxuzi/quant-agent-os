"""Chapter 5: one-line bias checks that catch the bugs that make a backtest look better than it is.

Run from the repository root (see docs/tutorials/toolbox/README.md):

    uv run python examples/toolbox-tutorial/5_bias_checks.py

In a project these are tests: each check raises AssertionError with a message saying what failed.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from quant_toolbox.data import random_walk_panel
from quant_toolbox.research import long_short_weights, momentum, run_backtest
from quant_toolbox.testing import (
    assert_costs_only_cost,
    assert_future_does_not_change_the_past,
    assert_no_edge_on_random_walks,
    assert_no_look_ahead,
)

FloatArray = np.ndarray


def honest_signal(prices: FloatArray) -> FloatArray:
    """Twenty-day momentum, skipping the last day: uses prices up to each bar only."""
    return momentum(prices, 20, 1)


def peeking_signal(prices: FloatArray) -> FloatArray:
    """Tomorrow's return, shifted the wrong way: the most common look-ahead bug."""
    returns = np.full_like(prices, np.nan)
    returns[:-1] = prices[1:] / prices[:-1] - 1.0
    return returns


def honest_strategy(prices: FloatArray) -> FloatArray:
    """The honest signal, long-short quintiles, traded a day late, at no cost: on a random walk,
    any mean return is an edge, since a cost would show as a negative one."""
    return run_backtest(prices, long_short_weights(honest_signal(prices)), cost_bps=0.0).net


def full_sample_strategy(prices: FloatArray) -> FloatArray:
    """Scores scaled by the whole history's mean and spread, which no trader had on day one."""
    signal = honest_signal(prices)
    scaled = (signal - np.nanmean(signal)) / np.nanstd(signal)
    weights = np.nan_to_num(np.clip(scaled, -1.0, 1.0)) / prices.shape[1]
    return run_backtest(prices, weights, cost_bps=0.0).net


def peeking_strategy(prices: FloatArray) -> FloatArray:
    """The peeking signal traded at once: it knows each day's winners."""
    return run_backtest(prices, long_short_weights(peeking_signal(prices)), cost_bps=0.0, lag=0).net


def honest_strategy_at(cost: float) -> FloatArray:
    """The honest strategy on a fixed random walk, at ``cost`` bps a trade."""
    prices, _ = random_walk_panel(300, 10, seed=1)
    return run_backtest(prices, long_short_weights(honest_signal(prices)), cost_bps=cost).net


def rebate_strategy(cost: float) -> FloatArray:
    """A cost with the wrong sign: trading earns a rebate, so more cost gives more return."""
    prices, _ = random_walk_panel(300, 10, seed=1)
    result = run_backtest(prices, long_short_weights(honest_signal(prices)), cost_bps=0.0)
    return result.gross + cost / 10_000 * result.turnover


def report(name: str, check: Callable[[], None]) -> None:
    """Run one check and print whether it passed, or what it found."""
    try:
        check()
    except AssertionError as error:
        print(f"FAIL  {name}\n      {error}")
    else:
        print(f"pass  {name}")


def main() -> None:
    """Run each check on an honest version and on a broken one."""
    report("honest signal: no look-ahead", lambda: assert_no_look_ahead(honest_signal))
    report("peeking signal: no look-ahead", lambda: assert_no_look_ahead(peeking_signal))
    report(
        "honest strategy: the future does not change the past",
        lambda: assert_future_does_not_change_the_past(honest_strategy),
    )
    report(
        "full-sample scaling: the future does not change the past",
        lambda: assert_future_does_not_change_the_past(full_sample_strategy),
    )
    report(
        "honest strategy: no edge on random walks",
        lambda: assert_no_edge_on_random_walks(honest_strategy),
    )
    report(
        "peeking strategy: no edge on random walks",
        lambda: assert_no_edge_on_random_walks(peeking_strategy),
    )
    report(
        "honest costs: costs only cost",
        lambda: assert_costs_only_cost(honest_strategy_at),
    )
    report("rebate bug: costs only cost", lambda: assert_costs_only_cost(rebate_strategy))


if __name__ == "__main__":
    main()
