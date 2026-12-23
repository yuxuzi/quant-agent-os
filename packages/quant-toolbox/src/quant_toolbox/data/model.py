"""The seven standard tables (decision 0037): columns, a validator, the as-of rule, wide tables.

Every table is long: one row per key. `TABLES` describes each one, `validate` names every problem
in a column-oriented ``dict[str, list]``, `as_of` picks the vintage a row list stands for, and
`to_wide` pivots a long table to the wide `Table` the tools read; `load_long` reads a long CSV file
straight to that `Table`. Pure Python and numpy.
"""

from __future__ import annotations

import csv
import datetime as dt
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np

from quant_toolbox._types import FloatArray
from quant_toolbox.data._tables import Table, TableError, parse_date
from quant_toolbox.data.sql import Rows, pivot_long

ColumnType = Literal["text", "date", "number"]


@dataclass(frozen=True)
class Column:
    """One column of a standard table: its name, its type, and whether every row must fill it."""

    name: str
    type: ColumnType
    required: bool = False


@dataclass(frozen=True)
class TableSpec:
    """A standard table: its columns, the key that makes a row unique, and what it holds."""

    name: str
    key: tuple[str, ...]
    columns: tuple[Column, ...]
    doc: str

    def column(self, name: str) -> Column | None:
        """Return the column called ``name``, or None when the table has no such column."""
        return next((column for column in self.columns if column.name == name), None)


def _req(name: str, kind: ColumnType) -> Column:
    return Column(name, kind, required=True)


def _opt(name: str, kind: ColumnType) -> Column:
    return Column(name, kind, required=False)


TABLES: Mapping[str, TableSpec] = {
    "securities": TableSpec(
        name="securities",
        key=("instrument", "valid_from"),
        columns=(
            _req("instrument", "text"),
            _req("valid_from", "date"),
            _opt("valid_to", "date"),
            _opt("ticker", "text"),
            _opt("cusip", "text"),
            _opt("isin", "text"),
            _opt("figi", "text"),
            _opt("asset_class", "text"),
            _opt("currency", "text"),
            _opt("sector", "text"),
            _opt("rating", "text"),
            _opt("issuer", "text"),
        ),
        doc="Identifiers with their history, asset class, currency, sector, rating, and issuer.",
    ),
    "prices": TableSpec(
        name="prices",
        key=("instrument", "date", "field", "source"),
        columns=(
            _req("instrument", "text"),
            _req("date", "date"),
            _req("field", "text"),
            _req("source", "text"),
            _req("value", "number"),
        ),
        doc="One price field (close, adjusted close, yield, spread) of one instrument on one day.",
    ),
    "returns": TableSpec(
        name="returns",
        key=("entity", "date", "as_of"),
        columns=(
            _req("entity", "text"),
            _req("date", "date"),
            _req("as_of", "date"),
            _req("value", "number"),
            _opt("frequency", "text"),
            _opt("basis", "text"),
            _opt("currency", "text"),
        ),
        doc="A return of a fund, book, strategy, share class, or benchmark, by vintage.",
    ),
    "holdings": TableSpec(
        name="holdings",
        key=("book", "instrument", "date"),
        columns=(
            _req("book", "text"),
            _req("instrument", "text"),
            _req("date", "date"),
            _opt("quantity", "number"),
            _opt("market_value", "number"),
            _opt("weight", "number"),
        ),
        doc="What a book held in one instrument on one day: quantity, market value, and weight.",
    ),
    "measures": TableSpec(
        name="measures",
        key=("entity", "date", "measure", "model", "as_of"),
        columns=(
            _req("entity", "text"),
            _req("date", "date"),
            _req("measure", "text"),
            _req("model", "text"),
            _req("as_of", "date"),
            _req("value", "number"),
        ),
        doc="A risk or analytics output (VaR, exposure, OAS, factor loading) by model and vintage.",
    ),
    "reference": TableSpec(
        name="reference",
        key=("kind", "name", "date"),
        columns=(
            _req("kind", "text"),
            _req("name", "text"),
            _req("date", "date"),
            _opt("value", "number"),
        ),
        doc=(
            "Named reference data: trading calendars, FX rates, benchmark constituents, and "
            "entity relations, told apart by kind."
        ),
    ),
    "weights": TableSpec(
        name="weights",
        key=("portfolio", "instrument", "date"),
        columns=(
            _req("instrument", "text"),
            _req("weight", "number"),
            _opt("portfolio", "text"),
            _opt("date", "date"),
        ),
        doc="A portfolio's weight in one instrument, on a date when the weights change over time.",
    ),
}


def validate(table_name: str, columns: Mapping[str, Sequence[Any]]) -> list[str]:
    """Return every problem with ``columns`` as ``table_name``, or an empty list when it is valid.

    ``columns`` maps each column name to its values, one per row. Problems named: an unknown
    table, a missing required column, columns of unequal length, a value of the wrong type (with
    its row), a required cell left empty, and two rows with the same key.
    """
    spec = _spec(table_name)
    problems: list[str] = []
    lengths = {len(values) for values in columns.values()}
    if len(lengths) > 1:
        problems.append("The columns have different lengths; every column needs one value per row.")
    rows = max(lengths, default=0)
    for column in spec.columns:
        if column.name not in columns:
            if column.required:
                problems.append(f"Missing required column '{column.name}' of {spec.name}.")
            continue
        for number, value in enumerate(columns[column.name], 1):
            problem = _cell_problem(column, value)
            if problem is not None:
                problems.append(f"Row {number}, column '{column.name}': {problem}")
    if table_name == "holdings" and not {"quantity", "market_value", "weight"} & set(columns):
        problems.append("holdings needs at least one of quantity, market_value, weight.")
    # Keys are compared row by row only when every column has every row; otherwise the
    # unequal lengths above are the problem to name. An optional key column left out (a weights
    # table with no date) is not part of the key.
    required = {column.name for column in spec.columns if column.required}
    keyed = [name for name in spec.key if name in columns]
    if len(lengths) <= 1 and required.intersection(spec.key) <= set(keyed):
        first_seen: dict[tuple[Any, ...], int] = {}
        for number in range(1, rows + 1):
            key = tuple(columns[name][number - 1] for name in keyed)
            if key in first_seen:
                shown = ", ".join(str(part) for part in key)
                problems.append(
                    f"Row {number} repeats the key ({', '.join(keyed)}) = ({shown}) of row "
                    f"{first_seen[key]}."
                )
            else:
                first_seen[key] = number
    return problems


def as_of(
    rows: Sequence[Mapping[str, Any]],
    date: dt.date,
    vintage: dt.date | None = None,
    *,
    key: Sequence[str] = ("entity", "date"),
) -> list[dict[str, Any]]:
    """Return one row per ``key`` group: its latest vintage at or before ``date``.

    Rows carry their vintage in ``as_of``. Without ``vintage``, each group keeps the row with the
    latest ``as_of`` that is on or before ``date``, so a restated figure replaces the original
    only from the day it was restated. With ``vintage``, each group keeps the row whose ``as_of``
    is exactly that day, and groups without one are left out. Rows are returned sorted by key.
    """
    chosen: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in rows:
        vintage_day = parse_date(row["as_of"])
        if vintage is None:
            if vintage_day > date:
                continue
        elif vintage_day != parse_date(vintage):
            continue
        group = tuple(row[name] for name in key)
        held = chosen.get(group)
        if held is None or vintage_day > parse_date(held["as_of"]):
            chosen[group] = dict(row)
    return [chosen[group] for group in sorted(chosen, key=str)]


def to_wide(
    columns: Mapping[str, Sequence[Any]],
    *,
    names: str = "entity",
    value: str = "value",
    date: str = "date",
    where: Mapping[str, object] | None = None,
) -> Table:
    """Pivot long rows to a wide `Table`: one date per row, one column per name.

    ``names`` is the column whose values become the table's columns, ``value`` the numbers, and
    ``date`` the index. ``where`` keeps only the rows whose columns equal the given values, so a
    prices table with several fields becomes one wide table per field. Two rows for the same
    date and name raise `TableError`, because a pivot would overwrite one of them.
    """
    wanted = dict(where or {})
    names_list = list(columns)
    for needed in (names, value, date, *wanted):
        if needed not in columns:
            raise TableError(f"No column '{needed}'; the table has {', '.join(names_list)}.")
    count = len(columns[date])
    kept = [
        row for row in range(count) if all(columns[name][row] == wanted[name] for name in wanted)
    ]
    if not kept:
        raise TableError("No rows match the filter, so there is no wide table to build.")
    long_rows = tuple(
        (
            parse_date(columns[date][row]),
            str(columns[names][row]),
            _float_or_none(columns[value][row]),
        )
        for row in kept
    )
    seen: set[tuple[dt.date, str]] = set()
    for day, name, _ in long_rows:
        if (day, name) in seen:
            raise TableError(
                f"Two rows for {day.isoformat()} and {name!r}; a pivot would overwrite one. If the "
                "table keeps restated vintages, take as_of() first; otherwise filter with where=."
            )
        seen.add((day, name))
    result = pivot_long(
        Rows(columns=("date", "name", "value"), rows=long_rows),
        "date",
        "name",
        "value",
        duplicates="error",
    )
    days = [parse_date(day) for day in result.column("date")]
    table_names = list(result.columns[1:])
    values = [[row[i] for i in range(1, len(row))] for row in result.rows]
    return Table(days, table_names, _matrix(values, len(days), len(table_names)))


def load_long(
    path: Path,
    *,
    date: str = "date",
    names: str = "entity",
    value: str = "value",
    where: Mapping[str, object] | None = None,
    date_format: str | None = None,
) -> Table:
    """Read a long CSV file (one row per date, name, and value) to a wide `Table`.

    A vendor delivery is usually long: a header such as ``date,instrument,source,close`` and one
    row per close. ``date``, ``names``, and ``value`` name the date column, the column whose values
    become the table's columns, and the numbers. ``where`` keeps only the rows whose columns equal
    the given values (compared as text, as a CSV holds them), so one file gives one table per source
    or field: ``where={"source": "vendor_a"}``. A blank value is missing (NaN), and a name with no
    row on a date is NaN, never 0. Dates are ISO, or read by ``date_format`` (a
    `datetime.strptime` pattern); a date that does not match it is refused with its line.

    Two kept rows for the same date and name are refused, naming both lines, because a pivot would
    overwrite one; for restated vintages take `as_of` first, or filter with ``where``. The pivot is
    `to_wide`'s, so the table is the one `to_wide` gives on the same columns. Source precedence,
    corrections, and calendars are a firm's own rules and are not applied here.
    """
    if not path.is_file():
        raise TableError(f"No file at {path}.")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        rows = [row for row in csv.reader(handle) if any(cell.strip() for cell in row)]
    if len(rows) < 2:
        raise TableError(f"{path} needs a header and at least one row.")
    header = [cell.strip() for cell in rows[0]]
    wanted = {name: str(expected) for name, expected in (where or {}).items()}
    for needed in (date, names, value, *wanted):
        if needed not in header:
            raise TableError(f"{path}: no column {needed!r}; the file has {', '.join(header)}.")
    position = {name: index for index, name in enumerate(header)}
    columns: dict[str, list[Any]] = {date: [], names: [], value: []}
    first_line: dict[tuple[dt.date, str], int] = {}
    for line, row in enumerate(rows[1:], 2):
        if len(row) != len(header):
            raise TableError(f"{path}, line {line}: expected {len(header)} cells, got {len(row)}.")
        if any(row[position[name]].strip() != expected for name, expected in wanted.items()):
            continue
        text = row[position[date]].strip()
        try:
            day = (
                dt.datetime.strptime(text, date_format).date()
                if date_format is not None
                else parse_date(text)
            )
        except (TableError, ValueError) as error:
            raise TableError(f"{path}, line {line}: {text!r} is not a date ({error}).") from None
        name = row[position[names]].strip()
        if (day, name) in first_line:
            raise TableError(
                f"{path}: lines {first_line[(day, name)]} and {line} are both {day.isoformat()} "
                f"for {name!r}; a pivot would overwrite one. If the file keeps restated vintages, "
                "take as_of() first; otherwise filter with where=."
            )
        first_line[(day, name)] = line
        cell = row[position[value]].strip()
        try:
            number = float(cell) if cell else None
        except ValueError:
            raise TableError(
                f"{path}, line {line}: {cell!r} in {value!r} is not a number."
            ) from None
        columns[date].append(day)
        columns[names].append(name)
        columns[value].append(number)
    if not columns[date]:
        raise TableError(f"{path}: no rows match {dict(wanted)}, so there is no table to build.")
    return to_wide(columns, names=names, value=value, date=date)


def _spec(table_name: str) -> TableSpec:
    spec = TABLES.get(table_name)
    if spec is None:
        raise TableError(f"No standard table {table_name!r}; the tables are {', '.join(TABLES)}.")
    return spec


def _cell_problem(column: Column, value: Any) -> str | None:
    if value is None:
        return "is empty." if column.required else None
    if column.type == "number":
        if isinstance(value, bool) or not isinstance(value, int | float):
            return f"expected a number, got {value!r}."
        return None
    if column.type == "date":
        if isinstance(value, dt.date | str):
            try:
                parse_date(value)
            except TableError:
                return f"expected a date as YYYY-MM-DD, got {value!r}."
            return None
        return f"expected a date, got {value!r}."
    if not isinstance(value, str):
        return f"expected text, got {value!r}."
    return None


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    number = float(value)
    return None if math.isnan(number) else number


def _matrix(values: list[list[Any]], rows: int, cols: int) -> FloatArray:
    grid = np.full((rows, cols), np.nan)
    for i, row in enumerate(values):
        for j, cell in enumerate(row):
            if cell is not None:
                grid[i, j] = cell
    return grid
