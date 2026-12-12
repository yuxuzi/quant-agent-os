"""A raw table: every cell as text, as it arrived, from CSV, JSON, a pandas DataFrame, or Python."""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from quant_toolbox._optional import require


class CleaningError(ValueError):
    """Raised when data, a plan, or a version cannot be used; the message says what to change."""


@dataclass(frozen=True)
class RawTable:
    """Columns of text cells, nothing parsed, and each row's line in the source.

    ``lines`` follow the rows through sorting and dropping, so a finding or a change names the
    line a person sees in the original file: a CSV row's is the physical line it starts on (the
    first row after a one-line header is line 2, and a quoted cell with a line break moves the
    rows after it down); other sources count rows from 1.
    """

    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    lines: tuple[int, ...]
    source: str = ""
    notes: tuple[str, ...] = ()  # what reading the source found: rows of the wrong length

    def __post_init__(self) -> None:
        if len(self.lines) != len(self.rows):
            raise CleaningError("A raw table needs one line number per row.")
        if any(len(row) != len(self.columns) for row in self.rows):
            raise CleaningError("Every row needs one cell per column.")
        if len(set(self.columns)) != len(self.columns):
            raise CleaningError(f"Column names must be unique: {', '.join(self.columns)}.")

    def column(self, name: str) -> list[str]:
        """The cells of column ``name``."""
        if name not in self.columns:
            raise CleaningError(f"No column {name!r}; the table has {', '.join(self.columns)}.")
        at = self.columns.index(name)
        return [row[at] for row in self.rows]

    def to_csv(self) -> str:
        """The table as CSV text, every cell exactly as held."""
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(self.columns)
        writer.writerows(self.rows)
        return out.getvalue()

    def fingerprint(self) -> str:
        """SHA-256 of the CSV text; any change to a name, a cell, or the row order changes it."""
        return hashlib.sha256(self.to_csv().encode("utf-8")).hexdigest()


def _text(value: Any) -> str:
    """One value as text: None and NaN are empty, a midnight timestamp is its date."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, dt.datetime) or hasattr(value, "isoformat"):
        if str(value) in ("NaT", "nan"):
            return ""
        time = getattr(value, "time", None)
        midnight = callable(time) and time() == dt.time() and getattr(value, "tzinfo", None) is None
        if midnight and hasattr(value, "date"):
            return str(value.date().isoformat())
        return str(value.isoformat())
    text = str(value)
    return "" if text in ("<NA>", "NaT") else text


def _from_columns(columns: Mapping[str, Sequence[Any]], source: str) -> RawTable:
    names = [str(name) for name in columns]
    lengths = {name: len(values) for name, values in zip(names, columns.values(), strict=True)}
    if len(set(lengths.values())) > 1:
        listed = ", ".join(f"{name} has {count}" for name, count in lengths.items())
        raise CleaningError(f"Every column needs the same number of values: {listed}.")
    rows = list(zip(*([_text(v) for v in values] for values in columns.values()), strict=True))
    return RawTable(tuple(names), tuple(rows), tuple(range(1, len(rows) + 1)), source)


def _from_records(records: Sequence[Mapping[str, Any]], source: str) -> RawTable:
    names: list[str] = []
    for record in records:
        names += [str(key) for key in record if str(key) not in names]
    rows = [tuple(_text(record.get(name)) for name in names) for record in records]
    return RawTable(tuple(names), tuple(rows), tuple(range(1, len(rows) + 1)), source)


def _from_frame(frame: Any, source: str) -> RawTable:
    if frame.index.name is not None or any(name is not None for name in frame.index.names[1:]):
        frame = frame.reset_index()
    columns = {str(name): frame[name].tolist() for name in frame.columns}
    return _from_columns(columns, source or "DataFrame")


def _read_csv(path: Path) -> RawTable:
    parsed = []  # (the physical line a record starts on, its cells)
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle)
        start = 1
        for row in reader:
            if any(row):
                parsed.append((start, row))
            start = reader.line_num + 1  # a quoted cell may span lines
    if not parsed:
        raise CleaningError(f"{path} has no header.")
    (_, header), body = parsed[0], parsed[1:]
    names = [name.strip() or f"column_{at}" for at, name in enumerate(header, 1)]
    names = [
        name if name not in names[:at] else f"{name}_{at + 1}" for at, name in enumerate(names)
    ]
    width = max([len(names), *(len(row) for _, row in body)])
    names += [f"extra_{at}" for at in range(len(names) + 1, width + 1)]
    # A short row is padded and a long one keeps its extra cells, so no cell is lost; `check`
    # names both.
    rows = [tuple(row) + ("",) * (width - len(row)) for _, row in body]
    notes = tuple(
        f"Line {at} has {len(row)} cells; the header has {len(header)}."
        for at, row in body
        if len(row) != len(header)
    )
    return RawTable(tuple(names), tuple(rows), tuple(at for at, _ in body), str(path), notes)


def _read_json(path: Path) -> RawTable:
    data = json.loads(path.read_text("utf-8"))
    if isinstance(data, dict) and {"columns", "data"} <= set(data):  # pandas orient="split"
        return _from_records(
            [dict(zip(data["columns"], row, strict=True)) for row in data["data"]], str(path)
        )
    if isinstance(data, dict) and all(isinstance(v, list) for v in data.values()):
        return _from_columns(data, str(path))
    if isinstance(data, list) and all(isinstance(item, dict) for item in data):
        return _from_records(data, str(path))
    raise CleaningError(
        f"{path} is not a table: give a list of records, an object of columns, or pandas' "
        '"split" form ({"columns": [...], "data": [[...]]}).'
    )


def load(data: Any, *, source: str = "") -> RawTable:
    """Read ``data`` as text cells, nothing parsed or changed.

    ``data`` is a path to a ``.csv`` or ``.json`` file, a pandas DataFrame (a named index becomes a
    column), a dict of columns, a list of records, or a `RawTable`. JSON is a list of records, an
    object of columns, or pandas' ``split`` form.
    """
    if isinstance(data, RawTable):
        return data
    if isinstance(data, (str, Path)):
        path = Path(data)
        if not path.is_file():
            raise CleaningError(f"No file at {path}.")
        suffix = path.suffix.lower()
        if suffix == ".csv":
            return _read_csv(path)
        if suffix == ".json":
            return _read_json(path)
        raise CleaningError(f"Cannot read {path.name}: give a .csv or .json file, or a DataFrame.")
    if hasattr(data, "columns") and hasattr(data, "index"):
        return _from_frame(data, source)
    if isinstance(data, Mapping):
        return _from_columns(data, source)
    if isinstance(data, Sequence) and all(isinstance(item, Mapping) for item in data):
        return _from_records(data, source)
    raise CleaningError(
        "Give a .csv or .json path, a pandas DataFrame, a dict of columns, or a list of records."
    )


def to_frame(raw: RawTable, kinds: Mapping[str, str] | None = None) -> Any:
    """A pandas DataFrame of ``raw``: each column typed by its kind (from `check`), else text.

    Number columns become floats, date and datetime columns pandas timestamps, booleans
    booleans; a cell that does not read as its kind is missing. Needs pandas.
    """
    pandas = require("pandas", purpose="returning a DataFrame")
    from quant_toolbox.cleaning._cells import read_boolean, read_number

    columns: dict[str, Any] = {}
    for name in raw.columns:
        cells = raw.column(name)
        kind = (kinds or {}).get(name, "text")
        if kind == "number":
            columns[name] = [
                read.value if (read := read_number(cell)) else math.nan for cell in cells
            ]
        elif kind in ("date", "datetime"):
            columns[name] = pandas.to_datetime(
                [cell or None for cell in cells], errors="coerce", format="ISO8601"
            )
        elif kind == "boolean":
            columns[name] = pandas.array([read_boolean(cell) for cell in cells], dtype="boolean")
        else:
            columns[name] = cells
    return pandas.DataFrame(columns)
