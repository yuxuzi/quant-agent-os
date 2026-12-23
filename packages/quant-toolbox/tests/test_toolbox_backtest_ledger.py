"""`run_backtest` against a ledger kept in money: costs are paid from the book (finding BA-40).

The ledger below knows nothing of drifted weights. It holds each position as an amount of money,
pays trading and holding costs and earns cash in money, values the book after every bar, and reads a
position's weight as its value over the book's. `run_backtest` must give the same net returns and
held books. Before 1.1.2 the book drifted by the gross return, as though costs were never paid from
it, and differed from this ledger after every costly bar.
"""

from __future__ import annotations

import numpy as np
import pytest

from quant_toolbox.research import run_backtest


def _ledger(
    prices: np.ndarray,
    weights: np.ndarray,
    trade_at: np.ndarray,
    *,
    cost_bps: np.ndarray,
    holding_bps: np.ndarray,
    periods: int,
    cash_return: float | None,
    funded: np.ndarray,
    spread: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Net return and held weights per bar, from positions kept in money (lag 0)."""
    bars, assets = prices.shape
    returns = np.vstack([np.zeros(assets), prices[1:] / prices[:-1] - 1.0])
    nav = 1.0
    position = np.zeros(assets)  # money in each asset at the last close, before trading
    net = np.zeros(bars)
    held = np.zeros((bars, assets))
    for bar in range(1, bars):
        close = bar - 1
        if trade_at[close]:
            target = weights[close] * nav
            cost = float(np.abs(target - position) @ cost_bps) / 2.0 / 10_000.0
            position = target
        else:
            cost = 0.0
        held[bar] = position / nav
        holding = float(np.abs(position) @ holding_bps) / 10_000.0 / periods
        pnl = float(position @ returns[bar])
        interest = 0.0
        if cash_return is not None:
            cash = nav - float(position[funded].sum())  # the unfunded balance, in money
            interest = cash * (cash_return + (spread if cash < 0.0 else 0.0))
        after = nav + pnl + interest - cost - holding
        net[bar] = after / nav - 1.0
        position = position * (1.0 + returns[bar])
        nav = after
    return net, held


@pytest.mark.parametrize("cash", [None, 0.0002])
def test_the_backtest_is_the_ledger_with_costs_paid_from_the_book(cash: float | None) -> None:
    rng = np.random.default_rng(20261223)
    bars, assets = 80, 4
    prices = np.vstack(
        [np.ones(assets), np.cumprod(1.0 + rng.normal(0.0005, 0.02, (bars - 1, assets)), axis=0)]
    )
    weights = rng.uniform(-0.6, 0.9, (bars, assets))
    trade_at = np.zeros(bars, dtype=bool)
    trade_at[::4] = True
    cost = np.array([5.0, 20.0, 40.0, 100.0])
    holding = np.array([0.0, 25.0, 10.0, 50.0])
    funded = np.array([True, False, True, False])

    result = run_backtest(
        prices,
        weights,
        cost_bps=cost,
        lag=0,
        rebalance_on=trade_at,
        holding_bps=holding,
        periods_per_year=252,
        cash_return=cash,
        funded=None if cash is None else funded,
        financing_spread=0.0 if cash is None else 0.0001,
    )
    net, held = _ledger(
        prices,
        weights,
        trade_at,
        cost_bps=cost,
        holding_bps=holding,
        periods=252,
        cash_return=cash,
        funded=funded,
        spread=0.0001,
    )
    np.testing.assert_allclose(result.net, net, rtol=0.0, atol=1e-13)
    np.testing.assert_allclose(result.held, held, rtol=0.0, atol=1e-13)


def test_without_costs_the_book_drifts_as_it_always_did() -> None:
    """No cost, no holding cost: net is gross, and the drift is bit for bit what it was."""
    rng = np.random.default_rng(7)
    prices = np.vstack([np.ones(3), np.cumprod(1.0 + rng.normal(0.0, 0.01, (40, 3)), axis=0)])
    weights = np.tile([0.5, 0.3, -0.2], (41, 1))
    result = run_backtest(prices, weights, cost_bps=0.0, lag=1, rebalance_every=10)
    assert np.array_equal(result.net, result.gross)
    returns = prices[1:] / prices[:-1] - 1.0
    for bar in range(2, 41):
        if bar - 1 in (1, 11, 21, 31):  # trades at these closes reset the book to the target
            continue
        drifted = result.held[bar - 1] * (1.0 + returns[bar - 2])
        drifted /= 1.0 + result.gross[bar - 1]
        np.testing.assert_allclose(result.held[bar], drifted, rtol=0.0, atol=1e-15)
