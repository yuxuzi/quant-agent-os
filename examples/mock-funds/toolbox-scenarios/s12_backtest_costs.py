"""PM at Lytham Long/Short: backtest a long/short signal with costs; prove no look-ahead.

Quirks: a planted look-ahead signal (bar t reads the price of bar t + 1) that the tests must catch,
a 3-asset, 4-bar hand example, weekly and monthly calendar rebalancing on a sample that ends before
its month does, and a negative cost. Every name and number is generated.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from pathlib import Path

import numpy as np
from _harness import Outcome
from numpy.typing import NDArray

from quant_toolbox.performance import turnover
from quant_toolbox.research import (
    TRADE_LAG,
    cost_drag,
    long_short_weights,
    rebalance_dates,
    reversal,
    run_backtest,
)
from quant_toolbox.testing import (
    assert_costs_only_cost,
    assert_future_does_not_change_the_past,
    assert_no_look_ahead,
)

FloatArray = NDArray[np.float64]
ASSETS, QUANTILES, COST_BPS = 12, 3, 5.0


def weekdays(count: int) -> list[dt.date]:
    """Consecutive weekdays from 2024-01-01, cut to end on a Friday."""
    days: list[dt.date] = []
    day = dt.date(2024, 1, 1)
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += dt.timedelta(days=1)
    while days[-1].weekday() != 4:
        days.pop()
    return days


def np_flags(days: list[dt.date], key: Callable[[dt.date], tuple[int, ...]]) -> NDArray[np.bool_]:
    """True on the last date of each period; the last date only if its period is over."""
    flags = np.zeros(len(days), dtype=bool)
    for i in range(len(days) - 1):
        flags[i] = key(days[i]) != key(days[i + 1])
    last = days[-1]
    nxt = last + dt.timedelta(days=1)
    while nxt.weekday() >= 5:
        nxt += dt.timedelta(days=1)
    flags[-1] = key(nxt) != key(last)
    return flags


def np_weights(signal: FloatArray, quantiles: int) -> FloatArray:
    """Long the top and short the bottom 1 / quantiles of finite names, +-0.5 gross per leg."""
    out = np.zeros(signal.shape)
    for t, row in enumerate(signal):
        ok = np.flatnonzero(np.isfinite(row))
        count = max(1, ok.size // quantiles)
        if 2 * count > ok.size:
            continue
        order = ok[np.argsort(row[ok], kind="stable")]
        out[t, order[-count:]] = 0.5 / count
        out[t, order[:count]] = -0.5 / count
    return out


def hand_book(prices: FloatArray, targets: FloatArray, cost_bps: float) -> tuple[FloatArray, ...]:
    """Daily rebalance by hand: a target set at close s is held over bar s + 2, drifting after.

    The book drifts by its net return: a bar's cost is paid from the book, so the positions, worth
    held x (1 + r) of the book's start, are weighed against the book's value after that cost.
    """
    t_count, n = prices.shape
    ret = prices[1:] / prices[:-1] - 1.0
    gross = np.zeros(t_count)
    turn = np.zeros(t_count)
    costs = np.zeros(t_count)
    start = np.zeros(n)
    for t in range(1, t_count):
        held = targets[t - 1 - TRADE_LAG] if t - 1 - TRADE_LAG >= 0 else np.zeros(n)
        turn[t] = 0.5 * np.abs(held - start).sum()
        gross[t] = held @ ret[t - 1]
        costs[t] = cost_bps / 1e4 * turn[t]
        net_t = gross[t] - costs[t]
        start = held * (1.0 + ret[t - 1]) / (1.0 + net_t)
    return gross, turn, gross - costs


def same_array(o: Outcome, name: str, got: FloatArray, want: FloatArray) -> None:
    """The same values to 1e-12, bar by bar."""
    o.close(f"{name}: max abs error", float(np.max(np.abs(got - want))), 0.0)


def passes(check: Callable[[], None]) -> bool:
    """True when an assertion-based check returns without raising."""
    try:
        check()
    except AssertionError:
        return False
    return True


def run(out: Path) -> Outcome:
    """Long/short backtest with costs, checked by hand and by the bias tests."""
    rng = np.random.default_rng(12)  # seed = scenario number
    o = Outcome()

    # 3-asset, 4-bar hand example: the prices, and the targets set at closes 0 to 3.
    hand_p = np.array([[1.0, 1.0, 1.0], [1.10, 0.95, 1.02], [1.21, 0.90, 1.00], [1.15, 0.99, 1.10]])
    hand_w = np.array([[0.5, 0.5, 0.0], [0.0, 0.5, 0.5], [0.5, 0.0, 0.5], [0.0, 0.0, 0.0]])
    res_hand = run_backtest(hand_p, hand_w, cost_bps=10.0)
    gross_h, turn_h, net_h = hand_book(hand_p, hand_w, 10.0)
    same_array(o, "hand example gross", res_hand.gross, gross_h)
    same_array(o, "hand example turnover", res_hand.turnover, turn_h)
    same_array(o, "hand example net", res_hand.net, net_h)
    o.close(
        "net = gross - cost_bps * turnover (hand example)",
        float(res_hand.net.sum()),
        float((gross_h - 10e-4 * turn_h).sum()),
    )

    days = weekdays(262)
    t_count = len(days)
    prices = np.ones((t_count, ASSETS))
    prices[1:] = np.cumprod(1.0 + rng.normal(0.0003, 0.01, (t_count - 1, ASSETS)), axis=0)
    weekly = rebalance_dates(days, "W")
    monthly = rebalance_dates(days, "M")
    same_array(
        o,
        "rebalance_dates W flags",
        weekly.astype(float),
        np_flags(days, lambda d: d.isocalendar()[:2]).astype(float),
    )
    same_array(
        o,
        "rebalance_dates M flags",
        monthly.astype(float),
        np_flags(days, lambda d: (d.year, d.month)).astype(float),
    )
    o.true("monthly sample ends before its month does: last flag off", not monthly[-1])
    o.close("TRADE_LAG", float(TRADE_LAG), 1.0)
    o.refuses(
        "dates not increasing",
        lambda: rebalance_dates(days[::-1], "W"),
        (ValueError,),
        mentions="increasing",
    )

    clean_signal = reversal(prices, 5)
    weights = long_short_weights(clean_signal, QUANTILES)
    same_array(o, "long_short_weights", weights, np_weights(clean_signal, QUANTILES))
    res = run_backtest(prices, weights, cost_bps=COST_BPS, rebalance_on=weekly)
    o.close(
        "costs = cost_bps x turnover (sum)",
        float(res.costs.sum()),
        COST_BPS / 1e4 * float(res.turnover.sum()),
    )
    o.close(
        "net = gross - costs (sum)", float(res.net.sum()), float(res.gross.sum() - res.costs.sum())
    )
    allowed = np.zeros(t_count, dtype=bool)
    allowed[1:] = weekly[:-1]  # a trade one bar after each rebalance close, as the lag says
    allowed[int(np.flatnonzero(res.turnover)[0])] = True  # and the first position always trades
    o.true(
        "trades only one bar after a weekly rebalance close, or at the first position",
        not res.turnover[~allowed].any(),
    )

    drag = cost_drag(res, 252)
    o.close("cost_drag gross annualised", drag.gross_return, float(res.gross.mean()) * 252)
    o.close("cost_drag net annualised", drag.net_return, float(res.net.mean()) * 252)
    o.close("cost_drag = gross - net", drag.cost_drag, drag.gross_return - drag.net_return)
    o.close("cost_drag annual turnover", drag.annual_turnover, float(res.turnover.mean()) * 252)
    o.close("cost per unit turnover (bps)", drag.cost_per_turnover_bps, COST_BPS)
    o.close(
        "break-even cost (bps)",
        drag.break_even_bps,
        float(res.gross.mean()) / float(res.turnover.mean()) * 1e4,
    )

    diffs = np.diff(weights, axis=0)
    o.close(
        "turnover of a weights matrix",
        turnover(weights),
        float(np.mean(0.5 * np.abs(diffs).sum(axis=1))),
    )

    def peek(p: FloatArray) -> FloatArray:
        """Planted look-ahead: bar t reads the price of bar t + 1."""
        sig = np.full(p.shape, np.nan)
        sig[:-1] = p[1:] / p[:-1] - 1.0
        return sig

    def clean(p: FloatArray) -> FloatArray:
        """Honest: a 5-bar reversal that reads prices up to bar t only."""
        return reversal(p, 5)

    o.refuses(
        "planted look-ahead signal",
        lambda: assert_no_look_ahead(peek, prices),
        (AssertionError,),
        mentions="looks ahead",
    )
    o.true(
        "clean reversal passes assert_no_look_ahead",
        passes(lambda: assert_no_look_ahead(clean, prices)),
    )

    def peek_two(p: FloatArray) -> FloatArray:
        """Planted look-ahead two bars ahead: bar t reads the price of bar t + 2."""
        sig = np.full(p.shape, np.nan)
        sig[:-2] = p[2:] / p[:-2] - 1.0
        return sig

    def leaky(p: FloatArray) -> FloatArray:
        """The one-bar look-ahead traded with no lag (lag=0), so it earns the bar it reads."""
        return run_backtest(p, long_short_weights(peek(p), QUANTILES), cost_bps=0.0, lag=0).net

    def leaky_two(p: FloatArray) -> FloatArray:
        """The two-bar look-ahead traded with no lag."""
        return run_backtest(p, long_short_weights(peek_two(p), QUANTILES), cost_bps=0.0, lag=0).net

    def honest(p: FloatArray) -> FloatArray:
        """The reversal book, one-bar lag, weekly rebalance, costs."""
        book = long_short_weights(reversal(p, 5), QUANTILES)
        return run_backtest(p, book, cost_bps=COST_BPS, rebalance_on=weekly).net

    o.refuses(
        "two-bar look-ahead traded with no lag",
        lambda: assert_future_does_not_change_the_past(leaky_two, prices),
        (AssertionError,),
        mentions="uses data",
    )
    o.true(
        "a one-bar look-ahead passes the price-cut test (documented: use assert_no_look_ahead)",
        passes(lambda: assert_future_does_not_change_the_past(leaky, prices)),
    )
    o.true(
        "honest backtest passes the future-does-not-change-the-past test",
        passes(lambda: assert_future_does_not_change_the_past(honest, prices)),
    )
    o.true(
        "costs only cost: honest backtest",
        passes(
            lambda: assert_costs_only_cost(
                lambda c: run_backtest(prices, weights, cost_bps=c, rebalance_on=weekly).net
            )
        ),
    )

    neg = run_backtest(prices, weights, cost_bps=-5.0, rebalance_on=weekly)
    o.true(
        "a negative cost is a rebate (documented): net exceeds gross",
        float(neg.net.sum()) > float(neg.gross.sum()),
    )
    return o
