"""The panels to choose from. Name them under ``panels`` in ``config.toml``.

A panel takes the `View` and returns blocks. Add your own in ``firm/panels.py``; a firm's panel
with the same name as one here replaces it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from quant_toolbox.data import TableError, infer_frequency, periods_behind
from quant_toolbox.performance import analyze, underwater
from quant_toolbox.report import (
    Block,
    Cell,
    Column,
    TableBlock,
    TextBlock,
    equity_curve,
    line_chart,
    rolling_sharpe_chart,
    underwater_chart,
)

from .dashboard import View
from .firm.panels import PANELS as FIRM_PANELS

Panel = Callable[[View], list[Block]]


@dataclass(frozen=True)
class Flag:
    """One book's state on the status panel; ``reasons`` is empty when nothing is flagged."""

    book: str
    last: str
    behind: float | None
    drawdown: float | None
    reasons: list[str]


def flags(view: View) -> list[Flag]:
    """Each book's last return, how far behind the as-of date it is, and its drawdown now."""
    stop = view.settings.alerts.get("drawdown_stop")
    stale = view.settings.alerts.get("stale_periods")
    result = []
    for name in view.books.columns:
        dates, values = view.book(name)
        if not dates:
            result.append(Flag(name, "none", None, None, ["no returns"]))
            continue
        behind = None
        if len(dates) > 1:
            behind = periods_behind(dates[-1], view.as_of, infer_frequency(dates))
        drawdown = float(underwater(values)[-1])
        reasons = []
        if stale is not None and behind is not None and behind > stale:
            reasons.append(f"stale: {behind:.0f} periods behind")
        if stop is not None and drawdown <= stop:
            reasons.append(f"drawdown stop: {drawdown:.2%} at or below {stop:.2%}")
        result.append(Flag(name, dates[-1].isoformat(), behind, drawdown, reasons))
    return result


def status(view: View) -> list[Block]:
    """Each book's last return, how stale it is, its drawdown now, and its flags."""
    rows = flags(view)
    flagged = sum(bool(row.reasons) for row in rows)
    return [
        TableBlock(
            title="Status",
            columns=[
                Column("Book", "text"),
                Column("Last return", "text"),
                Column("Periods behind", "ratio"),
                Column("Drawdown now"),
                Column("Flags", "text"),
            ],
            rows=[
                [row.book, row.last, row.behind, row.drawdown, "; ".join(row.reasons) or "ok"]
                for row in rows
            ],
            note=f"{flagged} of {len(rows)} books flagged, as of {view.as_of}.",
        )
    ]


def headline(view: View) -> list[Block]:
    """Month, year, and inception to date, annualised return and volatility, Sharpe, drawdown."""
    rows: list[list[Cell]] = []
    for name in view.books.columns:
        dates, values = view.book(name)
        if len(dates) < 2:
            rows.append([name, *([None] * 7)])
            continue
        result = analyze(dates, values, view.periods_per_year)
        rows.append(
            [
                name,
                result.horizons.get("MTD"),
                result.horizons.get("YTD"),
                result.horizons.get("ITD"),
                result.metrics["annualized_return"],
                result.metrics["annualized_volatility"],
                result.metrics["sharpe_ratio"],
                result.metrics["max_drawdown"],
            ]
        )
    return [
        TableBlock(
            title="Headline",
            columns=[
                Column("Book", "text"),
                Column("MTD"),
                Column("YTD"),
                Column("ITD"),
                Column("Annualised return"),
                Column("Volatility"),
                Column("Sharpe", "ratio"),
                Column("Max drawdown"),
            ],
            rows=rows,
            shade=True,
            note=f"{view.periods_per_year} periods a year; Sharpe with no risk-free rate.",
        )
    ]


def _series(view: View) -> dict[str, np.ndarray]:
    series = {name: view.books.column(name) for name in view.books.columns}
    if view.benchmark is not None:
        series[view.settings.benchmark or "Benchmark"] = view.benchmark
    return series


def growth(view: View) -> list[Block]:
    """Growth of 1 for each book, and the benchmark."""
    return [equity_curve(view.books.dates, _series(view))]


def drawdown(view: View) -> list[Block]:
    """Drawdown from the running peak, each book."""
    series = {name: view.books.column(name) for name in view.books.columns}
    return [underwater_chart(view.books.dates, series)]


def rolling_sharpe(view: View) -> list[Block]:
    """One-year rolling Sharpe, each book, once there is a year of returns."""
    if len(view.books.dates) <= view.periods_per_year:
        lines = [f"Needs more than {view.periods_per_year} periods of returns."]
        return [TextBlock("Rolling one-year Sharpe", lines)]
    series = {name: view.books.column(name) for name in view.books.columns}
    return [rolling_sharpe_chart(view.books.dates, series, view.periods_per_year)]


def exposures(view: View) -> list[Block]:
    """Gross and net exposure over time, from the positions file."""
    if view.positions is None:
        return [TextBlock("Exposures", ["Set positions in config.toml to see exposures."])]
    weights = np.nan_to_num(view.positions.values)
    series = {"Gross": np.abs(weights).sum(axis=1), "Net": weights.sum(axis=1)}
    return [line_chart("Exposures", view.positions.dates, series, percent=True)]


BUILT_IN: dict[str, Panel] = {
    "status": status,
    "headline": headline,
    "growth": growth,
    "drawdown": drawdown,
    "rolling_sharpe": rolling_sharpe,
    "exposures": exposures,
}


def available() -> dict[str, Panel]:
    """Built-in panels, with the firm's own added and replacing built-ins of the same name."""
    return {**BUILT_IN, **FIRM_PANELS}


def describe(panel: Panel) -> str:
    """The first line of a panel's docstring."""
    doc = (panel.__doc__ or "").strip()
    if not doc:
        raise TableError("Every panel needs a docstring, which `panels` shows.")
    return doc.splitlines()[0]
