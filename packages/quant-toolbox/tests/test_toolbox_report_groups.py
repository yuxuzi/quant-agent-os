"""Groups: columns and tabs in HTML without script, one copy of plotly.js on a page however the
charts nest, flattening for the formats that cannot draw a group, and nesting refused past once.

``groups_document`` has a columns group at place 1 (its id is ``g1``) and a tabs group at place 2
(``g2``). The tabs hold text, a chart, and a columns group nested once (``g2-2``).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from test_toolbox_report_golden import _normalise

from quant_toolbox.performance import BACKEND_VARIABLE
from quant_toolbox.report import (
    CalloutBlock,
    ChartBlock,
    Column,
    Document,
    TableBlock,
    TextBlock,
    bar_chart,
    line_chart,
    render_html,
    render_markdown,
    to_dict,
    write_report,
)
from quant_toolbox.report._document import GroupBlock, flatten
from quant_toolbox.report._options import ReportOptions

GOLDEN = Path(__file__).parent / "golden" / "reports"
DATES = [dt.date(2024, 1, 31), dt.date(2024, 2, 29), dt.date(2024, 3, 29)]


def table(title: str = "Returns") -> TableBlock:
    return TableBlock(title, [Column("Period", "text"), Column("Fund")], [["1Y", 0.1]])


def growth(title: str = "Growth") -> ChartBlock:
    return line_chart(title, DATES, {"Fund": [1.0, 1.1, 1.2]})


def groups_document() -> Document:
    """A columns group with a table and a chart, and a tabs group with text, a chart, and a
    columns group nested once."""
    inner = GroupBlock(
        "Breakdown",
        [table("Sectors"), bar_chart("Exposure", ["A", "B"], {"x": [1.0, 2.0]})],
    )
    tabs = GroupBlock(
        "Views",
        [TextBlock("Notes", ["Read first."]), growth("Growth in tab two"), inner],
        arrange="tabs",
    )
    columns = GroupBlock("Returns", [table("Monthly"), growth("Growth in a column")], columns=2)
    return Document(
        "Grouped fund",
        blocks=[CalloutBlock("Data", ["One day missing."]), columns, tabs],
        footer="Past performance is not a guide.",
    )


def _without_bundle(html: str) -> str:
    """The page without its scripts, so a check of the markup does not read plotly.js."""
    return re.sub(r"<script\b.*?</script>", "", html, flags=re.DOTALL)


def _panel(html: str, panel_id: str, next_id: str) -> str:
    """The markup of one tab panel: from its id to the next panel's id."""
    return html.split(f'id="{panel_id}"')[1].split(f'id="{next_id}"')[0]


def test_a_group_arranges_columns_or_tabs_and_nests_once() -> None:
    assert GroupBlock("G", [table()]).arrange == "columns"
    with pytest.raises(ValueError, match="arranged as columns or tabs"):
        GroupBlock("G", [table()], arrange="accordion")
    with pytest.raises(ValueError, match="at least 1"):
        GroupBlock("G", [table()], columns=0)
    with pytest.raises(ValueError, match="Groups nest once"):
        GroupBlock("Outer", [GroupBlock("Middle", [GroupBlock("Deep", [table()])])])
    GroupBlock("Ok", [GroupBlock("Once", [table()])])  # one level is allowed


def test_flatten_keeps_each_group_title_as_a_prefix() -> None:
    flat = flatten(groups_document())

    assert [block.title for block in flat.blocks] == [
        "Data",
        "Returns — Monthly",
        "Returns — Growth in a column",
        "Views — Notes",
        "Views — Growth in tab two",
        "Views — Breakdown — Sectors",
        "Views — Breakdown — Exposure",
    ]
    assert all(not isinstance(block, GroupBlock) for block in flat.blocks)


def test_flatten_of_a_document_without_groups_keeps_its_blocks() -> None:
    document = Document("Plain", blocks=[table()], footer="F")

    assert flatten(document).blocks == document.blocks
    assert render_markdown(flatten(document)) == render_markdown(document)


def test_json_writes_a_group_as_its_arrangement_and_blocks() -> None:
    data = to_dict(groups_document())["blocks"]
    group = {key: value for key, value in data[1].items() if key != "blocks"}

    assert group == {"type": "group", "title": "Returns", "arrange": "columns", "columns": 2}
    assert [child["type"] for child in data[1]["blocks"]] == ["table", "chart"]
    assert data[2]["arrange"] == "tabs"
    assert data[2]["blocks"][2]["type"] == "group"
    json.dumps(data)


def test_a_tabs_page_is_scriptless_and_hides_panels_without_display_none() -> None:
    pytest.importorskip("pygal")  # a chart is drawn by pygal, the charts extra
    html = render_html(groups_document())

    assert "<script" not in html
    assert 'class="tab-input" checked' in html  # the first tab is open
    assert ".tab-panel { visibility: hidden; height: 0; overflow: hidden; }" in html
    assert "display:none" not in html.replace(" ", "")
    assert "#g2-1:checked ~ .tab-panels > #g2-p1" in html  # the rule that shows a tab


@pytest.mark.parametrize("charts", ["static", "interactive"])
def test_a_chart_in_a_second_tab_and_in_a_column_draws_in_both_modes(charts: str) -> None:
    pytest.importorskip("pygal" if charts == "static" else "plotly")
    html = render_html(groups_document(), charts=charts)

    markup = _without_bundle(html)
    assert "display:none" not in markup.replace(" ", "")
    assert "display: none" not in markup
    column_chart = html.split("<h3>Growth in a column</h3>")[1].split("</figure>")[0]
    tab_chart = _panel(html, "g2-p1", "g2-p2")
    if charts == "static":
        assert 'viewBox="0 0 400 320"' in column_chart  # a column is narrower
        assert 'viewBox="0 0 720 320"' in tab_chart  # a tab is page width
    else:
        assert "<div" in tab_chart and "plotly" in tab_chart.lower()


def test_a_page_with_nested_charts_has_one_plotly_bundle() -> None:
    pytest.importorskip("plotly")
    html = render_html(groups_document(), charts="interactive")

    assert html.count("plotly.js v") == 1  # the bundle, inline once


def test_the_first_chart_carries_plotly_js_when_it_sits_in_a_tab() -> None:
    pytest.importorskip("plotly")
    document = Document(
        "Nested first", blocks=[GroupBlock("G", [growth("Nested")], arrange="tabs")]
    )
    html = render_html(document, charts="interactive")

    assert html.count("plotly.js v") == 1


def test_the_cdn_page_loads_plotly_once_and_inline_nowhere() -> None:
    pytest.importorskip("plotly")
    html = render_html(groups_document(), charts="interactive-cdn")

    assert html.count("cdn.plot.ly") == 1
    assert "plotly.js v" not in html


def test_plotly_fits_its_container_inside_a_group_and_its_default_is_the_same() -> None:
    """plotly 7 already writes ``{"responsive": true}`` by default, so the explicit setting a group
    asks for is the same output as the default: a plain page does not change."""
    pytest.importorskip("plotly")
    from quant_toolbox.report.interactive import chart_html

    block = growth("Top")
    fitted = _normalise(chart_html(block, include_plotlyjs=False, responsive=True))
    assert fitted == _normalise(chart_html(block, include_plotlyjs=False))
    assert '"responsive": true' in chart_html(block, include_plotlyjs=False)


def test_a_group_numbers_its_tables_and_figures_in_reading_order() -> None:
    pytest.importorskip("pygal")  # a chart is drawn by pygal, the charts extra
    html = render_html(groups_document(), options=ReportOptions(numbered=True))

    assert "<h3>Table 1. Monthly</h3>" in html
    assert "<h3>Figure 1. Growth in a column</h3>" in html
    assert 'label for="g2-2">Breakdown</label>' in html


def test_the_groups_page_is_unchanged() -> None:
    pytest.importorskip("pygal")
    text = _normalise(render_html(groups_document(), charts="static"))

    assert text == (GOLDEN / "groups.static.html").read_text(encoding="utf-8")


def test_the_groups_cdn_page_is_unchanged() -> None:
    pytest.importorskip("plotly")
    text = _normalise(render_html(groups_document(), charts="interactive-cdn"))

    assert text == (GOLDEN / "groups.cdn.html").read_text(encoding="utf-8")


def test_the_flattened_markdown_is_unchanged() -> None:
    text = render_markdown(groups_document())

    assert text == (GOLDEN / "groups.md").read_text(encoding="utf-8")


NUMPY_ONLY = r"""
import importlib.abc, sys

BLOCKED = {"pygal", "plotly", "openpyxl", "fpdf", "pandas", "empyrical", "scipy", "sqlalchemy"}

class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ImportError(f"blocked: {name}")
        return None

sys.meta_path.insert(0, Block())
from quant_toolbox.report import Column, Document, render_html, render_markdown, to_dict
from quant_toolbox.report import TableBlock
from quant_toolbox.report._document import GroupBlock

table = TableBlock("T", [Column("A"), Column("B")], [[1.0, 2.0]])
tiles = TableBlock("Tiles", [Column("A"), Column("B")], [[1.0, 2.0], [0.1, -0.1]], display="tiles")
document = Document("Table only", blocks=[GroupBlock("G", [table, tiles], arrange="tabs"), table])
assert "<table" in render_html(document)
assert "| A | B |" in render_markdown(document)
assert to_dict(document)["blocks"][0]["type"] == "group"
assert not BLOCKED & {m.split(".")[0] for m in sys.modules}
print("ok")
"""


def test_a_table_only_document_renders_with_numpy_alone() -> None:
    environment = {key: value for key, value in os.environ.items() if key != BACKEND_VARIABLE}
    done = subprocess.run(
        [sys.executable, "-c", NUMPY_ONLY],
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "ok"


def test_the_pdf_and_excel_of_a_grouped_document_are_written(tmp_path: Path) -> None:
    pytest.importorskip("fpdf")
    pytest.importorskip("openpyxl")

    assert write_report(groups_document(), tmp_path / "g.pdf").read_bytes().startswith(b"%PDF")
    assert write_report(groups_document(), tmp_path / "g.xlsx").stat().st_size > 0
