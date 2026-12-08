"""PM at Bramhall Equity (daily, against an index): beta, alpha, capture, tracking, and
rolling beta vs the benchmark.

Quirks: the benchmark file is one day shorter than the fund (a missing print), and a 63-day
stretch of
the benchmark is exactly zero (a stale index feed). Every name and number is generated.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
from _harness import Outcome

from quant_toolbox import performance as perf

PPY = 252
RF = 0.02  # annual risk-free rate, used for alpha and the Sharpe-type figures


def _ols(y: np.ndarray, x: np.ndarray) -> tuple[float, float]:
    """Return (slope, intercept) of y on x by least squares, numpy only."""
    design = np.column_stack([x, np.ones_like(x)])
    slope, intercept = np.linalg.lstsq(design, y, rcond=None)[0]
    return float(slope), float(intercept)


def _weekdays(start: dt.date, count: int) -> list[dt.date]:
    """Return ``count`` weekdays from ``start``."""
    out: list[dt.date] = []
    day = start
    while len(out) < count:
        if day.weekday() < 5:
            out.append(day)
        day += dt.timedelta(days=1)
    return out


def run(out: Path) -> Outcome:
    """Compare the benchmark figures with numpy, and check refusals of mismatched or short input."""
    rng = np.random.default_rng(2)
    o = Outcome()
    n = 500
    dates = _weekdays(dt.date(2024, 1, 1), n)
    market = rng.normal(0.0004, 0.010, n)
    fund = 0.9 * market + rng.normal(0.0002, 0.005, n)

    # The benchmark file lacks one fund date: align by date, as the desk does, before the toolbox.
    keep = [i for i, d in enumerate(dates) if d != dates[250]]
    bench = market[keep]
    fund_aligned = fund[keep]
    o.refuses(
        "benchmark one day shorter",
        lambda: perf.beta(fund, bench),
        (ValueError,),
        mentions="per bar",
    )
    m_al, f_al = bench, fund_aligned
    n_al = len(m_al)

    slope, _ = _ols(f_al, m_al)
    o.close("beta", perf.beta(f_al, m_al), slope)

    rate = RF / PPY
    y, x = f_al - rate, m_al - rate
    b, _ = _ols(y, x)
    want_alpha = (1.0 + float(np.mean(y - b * x))) ** PPY - 1.0
    o.close("alpha (annual, with risk-free)", perf.alpha(f_al, m_al, PPY, RF), want_alpha)
    o.close(
        "alpha within benchmark_metrics",
        perf.benchmark_metrics(f_al, m_al, PPY, RF)["alpha"],
        want_alpha,
    )
    o.close("benchmark_metrics beta", perf.benchmark_metrics(f_al, m_al, PPY, RF)["beta"], slope)

    up = m_al > 0.0
    down = m_al < 0.0
    cap = perf.capture_ratios(f_al, m_al)
    o.close("up_capture", cap["up_capture"], float(np.mean(f_al[up])) / float(np.mean(m_al[up])))
    o.close(
        "down_capture", cap["down_capture"], float(np.mean(f_al[down])) / float(np.mean(m_al[down]))
    )
    o.close("up_beta", cap["up_beta"], _ols(f_al[up], m_al[up])[0])
    o.close("down_beta", cap["down_beta"], _ols(f_al[down], m_al[down])[0])
    o.close("correlation", cap["correlation"], float(np.corrcoef(f_al, m_al)[0, 1]))

    active = f_al - m_al
    want_ar = float(np.mean(active)) * PPY
    want_te = float(np.std(active, ddof=1)) * np.sqrt(PPY)
    am = perf.active_metrics(f_al, m_al, PPY)
    o.close("active_return", am["active_return"], want_ar)
    o.close("tracking_error", am["tracking_error"], want_te)
    o.close("information_ratio", am["information_ratio"], want_ar / want_te)

    window = 63
    for i in (100, 300, n_al - 1):
        seg = slice(i - window + 1, i + 1)
        o.close(
            f"rolling_beta at bar {i}",
            perf.rolling_beta(f_al, m_al, window)[i],
            _ols(f_al[seg], m_al[seg])[0],
        )
        o.close(
            f"rolling_correlation at bar {i}",
            perf.rolling_correlation(f_al, m_al, window)[i],
            float(np.corrcoef(f_al[seg], m_al[seg])[0, 1]),
        )
    o.true(
        "rolling_beta NaN before the first full window",
        bool(np.isnan(perf.rolling_beta(f_al, m_al, window)[61])),
    )

    # A 63-bar stretch of zero index returns: the window ending on its last zero is flat, so NaN.
    flat_m = m_al.copy()
    flat_m[100:163] = 0.0
    rb = perf.rolling_beta(f_al, flat_m, window)
    o.true(
        "rolling_beta NaN on a zero-variance benchmark window",
        bool(np.isnan(rb[162])),
        f"{rb[162]!r}",
    )
    o.close(
        "rolling_beta after the flat stretch",
        rb[200],
        _ols(f_al[200 - 62 : 201], flat_m[200 - 62 : 201])[0],
    )
    o.true(
        "beta over the whole flat stretch is finite",
        np.isfinite(perf.beta(f_al, flat_m)),
        f"{perf.beta(f_al, flat_m)!r}",
    )

    o.true(
        "rolling beta, window longer than the series: all NaN (documented)",
        bool(np.all(np.isnan(perf.rolling_beta(f_al, m_al, n_al + 1)))),
    )
    o.refuses(
        "rolling window of 0",
        lambda: perf.rolling_beta(f_al, m_al, 0),
        (ValueError,),
        mentions="window",
    )
    o.refuses(
        "active metrics on unequal lengths",
        lambda: perf.active_metrics(f_al, m_al[:-1], PPY),
        (ValueError,),
        mentions="per bar",
    )
    o.true(
        "rolling correlation, window longer than the series: all NaN (documented)",
        bool(np.all(np.isnan(perf.rolling_correlation(f_al, m_al, n_al + 1)))),
    )
    o.finding(
        "Desk aligned the fund and benchmark dates by hand: "
        "about 3 lines of numpy date filtering before the toolbox call"
    )
    return o
