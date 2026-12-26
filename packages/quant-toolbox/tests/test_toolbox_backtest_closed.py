"""Known answers for `run_backtest`'s ``closed`` closes (decision 0045, the first slice).

A trade due at a closed close waits for the next open close, where the target then in force
applies; cash, financing, and holding costs still accrue; a nonzero return on a closed row is
refused; and without ``closed`` nothing changes.
"""

import numpy as np
import pytest

from quant_toolbox.research import prices_from_returns, run_backtest

RETURNS = np.array([0.0, 0.01, 0.0, 0.02, -0.01, 0.005])  # row 0 is the start; row 2 is closed
CASH = 1e-4
RATE = 20.0  # bps per unit of one-way turnover: 10 bp of traded notional


def _run(closed: np.ndarray | None) -> tuple[np.ndarray, object]:
    prices = prices_from_returns(RETURNS[1:, None])
    weights = np.array([[0.5], [0.5], [0.9], [0.7], [0.7], [0.7]])
    flags = np.array([True, False, True, False, False, False])  # closes 0 and 2
    result = run_backtest(
        prices,
        weights,
        cost_bps=RATE,
        lag=0,
        rebalance_on=flags,
        cash_return=CASH,
        closed=closed,
    )
    return weights, result


def test_a_trade_due_on_a_closed_close_waits_and_trades_the_target_then_in_force() -> None:
    shut = np.array([False, False, True, False, False, False])
    _, result = _run(shut)
    # Close 0 trades to 0.5 (held over session 1); closes 1 and 2 hold the drifted book.
    net1 = 0.5 * 0.01 + 0.5 * CASH - 0.5 * RATE / 2 / 1e4
    drift1 = 0.5 * 1.01 / (1.0 + net1)
    assert result.held[1, 0] == 0.5
    assert result.held[2, 0] == pytest.approx(drift1, abs=1e-15)
    # Session 3 follows the closed close 2: still the drifted book, and no trade, no fee.
    net2 = drift1 * 0.0 + (1.0 - drift1) * CASH
    drift2 = drift1 / (1.0 + net2)
    assert result.held[3, 0] == pytest.approx(drift2, abs=1e-15)
    assert result.costs[3] == 0.0
    assert result.turnover[3] == 0.0
    # Close 3 is open: the trade waits no more, to 0.7 (the decision of close 3), from the drift.
    net3 = drift2 * 0.02 + (1.0 - drift2) * CASH
    drift3 = drift2 * 1.02 / (1.0 + net3)
    assert result.held[4, 0] == 0.7
    assert result.turnover[4] == pytest.approx(abs(0.7 - drift3) / 2.0, abs=1e-15)
    assert result.costs[4] == pytest.approx(abs(0.7 - drift3) / 2.0 * RATE / 1e4, abs=1e-15)


def test_cash_accrues_on_the_closed_bar() -> None:
    shut = np.array([False, False, True, False, False, False])
    _, result = _run(shut)
    # Session 2 is the closed row: the asset returns zero, and cash still earns on what is unheld.
    assert result.gross[2] == pytest.approx((1.0 - result.held[2, 0]) * CASH, abs=1e-15)
    assert result.cash[2] == pytest.approx((1.0 - result.held[2, 0]) * CASH, abs=1e-15)
    assert result.net[2] == result.gross[2]


def test_without_closed_the_run_is_as_it_was() -> None:
    _, plain = _run(None)
    _, open_ = _run(np.zeros(6, dtype=bool))
    for name in ("gross", "net", "turnover", "held", "costs", "cash"):
        assert np.array_equal(getattr(plain, name), getattr(open_, name)), name
    assert plain.held[3, 0] == 0.9  # with every close open the trade of close 2 happens


def test_a_nonzero_return_on_a_closed_row_is_refused_naming_the_row() -> None:
    shut = np.array([False, False, False, True, False, False])  # row 3 returns 2%
    with pytest.raises(ValueError, match=r"row 3 is closed.*asset column 0.*0\.02"):
        _run(shut)


def test_closed_needs_one_flag_per_row() -> None:
    with pytest.raises(ValueError, match="one flag per row of prices"):
        _run(np.zeros(4, dtype=bool))


def test_nan_on_a_closed_row_is_accepted_and_gives_the_same_result_as_zero() -> None:
    shut = np.array([False, False, True, False, False, False])
    _, zero = _run(shut)
    prices = prices_from_returns(RETURNS[1:, None])
    prices[2] = np.nan  # the vendor's blank on the closed row (row 2)
    weights = np.array([[0.5], [0.5], [0.9], [0.7], [0.7], [0.7]])
    flags = np.array([True, False, True, False, False, False])
    blank = run_backtest(
        prices, weights, cost_bps=RATE, lag=0, rebalance_on=flags, cash_return=CASH, closed=shut
    )
    for name in ("gross", "net", "turnover", "held", "costs", "cash"):
        assert np.array_equal(getattr(zero, name), getattr(blank, name)), name
