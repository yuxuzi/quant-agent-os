"""Tables: one per file, a date column, then numeric columns; and price panels built on them.

Signals, weights, returns, positions, and prices all use this shape, so one application's output
is the next one's input, and a firm can replace any stage with a system that writes the same
file. `save_table` also writes ``<file>.meta.json``, recording what made the file and from what.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import math
import re
import warnings
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from quant_toolbox._types import FloatArray

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# An ISO date with a time, as pandas and spreadsheets export a date column: 2024-01-09 00:00:00.
_ISO_STAMP = re.compile(
    r"(\d{4}-\d{2}-\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d+))?)?(?:Z|[+-]00:?00)?"
)
# Cells that mean a missing value, stripped and lower-cased: the platform's datasets read the same
# (tests/contract/test_missing_cells.py); the cleaning tools read more (cleaning.MISSING_TOKENS).
MISSING_CELLS = frozenset({"", "na", "n/a", "nan", "null", "none", "#n/a", "#na", "#n/a n/a"})
# Labels a spreadsheet's summary row carries in its date column.
SUMMARY_LABELS = frozenset(
    {"total", "totals", "grand total", "subtotal", "sum", "average", "avg", "mean", "ytd", "itd"}
)
# Text dates an administrator writes; a column is read in one order or refused as ambiguous.
_DAY_FIRST = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y")
_MONTH_FIRST = ("%m/%d/%Y", "%m-%d-%Y", "%m.%d.%Y")


class TableError(ValueError):
    """Raised when a table cannot be used; the message says what to fix."""


@dataclass(frozen=True)
class Table:
    """``values`` for ``columns`` at ``dates``, with missing values as NaN."""

    dates: list[dt.date]
    columns: list[str]
    values: FloatArray

    def __post_init__(self) -> None:
        if self.values.shape != (len(self.dates), len(self.columns)):
            raise TableError("A table needs one row per date and one column per name.")
        if not self.dates:
            raise TableError("A table needs at least one date.")
        if len(set(self.columns)) != len(self.columns):
            raise TableError("Column names must be unique.")
        if len(self.dates) > 1 and self.dates == sorted(self.dates, reverse=True):
            raise TableError(
                f"The dates are newest first ({self.dates[0]} before {self.dates[-1]}); reverse "
                "the rows so the oldest is first, because returns compound in row order."
            )
        for earlier, later in zip(self.dates, self.dates[1:], strict=False):
            if later == earlier:
                raise TableError(_repeated(later))
            if later < earlier:
                raise TableError(f"Dates must be unique and ascending: {later} follows {earlier}.")

    def column(self, name: str) -> FloatArray:
        """Return one column by name."""
        if name not in self.columns:
            raise TableError(f"No column {name!r}; the table has {', '.join(self.columns)}.")
        return self.values[:, self.columns.index(name)]

    def until(self, last: dt.date) -> Table:
        """Return the rows up to and including ``last``."""
        keep = [index for index, day in enumerate(self.dates) if day <= last]
        if not keep:
            raise TableError(f"No rows on or before {last}; the table starts {self.dates[0]}.")
        return Table([self.dates[i] for i in keep], self.columns, self.values[keep])

    def select(self, names: list[str]) -> Table:
        """Return only the columns in ``names``, in that order."""
        columns = [self.column(name) for name in names]
        return Table(self.dates, names, np.column_stack(columns))

    def fingerprint(self) -> str:
        """SHA-256 of the dates, columns, and values: changing any of them changes it."""
        digest = hashlib.sha256()
        digest.update("\n".join(day.isoformat() for day in self.dates).encode())
        digest.update(b"\0" + "\n".join(self.columns).encode() + b"\0")
        canonical = np.where(np.isfinite(self.values), self.values, np.nan)  # one NaN pattern
        digest.update(np.ascontiguousarray(canonical, dtype="<f8").tobytes())
        return digest.hexdigest()


Loader = Callable[[Path], Table]


def _repeated(day: dt.date, lines: tuple[int, int] | None = None) -> str:
    """The refusal for a date on two rows: which rows, if known, and which one to keep."""
    where = f" (lines {lines[0]} and {lines[1]})" if lines is not None else ""
    return (
        f"Dates must be unique and ascending: {day} appears twice{where}: a restatement? keep the "
        "row that is right and remove the other."
    )


def load_table(path: Path, loaders: Mapping[str, Loader] | None = None) -> Table:
    """Load ``path``: by a firm's loader for its suffix if there is one, otherwise as CSV."""
    if not path.is_file():
        raise TableError(f"No file at {path}.")
    loader = (loaders or {}).get(path.suffix.lower())
    if loader is not None:
        return loader(path)
    if path.suffix.lower() == ".csv":
        return load_csv(path)
    raise TableError(
        f"Cannot read {path.name}; use a .csv file, or add a loader for "
        f"{path.suffix or 'this file'} (a generated application has firm/loaders.py for that)."
    )


def load_csv(path: Path, *, percent_text: bool = False, date_format: str | None = None) -> Table:
    """Read a header ``date,NAME1,NAME2,...`` and one row per date.

    With ``percent_text``, a cell such as ``0.53%`` reads as 0.0053 and an accounting negative such
    as ``(0.53%)`` as -0.0053; without it, such a cell is refused and the refusal says so.

    With ``date_format`` (a `datetime.strptime` pattern such as ``%d/%m/%Y``), every date is read by
    that pattern, and a date that does not match it is refused, naming its line and value. Without
    it, dates are read as `parse_dates` reads them.
    """
    with path.open(newline="", encoding="utf-8-sig") as handle:
        rows = [row for row in csv.reader(handle) if any(cell.strip() for cell in row)]
    _refuse_title_or_footnote(path, rows)
    if len(rows) < 2 or len(rows[0]) < 2:
        raise TableError(f"{path} needs a header with a date column and at least one row.")
    columns = [name.strip() for name in rows[0][1:]]
    values = []
    for number, row in enumerate(rows[1:], 2):
        if len(row) != len(rows[0]):
            raise TableError(f"{path}, line {number}: expected {len(rows[0])} cells.")
        values.append([_number(cell, path, number, percent_text) for cell in row[1:]])
    labels = [row[0] for row in rows[1:]]
    serial = _serial_date(labels)
    if serial is not None:
        raise TableError(
            f"{path}: the dates look like Excel serial numbers ({serial[0]} is {serial[1]}); write "
            "them as ISO dates (YYYY-MM-DD)."
        )
    if date_format is not None:
        dates = [
            _parse_with_format(label, date_format, f"{path}, line {number}")
            for number, label in enumerate(labels, 2)
        ]
        return _table_from_rows(path, columns, dates, values)
    try:
        dates = parse_dates(labels)
    except TableError as error:
        if not any(
            _looks_like_date(label) or _ISO_STAMP.fullmatch(label.strip()) for label in labels
        ):
            raise TableError(
                f"{path}: the first column holds {labels[0].strip()!r}, not a date, so the file "
                "has one row per asset rather than one per date. A table has a header "
                "date,NAME1,NAME2,... and one row per date; read this file with "
                "load_cross_section(path, on=<its date>), or turn it so each asset is a column."
            ) from error
        raise
    return _table_from_rows(path, columns, dates, values)


def _table_from_rows(
    path: Path, columns: list[str], dates: list[dt.date], values: list[list[float]]
) -> Table:
    """A table of ``dates`` and ``values``, refusing a date that repeats and naming both lines."""
    first_line: dict[dt.date, int] = {}
    for line, day in enumerate(dates, 2):
        if day in first_line:
            raise TableError(f"{path}: {_repeated(day, (first_line[day], line))}")
        first_line[day] = line
    return Table(dates, columns, np.array(values, dtype=np.float64))


def _parse_with_format(text: str, date_format: str, where: str) -> dt.date:
    """Read ``text`` with the strptime pattern ``date_format``; refuse it, naming ``where``."""
    try:
        return dt.datetime.strptime(text.strip(), date_format).date()
    except ValueError:
        raise TableError(
            f"{where}: {text.strip()!r} does not match the date format {date_format!r} "
            "(date_format in config.toml, or the date_format argument); fix the value or the "
            "format."
        ) from None


# Column names a date column has, for finding a header below a title line.
_DATE_COLUMN_NAMES = frozenset(
    {"date", "dates", "as of", "as-of", "asof", "month", "period", "day", "time", "timestamp"}
)
# Excel's serial day numbers for dates from about 1954 to 2119: how an unformatted column reads.
_SERIAL_RANGE = (20000, 80000)


def _refuse_title_or_footnote(path: Path, rows: list[list[str]]) -> None:
    """Refuse a title line above the header, or a footnote below the data, by name.

    A title is a first line of one text cell with a header (a date column name and more cells)
    below it; a footnote is a last line of one text cell, such as ``Source: ...``.
    """
    if len(rows) >= 2 and len(rows[0]) == 1 and rows[0][0].strip() and not _is_number(rows[0][0]):
        for number, row in enumerate(rows[1:], 2):
            if len(row) >= 2 and row[0].strip().lower() in _DATE_COLUMN_NAMES:
                raise TableError(
                    f"{path}: line 1, {rows[0][0].strip()!r}, looks like a title above the header "
                    f"on line {number}; remove the lines above the header."
                )
    if len(rows) >= 3 and len(rows[-1]) == 1:
        text = rows[-1][0].strip()
        if text and not _is_number(text) and not _looks_like_date(text):
            raise TableError(f"{path}: the last line, {text!r}, looks like a footnote; remove it.")


def _serial_date(labels: list[str]) -> tuple[int, dt.date] | None:
    """The first label and its date, when every date label is an Excel serial number, else None."""
    if not labels or not all(label.strip().isdigit() for label in labels):
        return None
    serials = [int(label) for label in labels]
    if not all(_SERIAL_RANGE[0] <= serial <= _SERIAL_RANGE[1] for serial in serials):
        return None
    return serials[0], dt.date(1899, 12, 30) + dt.timedelta(days=serials[0])


def load_cross_section(path: Path, on: dt.date, column: str | None = None) -> Table:
    """Read a file with one row per asset, such as holdings or weights, as a one-row table.

    The header is an asset column (any name) and then value columns; ``column`` names the one to
    read, and may be left out when only one column holds numbers. The table's one date is ``on``,
    the date the file describes, which such a file does not state. Raises TableError naming the
    line of a repeated asset or of a cell that is not a number, and the columns to choose from.
    """
    with path.open(newline="", encoding="utf-8-sig") as handle:
        rows = [row for row in csv.reader(handle) if any(cell.strip() for cell in row)]
    if len(rows) < 2 or len(rows[0]) < 2:
        raise TableError(f"{path} needs a header with an asset column and at least one row.")
    header = [name.strip() for name in rows[0]]
    body = rows[1:]
    if column is None:
        numeric = [
            name
            for position, name in enumerate(header[1:], 1)
            if all(_is_number(row[position]) for row in body if position < len(row))
        ]
        if len(numeric) != 1:
            raise TableError(
                f"{path} has {len(numeric)} columns of numbers ({', '.join(numeric) or 'none'}); "
                "name the one to read with column=."
            )
        column = numeric[0]
    if column not in header[1:]:
        raise TableError(f"{path} has no column {column!r}; its columns are {', '.join(header)}.")
    position = header.index(column)
    assets: list[str] = []
    values: list[float] = []
    for number, row in enumerate(body, 2):
        if len(row) != len(header):
            raise TableError(f"{path}, line {number}: expected {len(header)} cells.")
        asset = row[0].strip()
        if asset in assets:
            raise TableError(f"{path}, line {number}: {asset!r} is listed twice.")
        assets.append(asset)
        values.append(_number(row[position], path, number))
    return Table([parse_date(on)], assets, np.array([values], dtype=np.float64))


def _is_number(cell: str) -> bool:
    text = cell.strip()
    if text == "":
        return True
    try:
        float(text)
    except ValueError:
        return False
    return True


def save_table(
    path: Path, table: Table, *, made_by: str, inputs: Mapping[str, str] | None = None
) -> Path:
    """Write ``table`` as CSV with its provenance beside it, and return ``path``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["date", *table.columns])
        for day, row in zip(table.dates, table.values, strict=True):
            writer.writerow(
                [day.isoformat(), *("" if math.isnan(v) else repr(float(v)) for v in row)]
            )
    meta = {
        "made_by": made_by,
        "created": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "fingerprint": f"sha256:{table.fingerprint()}",
        "inputs": dict(inputs or {}),
    }
    meta_path(path).write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", "utf-8")
    return path


def read_meta(path: Path) -> dict[str, Any]:
    """Return the provenance saved beside ``path``, or an empty dict when there is none.

    A sidecar that exists but cannot be read, or is not a JSON object, also gives an empty dict,
    with a warning that names the file, so damaged provenance is not mistaken for none.
    """
    sidecar = meta_path(path)
    try:
        meta = json.loads(sidecar.read_text("utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        warnings.warn(f"Cannot read the provenance in {sidecar}: {error}", stacklevel=2)
        return {}
    if not isinstance(meta, dict):
        warnings.warn(f"The provenance in {sidecar} is not a JSON object.", stacklevel=2)
        return {}
    return meta


def meta_path(path: Path) -> Path:
    """Return where `save_table` keeps the provenance of ``path``."""
    return path.with_name(path.name + ".meta.json")


def parse_date(value: Any) -> dt.date:
    """Read a date: a ``date``, a midnight ``datetime``, or ISO text such as ``2024-01-09``.

    ISO text with a midnight time (``2024-01-09 00:00:00``, ``2024-01-09T00:00:00Z``), as pandas and
    spreadsheets export a date column, is that date; another time of day is refused.
    """
    if isinstance(value, dt.datetime):
        if value.time() != dt.time():
            raise TableError(f"{value} has a time of day; use one row per date.")
        return value.date()
    if isinstance(value, dt.date):
        return value
    text = str(value).strip()
    if _ISO_DATE.fullmatch(text):
        try:
            return dt.date.fromisoformat(text)
        except ValueError:
            pass
    if stamp := _ISO_STAMP.fullmatch(text):
        if any(int(part or 0) for part in stamp.groups()[1:]):
            raise TableError(
                f"{text!r} has a time of day; a table takes one row per date: write the date alone "
                f"({stamp.group(1)}). Only midnight, with no offset or UTC, is read as the date; "
                "another time is refused, never dropped."
            )
        try:
            return dt.date.fromisoformat(stamp.group(1))
        except ValueError:
            pass
    if text.lower() in SUMMARY_LABELS:
        raise TableError(
            f"{text!r} is not a date; if it is a summary row (a total, an average), remove it, "
            "since every row is read as a period."
        )
    raise TableError(
        f"{text!r} is not an ISO date; write dates as YYYY-MM-DD, or add a loader for the file "
        "that reads its dates."
    )


def parse_dates(values: Sequence[Any], date_format: str | None = None) -> list[dt.date]:
    """Read a column of dates: each as `parse_date` reads it, or all in one text order.

    Text such as ``31/01/2026`` (with ``/``, ``-``, or ``.``) is read day first or month first,
    whichever reads every value in the column. Raises TableError when both do, since then every day
    is 12 or less and the order cannot be told, or when neither does.

    With ``date_format`` (a `datetime.strptime` pattern), every value is read by that pattern, and a
    value that does not match it is refused, naming its position in ``values`` (1-based).
    """
    if date_format is not None:
        return [
            _parse_with_format(str(value), date_format, f"value {position}")
            for position, value in enumerate(values, 1)
        ]
    try:
        return [parse_date(value) for value in values]
    except TableError as error:
        refusal = error
    texts = [str(value).strip() for value in values]
    if serial := _serial_date(texts):
        raise TableError(
            f"The dates look like Excel serial numbers ({serial[0]} is {serial[1]}); write them "
            "as ISO dates (YYYY-MM-DD)."
        )
    readings: dict[str, list[dt.date]] = {}
    for order, patterns in (("day first", _DAY_FIRST), ("month first", _MONTH_FIRST)):
        for pattern in patterns:
            try:
                readings[order] = [dt.datetime.strptime(text, pattern).date() for text in texts]
            except ValueError:
                continue
            break
    if len(readings) == 1:
        return next(iter(readings.values()))
    if readings:
        raise TableError(
            f"The dates are written like {texts[0]!r}, and every one of them reads both day "
            "first and month first; write them as YYYY-MM-DD, or add a loader that reads them."
        )
    raise refusal


def _looks_like_date(text: str) -> bool:
    """Whether ``text`` has the digits and separators of a date, read in any order."""
    return bool(re.fullmatch(r"\s*\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}\s*", text))


_ACCOUNTING_NEGATIVE = re.compile(r"\(\s*((?:\d+\.?\d*|\.\d+))\s*\)")
_PERCENT_TEXT = re.compile(r"\s*(\()?\s*([+-]?(?:\d+\.?\d*|\.\d+))\s*%\s*(\))?\s*")


def percent_value(text: str) -> float | None:
    """The fraction that percent text reads as: ``0.53%`` is 0.0053, and an accounting ``(0.53%)``
    is -0.0053 (a negative in parentheses is negative, whatever sign is inside). None for any other
    text."""
    match = _PERCENT_TEXT.fullmatch(text)
    if match is None or (match.group(1) is None) != (match.group(3) is None):
        return None
    value = float(match.group(2)) / 100.0
    return -abs(value) if match.group(1) else value


def _number(cell: str, path: Path, line: int, percent_text: bool = False) -> float:
    text = cell.strip()
    if text.lower() in MISSING_CELLS:
        return math.nan
    try:
        return float(text)
    except ValueError:
        if percent_text and (fraction := percent_value(text)) is not None:
            return fraction
        accounting = _ACCOUNTING_NEGATIVE.fullmatch(text)
        if text.endswith("%") or percent_value(text) is not None:
            # An application's user edits the file or adds a loader; Python reads it as it is.
            hint = (
                "; it is percent text: write it as a number (1.5 for 1.5%), add a loader for the "
                "file, or, in Python, read it with load_csv(path, percent_text=True)"
            )
        elif accounting is not None:
            hint = f"; accounting parentheses for a negative: write it as -{accounting.group(1)}"
        else:
            hint = ""
        raise TableError(f"{path}, line {line}: {text!r} is not a number{hint}.") from None


@dataclass(frozen=True)
class Panel:
    """Prices for ``assets`` (columns) at ``dates`` (rows). Missing prices are NaN."""

    dates: list[dt.date]
    assets: list[str]
    prices: FloatArray

    def __post_init__(self) -> None:
        table = Table(self.dates, self.assets, self.prices)  # shape, order, and unique names
        if len(table.dates) < 2:
            raise TableError("A panel needs at least two dates.")
        bad = np.argwhere(np.isfinite(self.prices) & (self.prices <= 0.0))
        if bad.size:
            row, column = (int(index) for index in bad[0])
            price = float(self.prices[row, column])
            if (self.prices[np.isfinite(self.prices)] < 0.0).any():
                cause = (
                    "Negative prices usually mean a file of returns: compound them into prices "
                    "first (quant_toolbox.research.prices_from_returns)."
                )
            else:
                cause = "A price of 0 is a total loss: end the asset's prices before it."
            raise TableError(
                f"Prices must be positive: {self.assets[column]} is {price:g} on "
                f"{self.dates[row]}, one of {len(bad)} price(s) of 0 or less. {cause}"
            )

    @classmethod
    def from_table(cls, table: Table) -> Panel:
        """A panel of the prices in ``table``."""
        return cls(table.dates, table.columns, table.values)

    def table(self) -> Table:
        """The prices as a `Table`."""
        return Table(self.dates, self.assets, self.prices)

    def fingerprint(self) -> str:
        """SHA-256 of the dates, assets, and prices: changing any of them changes it."""
        return self.table().fingerprint()


def aligned(table: Table, panel: Panel, what: str) -> FloatArray:
    """Return ``table``'s values on ``panel``'s dates and assets, NaN where it has none.

    A signal or weight is used on the date it carries, never earlier, so a file cannot move data
    backward. Its timing is its author's responsibility; a run records its fingerprint.
    """
    shared = [asset for asset in panel.assets if asset in table.columns]
    if not shared:
        raise TableError(f"The {what} file has none of the prices file's assets.")
    rows = {day: index for index, day in enumerate(table.dates)}
    if not any(day in rows for day in panel.dates):
        raise TableError(f"The {what} file has no date in common with the prices file.")
    result = np.full(panel.prices.shape, np.nan)
    for row, day in enumerate(panel.dates):
        if day in rows:
            for asset in shared:
                result[row, panel.assets.index(asset)] = table.column(asset)[rows[day]]
    return result
