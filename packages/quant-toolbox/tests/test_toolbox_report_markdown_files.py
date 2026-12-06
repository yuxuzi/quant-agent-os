"""Markdown chart files: ``markdown_charts="files"`` writes each chart as an SVG beside the ``.md``
and links it by a relative path. The text is golden (``golden/reports/files.md``); the files are
checked by name and by content. Default Markdown is unchanged (see the golden tests)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from test_toolbox_report_golden import fixture

from quant_toolbox.report import (
    ChartBlock,
    Document,
    GroupBlock,
    TextBlock,
    line_chart,
    render_markdown,
    write_report,
)
from quant_toolbox.report._document import _charts_in_order, _markdown
from quant_toolbox.report._options import ReportOptions

GOLDEN = Path(__file__).parent / "golden" / "reports"
LINKS = ["fund_files/01-growth-of-1.svg", "fund_files/02-calendar-years.svg"]


def test_the_markdown_with_chart_links_is_golden() -> None:
    text = _markdown(fixture(), ReportOptions(markdown_charts="files"), LINKS)

    assert text == (GOLDEN / "files.md").read_text(encoding="utf-8")


def test_write_report_writes_each_chart_beside_the_markdown(tmp_path: Path) -> None:
    pytest.importorskip("pygal")
    options = ReportOptions(markdown_charts="files", colours=("#0b3d91", "#c8102e"))
    path = write_report(fixture(), tmp_path / "fund.md", options=options)

    assert path.read_text(encoding="utf-8") == (GOLDEN / "files.md").read_text(encoding="utf-8")
    folder = tmp_path / "fund_files"
    assert sorted(item.name for item in folder.iterdir()) == [
        "01-growth-of-1.svg",
        "02-calendar-years.svg",
    ]
    for item in folder.iterdir():
        text = item.read_text(encoding="utf-8")
        assert text.lstrip().startswith("<?xml") and "<svg" in text
        assert "<script" not in text
    assert "#0b3d91" in (folder / "01-growth-of-1.svg").read_text(encoding="utf-8")


def test_without_charts_no_folder_is_made(tmp_path: Path) -> None:
    document = Document("Text only", blocks=[TextBlock("Notes", ["One."])])
    path = write_report(document, tmp_path / "t.md", options=ReportOptions(markdown_charts="files"))

    assert "![" not in path.read_text(encoding="utf-8")
    assert not (tmp_path / "t_files").exists()


def test_a_group_chart_is_numbered_in_reading_order_and_its_title_is_kept() -> None:
    dates = [dt.date(2024, 1, 31), dt.date(2024, 2, 29)]
    chart = line_chart("Equity", dates, {"Fund": [1.0, 1.1]})
    document = Document(
        "Grouped",
        blocks=[
            GroupBlock("Pair", [TextBlock("Notes", ["x"]), chart], arrange="tabs"),
            line_chart("Drawdown, 2024!", dates, {"Fund": [0.0, -0.1]}),
        ],
    )
    charts = _charts_in_order(document)

    assert [c.title for c in charts] == ["Pair — Equity", "Drawdown, 2024!"]
    text = _markdown(document, ReportOptions(markdown_charts="files"), ["a", "b"])
    assert "![Pair — Equity](a)" in text and "![Drawdown, 2024!](b)" in text


def test_a_title_with_brackets_is_escaped_in_the_link_text() -> None:
    chart = ChartBlock("Returns [net]", [dt.date(2024, 1, 31)], {"Fund": [0.1]})
    text = _markdown(Document("T", blocks=[chart]), None, ["t_files/01-returns-net.svg"])

    assert "![Returns \\[net\\]](t_files/01-returns-net.svg)" in text


def test_render_markdown_refuses_files_because_it_writes_no_file() -> None:
    with pytest.raises(ValueError, match="use write_report"):
        render_markdown(fixture(), options=ReportOptions(markdown_charts="files"))


def test_a_missing_charts_extra_refuses_before_any_file_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from quant_toolbox import MissingExtraError
    from quant_toolbox.report import svg

    def no_pygal(*args: object, **kwargs: object) -> None:
        raise MissingExtraError("pygal is needed for drawing static charts")

    monkeypatch.setattr(svg, "require", no_pygal)
    with pytest.raises(MissingExtraError):
        write_report(
            fixture(), tmp_path / "fund.md", options=ReportOptions(markdown_charts="files")
        )
    assert not (tmp_path / "fund.md").exists()
    assert not (tmp_path / "fund_files").exists()
