"""An investor tear sheet: one return series, optionally against a benchmark, as a `Document`.

Every number comes from `quant_toolbox.performance.analyze`, so the tear sheet, a tool's output,
and a notebook show the same figures under the same conventions. It renders like any document:
`render_html` (static SVG charts by default), `render_markdown`, or `report.excel.write_workbook`.

Blocks, in order: data warnings (only when the data has gaps, or gains over 100% in one period),
headline metrics, returns by horizon, the benchmark comparison (with one), the return grid for the
series' frequency (monthly, quarterly, or annual), the deepest drawdowns, the return distribution,
growth of 1, drawdown from peak, rolling one-year Sharpe, and the data notes and conventions. A
series with no valid returns gives one error callout and nothing else. A simple return below -100%
is refused as impossible; gains above 100% are reported as data warnings.
"""

from __future__ import annotations

import calendar
import datetime as dt
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

import numpy as np

from quant_toolbox import quality
from quant_toolbox._types import FloatArray
from quant_toolbox.data import percent_like
from quant_toolbox.performance import (
    Analysis,
    MetricsFunction,
    Series,
    all_metrics,
    analyze,
    monthly_returns,
    rolling_sharpe,
)
from quant_toolbox.report._charts import equity_curve, line_chart, underwater_chart
from quant_toolbox.report._document import (
    Block,
    CalloutBlock,
    Cell,
    Column,
    Document,
    TableBlock,
    TextBlock,
)
from quant_toolbox.report._format import (
    frequency_name,
    label,
    metric_kind,
    period_name,
)
from quant_toolbox.report._quality import quality_block
from quant_toolbox.report._returns import RETURN_PERIODS, returns_table
from quant_toolbox.report._sections import chosen_sections

MONTHS = tuple(calendar.month_abbr[1:])
QUARTERS = ("Q1", "Q2", "Q3", "Q4")
HEADLINE = (
    "annualized_return",
    "annualized_volatility",
    "sharpe_ratio",
    "sortino_ratio",
    "calmar_ratio",
    "max_drawdown",
    "value_at_risk",
    "hit_rate",
)
# The sections of a tear sheet, in the order a default tear sheet has them. "tiles" is the one
# optional section: the headline numbers as tiles, not in the default.
TEAR_SHEET_SECTIONS = (
    "warnings",
    "headline",
    "returns",
    "benchmark",
    "monthly",
    "drawdowns",
    "distribution",
    "equity",
    "underwater",
    "rolling",
    "notes",
)
TEAR_SHEET_VALID = (*TEAR_SHEET_SECTIONS, "tiles")
LARGE_MOVE = 1.0  # a return beyond this, in one period, is named in the data warnings
LARGE_MOVES_SHOWN = 5
_CONVENTIONS_ALWAYS = ("source", "returns", "calendar", "metrics")
_DISTRIBUTION = (
    "best",
    "worst",
    "average_gain",
    "average_loss",
    "gain_loss_ratio",
    "profit_factor",
    "skewness",
    "excess_kurtosis",
    "sharpe_standard_error",
    "probabilistic_sharpe_ratio",
)
_BENCHMARK = (
    "beta",
    "alpha",
    "active_return",
    "tracking_error",
    "information_ratio",
    "up_capture",
    "down_capture",
    "correlation",
)


def monthly_table(
    dates: Sequence[dt.date], returns: Series, *, title: str = "Monthly returns"
) -> TableBlock:
    """Compounded returns by month, one row per year, with the year's compounded total last.

    A month with no return is n/a, and so is a year with any month missing between its first
    and last month with a return.
    """
    values = np.asarray(returns, dtype=np.float64).ravel()
    months = monthly_returns(list(dates), values)
    rows: list[list[Cell]] = []
    for year in sorted({year for year, _ in months}):
        cells: list[Cell] = [months.get((year, month)) for month in range(1, 13)]
        rows.append([str(year), *cells, _year_total(cells)])
    columns = [Column("Year", "text"), *(Column(month) for month in MONTHS), Column("Year total")]
    return TableBlock(title, columns, rows, note="Compounded from per-bar returns.")


def quarterly_table(
    dates: Sequence[dt.date], returns: Series, *, title: str = "Quarterly returns"
) -> TableBlock:
    """Compounded returns by quarter, one row per year, with the year's compounded total last.

    A year total compounds the quarters it has. It is n/a only when a quarter between the year's
    first and last quarter with a return is missing.
    """
    values = np.asarray(returns, dtype=np.float64).ravel()
    quarters = _compounded(list(dates), values, lambda day: (day.year, (day.month - 1) // 3 + 1))
    rows: list[list[Cell]] = []
    for year in sorted({year for year, _ in quarters}):
        cells: list[Cell] = [quarters.get((year, quarter)) for quarter in range(1, 5)]
        rows.append([str(year), *cells, _year_total(cells)])
    columns = [Column("Year", "text"), *(Column(name) for name in QUARTERS), Column("Year total")]
    return TableBlock(title, columns, rows, note="Compounded from per-bar returns.")


def annual_table(
    dates: Sequence[dt.date], returns: Series, *, title: str = "Annual returns"
) -> TableBlock:
    """One row per calendar year from the first to the last, with its compounded return.

    A year with no return is n/a. For annual data each year is one return.
    """
    values = np.asarray(returns, dtype=np.float64).ravel()
    years = _compounded(list(dates), values, lambda day: day.year)
    if not years:
        return TableBlock(title, [Column("Year", "text"), Column("Return")], [])
    first, last = min(years), max(years)
    rows: list[list[Cell]] = [[str(year), years.get(year)] for year in range(first, last + 1)]
    return TableBlock(
        title,
        [Column("Year", "text"), Column("Return")],
        rows,
        note="Compounded from per-bar returns; n/a for a year with no return.",
    )


def _compounded(
    days: list[dt.date], values: FloatArray, key: Callable[[dt.date], Any]
) -> dict[Any, float]:
    """The compounded return of each group of dates, for the finite returns in it."""
    growth: dict[Any, float] = {}
    for day, value in zip(days, values, strict=True):
        if math.isfinite(value):
            growth[key(day)] = growth.get(key(day), 1.0) * (1.0 + float(value))
    return {group: total - 1.0 for group, total in growth.items()}


def _year_total(cells: list[Cell]) -> float | None:
    """The compounded total of a year's periods; None when a period between its first and last
    with a return is missing."""
    held = [index for index, cell in enumerate(cells) if cell is not None]
    if not held:
        return None
    inside = cells[held[0] : held[-1] + 1]
    if any(cell is None for cell in inside):
        return None
    return float(np.prod([1.0 + float(cell) for cell in inside if cell is not None])) - 1.0


def _period_grid(days: list[dt.date], fund: FloatArray, periods_per_year: int) -> TableBlock:
    """The return grid of the series' frequency: quarters, years, or months (the default)."""
    if periods_per_year == 4:
        return quarterly_table(days, fund)
    if periods_per_year == 1:
        return annual_table(days, fund)
    return monthly_table(days, fund)


def _headline(values: dict[str, float], standard: bool) -> dict[str, float]:
    """The standard headline metrics a set has, then, for a firm's own set, the rest of it."""
    chosen = {key: values[key] for key in HEADLINE if key in values}
    if not standard:
        chosen.update({key: value for key, value in values.items() if key not in chosen})
    return chosen


def tear_sheet(
    dates: Sequence[dt.date],
    returns: Series,
    periods_per_year: int,
    *,
    name: str = "Fund",
    benchmark: Series | None = None,
    benchmark_name: str = "Benchmark",
    risk_free: float = 0.0,
    backend: str | None = None,
    title: str | None = None,
    calendar: object = None,
    metrics: MetricsFunction | None = None,
    compare: Mapping[str, Series] | None = None,
    periods: Sequence[str] = RETURN_PERIODS,
    sections: Iterable[str] | None = None,
) -> Document:
    """The investor tear sheet of ``returns`` (one per date), against ``benchmark`` if given.

    ``sections`` chooses and orders the sections by name (`TEAR_SHEET_SECTIONS` is all of them,
    in their order, and the default). A section with no data (no benchmark, say) is left out.
    ``"tiles"`` adds the first four headline numbers as tiles; it is not in the default.

    The returns table shows the fund, the benchmark, and each series in ``compare`` (more
    benchmarks or peers, one return per date each), with the fund's excess over each, for
    ``periods`` (`RETURN_PERIODS` by default: the last day, MTD, QTD, YTD, 1Y, 3Y, 5Y, and ITD).

    ``metrics`` is `analyze`'s: the headline table shows the standard headline metrics it has,
    then any others it adds. A series with no valid returns gives a document with one error
    callout; a series with gaps, or gains beyond 100% in one period, opens with a warning. A simple
    return below -100% is refused.
    """
    wanted = chosen_sections(
        sections, default=TEAR_SHEET_SECTIONS, valid=TEAR_SHEET_VALID, report="tear sheet"
    )
    fund = np.asarray(returns, dtype=np.float64).ravel()
    days = list(dates)
    if fund.size != len(days):
        raise ValueError(f"{len(days)} dates for {fund.size} returns; give one date per return.")
    _refuse_returns_below_total_loss(name, days, fund, periods_per_year)
    if not np.isfinite(fund).any():
        return Document(
            title or f"{name}: tear sheet",
            blocks=[
                CalloutBlock(
                    "No valid returns",
                    [
                        f"{name} has no valid returns: none of its {fund.size} values is a "
                        "finite number, so there is nothing to report."
                    ],
                    level="error",
                )
            ],
        )
    bench = None if benchmark is None else np.asarray(benchmark, dtype=np.float64).ravel()
    if bench is not None:
        if bench.size != len(days):
            raise ValueError(f"{len(days)} dates for {bench.size} benchmark returns.")
        _refuse_returns_below_total_loss(benchmark_name, days, bench, periods_per_year)
    data_warnings = _data_warnings(days, name, fund, benchmark_name, bench, periods_per_year)
    analysis = analyze(
        days,
        fund,
        periods_per_year,
        benchmark=bench,
        risk_free=risk_free,
        backend=backend,
        calendar=calendar,
        metrics=metrics,
    )
    series: dict[str, FloatArray] = {name: fund}
    if bench is not None:
        series[benchmark_name] = bench
    headline = _headline(analysis.metrics, metrics in (None, all_metrics))
    named: dict[str, Block] = {}
    if data_warnings is not None:
        named["warnings"] = data_warnings
    headline_table = _metrics_table("Headline metrics", {name: headline})
    named["headline"] = headline_table
    if "tiles" in wanted and headline_table.rows:
        named["tiles"] = _tiles_from(headline_table, "Headline numbers", count=4)
    named["returns"] = _returns_section(
        days,
        fund,
        name,
        benchmark,
        benchmark_name,
        compare,
        periods,
        periods_per_year,
        calendar,
    )
    shown: set[str] = set(headline) if "headline" in wanted else set()
    if analysis.benchmark is not None:
        named["benchmark"] = _metrics_table(
            f"Against {benchmark_name}", {benchmark_name: analysis.benchmark}
        )
        if "benchmark" in wanted:
            shown |= set(analysis.benchmark)
    named["monthly"] = _period_grid(days, fund, periods_per_year)
    named["drawdowns"] = _drawdowns_table(analysis)
    named["distribution"] = _distribution_table(analysis, name)
    named["equity"] = equity_curve(days, series)
    named["underwater"] = underwater_chart(days, {name: fund})
    if "drawdowns" in wanted:
        shown.add("max_drawdown")
    if "distribution" in wanted:
        shown |= set(_DISTRIBUTION)
    if periods_per_year >= 2 and len(days) > periods_per_year:
        rolled = rolling_sharpe(fund, periods_per_year, periods_per_year, risk_free)
        named["rolling"] = line_chart(
            "Rolling one-year Sharpe",
            days,
            {name: rolled},
            note=f"Over {periods_per_year} bars; blank until a full window, or over a gap.",
        )
        if "rolling" in wanted:
            shown.add("rolling")
    named["notes"] = _notes(analysis, shown, periods_per_year)
    blocks: list[Block] = [named[section] for section in wanted if section in named]
    subtitle = f"{analysis.observations} returns, {frequency_name(periods_per_year)}"
    subtitle += f" ({periods_per_year} per year)"
    if bench is not None:
        subtitle += f", against {benchmark_name}"
    return Document(
        title or f"{name}: tear sheet",
        subtitle=subtitle,
        blocks=blocks,
        footer=f"Metrics computed by the {analysis.backend} backend.",
        as_of=analysis.as_of,
    )


def _refuse_returns_below_total_loss(
    name: str, dates: list[dt.date], values: FloatArray, periods_per_year: int
) -> None:
    """Refuse an impossible simple loss and preserve the quality check's likely unit diagnosis."""
    impossible = np.flatnonzero(np.isfinite(values) & (values < -1.0))
    if impossible.size:
        index = int(impossible[0])
        diagnosis = percent_like(name, values.tolist(), periods_per_year=periods_per_year)
        hint = f" {diagnosis[0]}" if diagnosis else " Check for a units or splice error."
        raise ValueError(
            f"{name} return on {dates[index]} is {values[index]:g}: a simple return cannot be "
            f"below -100%;{hint}"
        )


def _tiles_from(table: TableBlock, title: str, *, count: int) -> TableBlock:
    """The first ``count`` rows of a metrics table (label, value) as tiles: each metric is a tile,
    in its own kind. Nothing is computed; the values are the table's own."""
    rows = table.rows[:count]
    kinds = table.row_kinds or [table.columns[1].kind] * len(table.rows)
    columns = [Column(str(row[0]), kinds[index]) for index, row in enumerate(rows)]
    return TableBlock(title, columns, [[row[1] for row in rows]], display="tiles")


def _data_warnings(
    days: list[dt.date],
    name: str,
    fund: FloatArray,
    benchmark_name: str,
    benchmark: FloatArray | None,
    periods_per_year: int,
) -> CalloutBlock | None:
    """Gaps, percentage units, and outliers from `quality`, and moves beyond 100% in one period."""
    columns = {name: fund} | ({} if benchmark is None else {benchmark_name: benchmark})
    subject = quality.Subject(
        name=name,
        dates=days,
        columns=list(columns),
        values=np.column_stack(list(columns.values())),
        kind="returns",
        periods_per_year=periods_per_year,
    )
    report = quality.run_checks(subject, checks=["missing_values", "outliers", "percent_units"])
    found = quality_block(report, title="Data warnings")
    lines = list(found.lines) if found is not None else []
    for column, values in columns.items():
        moves = [
            (day, float(value))
            for day, value in zip(days, values, strict=True)
            if math.isfinite(value) and abs(value) > LARGE_MOVE
        ]
        if moves:
            shown = ", ".join(f"{day.isoformat()} ({value:+.0%})" for day, value in moves[:5])
            more = f", and {len(moves) - LARGE_MOVES_SHOWN} more" if len(moves) > 5 else ""
            lines.append(
                f"{column} has {len(moves)} return(s) beyond 100% in one period: {shown}{more}."
                " Check for a units or splice error."
            )
    if not lines:
        return None
    level = "error" if found is not None and found.level == "error" else "warning"
    return CalloutBlock("Data warnings", lines, level)


def _metrics_table(title: str, series: Mapping[str, Mapping[str, float]]) -> TableBlock:
    """Metrics as rows, read top to bottom, with one column per series. Each row is shown in its
    metric's kind (percent, ratio, or number for a count); a missing or non-finite value is n/a."""
    keys = list(dict.fromkeys(key for metrics in series.values() for key in metrics))
    columns = [Column("Metric", "text"), *(Column(name, "ratio") for name in series)]
    rows: list[list[Cell]] = []
    for key in keys:
        values: list[Cell] = []
        for metrics in series.values():
            value = metrics.get(key)
            values.append(None if value is None or not math.isfinite(value) else value)
        rows.append([label(key), *values])
    row_kinds = [_kind(key) for key in keys]
    return TableBlock(title, columns, rows, row_kinds=row_kinds)


def _kind(key: str) -> str:
    """A metric's column kind: percent, ratio, or number for a count."""
    kind = metric_kind(key)
    return {"percent": "percent", "count": "number"}.get(kind, "ratio")


def _returns_section(
    days: list[dt.date],
    fund: FloatArray,
    name: str,
    benchmark: Series | None,
    benchmark_name: str,
    compare: Mapping[str, Series] | None,
    periods: Sequence[str],
    periods_per_year: int,
    calendar: object,
) -> TableBlock:
    series: dict[str, Series] = {name: fund}
    if benchmark is not None:
        series[benchmark_name] = benchmark
    for other, values in (compare or {}).items():
        if other in series:
            raise ValueError(
                f"{other!r} names two series in the tear sheet; give each its own name."
            )
        series[other] = values
    excess = name if len(series) > 1 else None
    return returns_table(
        days, series, periods_per_year, periods=periods, excess_over=excess, calendar=calendar
    )


def _drawdowns_table(analysis: Analysis) -> TableBlock:
    rows: list[list[Cell]] = [
        [
            "start" if episode.peak is None else episode.peak.isoformat(),
            episode.trough.isoformat(),
            "not yet" if episode.recovered is None else episode.recovered.isoformat(),
            episode.depth,
            episode.length,
        ]
        for episode in analysis.drawdowns
    ]
    columns = [
        Column("Peak", "text"),
        Column("Trough", "text"),
        Column("Recovered", "text"),
        Column("Depth"),
        Column("Bars", "number"),
    ]
    return TableBlock("Deepest drawdowns", columns, rows)


def _distribution_table(analysis: Analysis, name: str) -> TableBlock:
    shape = analysis.distribution
    figures = {
        "best": shape.best,
        "worst": shape.worst,
        "average_gain": shape.average_gain,
        "average_loss": shape.average_loss,
        "gain_loss_ratio": shape.gain_loss_ratio,
        "profit_factor": shape.profit_factor,
        "skewness": shape.skewness,
        "excess_kurtosis": shape.excess_kurtosis,
        **{
            f"sharpe_{key}" if key == "standard_error" else key: value
            for key, value in analysis.sharpe_inference.items()
        },
    }
    return _metrics_table("Distribution and Sharpe confidence", {name: figures})


# The conventions as a reader sees them: the library's wording where it suits, with "NaN" replaced
# by what a reader needs (blank) and the period named.
def _reader_convention(key: str, text: str, period: str) -> str:
    if key == "rolling":
        return (
            "trailing window ending at each bar; blank until a full window, or over a gap; "
            "annualised with periods per year, never the window"
        )
    if key == "value_at_risk":
        return f"5th percentile of per-{period} returns (historical)"
    return text


def _notes(analysis: Analysis, shown: set[str], periods_per_year: int) -> TextBlock:
    """The data notes, then the conventions of the figures the tear sheet shows, and no others."""
    lines = list(analysis.notes) or ["No data notes."]
    period = period_name(periods_per_year)
    for key, text in analysis.conventions.items():
        if key in _CONVENTIONS_ALWAYS or key in shown:
            lines.append(f"{label(key)}: {_reader_convention(key, text, period)}.")
    return TextBlock("Data notes and conventions", lines)
