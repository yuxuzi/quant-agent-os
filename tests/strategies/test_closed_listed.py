"""Closed, listed, and tradable (decision 0046, section 1): what a rule sees and what is refused."""

from __future__ import annotations

import numpy as np
import pytest

from quant_strategies import History, Limits, Strategy, walk_forward
from quant_toolbox.research import prices_from_returns


def watcher(seen: list[History]) -> Strategy:
    """A rule that records every history it is given and holds one unit of asset 0."""

    def rule(history: History) -> np.ndarray:
        seen.append(history)
        return np.array([1.0, 0.0])

    return Strategy(
        name="watcher",
        version="1.0.0",
        rule=rule,
        params={},
        limits=Limits(long_only=True),
        convention="Records its histories, for a test.",
        warmup=0,
        cost_bps=0.0,
    )


def returns_with(rows: int = 6) -> np.ndarray:
    return np.full((rows, 2), 0.01)


def test_neither_mask_is_the_old_run_bit_for_bit() -> None:
    values = returns_with()
    values[2, 1] = np.nan  # an unexplained NaN is allowed when no mask is passed
    seen: list[History] = []
    result = walk_forward(watcher(seen), values)
    assert not seen[-1].closed.any()
    assert seen[-1].listed[2].tolist() == [True, False]  # the old reading: a missing price
    assert np.isfinite(result.backtest.net).all()


def test_explicit_mode_with_only_closed_refuses_an_unexplained_nan() -> None:
    values = returns_with()
    values[3, 1] = np.nan
    closed = np.zeros(6, dtype=bool)
    closed[1] = True
    with pytest.raises(ValueError, match=r"asset1.*bar 3.*closed=.*listed="):
        walk_forward(watcher([]), values, assets=["asset0", "asset1"], closed=closed)


def test_explicit_mode_with_only_listed_refuses_an_unexplained_nan() -> None:
    values = returns_with()
    values[3, 0] = np.nan
    with pytest.raises(ValueError, match=r"asset0.*bar 3"):
        walk_forward(
            watcher([]), values, assets=["asset0", "asset1"], listed=np.ones((6, 2), dtype=bool)
        )


def test_a_closed_nan_is_zero_and_a_closed_move_is_refused() -> None:
    values = returns_with()
    closed = np.zeros((6, 2), dtype=bool)
    closed[2, 0] = True
    values[2, 0] = np.nan
    seen: list[History] = []
    walk_forward(watcher(seen), values, closed=closed)
    assert seen[-1].returns[2, 0] == 0.0
    assert seen[-1].prices[2, 0] == seen[-1].prices[1, 0]  # the price is carried forward
    with pytest.raises(ValueError, match="closed"):
        walk_forward(watcher([]), returns_with(), closed=closed)  # 0.01 on a closed bar


def test_history_closed_and_listed_hold_no_row_after_the_bar() -> None:
    values = returns_with()
    closed = np.zeros((6, 2), dtype=bool)
    closed[4, 1] = True
    values[4, 1] = 0.0
    seen: list[History] = []
    walk_forward(watcher(seen), values, closed=closed)
    for t, history in enumerate(seen):
        assert history.closed.shape == (t + 1, 2)
        assert history.listed.shape == (t + 1, 2)
        assert history.tradable.shape == (t + 1, 2)
    assert seen[3].closed.any() == False  # noqa: E712  bar 4 is not known at bar 3
    assert seen[4].closed[4].tolist() == [False, True]
    assert seen[4].tradable[4].tolist() == [True, False]
    assert not seen[4].closed.flags.writeable


def test_a_delisting_shows_at_the_first_bar_after_the_last_listed_one() -> None:
    values = returns_with()
    listed = np.ones((6, 2), dtype=bool)
    listed[3:, 1] = False  # last listed bar is 2
    values[3:, 1] = np.nan
    seen: list[History] = []
    walk_forward(watcher(seen), values, listed=listed)
    assert seen[2].listed[:, 1].all()
    assert seen[3].listed[:, 1].tolist() == [True, True, True, False]
    assert seen[3].prices[3, 1] != seen[3].prices[3, 1]  # a NaN price means not listed


def test_prices_carry_a_closed_bar_forward_and_keep_a_delisting_nan() -> None:
    values = np.array([[0.1, 0.1], [np.nan, np.nan], [0.1, np.nan], [0.1, np.nan]])
    closed = np.array([False, True, False, False])
    prices = prices_from_returns(values, closed)
    assert prices[2, 0] == prices[1, 0]
    assert prices[3, 0] == pytest.approx(prices[1, 0] * 1.1)
    assert prices[2, 1] == prices[1, 1]
    assert np.isnan(prices[3, 1]) and np.isnan(prices[4, 1])  # not listed: still NaN
    assert np.isnan(prices_from_returns(values)[2, 0])  # without closed, as before


def test_prices_from_returns_refuses_a_move_on_a_closed_bar() -> None:
    with pytest.raises(ValueError, match="closed"):
        prices_from_returns(np.array([[0.1], [0.1]]), np.array([False, True]))
