"""Seeded report scenarios that exercise `quant_toolbox.report`, for the gallery and the probes.

`SCENARIOS` maps a name to a builder. A builder returns a `Document` (rendered to every format)
or a Markdown ``str`` (a run report, which is Markdown only). Every input is deterministic: the
data comes from `quant_toolbox.data` or from a numpy ``default_rng`` with a fixed seed, and the
names are fictional. When the library refuses an input, the builder returns the refusal as
Markdown instead, because the refusal is itself evidence for the audit.

This is a test helper, not a test module: `report_gallery.py` writes every scenario to disk, and
`test_toolbox_report_scenarios.py` probes each one.
"""

from __future__ import annotations

import calendar
import datetime as dt
import hashlib
from collections.abc import Callable
from typing import Any

import numpy as np

from quant_toolbox.data import business_days, demo_book, demo_returns
from quant_toolbox.report import (
    Column,
    Document,
    TableBlock,
    comparison_markdown,
    factsheet,
    line_chart,
    returns_table,
    risk_report,
    run_markdown,
    tear_sheet,
)

Builder = Callable[[], Document | str]
LONG_NAME = (
    "Fonds équilibré Müller 中文 & <script>alert('x')</script> Global Multi-Strategy Vehicle "
)


def _rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def _month_ends(count: int, first: tuple[int, int] = (2015, 1)) -> list[dt.date]:
    """Month-end dates, one per month, from ``first`` (year, month)."""
    year, month = first
    days: list[dt.date] = []
    for _ in range(count):
        days.append(dt.date(year, month, calendar.monthrange(year, month)[1]))
        month += 1
        if month > 12:
            year, month = year + 1, 1
    return days


def _quarter_ends(count: int) -> list[dt.date]:
    """Quarter-end dates, one per quarter, from 2015 Q1."""
    days: list[dt.date] = []
    for index in range(count):
        year = 2015 + index // 4
        month = 3 * (index % 4 + 1)
        days.append(dt.date(year, month, calendar.monthrange(year, month)[1]))
    return days


def _refusal(title: str, build: Callable[[], Document]) -> Document | str:
    """The document, or, when the library refuses the input, the refusal as Markdown."""
    try:
        return build()
    except ValueError as error:
        return f"# {title}\n\nRefused by the library: {error}\n"


def daily_full() -> Document:
    """Four years of daily returns for a fund and an index, with the full tear sheet."""
    table = demo_returns(1044)
    return tear_sheet(
        table.dates,
        table.column("Macro"),
        252,
        name="Macro",
        benchmark=table.column("Index"),
        benchmark_name="Index",
    )


def short_history() -> Document:
    """Six months of daily returns: too short for a rolling year and a full calendar year."""
    dates = business_days(126)
    returns = _rng(2).normal(0.0004, 0.01, len(dates))
    return tear_sheet(dates, returns, 252, name="Short Book")


def monthly_fund() -> Document:
    """Ten years of month-end returns, twelve periods a year."""
    dates = _month_ends(120)
    returns = _rng(3).normal(0.006, 0.035, len(dates))
    return tear_sheet(dates, returns, 12, name="Monthly Income Fund")


def quarterly_fund() -> Document:
    """Ten years of quarter-end returns, four periods a year."""
    dates = _quarter_ends(40)
    returns = _rng(4).normal(0.02, 0.06, len(dates))
    return tear_sheet(dates, returns, 4, name="Quarterly Credit Fund")


def gaps_inside() -> Document:
    """Three years of daily returns with a NaN run of ten bars and a single missing bar."""
    dates = business_days(780)
    returns = _rng(5).normal(0.0004, 0.01, len(dates))
    returns[200:210] = np.nan
    returns[500] = np.nan
    return _refusal("Gaps inside", lambda: tear_sheet(dates, returns, 252, name="Gappy Fund"))


def no_benchmark() -> Document:
    """Three years of daily returns with no benchmark: the comparison section is absent."""
    dates = business_days(780)
    returns = _rng(6).normal(0.0005, 0.011, len(dates))
    return tear_sheet(dates, returns, 252, name="Solo Fund")


def three_benchmarks() -> Document:
    """A fund against three benchmarks and a peer, by horizon, with the excess over each."""
    table = demo_returns(1044)
    series = {
        "Macro": table.column("Macro"),
        "Index": table.column("Index"),
        "Equity L/S": table.column("Equity L/S"),
        "Stat Arb": table.column("Stat Arb"),
    }
    return Document(
        "Three benchmarks",
        subtitle="Returns by horizon against three benchmarks",
        blocks=[returns_table(table.dates, series, 252, excess_over="Macro")],
    )


def all_losses() -> Document:
    """Three years of daily returns that are all negative: no gain, so no gain ratio."""
    dates = business_days(780)
    returns = -np.abs(_rng(8).normal(0.0, 0.01, len(dates))) - 0.0005
    return tear_sheet(dates, returns, 252, name="Losing Fund")


def huge_values() -> Document:
    """A return of 500 percent in one bar, and a balance table with values in billions."""
    dates = business_days(780)
    returns = _rng(9).normal(0.0004, 0.01, len(dates))
    returns[300] = 5.0
    document = tear_sheet(dates, returns, 252, name="Venture Sleeve")
    balances = TableBlock(
        "Balances",
        [Column("Holding", "text"), Column("Value", "number"), Column("Cash", "number")],
        [
            ["Alpha", 3_250_000_000.0, 12_000_000_000.0],
            ["Beta", 987_654_321_000.0, 0.5],
            ["Gamma", -4_500_000_000.0, None],
        ],
        note="Values in the fund's currency.",
    )
    return Document(
        document.title,
        subtitle=document.subtitle,
        blocks=[*document.blocks, balances],
        footer=document.footer,
    )


def unicode_long_names() -> Document:
    """A fund named with accents, Chinese characters, an ampersand, and a script tag, 120 long."""
    name = (LONG_NAME * 3)[:120]
    assert len(name) == 120
    return tear_sheet(business_days(260), _rng(10).normal(0.0004, 0.01, 260), 252, name=name)


def all_nan_series() -> Document | str:
    """A return series with no value at all: every table cell is n/a."""
    dates = business_days(300)
    returns = np.full(len(dates), np.nan)
    return _refusal("All NaN series", lambda: tear_sheet(dates, returns, 252, name="Empty Fund"))


def _fund_weights(count: int, seed: int) -> dict[str, float]:
    generator = _rng(seed)
    raw = generator.uniform(0.2, 1.0, count)
    weights = raw / raw.sum()
    return {f"Holding {index:02d}": float(weight) for index, weight in enumerate(weights)}


def factsheet_full() -> Document:
    """A factsheet with facts, a benchmark, holdings, and a group breakdown against a benchmark."""
    table = demo_returns(1044)
    weights = _fund_weights(12, 12)
    groups = {name: ("Equity" if index % 2 else "Credit") for index, name in enumerate(weights)}
    bench = _fund_weights(12, 13)
    return factsheet(
        table.dates,
        table.column("Macro"),
        252,
        name="Macro",
        benchmark=table.column("Index"),
        benchmark_name="Index",
        facts={
            "Fund": "Macro Fund",
            "Inception": "2014-03-01",
            "Management fee": 0.0125,
            "Currency": "USD",
            "Hedged": None,
            "AUM (USD m)": 1234.5,
        },
        weights=weights,
        groups=groups,
        benchmark_weights=bench,
        facts_kinds={"Management fee": "percent", "AUM (USD m)": "number"},
        disclaimer="For internal use only. Not investment advice.",
    )


def factsheet_sixty_holdings() -> Document:
    """A factsheet whose holdings table shows ten of sixty positions."""
    table = demo_returns(1044)
    weights = _fund_weights(60, 14)
    groups = {name: f"Sector {index % 7}" for index, name in enumerate(weights)}
    return factsheet(
        table.dates,
        table.column("Macro"),
        252,
        name="Diversified",
        weights=weights,
        groups=groups,
    )


def factsheet_empty_breakdowns() -> Document:
    """A factsheet with holdings but no groups, and no facts: the breakdown sections are absent."""
    table = demo_returns(1044)
    return factsheet(
        table.dates,
        table.column("Macro"),
        252,
        name="Bare",
        facts={},
        weights={"Alpha": 0.5, "Beta": 0.5},
        groups={},
    )


def _book() -> tuple[list[dt.date], dict[str, np.ndarray], dict[str, float], dict[str, str]]:
    positions, prices, groups = demo_book(count=300)
    index = {name: column for column, name in enumerate(prices.columns)}
    returns = prices.values[1:] / prices.values[:-1] - 1.0
    asset_returns = {name: returns[:, index[name]] for name in positions.columns}
    weights = {
        name: float(positions.values[-1, column]) for column, name in enumerate(positions.columns)
    }
    return prices.dates[1:], asset_returns, weights, groups


def risk_report_full() -> Document:
    """The risk report of the demo book, with every optional section and a disclaimer."""
    dates, asset_returns, weights, groups = _book()
    names = list(weights)
    loadings = {name: {"Market": 1.0} for name in names}
    market = np.mean(np.column_stack(list(asset_returns.values())), axis=1)
    covariance = {"Market": {"Market": float(np.var(market, ddof=1)) * 252}}
    specific = {name: 0.01 for name in names}
    return risk_report(
        weights=weights,
        dates=dates,
        asset_returns=asset_returns,
        periods_per_year=252,
        groups=groups,
        adv={name: 5e6 for name in names},
        positions={name: 1e6 * weight for name, weight in weights.items()},
        factor_exposures=loadings,
        factor_covariance=covariance,
        specific_variance=specific,
        top=5,
        title="Demo book risk",
        disclaimer="For internal use only.",
    )


def risk_report_one_asset() -> Document:
    """The risk report of a book with one position: the correlation section is absent."""
    dates, asset_returns, weights, _ = _book()
    one = next(iter(weights))
    return risk_report(
        weights={one: 1.0},
        dates=dates,
        asset_returns={one: asset_returns[one]},
        periods_per_year=252,
    )


def wide_table() -> Document:
    """One table of fifteen columns, as a firm's own section might lay out a grid of periods."""
    columns = [Column("Series", "text"), *(Column(f"Period {index}") for index in range(1, 15))]
    rows: list[list[float | str | None]] = []
    for row_index in range(4):
        values: list[float | str | None] = [f"Series {row_index}"]
        values += [round(0.001 * (row_index + 1) * column, 4) for column in range(1, 15)]
        rows.append(values)
    rows[-1][5] = None
    return Document(
        "Wide table",
        blocks=[TableBlock("Fifteen columns", columns, rows, note="A grid of fourteen periods.")],
    )


def _results(name: str, seed: int, *, fingerprint: str | None = None) -> dict[str, Any]:
    """A run's results document, its metrics computed from its own seeded return series."""
    returns = _rng(seed).normal(0.0004 + 0.0001 * (seed % 3), 0.01, 260)
    days = business_days(260)
    dates = [day.isoformat() for day in days]
    years = 260 / 252
    growth = float(np.prod(1.0 + returns))
    annual = growth ** (1.0 / years) - 1.0
    volatility = float(np.std(returns, ddof=1)) * np.sqrt(252)
    wealth = np.cumprod(1.0 + returns)
    drawdown = float(np.min(wealth / np.maximum.accumulate(wealth) - 1.0))
    digest = hashlib.sha256(f"{name}:{seed}".encode()).hexdigest()
    return {
        "kind": "backtest",
        "title": f"{name} momentum",
        "period": [dates[0], dates[-1]],
        "bars": 260,
        "assets": 30,
        "parameters": {"lookback": 60, "top_n": 10, "cost_bps": 5},
        "metrics": {
            "sharpe_ratio": float(np.mean(returns) * np.sqrt(252) / np.std(returns, ddof=1)),
            "annualized_return": annual,
            "annualized_volatility": volatility,
            "max_drawdown": drawdown,
            "bars": 260,
            "hit_rate": float(np.mean(returns > 0)),
        },
        "series": {"dates": dates, "net_returns": [float(value) for value in returns]},
        "conventions": {"cost model": "5 bps per turnover", "rebalance": "weekly"},
        "limitations": ["Survivorship bias is not removed.", "Costs are a flat estimate."],
        "folds": [
            {
                "train": [dates[0], dates[99]],
                "test": [dates[100], dates[159]],
                "lookback": 60,
                "training_score": 0.41,
            },
        ],
        "provenance": {
            "data_fingerprint": fingerprint or f"sha256:{digest}",
            "code_version": {"package": "quant-toolbox 1.0.2", "git": "abc1234"},
            "created": "2026-11-30T10:00:00Z",
        },
    }


def backtest_run() -> str:
    """One backtest run, as a Markdown report with folds and an equity-curve image link."""
    return run_markdown(_results("Demo", 18), chart="equity.svg")


def run_comparison() -> str:
    """Four backtest runs compared side by side, on different data fingerprints."""
    runs = [(f"variant {index}", _results(f"v{index}", 19 + index)) for index in range(4)]
    return comparison_markdown(runs, chart="equities.svg")


def many_series_chart() -> Document:
    """A line chart with ten series over 250 bars, for the palette and legend."""
    dates = business_days(250)
    generator = _rng(20)
    series = {
        f"Series {index:02d}": np.cumsum(generator.normal(0.0, 0.01, 250)).tolist()
        for index in range(10)
    }
    return Document(
        "Ten series",
        blocks=[line_chart("Ten series over 250 bars", dates, series, note="Cumulative sums.")],
    )


SCENARIOS: dict[str, Builder] = {
    "daily_full": daily_full,
    "short_history": short_history,
    "monthly_fund": monthly_fund,
    "quarterly_fund": quarterly_fund,
    "gaps_inside": gaps_inside,
    "no_benchmark": no_benchmark,
    "three_benchmarks": three_benchmarks,
    "all_losses": all_losses,
    "huge_values": huge_values,
    "unicode_long_names": unicode_long_names,
    "all_nan_series": all_nan_series,
    "factsheet_full": factsheet_full,
    "factsheet_sixty_holdings": factsheet_sixty_holdings,
    "factsheet_empty_breakdowns": factsheet_empty_breakdowns,
    "risk_report_full": risk_report_full,
    "risk_report_one_asset": risk_report_one_asset,
    "wide_table": wide_table,
    "backtest_run": backtest_run,
    "run_comparison": run_comparison,
    "many_series_chart": many_series_chart,
}
