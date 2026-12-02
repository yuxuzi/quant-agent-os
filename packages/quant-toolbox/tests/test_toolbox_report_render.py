"""Rendering fixes for `quant_toolbox.report`: one test per audit item, read back from the output.

Each test names its audit id. A test that needs an optional extra or a font found on the machine
is skipped when it is absent; the rest run offline everywhere.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from quant_toolbox.report import (
    ChartBlock,
    Document,
    line_chart,
    render_markdown,
    write_report,
)
from quant_toolbox.report._document import COLOURS, format_cell

DATES = [dt.date(2024, 1, 31), dt.date(2024, 2, 29), dt.date(2024, 3, 31)]


def _contrast(hex_colour: str) -> float:
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    luminance = 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    return 1.05 / (luminance + 0.05)


# audit: A14
def test_a_markdown_line_chart_is_a_table_of_its_series() -> None:
    chart = line_chart(
        "Growth",
        DATES,
        {"Fund": [100.0, 110.0, 99.0], "Index": [100.0, float("nan"), 120.0]},
        percent=False,
    )
    document = Document("Doc", blocks=[chart])
    text = render_markdown(document)
    assert "| Series | Start | End | Low | High |" in text
    assert "| Fund | 100 | 99 | 99 | 110 |" in text
    assert "| Index | 100 | 120 | 100 | 120 |" in text
    assert "Dates 2024-01-31 to 2024-03-31." in text
    assert "The HTML report draws this chart." in text
    assert "A chart: see the HTML report" not in text


# audit: A14
def test_a_markdown_percent_chart_shows_change_and_bar_charts_label_by_series() -> None:
    growth = ChartBlock("Returns", DATES, {"Fund": [0.01, 0.05, 0.03]}, percent=True)
    bars = ChartBlock(
        "Monthly",
        [],
        {"Fund": [0.01, -0.02], "Index": [0.0, 0.03]},
        kind="bar",
        labels=["Jan", "Feb"],
        percent=True,
    )
    text = render_markdown(Document("Doc", blocks=[growth, bars]))
    assert "| Series | Start | End | Change |" in text
    assert "| Fund | 1.00% | 3.00% | 2.00% |" in text
    assert "| Label | Fund | Index |" in text
    assert "| Feb | -2.00% | 3.00% |" in text


# audit: A20
def test_a_number_shows_no_decimals_when_whole_or_large_and_two_when_small() -> None:
    assert format_cell(7, "number") == "7"
    assert format_cell(150.0, "number") == "150"
    assert format_cell(12345.678, "number") == "12,346"
    assert format_cell(0.5, "number") == "0.50"
    assert format_cell(-0.5, "number") == "-0.50"
    assert format_cell(float("nan"), "number") == "n/a"


# audit: A29
def test_the_palette_has_ten_distinct_colours_readable_on_white() -> None:
    assert len(COLOURS) == 10
    assert len(set(COLOURS)) == 10
    for colour in COLOURS:
        assert _contrast(colour) >= 3.0, colour
        assert not all(int(colour[i : i + 2], 16) < 0x50 for i in (1, 3, 5)), colour


def test_a_markdown_document_keeps_its_table_column_counts() -> None:
    chart = line_chart("Growth", DATES, {"A": [1.0, 2.0, 3.0]})
    lines = [
        ln for ln in render_markdown(Document("D", blocks=[chart])).splitlines() if ln[:1] == "|"
    ]
    counts = {line.count("|") for line in lines}
    assert len(counts) == 1


def test_a_chart_block_rejects_a_mismatched_series_length() -> None:
    with pytest.raises(ValueError):
        ChartBlock("x", DATES, {"A": [1.0]})


def test_write_report_still_writes_a_markdown_file(tmp_path: Path) -> None:
    target = write_report(
        Document("D", blocks=[line_chart("G", DATES, {"A": [1.0, 2.0, 3.0]})]), tmp_path / "r.md"
    )
    assert "| Series |" in target.read_text(encoding="utf-8")
