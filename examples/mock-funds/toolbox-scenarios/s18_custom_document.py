"""Strategist at Rowsley Partners: a custom research note with groups, tables, callouts, and charts.

Quirks: nested groups, and a table cell with a [link](x) in it. Every name and number is generated.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import cast

import numpy as np
from _harness import Outcome

from quant_toolbox.report import (
    CalloutBlock,
    ChartBlock,
    Column,
    Document,
    GroupBlock,
    ReportOptions,
    TableBlock,
    TextBlock,
    flatten,
    render_html,
    render_markdown,
    to_dict,
    write_report,
)

LINK_CELL = "see [link](x)"


def _count_charts(blocks: list[object]) -> int:
    """Chart blocks anywhere in the list, groups included."""
    total = 0
    for block in blocks:
        if isinstance(block, ChartBlock):
            total += 1
        elif isinstance(block, GroupBlock):
            total += _count_charts(list(block.blocks))
    return total


def _leaves(blocks: list[object]) -> list[object]:
    """Every non-group block, groups opened."""
    out: list[object] = []
    for block in blocks:
        if isinstance(block, GroupBlock):
            out.extend(_leaves(list(block.blocks)))
        else:
            out.append(block)
    return out


def _note(rng: np.random.Generator) -> Document:
    """The note: text, a callout, a table with a link cell, two charts, and nested groups."""
    days = [dt.date(2026, 1, 1) + dt.timedelta(days=i) for i in range(30)]
    curve = np.cumprod(1.0 + rng.normal(0.001, 0.01, 30))
    curve[12] = np.nan  # a gap a line chart draws as a break
    equity = ChartBlock("Equity curve", days, {"Fund": curve.tolist()})
    bars = ChartBlock(
        "Bars by book", [], {"Exposure": [0.4, -0.1]}, kind="bar", labels=["Long", "Short"]
    )
    table = TableBlock(
        "Positions",
        [Column("Name", "text"), Column("Weight")],
        [[LINK_CELL, 0.12], ["Plain name", None]],
        note="None is shown as n/a.",
    )
    inner = GroupBlock("Inner pair", [TextBlock("Inner text", ["A line."]), table])
    outer = GroupBlock(
        "Outer tabs", [inner, TextBlock("Outer text", ["Beside the inner group."])], arrange="tabs"
    )
    side = GroupBlock("Side by side", [equity, bars], arrange="columns", columns=2)
    return Document(
        "Rowsley research note",
        blocks=[
            TextBlock("Summary", ["Momentum held up in January.", "Costs are not included."]),
            CalloutBlock("Data warning", ["One day is missing in March."], level="warning"),
            side,
            outer,
        ],
    )


def run(out: Path) -> Outcome:
    """A custom note: groups, tables, charts, round trips, and refusals."""
    rng = np.random.default_rng(18)
    o = Outcome()
    doc = _note(rng)
    markdown = render_markdown(doc)

    titles = [
        "Summary",
        "Data warning",
        "Equity curve",
        "Bars by book",
        "Positions",
        "Inner text",
        "Outer text",
    ]
    for title in titles:
        o.true(
            f"'{title}' once in Markdown", markdown.count(title) == 1, str(markdown.count(title))
        )
    cell_line = next((line for line in markdown.splitlines() if "link" in line and "|" in line), "")
    o.true("table link cell is not a live link", "[link](x)" not in cell_line, cell_line[:120])

    o.finding(
        "no way to walk a Document's blocks through groups: _count_charts and _leaves are 20 "
        "hand-written lines, and flatten() is the only helper"
    )
    leaves = _leaves(list(doc.blocks))
    flat = flatten(doc)
    o.true("flatten leaves no group", not any(isinstance(b, GroupBlock) for b in flat.blocks))
    o.close("flatten keeps every leaf block", len(flat.blocks), len(leaves))
    o.true(
        "flatten prefixes group titles",
        any("Inner pair" in b.title for b in flat.blocks if hasattr(b, "title")),
    )

    html = render_html(doc)
    o.true("html draws the static charts", html.count("<svg") >= 2, str(html.count("<svg")))
    o.true("html makes no anchor of the link cell", 'href="x"' not in html)

    payload = to_dict(doc)
    json.dumps(payload, allow_nan=False)  # raises on NaN, so the NaN gap must be None
    o.true("to_dict keeps the NaN gap as null", "null" in json.dumps(payload))

    md_path = out / "note.md"
    write_report(doc, md_path, options=ReportOptions(markdown_charts="files"))
    o.files.append(md_path)
    folder = out / "note_md_files"
    svgs = sorted(folder.glob("*.svg")) if folder.is_dir() else []
    charts = _count_charts(list(doc.blocks))
    o.close("one svg per chart (groups included)", float(len(svgs)), float(charts))

    o.refuses(
        "nested group in a group",
        lambda: render_html(
            Document(
                "deep",
                blocks=[
                    GroupBlock(
                        "Outer", [GroupBlock("Mid", [GroupBlock("Deep", [TextBlock("t", ["x"])])])]
                    )
                ],
            )
        ),
        (ValueError,),
        mentions="group",
    )
    o.refuses(
        "unknown callout level",
        lambda: render_markdown(Document("t", blocks=[CalloutBlock("X", ["y"], level="fatal")])),
        (ValueError,),
        mentions="level",
    )
    o.refuses(
        "slide_rows of 1.5",
        lambda: render_html(
            doc, options=ReportOptions(layout="slides", slide_rows=cast("int", 1.5))
        ),
        (ValueError,),
        mentions="slide_rows",
    )
    return o
