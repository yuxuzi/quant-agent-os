"""Write a report as one Excel workbook: each table on its own sheet, each chart with its data.

Cells hold real numbers with number formats, so people can work with them. Text that a
spreadsheet would run as a formula is written so that it stays text. Each block gets a sheet
named ``NN Title`` (``NN`` is its place in the document). A chart's sheet holds its data and a
native Excel line or bar chart drawn from that data. Needs openpyxl: the ``excel`` extra.
Importing this module never fails; writing without openpyxl raises
`quant_toolbox.MissingExtraError`.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from quant_toolbox._optional import require
from quant_toolbox.report._document import (
    Block,
    CalloutBlock,
    Cell,
    ChartBlock,
    Document,
    TableBlock,
    TextBlock,
    _cell_kind,
    flatten,
    provenance,
)

SHEET_NAME_LIMIT = 31
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_FORMATS = {"percent": "0.00%", "ratio": "0.00"}
_ILLEGAL_SHEET = re.compile(r"[\[\]:*?/\\]")


def write_workbook(document: Document, path: Path) -> Path:
    """Write each block to its own sheet (tables with their notes, charts with their data and a
    native chart), and return ``path``. The first sheet, About, holds the title and provenance."""
    openpyxl = require("openpyxl", purpose="writing Excel workbooks")
    document = flatten(document)
    workbook = openpyxl.Workbook()
    first = workbook.active
    first.title = "About"
    first.append([_safe(document.title)])
    if document.subtitle:
        first.append([_safe(document.subtitle)])
    if provenance(document):
        first.append([_safe(provenance(document))])
    if document.footer:
        first.append([])
        first.append([_safe(document.footer)])
    used = {"About"}
    for number, block in enumerate(document.blocks, 1):
        sheet = workbook.create_sheet(_sheet_name(number, block.title, used))
        if isinstance(block, ChartBlock):
            _chart_sheet(sheet, block)
        else:
            _block_sheet(sheet, block)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
    return path


def _block_sheet(sheet: Any, block: Block) -> None:
    if isinstance(block, CalloutBlock):
        for line in block.lines:
            sheet.append([_safe(f"{block.level.title()}: {line}")])
    elif isinstance(block, TextBlock):
        for line in block.lines:
            sheet.append([_safe(line)])
    elif isinstance(block, TableBlock):
        sheet.append([_safe(column.name) for column in block.columns])
        for row_number, row in enumerate(block.rows, 2):
            sheet.append([_cell(value) for value in row])
            for position, value in enumerate(row):
                fmt = _number_format(value, _cell_kind(block, row_number - 2, position))
                if fmt:
                    sheet.cell(row=row_number, column=position + 1).number_format = fmt
        if block.note:
            sheet.append([])
            sheet.append([_safe(block.note)])


def _chart_sheet(sheet: Any, block: ChartBlock) -> None:
    """A chart's data, one column per series, and the native chart beside it."""
    from openpyxl.chart import BarChart, LineChart, Reference
    from openpyxl.utils import get_column_letter

    if block.kind == "bar":
        sheet.append(["Label", *(_safe(name) for name in block.series)])
        for position, label in enumerate(block.labels):
            values = [_cell(series[position]) for series in block.series.values()]
            sheet.append([_safe(label), *values])
    else:
        sheet.append(["Date", *(_safe(name) for name in block.series)])
        for position, day in enumerate(block.dates):
            values = [_cell(series[position]) for series in block.series.values()]
            sheet.append([day, *values])
            sheet.cell(row=position + 2, column=1).number_format = "yyyy-mm-dd"
    width = len(block.series)
    count = len(block.labels) if block.kind == "bar" else len(block.dates)
    value_format = "0.00%" if block.percent else "#,##0.00"
    for row_number in range(2, count + 2):
        for column_number in range(2, width + 2):
            sheet.cell(row=row_number, column=column_number).number_format = value_format
    if not width or not count:
        return
    chart: Any = BarChart() if block.kind == "bar" else LineChart()
    chart.title = block.title
    chart.width, chart.height = 18, 9
    chart.add_data(
        Reference(sheet, min_col=2, max_col=width + 1, min_row=1, max_row=count + 1),
        titles_from_data=True,
    )
    chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=count + 1))
    sheet.add_chart(chart, f"{get_column_letter(width + 3)}2")


def _number_format(value: Cell, kind: str) -> str | None:
    """The Excel format of a table cell of ``kind``: a count or amount as format_cell shows it."""
    if kind == "number":
        if not isinstance(value, int | float) or isinstance(value, bool):
            return None
        whole = float(value).is_integer() or abs(value) >= 100
        return "#,##0" if whole else "#,##0.00"
    return _FORMATS.get(kind)


def _cell(value: Any) -> Any:
    if isinstance(value, str):
        return _safe(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _safe(text: str) -> str:
    """Keep text from running as a formula when the workbook is opened."""
    return "'" + text if text.startswith(_FORMULA_START) else text


def _sheet_name(number: int, title: str, used: set[str]) -> str:
    """``NN Title``: a two-digit place, illegal characters as '-', single spaces, at most 31
    characters, and unique without regard to case."""
    prefix = f"{number:02d} "
    room = SHEET_NAME_LIMIT - len(prefix)
    text = " ".join(_ILLEGAL_SHEET.sub("-", title).split()).strip("' ")
    base = text[:room].rstrip("' ") or "Sheet"
    name = prefix + base
    counter = 2
    while name.lower() in {item.lower() for item in used}:
        suffix = f" {counter}"
        name = prefix + base[: room - len(suffix)].rstrip("' ") + suffix
        counter += 1
    used.add(name)
    return name
