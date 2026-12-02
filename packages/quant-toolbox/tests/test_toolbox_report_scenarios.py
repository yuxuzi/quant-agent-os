"""Probes of every report scenario in every format: they render, and their output is well formed.

The scenarios come from `report_scenarios.py`. A probe that fails on a real defect is marked
strict xfail with the audit id it documents (``# audit: A<n>``), so the suite stays green and the
defect is recorded; when the defect is fixed, the strict mark makes the suite say so.
"""

from __future__ import annotations

import functools
import json
import re
from pathlib import Path
from typing import Any

import pytest
from report_scenarios import SCENARIOS

from quant_toolbox.report import (
    Document,
    TableBlock,
    render_html,
    render_markdown,
    to_dict,
    write_report,
)

DOCUMENT_FORMATS = ("html", "md", "json", "pdf", "xlsx")
NAN_TOKEN = re.compile(r"\b(nan|NaN|inf|Infinity)\b")
TABLE_ROW = re.compile(r"(?<!\\)\|")
# Scenarios whose conventions note says "NaN" to the reader (audit A1).
NAN_IN_PROSE = {
    "daily_full",
    "short_history",
    "monthly_fund",
    "quarterly_fund",
    "gaps_inside",
    "no_benchmark",
    "all_losses",
    "huge_values",
    "unicode_long_names",
    "all_nan_series",
}


@functools.cache
def _built(name: str) -> Document | str:
    return SCENARIOS[name]()


def _cases() -> list[Any]:
    cases: list[Any] = []
    for name in SCENARIOS:
        built = _built(name)
        formats = ("md",) if isinstance(built, str) else DOCUMENT_FORMATS
        cases += [pytest.param(name, fmt, id=f"{name}-{fmt}") for fmt in formats]
    return cases


def _text_cases() -> list[Any]:
    """The HTML and Markdown cases of every scenario: the forms a reader reads as text."""
    return [case for case in _cases() if case.values[1] in ("html", "md")]


def _markdown(name: str) -> str:
    built = _built(name)
    return built if isinstance(built, str) else render_markdown(built)


def _html(name: str) -> str:
    built = _built(name)
    if isinstance(built, str):
        pytest.skip("a Markdown run report has no HTML form")
    return render_html(built)


@pytest.mark.parametrize(("name", "fmt"), _cases())
def test_every_scenario_renders_in_every_format(tmp_path: Path, name: str, fmt: str) -> None:
    built = _built(name)
    if fmt == "pdf":
        pytest.importorskip("fpdf")
    if fmt == "xlsx":
        pytest.importorskip("openpyxl")
    if isinstance(built, str):
        assert fmt == "md"
        assert built.strip(), "a run report is empty"
        return
    target = write_report(built, tmp_path / f"{name}.{fmt}")
    assert target.stat().st_size > 0
    if fmt == "pdf":
        assert target.read_bytes().startswith(b"%PDF")


@pytest.mark.parametrize(("name", "fmt"), _text_cases())
def test_no_nan_or_inf_as_a_table_value(name: str, fmt: str) -> None:
    built = _built(name)
    if isinstance(built, str):
        pytest.skip("a run report has no tables of values")
    for block in built.blocks:
        if not isinstance(block, TableBlock):
            continue
        for row in block.rows:
            for value in row:
                if isinstance(value, float):
                    assert value == value and value not in (float("inf"), float("-inf"))
                if isinstance(value, str):
                    assert not NAN_TOKEN.search(value), f"{block.title}: {value!r}"
    text = _html(name) if fmt == "html" else _markdown(name)
    for line in text.splitlines():
        if line.lstrip().startswith(("|", "<td")):
            assert not NAN_TOKEN.search(line), line[:120]


@pytest.mark.parametrize(("name", "fmt"), _text_cases())
def test_no_literal_nan_in_reader_text(request: pytest.FixtureRequest, name: str, fmt: str) -> None:
    if name in NAN_IN_PROSE:
        request.applymarker(
            pytest.mark.xfail(
                strict=True,
                reason="audit A1: the conventions note says NaN to the reader, not 'blank'",
            )
        )
    text = _html(name) if fmt == "html" else _markdown(name)
    found = NAN_TOKEN.search(text)
    assert found is None, text[max(0, found.start() - 60) : found.end() + 20]


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_markdown_tables_have_consistent_column_counts(name: str) -> None:
    lines = _markdown(name).splitlines()
    tables: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        if line.lstrip().startswith("|"):
            current.append(line.strip())
        elif current:
            tables.append(current)
            current = []
    if current:
        tables.append(current)
    for table in tables:
        counts = [len(TABLE_ROW.split(row)) - 2 for row in table]
        assert len(set(counts)) == 1, f"column counts {counts} in {table[0][:80]}"


@pytest.mark.parametrize("name", [n for n in SCENARIOS if not isinstance(_built(n), str)])
def test_html_escapes_the_names_and_tags_it_is_given(name: str) -> None:
    html = _html(name)
    assert "<script" not in html.lower(), "a tag in a name reached the page unescaped"
    if name == "unicode_long_names":
        assert "&lt;script&gt;alert(" in html


@pytest.mark.parametrize("name", [n for n in SCENARIOS if not isinstance(_built(n), str)])
def test_json_round_trips_without_nan(name: str) -> None:
    built = _built(name)
    assert isinstance(built, Document)
    text = json.dumps(to_dict(built), allow_nan=False)
    assert json.loads(text)["title"] == built.title


# audit: A2
@pytest.mark.xfail(
    strict=True,
    reason="audit A2: the PDF's built-in font drops CJK characters, which print as '??'",
)
def test_the_unicode_scenario_keeps_its_characters_in_the_pdf(tmp_path: Path) -> None:
    pytest.importorskip("fpdf")
    pypdf = pytest.importorskip("pypdf")
    built = _built("unicode_long_names")
    assert isinstance(built, Document)
    target = write_report(built, tmp_path / "unicode.pdf")
    text = pypdf.PdfReader(str(target)).pages[0].extract_text()
    assert "中文" in text and "équilibré" in text


# audit: A3
@pytest.mark.xfail(
    strict=True,
    reason="audit A3: sheet names are cut at 28 characters, with illegal characters left as "
    "double spaces ('Macro  monthly retu')",
)
def test_excel_sheet_names_read_as_their_titles(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    built = _built("daily_full")
    assert isinstance(built, Document)
    target = write_report(built, tmp_path / "daily.xlsx")
    names = openpyxl.load_workbook(target).sheetnames
    assert all("  " not in name and not name.endswith(" ") for name in names), names


def test_every_document_scenario_is_a_document_with_blocks() -> None:
    for name, builder in SCENARIOS.items():
        built = _built(name)
        assert callable(builder)
        assert isinstance(built, str) or built.blocks, name
