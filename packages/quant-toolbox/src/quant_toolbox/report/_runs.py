"""Run reports: one run, or several compared, as a `Document` and as Markdown, with an equity curve.

A run is a results document: ``kind``, ``title``, ``period``, ``bars``, ``assets``,
``parameters``, ``metrics``, ``series`` (``dates`` and ``net_returns``), ``conventions``,
``limitations``, and, once saved, ``provenance``. Computed figures and interpretation stay apart:
everything the report prints comes from the results, and the interpretation section is left for
a person to write. `run_document` and `comparison_document` build the report; `run_markdown` and
`comparison_markdown` render it as Markdown.
"""

from __future__ import annotations

import datetime as dt
import math
from typing import Any

from quant_toolbox.report._document import (
    Block,
    Cell,
    ChartBlock,
    Column,
    Document,
    TableBlock,
    TextBlock,
    render_markdown,
)
from quant_toolbox.report._format import format_metric, label

INTERPRETATION = [
    "",
    "## Interpretation",
    "",
    "_Not written yet. Nothing above this section is interpretation._",
]
_NOT_WRITTEN = "Not written yet. Nothing above this section is interpretation."


def run_document(results: dict[str, Any], chart: ChartBlock | None = None) -> Document:
    """The report of one run: its data, computed results, calendar years, folds, conventions,
    an interpretation section left for a person, and limitations.

    ``chart`` (an equity curve, say) is shown after the calendar years.
    """
    title = str(results.get("title") or f"{results.get('kind', 'research')} results")
    start, end = results.get("period") or ["?", "?"]
    lines = [
        f"Kind: {results.get('kind', 'unknown')}",
        f"Period: {start} to {end} ({results.get('bars', '?')} bars, "
        f"{results.get('assets', '?')} assets)",
    ]
    provenance = results.get("provenance") or {}
    if provenance:
        code = provenance.get("code_version") or {}
        git = f" (git {code['git']})" if code.get("git") else ""
        lines += [
            f"Data fingerprint: {provenance.get('data_fingerprint', '?')}",
            f"Code version: {code.get('package', '?')}{git}",
            f"Run at: {provenance.get('created', '?')}",
        ]
    parameters = results.get("parameters") or {}
    if parameters:
        lines.append(
            "Parameters: " + ", ".join(f"{key} = {value}" for key, value in parameters.items())
        )
    blocks: list[Block] = [TextBlock("Data", lines)]
    metrics = results.get("metrics") or {}
    blocks.append(
        TableBlock(
            "Computed results",
            [Column("Metric", "text"), Column("Value", "text")],
            [
                [label(name), format_metric(name, metrics[name], ratio_digits=2)]
                for name in sorted(metrics)
            ],
        )
    )
    years = run_calendar_years(results)
    if years:
        blocks.append(
            TableBlock(
                "Calendar years",
                [Column("Year", "text"), Column("Net return", "percent")],
                [[year, value] for year, value in years.items()],
            )
        )
    if chart is not None:
        blocks.append(chart)
    folds = results.get("folds") or []
    if folds:
        blocks.append(
            TableBlock(
                "Folds",
                [
                    Column("Train", "text"),
                    Column("Test", "text"),
                    Column("Lookback", "text"),
                    Column("Training score", "ratio"),
                ],
                [
                    [
                        " to ".join(fold["train"]),
                        " to ".join(fold["test"]),
                        str(fold["lookback"]),
                        fold.get("training_score"),
                    ]
                    for fold in folds
                ],
            )
        )
    conventions = results.get("conventions") or {}
    blocks.append(
        TextBlock("Conventions", [f"{key}: {value}" for key, value in sorted(conventions.items())])
    )
    blocks.append(TextBlock("Interpretation", [_NOT_WRITTEN]))
    blocks.append(TextBlock("Limitations", list(results.get("limitations") or ["None recorded."])))
    return Document(title, blocks=blocks)


def comparison_document(
    runs: list[tuple[str, dict[str, Any]]], chart: ChartBlock | None = None
) -> Document:
    """The report comparing ``runs`` (name, results) side by side, with an interpretation section
    left for a person and the limitations of all the runs together."""
    names = [name for name, _ in runs]
    # A blank corner and spaced parameter names keep the Markdown of 1.0.1, which firms' tests read.
    header = [Column("", "text"), *(Column(name, "text") for name in names)]
    fingerprints = {(r.get("provenance") or {}).get("data_fingerprint") for _, r in runs}
    fields = (
        ("Title", lambda r: str(r.get("title", "?"))),
        ("Kind", lambda r: str(r.get("kind", "?"))),
        ("Period", lambda r: " to ".join(r.get("period") or ["?", "?"])),
        ("Data", lambda r: _short((r.get("provenance") or {}).get("data_fingerprint"))),
        ("Code", _code_version),
    )
    runs_rows: list[list[Cell]] = [
        [field, *[read(results) for _, results in runs]] for field, read in fields
    ]
    blocks: list[Block] = [
        TableBlock(
            "Runs",
            header,
            runs_rows,
            note=(
                "These runs used different data (the fingerprints differ)."
                if len(fingerprints) > 1
                else ""
            ),
        )
    ]
    parameter_names = sorted({k for _, r in runs for k in (r.get("parameters") or {})})
    blocks.append(
        TableBlock(
            "Parameters",
            header,
            [
                [
                    name.replace("_", " "),
                    *[
                        ""
                        if name not in (r.get("parameters") or {})
                        else str(r["parameters"][name])
                        for _, r in runs
                    ],
                ]
                for name in parameter_names
            ],
        )
    )
    metric_names = sorted({k for _, r in runs for k in (r.get("metrics") or {})})
    blocks.append(
        TableBlock(
            "Computed results",
            header,
            [
                [
                    label(name),
                    *[
                        ""
                        if name not in (r.get("metrics") or {})
                        else format_metric(name, r["metrics"][name], ratio_digits=2)
                        for _, r in runs
                    ],
                ]
                for name in metric_names
            ],
        )
    )
    years = [run_calendar_years(results) for _, results in runs]
    all_years = sorted({year for table in years for year in table})
    if all_years:
        blocks.append(
            TableBlock(
                "Calendar years",
                [Column("Year", "text"), *(Column(name, "percent") for name in names)],
                [[year, *[table.get(year) for table in years]] for year in all_years],
            )
        )
    if chart is not None:
        blocks.append(chart)
    limitations = list(dict.fromkeys(item for _, r in runs for item in r.get("limitations") or []))
    blocks.append(TextBlock("Interpretation", [_NOT_WRITTEN]))
    blocks.append(TextBlock("Limitations", limitations or ["None recorded."]))
    return Document(f"Comparison of {len(runs)} runs", blocks=blocks)


def run_markdown(results: dict[str, Any], chart: str | None = None) -> str:
    """Return a Markdown report of ``results``; ``chart`` names an equity-curve image to show.

    The text is `render_markdown` of `run_document`; the image link goes before the folds, or the
    conventions when there are none, since a Markdown document has no image block of its own.
    """
    text = render_markdown(run_document(results))
    return _with_image(text, "Equity curve", chart, before=("## Folds", "## Conventions"))


def comparison_markdown(runs: list[tuple[str, dict[str, Any]]], chart: str | None = None) -> str:
    """Return a Markdown report comparing ``runs`` (name, results) side by side.

    The text is `render_markdown` of `comparison_document`, with the image link before the
    interpretation section.
    """
    text = render_markdown(comparison_document(runs))
    return _with_image(text, "Equity curves", chart, before=("## Interpretation",))


def _with_image(text: str, alt: str, chart: str | None, *, before: tuple[str, ...]) -> str:
    if not chart:
        return text
    lines = text.split("\n")
    at = next((index for index, line in enumerate(lines) if line in before), len(lines))
    return "\n".join([*lines[:at], f"![{alt}]({chart})", "", *lines[at:]])


def run_calendar_years(results: dict[str, Any]) -> dict[str, float]:
    """Compounded net return per calendar year, from the results' dated return series."""
    series = results.get("series") or {}
    years: dict[str, float] = {}
    pairs = zip(series.get("dates") or [], series.get("net_returns") or [], strict=False)
    for day, value in pairs:
        if value is not None and math.isfinite(value):
            years[day[:4]] = (1.0 + years.get(day[:4], 0.0)) * (1.0 + value) - 1.0
    return years


def equity_chart(runs: list[tuple[str, dict[str, Any]]]) -> ChartBlock | None:
    """Each run's compounded net wealth over the union of their dates, or None without series."""
    curves: dict[str, dict[dt.date, float]] = {}
    for name, results in runs:
        series = results.get("series") or {}
        days = [dt.date.fromisoformat(day) for day in series.get("dates") or []]
        values = series.get("net_returns") or []
        if len(days) != len(values) or len(days) < 2:
            continue
        level, curve = 1.0, {}
        for day, value in zip(days, values, strict=True):
            level *= 1.0 + (value if value is not None and math.isfinite(value) else 0.0)
            curve[day] = level
        curves[name] = curve
    if not curves:
        return None
    dates = sorted({day for curve in curves.values() for day in curve})
    return ChartBlock(
        title="Equity curve, net of costs" if len(curves) == 1 else "Equity curves, net of costs",
        dates=dates,
        series={
            name: [curve.get(day, math.nan) for day in dates] for name, curve in curves.items()
        },
    )


def _code_version(results: dict[str, Any]) -> str:
    code = (results.get("provenance") or {}).get("code_version") or {}
    return str(code.get("git") or code.get("package") or "?")


def _short(fingerprint: object) -> str:
    text = str(fingerprint or "?")
    return text[:19] if text.startswith("sha256:") else text
