"""TableBlock.row_kinds: each row's non-text cells take the row's kind, in every format."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import numpy as np
import pytest

from quant_toolbox.report import (
    Column,
    Document,
    TableBlock,
    render_html,
    render_markdown,
    tear_sheet,
    to_dict,
    write_report,
)
from quant_toolbox.report._document import _cell_kind


def _metrics() -> TableBlock:
    """Metrics as rows: the column says ratio, but the row kinds say percent and ratio."""
    return TableBlock(
        "Headline metrics",
        [Column("Metric", "text"), Column("Fund", "ratio")],
        [["Annualized return", 0.1905], ["Sharpe ratio", 1.4189]],
        row_kinds=["percent", "ratio"],
    )


def _document(table: TableBlock) -> Document:
    return Document("Row kinds", blocks=[table])


def test_row_kinds_format_each_row_in_its_kind_in_markdown() -> None:
    text = render_markdown(_document(_metrics()))

    assert "| Annualized return | 19.05% |" in text
    assert "| Sharpe ratio | 1.42 |" in text


def test_the_row_kind_overrides_the_column_kind_for_numbers_only() -> None:
    table = TableBlock(
        "Mixed",
        [Column("Label", "percent"), Column("Value", "percent"), Column("Name", "text")],
        [[0.5, 0.5, "x"]],
        row_kinds=["ratio"],
    )

    assert _cell_kind(table, 0, 0) == "percent"  # the first column keeps its own kind
    assert _cell_kind(table, 0, 1) == "ratio"
    assert _cell_kind(table, 0, 2) == "text"  # a text column stays text
    assert "| 50.00% | 0.50 | x |" in render_markdown(_document(table))


def test_row_kinds_must_match_the_rows_in_number() -> None:
    with pytest.raises(ValueError, match="2 kinds for 3 rows"):
        TableBlock(
            "Bad", [Column("Metric", "text")], [["a"], ["b"], ["c"]], row_kinds=["ratio"] * 2
        )


def test_row_kinds_must_be_known_kinds() -> None:
    with pytest.raises(ValueError, match="Unknown row kind\\(s\\) 'percentage'"):
        TableBlock("Bad", [Column("Metric", "text")], [["a"]], row_kinds=["percentage"])


def test_no_row_kinds_leaves_the_column_kinds_as_they_were() -> None:
    table = TableBlock("Plain", [Column("Metric", "text"), Column("Fund")], [["a", 0.1905]])

    assert "| a | 19.05% |" in render_markdown(_document(table))
    assert "row_kinds" not in to_dict(_document(table))["blocks"][0]


def test_row_kinds_are_formatted_and_shaded_in_html() -> None:
    table = TableBlock(
        "Shaded",
        [Column("Metric", "text"), Column("Fund", "ratio")],
        [["Annualized return", 0.1905], ["Max drawdown", -0.2], ["Sharpe ratio", 1.4189]],
        shade=True,
        row_kinds=["percent", "percent", "ratio"],
    )
    html = render_html(_document(table))

    assert '<td class="num gain">19.05%</td>' in html
    assert '<td class="num loss">-20.00%</td>' in html
    assert '<td class="num gain">1.42</td>' in html
    assert '<th scope="row" class="text">Annualized return</th>' in html


def test_to_dict_emits_row_kinds_only_when_set() -> None:
    with_kinds = to_dict(_document(_metrics()))["blocks"][0]
    assert with_kinds["row_kinds"] == ["percent", "ratio"]
    assert with_kinds["rows"] == [["Annualized return", 0.1905], ["Sharpe ratio", 1.4189]]


def test_excel_formats_each_cell_by_its_row_kind(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    path = write_report(_document(_metrics()), tmp_path / "rows.xlsx")
    sheet = openpyxl.load_workbook(path).worksheets[1]

    assert sheet["B2"].number_format == "0.00%" and sheet["B2"].value == pytest.approx(0.1905)
    assert sheet["B3"].number_format == "0.00" and sheet["B3"].value == pytest.approx(1.4189)


def test_pdf_shows_each_row_in_its_kind(tmp_path: Path) -> None:
    pypdf = pytest.importorskip("pypdf")
    path = write_report(_document(_metrics()), tmp_path / "rows.pdf")
    text = "\n".join(page.extract_text() for page in pypdf.PdfReader(str(path)).pages)

    assert "19.05%" in text
    assert "1.42" in text and "141.89%" not in text


def test_a_headline_table_keeps_floats_in_json() -> None:
    dates = [dt.date(2024, 1, 1) + dt.timedelta(days=index) for index in range(120)]
    returns = np.random.default_rng(3).normal(0.0005, 0.01, len(dates))
    document = tear_sheet(dates, returns, 252, name="Fund")
    headline = to_dict(document)["blocks"][0]

    assert headline["columns"] == ["Metric", "Fund"]
    assert len(headline["row_kinds"]) == len(headline["rows"])
    assert all(isinstance(row[1], float) for row in headline["rows"])
    json.dumps(headline)
