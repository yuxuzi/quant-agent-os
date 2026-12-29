"""The worked bars of docs/contract.md, as tests against QAOS's own mechanics.

Each test is one rule of the contract and needs no legacy run. Where the desk's rule differs, add
its own hand-calculated bar here. Bar t's figure sits at index t + 1 of a result array (the start
row).
"""

from __future__ import annotations

import numpy as np
import pytest
from quant_strategies import Limits, Strategy, StrategyResult, walk_forward

TARGET = np.array([0.6, 0.4])
RETURNS = np.array(
    [[0.01, -0.02], [0.02, 0.01], [-0.01, 0.03], [0.00, 0.01], [0.01, 0.00]], dtype=float
)


def _rule(history):  # type: ignore[no-untyped-def]
    """Decide the target at bars 1 and 3; hold (None) otherwise."""
    bar = len(history.returns) - 1
    return TARGET.copy() if bar in (1, 3) else None


STRATEGY = Strategy(
    name="contract.bars",
    version="1.0.0",
    rule=_rule,
    params={},
    limits=Limits(),
    convention="contract worked bars",
    warmup=1,
    cost_bps=10.0,
)


def _walk(returns: np.ndarray = RETURNS, **kwargs: object) -> StrategyResult:
    return walk_forward(STRATEGY, returns, **kwargs)  # type: ignore[arg-type]


def _at(series: np.ndarray, bar: int) -> np.ndarray:
    return series[bar + 1]


def test_lag_first_return() -> None:
    """Rule 1: decided at bar 1, traded at bar 2's close, first earned over bar 3."""
    backtest = _walk().backtest
    assert _at(backtest.gross, 2) == 0.0
    assert _at(backtest.gross, 3) == pytest.approx(0.6 * 0.00 + 0.4 * 0.01, abs=1e-15)


def test_fee_on_first_bar() -> None:
    """Rule 2: turnover 0.5 at 10 bp is 0.0005, charged on bar 3."""
    backtest = _walk().backtest
    assert _at(backtest.turnover, 3) == pytest.approx(0.5, abs=1e-15)
    assert _at(backtest.costs, 3) == pytest.approx(0.0005, abs=1e-15)
    assert _at(backtest.net, 3) == pytest.approx(0.0035, abs=1e-15)


def test_drift_is_net_of_fees() -> None:
    """Rule 3: weights drift by their return over the book's net growth."""
    drifted = _at(_walk().backtest.held, 4)  # the book held over bar 4 is bar 3's drifted book
    assert drifted == pytest.approx([0.6 * 1.00 / 1.0035, 0.4 * 1.01 / 1.0035], abs=1e-12)


def test_final_bar_trade_not_executed() -> None:
    """Rule 4: the bar-3 decision is due after the last bar, so bar 4 holds the drifted book."""
    result = _walk()
    assert 3 in result.decisions
    assert _at(result.backtest.turnover, 4) == 0.0
    assert _at(result.backtest.gross, 4) == pytest.approx(0.6 / 1.0035 * 0.01, abs=1e-12)


def test_cash_accrual_and_borrowing() -> None:
    """Rule 5: idle cash earns the rate; the cost-funded overdraft pays it."""
    cash = _walk(cash_return=0.0001).backtest.cash
    assert [_at(cash, bar) for bar in (0, 1, 2)] == pytest.approx([0.0001] * 3, abs=1e-15)
    assert _at(cash, 3) == pytest.approx(0.0, abs=1e-15)
    held = 0.6 / 1.0035 + 0.4 * 1.01 / 1.0035
    assert _at(cash, 4) == pytest.approx((1.0 - held) * 0.0001, abs=1e-12)


def test_closed_bar_delays_trade() -> None:
    """Rule 6: a trade due on a closed bar waits for the next open close."""
    returns = np.vstack([RETURNS[:2], [[0.0, 0.0]], RETURNS[2:]])  # bar 2 is the holiday
    closed = np.zeros(returns.shape, dtype=bool)
    closed[2, :] = True
    backtest = _walk(returns, closed=closed).backtest
    assert _at(backtest.turnover, 3) == 0.0
    assert _at(backtest.turnover, 4) == pytest.approx(0.5, abs=1e-15)


def _delisted(bars: int) -> tuple[np.ndarray, np.ndarray]:
    """``bars`` rows of the example (a sixth row is added), with B last listed at bar 3."""
    returns = np.vstack([RETURNS, [[0.02, 0.01]]])[:bars].copy()
    returns[4:, 1] = np.nan
    listed = np.ones(returns.shape, dtype=bool)
    listed[4:, 1] = False
    return returns, listed


def test_delisting_writes_off_at_minus_30() -> None:
    """Rule 7: B's price stops after bar 3; the position earns -30% once and is forced out."""
    returns, listed = _delisted(6)
    backtest = _walk(returns, listed=listed).backtest
    a, b = 0.6 / 1.0035, 0.4 * 1.01 / 1.0035
    assert _at(backtest.gross, 4) == pytest.approx(a * 0.01 + b * -0.30, abs=1e-12)
    assert _at(backtest.forced_exits, 4) == 1.0


def test_delisting_on_the_last_bar_is_written_off() -> None:
    """Rule 7 on the last bar: `listed` declares B gone, so its stop on bar 4 is a delisting."""
    returns, listed = _delisted(5)
    backtest = _walk(returns, listed=listed).backtest
    a, b = 0.6 / 1.0035, 0.4 * 1.01 / 1.0035
    assert _at(backtest.gross, 4) == pytest.approx(a * 0.01 + b * -0.30, abs=1e-12)
    assert _at(backtest.forced_exits, 4) == 1.0


def test_stale_flat_returns_after_a_delisting_are_ignored() -> None:
    """The listing lifecycle wins over a feed that keeps emitting flat returns after delisting."""
    returns, listed = _delisted(6)
    returns[4:, 1] = 0.0

    backtest = _walk(returns, listed=listed).backtest

    a, b = 0.6 / 1.0035, 0.4 * 1.01 / 1.0035
    assert _at(backtest.gross, 4) == pytest.approx(a * 0.01 + b * -0.30, abs=1e-12)
    assert _at(backtest.forced_exits, 4) == 1.0


def test_a_blank_last_bar_without_listed_is_a_late_report() -> None:
    """Without `listed`, a price missing only on the last bar earns 0 and nothing exits."""
    returns, _ = _delisted(5)
    backtest = _walk(returns).backtest
    assert _at(backtest.gross, 4) == pytest.approx(0.6 / 1.0035 * 0.01, abs=1e-12)
    assert _at(backtest.forced_exits, 4) == 0.0
