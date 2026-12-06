"""Interactive charts: a `ChartBlock` drawn by plotly's graph objects (never plotly express).

plotly comes with the ``interactive`` extra; pandas is not needed. Importing this module never
fails; drawing without plotly raises `quant_toolbox.MissingExtraError`.
"""

from __future__ import annotations

import math
from typing import Any

from quant_toolbox._optional import require
from quant_toolbox.report._document import ChartBlock
from quant_toolbox.report._options import COLOURS, DEFAULT_FONT, ReportOptions

SLIDE_HEIGHT = 440  # a chart across a slide, in pixels; its title is the slide's heading


def figure(block: ChartBlock, *, theme: ReportOptions | None = None) -> Any:
    """``block`` as a plotly ``Figure``, for a notebook or further styling. ``theme`` (a
    `ReportOptions`) sets the trace colours and the font; None is the default look."""
    return _figure(block, theme=theme, height=360, title=True)


def _figure(block: ChartBlock, *, theme: ReportOptions | None, height: int, title: bool) -> Any:
    """`figure`, with the height and the title chosen: a slide's chart has no title of its own."""
    graph = require("plotly.graph_objects", extra="interactive", purpose="interactive charts")
    colours = COLOURS if theme is None else tuple(theme.colours)
    traces = []
    for index, (name, values) in enumerate(block.series.items()):
        colour = colours[index % len(colours)]
        cleaned = [float(v) if v is not None and math.isfinite(v) else None for v in values]
        if block.kind == "bar":
            traces.append(graph.Bar(x=block.labels, y=cleaned, name=name, marker_color=colour))
        else:
            dates = [day.isoformat() for day in block.dates]
            traces.append(
                graph.Scatter(x=dates, y=cleaned, name=name, mode="lines", line_color=colour)
            )
    chart = graph.Figure(traces)
    chart.update_layout(
        title=block.title if title else None,
        template="plotly_white",
        height=height,
        margin={"l": 48, "r": 16, "t": 48 if title else 16, "b": 40},
        legend={"orientation": "h"},
        showlegend=len(block.series) > 1,
    )
    if theme is not None and theme.font != DEFAULT_FONT:
        chart.update_layout(font={"family": theme.font})
    if block.percent:
        chart.update_yaxes(tickformat=".1%")
    return chart


def chart_html(
    block: ChartBlock,
    *,
    include_plotlyjs: bool | str = True,
    theme: ReportOptions | None = None,
    responsive: bool = False,
) -> str:
    """``block`` as an HTML fragment; plotly.js inline (``True``), from its CDN (``"cdn"``), or
    not at all (``False``, when the page already has it). ``theme`` is as in `figure`.
    ``responsive`` lets the chart fill its container, as a chart in a group needs."""
    return _chart_html(
        block,
        include_plotlyjs=include_plotlyjs,
        theme=theme,
        responsive=responsive,
        height=360,
        title=True,
    )


def _chart_html(
    block: ChartBlock,
    *,
    include_plotlyjs: bool | str,
    theme: ReportOptions | None,
    responsive: bool,
    height: int,
    title: bool,
) -> str:
    """`chart_html` with the height and the title chosen, as a slide's chart needs them."""
    chart = _figure(block, theme=theme, height=height, title=title)
    config = {"responsive": True} if responsive else None
    return str(chart.to_html(full_html=False, include_plotlyjs=include_plotlyjs, config=config))
