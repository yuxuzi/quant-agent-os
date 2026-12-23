"""`load_long`: a long CSV file (one row per date, name, and value) read to a wide table (BA-23)."""

from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

import numpy as np
import pytest

from quant_toolbox.data import TableError
from quant_toolbox.data.model import load_long, to_wide

VENDOR = """date,instrument,source,close
2026-01-05,GC,vendor_a,2050.5
2026-01-05,CL,vendor_a,71.2
2026-01-05,GC,vendor_b,2050.0
2026-01-06,GC,vendor_a,2061.0
2026-01-06,CL,vendor_a,
2026-01-07,CL,vendor_a,72.4
"""


def _file(tmp_path: Path, text: str, name: str = "prices.csv") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_a_long_file_becomes_one_column_per_name(tmp_path: Path) -> None:
    table = load_long(
        _file(tmp_path, VENDOR),
        names="instrument",
        value="close",
        where={"source": "vendor_a"},
    )
    assert table.dates == [dt.date(2026, 1, 5), dt.date(2026, 1, 6), dt.date(2026, 1, 7)]
    assert table.columns == ["CL", "GC"]
    assert table.values[0].tolist() == [71.2, 2050.5]
    # a blank close is missing, and a name with no row on a date is missing, never 0
    assert math.isnan(table.values[1, 0]) and table.values[1, 1] == 2061.0
    assert table.values[2, 0] == 72.4 and math.isnan(table.values[2, 1])


def test_where_picks_one_source(tmp_path: Path) -> None:
    table = load_long(
        _file(tmp_path, VENDOR), names="instrument", value="close", where={"source": "vendor_b"}
    )
    assert table.dates == [dt.date(2026, 1, 5)]
    assert table.columns == ["GC"] and table.values.tolist() == [[2050.0]]


def test_a_where_value_is_compared_as_text(tmp_path: Path) -> None:
    text = "date,entity,field,value\n2026-01-05,A,1,3.0\n2026-01-05,A,2,4.0\n"
    table = load_long(_file(tmp_path, text), where={"field": 2})
    assert table.values.tolist() == [[4.0]]


def test_two_rows_for_one_date_and_name_are_refused_naming_both_lines(tmp_path: Path) -> None:
    with pytest.raises(TableError, match=r"lines 2 and 4 are both 2026-01-05 for 'GC'"):
        load_long(_file(tmp_path, VENDOR), names="instrument", value="close")


def test_a_date_format_reads_every_date_by_it(tmp_path: Path) -> None:
    text = "date,entity,value\n05/01/2026,A,1.0\n06/01/2026,A,2.0\n"
    table = load_long(_file(tmp_path, text), date_format="%d/%m/%Y")
    assert table.dates == [dt.date(2026, 1, 5), dt.date(2026, 1, 6)]


def test_a_date_that_does_not_match_the_format_is_refused_with_its_line(tmp_path: Path) -> None:
    text = "date,entity,value\n05/01/2026,A,1.0\n2026-01-06,A,2.0\n"
    with pytest.raises(TableError, match=r"line 3: '2026-01-06' is not a date"):
        load_long(_file(tmp_path, text), date_format="%d/%m/%Y")


def test_the_table_is_to_wide_of_the_same_columns(tmp_path: Path) -> None:
    rng = np.random.default_rng(7)
    lines = ["date,entity,value"]
    columns: dict[str, list[object]] = {"date": [], "entity": [], "value": []}
    for day in range(1, 21):
        for name in ("A", "B", "C"):
            if rng.random() < 0.8:
                number = round(float(rng.normal()), 6)
                lines.append(f"2026-01-{day:02d},{name},{number}")
                columns["date"].append(f"2026-01-{day:02d}")
                columns["entity"].append(name)
                columns["value"].append(number)
    read = load_long(_file(tmp_path, "\n".join(lines) + "\n"))
    pivoted = to_wide(columns)
    assert read.dates == pivoted.dates and read.columns == pivoted.columns
    assert np.array_equal(read.values, pivoted.values, equal_nan=True)


@pytest.mark.parametrize(
    ("text", "kwargs", "message"),
    [
        ("date,entity,value\n2026-01-05,A,1\n", {"names": "instrument"}, "no column 'instrument'"),
        ("date,entity,value\n2026-01-05,A\n", {}, "line 2: expected 3 cells, got 2"),
        ("date,entity,value\n2026-01-05,A,abc\n", {}, "line 2: 'abc' in 'value' is not a number"),
        ("date,entity,value\n2026-01-05,A,1\n", {"where": {"entity": "B"}}, "no rows match"),
        ("date,entity,value\n", {}, "needs a header and at least one row"),
    ],
)
def test_a_file_it_cannot_read_is_refused_by_name(
    tmp_path: Path, text: str, kwargs: dict[str, object], message: str
) -> None:
    with pytest.raises(TableError, match=message):
        load_long(_file(tmp_path, text), **kwargs)  # type: ignore[arg-type]


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(TableError, match="No file at"):
        load_long(tmp_path / "absent.csv")
