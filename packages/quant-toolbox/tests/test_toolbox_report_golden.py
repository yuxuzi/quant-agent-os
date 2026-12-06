"""Golden files for `quant_toolbox.report`: a fixture document with every block type, read back
byte for byte in every text format and chart mode.

The goldens in ``tests/golden/reports/`` were written from the renderers before any option existed,
so default output must never change. pygal and plotly write a random UUID per chart (an SVG
id, a plotly div id). The test replaces those UUIDs, and only those, with fixed text; the
comparison is exact otherwise.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from pathlib import Path

import pytest

from quant_toolbox.report import (
    CalloutBlock,
    Column,
    Document,
    TableBlock,
    TextBlock,
    bar_chart,
    line_chart,
    render_html,
    render_markdown,
    to_dict,
)

GOLDEN = Path(__file__).parent / "golden" / "reports"
DATES = [dt.date(2024, 1, 31), dt.date(2024, 2, 29), dt.date(2024, 3, 29), dt.date(2024, 4, 30)]
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def fixture() -> Document:
    """Every block type, with as_of, sources, and a footer. All values are fixed."""
    returns = TableBlock(
        "Returns by horizon",
        [Column("Period", "text"), Column("Fund"), Column("Index")],
        [["1 month", 0.0123, -0.0045], ["1 year", 0.1234, None], ["Since start", -0.02, 0.0567]],
        note="Net of fees. Index is the benchmark.",
        shade=True,
    )
    metrics = TableBlock(
        "Metrics",
        [Column("Metric", "text"), Column("Fund", "number")],
        [["Sharpe ratio", 1.2345], ["Observations", 250.0], ["Trades", 1234.0]],
        row_kinds=["ratio", "number", "number"],
    )
    growth = line_chart(
        "Growth of 1",
        DATES,
        {"Fund": [1.0, 1.02, float("nan"), 1.05], "Index": [1.0, 1.01, 1.03, 1.04]},
        note="Monthly, compounded.",
    )
    years = bar_chart("Calendar years", ["2022", "2023"], {"Fund": [0.1, -0.02]}, percent=True)
    notes = TextBlock("Observations", ["First statement.", "Second | with a pipe."])
    warning = CalloutBlock("Data", ["Two days are missing from the index."], level="warning")
    return Document(
        "Golden fund",
        subtitle="A fixture for byte-identity tests",
        blocks=[returns, metrics, growth, years, notes, warning],
        footer="Past performance is not a guide.",
        as_of=dt.date(2024, 4, 30),
        sources=("fund administrator", "index provider"),
    )


def _normalise(text: str) -> str:
    """Replace the random chart ids that pygal and plotly write (a UUID per chart), and nothing
    else, with fixed text."""
    return UUID.sub("ID", text)


def _read(name: str) -> str:
    return (GOLDEN / name).read_text(encoding="utf-8")


def test_static_html_is_unchanged() -> None:
    pytest.importorskip("pygal")  # a chart is drawn by pygal, the charts extra
    assert _normalise(render_html(fixture(), charts="static")) == _read("fixture.static.html")


def test_markdown_is_unchanged() -> None:
    assert render_markdown(fixture()) == _read("fixture.md")


def test_json_is_unchanged() -> None:
    assert json.dumps(to_dict(fixture()), indent=2) + "\n" == _read("fixture.json")


def test_plotly_cdn_html_is_unchanged() -> None:
    pytest.importorskip("plotly")
    assert _normalise(render_html(fixture(), charts="interactive-cdn")) == _read("fixture.cdn.html")


def test_plotly_inline_html_is_unchanged() -> None:
    """The page inlines plotly.js (about 4.6 MB), too large to commit, so its golden is the SHA-256
    of the normalised page. A plotly upgrade changes it: regenerate it deliberately."""
    pytest.importorskip("plotly")
    text = _normalise(render_html(fixture(), charts="interactive"))
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert digest == _read("fixture.interactive.sha256").strip()
