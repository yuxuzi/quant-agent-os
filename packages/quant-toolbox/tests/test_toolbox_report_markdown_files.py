"""Markdown chart files: ``markdown_charts="files"`` writes each chart as an SVG beside the ``.md``
and links it by a relative path. The text is golden (``golden/reports/files.md``); the files are
checked by name and by content. Default Markdown is unchanged (see the golden tests)."""

from __future__ import annotations

import datetime as dt
import os
import stat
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
LINKS = ["fund_md_files/01-growth-of-1.svg", "fund_md_files/02-calendar-years.svg"]
DATES = [dt.date(2024, 1, 31), dt.date(2024, 2, 29)]


def test_the_markdown_with_chart_links_is_golden() -> None:
    text = _markdown(fixture(), ReportOptions(markdown_charts="files"), LINKS)

    assert text == (GOLDEN / "files.md").read_text(encoding="utf-8")


def test_write_report_writes_each_chart_beside_the_markdown(tmp_path: Path) -> None:
    pytest.importorskip("pygal")
    options = ReportOptions(markdown_charts="files", colours=("#0b3d91", "#c8102e"))
    path = write_report(fixture(), tmp_path / "fund.md", options=options)

    assert path.read_text(encoding="utf-8") == (GOLDEN / "files.md").read_text(encoding="utf-8")
    folder = tmp_path / "fund_md_files"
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
    assert not (tmp_path / "t_md_files").exists()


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
    assert not (tmp_path / "fund_md_files").exists()


def test_an_obsolete_chart_is_removed_when_the_report_is_written_again(tmp_path: Path) -> None:
    pytest.importorskip("pygal")
    options = ReportOptions(markdown_charts="files")
    write_report(fixture(), tmp_path / "fund.md", options=options)
    one = Document("Again", blocks=[line_chart("Equity", DATES, {"Fund": [1.0, 1.1]})])
    write_report(one, tmp_path / "fund.md", options=options)

    names = sorted(item.name for item in (tmp_path / "fund_md_files").iterdir())
    assert names == ["01-equity.svg"]


def test_the_md_and_qmd_siblings_keep_separate_folders(tmp_path: Path) -> None:
    pytest.importorskip("pygal")
    write_report(fixture(), tmp_path / "fund.md", options=ReportOptions(markdown_charts="files"))
    write_report(fixture(), tmp_path / "fund.qmd")

    for folder in ("fund_md_files", "fund_qmd_files"):
        names = sorted(item.name for item in (tmp_path / folder).iterdir())
        assert names == ["01-growth-of-1.svg", "02-calendar-years.svg"]
    assert "fund_md_files/01-growth-of-1.svg" in (tmp_path / "fund.md").read_text("utf-8")
    assert "fund_qmd_files/01-growth-of-1.svg" in (tmp_path / "fund.qmd").read_text("utf-8")


def test_a_title_of_300_characters_writes_a_short_file_name(tmp_path: Path) -> None:
    pytest.importorskip("pygal")
    long = Document("Long", blocks=[line_chart("a" * 300, DATES, {"Fund": [1.0, 1.1]})])
    write_report(long, tmp_path / "long.md", options=ReportOptions(markdown_charts="files"))

    (name,) = [item.name for item in (tmp_path / "long_md_files").iterdir()]
    assert name == "01-" + "a" * 60 + ".svg"
    assert "(long_md_files/01-" + "a" * 60 + ".svg)" in (tmp_path / "long.md").read_text("utf-8")


def _snapshot(folder: Path) -> dict[str, str]:
    return {item.name: item.read_text(encoding="utf-8") for item in folder.iterdir()}


def test_a_failed_folder_rename_keeps_the_old_text_and_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("pygal")
    options = ReportOptions(markdown_charts="files")
    path = write_report(fixture(), tmp_path / "fund.md", options=options)
    old_text = path.read_text(encoding="utf-8")
    old_folder = _snapshot(tmp_path / "fund_md_files")
    real_rename = Path.rename

    def fail_the_new_folder(self: Path, target: str | Path) -> Path:
        if self.name.startswith(".fund_md_files.") and ".old-" not in self.name:
            raise OSError("disk full")
        return real_rename(self, target)

    monkeypatch.setattr(Path, "rename", fail_the_new_folder)
    changed = Document("Changed", blocks=[line_chart("New", DATES, {"Fund": [1.0, 1.1]})])
    with pytest.raises(OSError, match="disk full"):
        write_report(changed, tmp_path / "fund.md", options=options)
    monkeypatch.undo()

    assert path.read_text(encoding="utf-8") == old_text
    assert _snapshot(tmp_path / "fund_md_files") == old_folder
    assert [item.name for item in tmp_path.iterdir() if item.name.startswith(".")] == []


def test_a_failed_text_replace_restores_the_old_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    pytest.importorskip("pygal")
    options = ReportOptions(markdown_charts="files")
    path = write_report(fixture(), tmp_path / "fund.md", options=options)
    old_text = path.read_text(encoding="utf-8")
    old_folder = _snapshot(tmp_path / "fund_md_files")
    real_replace = os.replace

    def fail_the_text(src: str | Path, dst: str | Path) -> None:
        if Path(dst).name == "fund.md":
            raise OSError("text write refused")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", fail_the_text)
    changed = Document("Changed", blocks=[line_chart("New", DATES, {"Fund": [1.0, 1.1]})])
    with pytest.raises(OSError, match="text write refused"):
        write_report(changed, tmp_path / "fund.md", options=options)
    monkeypatch.undo()

    assert path.read_text(encoding="utf-8") == old_text
    assert _snapshot(tmp_path / "fund_md_files") == old_folder
    assert [item.name for item in tmp_path.iterdir() if item.name.startswith(".")] == []


def test_the_suffix_keeps_its_case_in_the_folder_name(tmp_path: Path) -> None:
    pytest.importorskip("pygal")
    write_report(fixture(), tmp_path / "fund.MD", options=ReportOptions(markdown_charts="files"))

    assert (tmp_path / "fund_MD_files" / "01-growth-of-1.svg").is_file()
    # The exact names: a case-insensitive file system would match fund_md_files as well.
    assert sorted(item.name for item in tmp_path.iterdir()) == ["fund.MD", "fund_MD_files"]


def test_a_plain_markdown_rewrite_removes_the_chart_folder_of_an_earlier_one(
    tmp_path: Path,
) -> None:
    pytest.importorskip("pygal")
    write_report(fixture(), tmp_path / "fund.md", options=ReportOptions(markdown_charts="files"))
    assert (tmp_path / "fund_md_files").is_dir()

    write_report(fixture(), tmp_path / "fund.md", options=ReportOptions())

    assert not (tmp_path / "fund_md_files").exists()
    assert sorted(item.name for item in tmp_path.iterdir()) == ["fund.md"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_a_report_and_its_chart_folder_are_as_private_as_the_umask(tmp_path: Path) -> None:
    pytest.importorskip("pygal")
    options = ReportOptions(markdown_charts="files")
    old = os.umask(0o077)
    try:
        path = write_report(fixture(), tmp_path / "fund.md", options=options)
    finally:
        os.umask(old)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE((tmp_path / "fund_md_files").stat().st_mode) == 0o700
