"""`prices_from_returns(closed=)` carries a closed bar's price forward (decision 0046)."""

from __future__ import annotations

import numpy as np
import pytest

from quant_toolbox.research import prices_from_returns


def test_a_closed_bar_carries_the_price_and_an_unlisted_bar_stays_nan() -> None:
    values = np.array([[0.1, 0.1], [np.nan, np.nan], [0.1, np.nan], [0.1, np.nan]])
    prices = prices_from_returns(values, np.array([False, True, False, False]))
    assert prices[2, 0] == prices[1, 0]
    assert prices[3, 0] == pytest.approx(prices[1, 0] * 1.1)
    assert np.isnan(prices[3, 1]) and np.isnan(prices[4, 1])
    assert np.isnan(prices_from_returns(values)[2, 0])  # without closed, as before


def test_a_cell_mask_and_a_move_on_a_closed_bar() -> None:
    values = np.array([[0.1, 0.1], [0.1, np.nan], [0.1, 0.1]])
    closed = np.array([[False, False], [False, True], [False, False]])
    prices = prices_from_returns(values, closed)
    assert prices[2, 1] == prices[1, 1]
    with pytest.raises(ValueError, match="closed"):
        prices_from_returns(values, np.array([[False, False], [True, False], [False, False]]))


def test_a_closed_bar_before_the_first_return_stays_nan() -> None:
    prices = prices_from_returns(np.array([[np.nan], [0.1]]), np.array([True, False]))
    assert np.isnan(prices[0, 0])  # the asset is priced only from its first return
    assert prices[1, 0] == 1.0 and prices[2, 0] == pytest.approx(1.1)
