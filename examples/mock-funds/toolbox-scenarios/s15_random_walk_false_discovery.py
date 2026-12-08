"""Model validator at Ormskirk Capital: show a candidate signal has no edge on random walks.

Quirks: a candidate that peeks one bar ahead (it must fail the random-walk test), and quantile
spreads that are noise on a random walk. A 10-name date is assigned to quintiles by hand. Every
name and number is generated.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
from _harness import Outcome
from numpy.typing import NDArray

from quant_toolbox.data import random_walk_panel
from quant_toolbox.research import (
    forward_returns,
    long_short_weights,
    quantile_returns,
    quantile_spread,
    reversal,
    run_backtest,
    signal_autocorrelation,
)
from quant_toolbox.testing import Signal, assert_no_edge_on_random_walks

FloatArray = NDArray[np.float64]
BARS, ASSETS, SEED = 500, 20, 15


def np_reversal(p: FloatArray, lookback: int) -> FloatArray:
    """Minus the return over the last ``lookback`` bars, ending at bar t."""
    out = np.full(p.shape, np.nan)
    out[lookback:] = -(p[lookback:] / p[:-lookback] - 1.0)
    return out


def np_bucket_means(sig: FloatArray, fwd: FloatArray, quantiles: int) -> FloatArray:
    """Per bar, names split by signal rank into equal buckets, lowest first; mean forward return."""
    out = np.full((sig.shape[0], quantiles), np.nan)
    for t in range(sig.shape[0]):
        ok = np.flatnonzero(np.isfinite(sig[t]) & np.isfinite(fwd[t]))
        if ok.size < 2 * quantiles:
            continue
        order = ok[np.argsort(sig[t][ok], kind="stable")]
        for k, chunk in enumerate(np.array_split(order, quantiles)):
            out[t, k] = fwd[t, chunk].mean()
    return out


def np_autocorr(sig: FloatArray, lag: int) -> float:
    """Mean over bars of the rank correlation of the signal with itself ``lag`` bars earlier."""
    values = []
    for t in range(lag, sig.shape[0]):
        ok = np.isfinite(sig[t]) & np.isfinite(sig[t - lag])
        if ok.sum() < 3:
            continue
        a = np.argsort(np.argsort(sig[t][ok])).astype(float)
        b = np.argsort(np.argsort(sig[t - lag][ok])).astype(float)
        values.append(np.corrcoef(a, b)[0, 1])
    return float(np.mean(values))


def passes(check: Callable[[], object]) -> bool:
    """True when the assertion-based check runs without raising."""
    try:
        check()
    except AssertionError:
        return False
    return True


def run(out: Path) -> Outcome:
    """Random-walk tests of a reversal book and of a peeking signal, and quantiles by hand."""
    o = Outcome()
    prices, noise = random_walk_panel(BARS, ASSETS, seed=SEED)
    again, _ = random_walk_panel(BARS, ASSETS, seed=SEED)
    o.true("random_walk_panel is reproducible for a seed", np.array_equal(prices, again))
    o.true("random-walk prices are positive", bool(np.all(prices > 0)))
    o.true("the panel's signal is finite noise", bool(np.all(np.isfinite(noise))))

    sig = reversal(prices, 5)
    same = np_reversal(prices, 5)
    o.close("reversal 5 bars: max abs error", float(np.nanmax(np.abs(sig - same))), 0.0)

    def honest(p: FloatArray) -> FloatArray:
        """A reversal book, quintiles, one-bar lag, no costs: per-bar gross return."""
        return run_backtest(p, long_short_weights(reversal(p, 5), 5), cost_bps=0.0).gross

    o.true(
        "reversal book has no edge on random walks",
        passes(lambda: assert_no_edge_on_random_walks(honest)),
    )

    def peek(p: FloatArray) -> FloatArray:
        """Planted: bar t reads the price of bar t + 1."""
        out = np.full(p.shape, np.nan)
        out[:-1] = p[1:] / p[:-1] - 1.0
        return out

    peek_signal: Signal = peek

    def peeker(p: FloatArray) -> FloatArray:
        """Trades the peek with no lag, so it earns the bar it reads."""
        return run_backtest(p, long_short_weights(peek_signal(p), 5), cost_bps=0.0, lag=0).gross

    o.refuses(
        "one-bar peeking strategy fails the random-walk test",
        lambda: assert_no_edge_on_random_walks(peeker),
        (AssertionError,),
        mentions="edge",
    )

    fwd = forward_returns(prices, horizon=1, lag=1)
    qr = quantile_returns(sig, prices, quantiles=5, lag=1)
    want = np_bucket_means(sig, fwd, 5)
    both = np.isfinite(qr) & np.isfinite(want)
    o.true("quantile_returns NaN in the same bars", np.array_equal(np.isnan(qr), np.isnan(want)))
    o.close("quantile_returns: max abs error", float(np.max(np.abs(qr[both] - want[both]))), 0.0)
    qs = quantile_spread(sig, prices, quantiles=5, lag=1)
    o.close(
        "quantile_spread = top minus bottom",
        float(np.nansum(np.abs(qs - (want[:, -1] - want[:, 0])))),
        0.0,
    )
    o.close(
        "random-walk spread is noise: mean of spread",
        float(np.nanmean(qs)),
        float(np.nanmean(want[:, -1] - want[:, 0])),
    )

    hand_sig = np.full((3, 10), np.nan)
    hand_sig[0] = [0.9, 0.1, 0.5, 0.3, 0.7, 0.2, 0.8, 0.4, 0.6, 1.0]
    hand_p = np.ones((3, 10))
    hand_p[2] = 1.0 + np.array([0.01, -0.02, 0.03, 0.00, 0.05, -0.01, 0.02, 0.04, -0.03, 0.06])
    hand = quantile_returns(hand_sig, hand_p, quantiles=5, lag=1)[0]
    by_hand = [
        (-0.02 - 0.01) / 2,
        (0.00 + 0.04) / 2,
        (0.03 - 0.03) / 2,
        (0.05 + 0.02) / 2,
        (0.01 + 0.06) / 2,
    ]
    for k, value in enumerate(by_hand):
        o.close(f"10-name date, bucket {k + 1}", float(hand[k]), value)
    o.close(
        "quantiles=1 is one bucket (documented: at least 1), so the spread is 0",
        float(quantile_spread(sig, prices, quantiles=1, lag=1)[5]),
        0.0,
    )

    auto = signal_autocorrelation(sig, lag=1)
    o.close("signal autocorrelation, lag 1", auto, np_autocorr(sig, 1))
    return o
