"""Analyst at Ashcombe Multi-Asset (GBP, monthly): quarter-end letter figures from 8 years of
monthly returns.

Quirks: monthly data, one -18% crash month, the history starts mid-year (July). Every name and
number is generated.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
from _harness import Outcome

from quant_toolbox import data as dat
from quant_toolbox import performance as perf


def _month_ends(start: dt.date, count: int) -> list[dt.date]:
    """Return ``count`` month-end dates, the first in the month of ``start``."""
    out: list[dt.date] = []
    year, month = start.year, start.month
    for _ in range(count):
        nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
        out.append(nxt - dt.timedelta(days=1))
        year, month = nxt.year, nxt.month
    return out


def _max_drawdown(r: np.ndarray) -> float:
    """Peak-to-trough drawdown of compounded wealth, starting at 1, as a negative fraction."""
    wealth = np.concatenate([[1.0], np.cumprod(1.0 + r)])
    peak = np.maximum.accumulate(wealth)
    return float(np.min(wealth / peak - 1.0))


def run(out: Path) -> Outcome:
    """Compare the toolbox's letter figures with numpy, and its refusals of bad input."""
    rng = np.random.default_rng(1)
    o = Outcome()
    n = 96
    dates = _month_ends(dt.date(2018, 7, 1), n)
    r = rng.normal(0.007, 0.035, n)
    r[20] = -0.18  # the crash month
    r = np.round(r, 6)

    summary = perf.summarize(r, 12)
    analysis = perf.analyze(dates, r, 12)
    wealth = float(np.prod(1.0 + r))
    want_ann = wealth ** (12.0 / n) - 1.0
    want_vol = float(np.std(r, ddof=1) * np.sqrt(12))
    want_sharpe = float(np.mean(r) / np.std(r, ddof=1) * np.sqrt(12))
    o.close("annualized_return", summary["annualized_return"], want_ann)
    o.close("annualized_volatility", summary["annualized_volatility"], want_vol)
    o.close("sharpe_ratio", summary["sharpe_ratio"], want_sharpe)
    o.close("max_drawdown", summary["max_drawdown"], _max_drawdown(r))
    o.close("analyze.annualized_return", analysis.metrics["annualized_return"], want_ann)
    o.close("analyze.sharpe_ratio", analysis.metrics["sharpe_ratio"], want_sharpe)
    o.true("analyze.observations", analysis.observations == n, str(analysis.observations))

    years = perf.calendar_years(dates, r)
    for year in sorted({d.year for d in dates}):
        idx = [i for i, d in enumerate(dates) if d.year == year]
        o.close(f"calendar_year {year}", years[year], float(np.prod(1.0 + r[idx]) - 1.0))
    o.true(
        "calendar_years covers every year",
        set(years) == {d.year for d in dates},
        str(sorted(years)),
    )

    monthly = perf.monthly_returns(dates, r)
    o.true("monthly_returns has 96 months", len(monthly) == n, str(len(monthly)))
    o.close("monthly crash month", monthly[(dates[20].year, dates[20].month)], -0.18)

    deepest = perf.drawdowns(dates, r, top=3)[0]
    o.close("deepest drawdown depth", deepest.depth, summary["max_drawdown"])
    wealth_path = np.concatenate([[1.0], np.cumprod(1.0 + r)])
    trough_bar = int(np.argmin(wealth_path / np.maximum.accumulate(wealth_path) - 1.0))
    o.true(
        "deepest drawdown trough by hand",
        deepest.trough == dates[trough_bar - 1],
        f"trough {deepest.trough}, want {dates[trough_bar - 1]}",
    )
    o.true(
        "drawdown lengths are at least 1", all(d.length >= 1 for d in perf.drawdowns(dates, r)), ""
    )

    conv = perf.conventions()
    o.true("conventions name annualized_return", "annualized_return" in conv, str(sorted(conv)[:4]))

    o.refuses(
        "unsorted dates",
        lambda: perf.analyze(dates[::-1], r, 12),
        (ValueError,),
        mentions="ascending",
    )
    nan_r = np.where(np.arange(n) == 40, np.nan, r)
    nan_table = dat.Table(dates, ["FUND"], nan_r[:, None])
    o.close(
        "a NaN return is left out (documented)",
        perf.summarize(nan_r, 12)["annualized_volatility"],
        perf.summarize(np.delete(r, 40), 12)["annualized_volatility"],
    )
    o.true(
        "return_notes names the missing return, which analyze leaves out",
        any("1 missing returns" in note for note in dat.return_notes(nan_table)),
        repr(dat.return_notes(nan_table)),
    )
    o.refuses(
        "periods_per_year=0",
        lambda: perf.summarize(r, 0),
        (ValueError,),
        mentions="periods_per_year",
    )
    return o
