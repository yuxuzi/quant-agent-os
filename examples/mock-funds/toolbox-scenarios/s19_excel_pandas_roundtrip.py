"""Operations at Stainmore Pension: read a workbook, analyse in pandas, write a workbook back.

Quirks: a header row with a blank (trailing, so it is dropped; a blank in the middle is refused),
and a text cell in a numeric column. Every name and number is generated.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import openpyxl
from _harness import Outcome

from quant_toolbox.data import load_table, meta_path, save_table
from quant_toolbox.data.excel import read_workbook
from quant_toolbox.data.frames import from_pandas, to_pandas
from quant_toolbox.report import Column, Document, TableBlock, TextBlock
from quant_toolbox.report.excel import write_workbook


def _write_source(path: Path, header: list[object], rows: list[list[object]]) -> Path:
    """A workbook with one sheet, the given header row, and rows below it."""
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Returns"
    sheet.append(header)
    for row in rows:
        sheet.append(row)
    book.save(path)
    return path


def close_cells(got: np.ndarray, want: np.ndarray, rel: float) -> bool:
    """Same shape, same NaN places, and every number within ``rel`` relative."""
    if got.shape != want.shape or not np.array_equal(np.isnan(got), np.isnan(want)):
        return False
    keep = ~np.isnan(want)
    return bool(np.allclose(got[keep], want[keep], rtol=rel, atol=0.0))


def run(out: Path) -> Outcome:
    """Workbook in, pandas analysis, workbook out, with the table's values and dates checked."""
    rng = np.random.default_rng(19)
    o = Outcome()
    days = [dt.date(2026, 3, 2) + dt.timedelta(days=i) for i in range(20)]
    fund_a = rng.normal(0.001, 0.01, 20)
    fund_b = rng.normal(0.0005, 0.012, 20)
    fund_a[7] = np.nan  # a blank cell: missing, not zero
    fund_b[4] = np.nan  # a formula with no value saved by Excel: missing as well

    rows: list[list[object]] = []
    for i, day in enumerate(days):
        a_cell: object = None if np.isnan(fund_a[i]) else float(fund_a[i])
        b_cell: object = f"=B{i + 2}*2" if np.isnan(fund_b[i]) else float(fund_b[i])
        rows.append([day, a_cell, b_cell, None])  # the fourth header cell is blank
    rows.append(["Total", None, None, None])  # a footnote row ends the table
    source = _write_source(out / "stainmore_returns.xlsx", ["Date", "Fund A", "Fund B", None], rows)
    o.files.append(source)

    table = read_workbook(source, sheet="Returns")
    o.true(
        "trailing blank header dropped", table.columns == ["Fund A", "Fund B"], str(table.columns)
    )
    want = np.column_stack([fund_a, fund_b])
    got = table.values
    # Tolerance: openpyxl writes the source floats with one fewer significant digit in the last
    # place (differences near 1e-16 relative, seen on 10 cells), so 1e-12 is the honest bound.
    o.true("values survive the round trip", close_cells(got, want, rel=1e-12))
    o.true(
        "blank and uncached formula read as missing",
        bool(np.isnan(got[7, 0]) and np.isnan(got[4, 1])),
    )
    o.true("dates survive the read", table.dates == days, f"{table.dates[0]} .. {table.dates[-1]}")

    frame = to_pandas(table)
    frame["Spread"] = frame["Fund A"] - frame["Fund B"]  # analysis in pandas
    back = from_pandas(frame)
    o.true("pandas index holds the dates", list(frame.index.date) == days)
    o.true("from_pandas keeps the dates", back.dates == days)
    spread_want = np.where(
        np.isnan(want[:, 0]) | np.isnan(want[:, 1]), np.nan, want[:, 0] - want[:, 1]
    )
    o.true(
        "pandas spread equals numpy",
        bool(
            np.allclose(back.column("Spread"), spread_want, rtol=1e-10, atol=1e-12, equal_nan=True)
        ),
    )

    saved = save_table(out / "spread.csv", back, made_by="stainmore-s19")
    loaded = load_table(saved)
    o.close(
        "csv keeps the spread sum", float(np.nansum(loaded.values)), float(np.nansum(back.values))
    )
    o.true(
        "csv keeps values exactly",
        bool(
            np.array_equal(
                np.nan_to_num(loaded.values, nan=-9.0), np.nan_to_num(back.values, nan=-9.0)
            )
        ),
    )
    o.true("csv keeps dates", loaded.dates == days)
    o.true("fingerprint unchanged by csv", loaded.fingerprint() == back.fingerprint())
    o.true("provenance sidecar written", meta_path(saved).is_file())

    report = Document(
        "Stainmore returns",
        blocks=[
            TextBlock("Notes", ["=1+1 is a formula a spreadsheet would run."]),
            TableBlock(
                "Returns",
                [Column("Date", "text"), Column("Fund A"), Column("Fund B"), Column("Spread")],
                [
                    [day.isoformat(), *(None if np.isnan(v) else float(v) for v in row)]
                    for day, row in zip(back.dates, back.values, strict=True)
                ],
            ),
        ],
    )
    xlsx = write_workbook(report, out / "stainmore_out.xlsx")
    o.files.append(xlsx)
    book = openpyxl.load_workbook(xlsx)
    notes = book["01 Notes"]
    first = notes.cell(row=1, column=1).value
    o.true(
        "formula-like text stays text",
        str(first).lstrip("'") == "=1+1 is a formula a spreadsheet would run.",
        repr(first),
    )
    if isinstance(first, str) and first.startswith("'"):
        o.finding(
            "write_workbook stores a leading apostrophe as visible text: the cell holds "
            f"{first!r} and its quotePrefix style is 0, so Excel shows the apostrophe "
            "(report/excel.py _safe)"
        )

    again = read_workbook(xlsx, sheet="02 Returns")
    o.true("written sheet reads back as a table", again.dates == days, f"{len(again.dates)} dates")
    o.true(
        "written values survive the round trip", close_cells(again.values, back.values, rel=1e-12)
    )

    bad_header = _write_source(
        out / "bad_header.xlsx", ["Date", "Fund A", None, "Fund C"], [[days[0], 0.1, None, 0.2]]
    )
    o.refuses(
        "blank in the middle of the header",
        lambda: read_workbook(bad_header, sheet="Returns"),
        (ValueError,),
        mentions="named",
    )
    bad_number = _write_source(
        out / "bad_number.xlsx", ["Date", "Fund A"], [[days[0], 0.1], [days[1], "n/a"]]
    )
    o.refuses(
        "text in a numeric column",
        lambda: read_workbook(bad_number, sheet="Returns"),
        (ValueError,),
        mentions="not a number",
    )
    o.refuses(
        "sheet that does not exist",
        lambda: read_workbook(source, sheet="Missing"),
        (ValueError,),
        mentions="Missing",
    )
    return o
