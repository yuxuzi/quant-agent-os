"""Datasets: numeric tables that tools read by id, so numbers never pass through a model.

A dataset is a CSV file with a header row. The first column is its index when it is named like
a date (``date``, ``datetime``, ``time``, ``period``), when it holds compact dates (``20240102``,
``202401``), or when its values are not all numbers; ``--index`` names any other column. Every
other column must be numeric, and a blank or ``NaN`` cell is kept as a missing value (NaN), never
filled in. An operator adds datasets with ``qaos data add`` (a write, so it is a
command, not a tool), and tools name them by id. Each dataset's fingerprint is the SHA-256 of its
file, recorded as a data version so a result says exactly which data it came from.

A Parquet file (the ``parquet`` extra) is converted to CSV when it is added, so the stored file,
and so the fingerprint, is that CSV. From Python, `MemoryDatasetStore.put` takes a pandas object.
Both go through the same parser as a CSV file, so their dates, missing values, and limits are
treated the same, and nothing else here needs pandas.
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
import os
import re
import statistics
import time
import tomllib
import uuid
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from functools import cached_property
from itertools import pairwise
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field, PrivateAttr

from quant_agent_os.tools.access import AccessPolicy, note_refusal, permits

DATASET_ID = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_ROWS = 200_000
MAX_COLUMNS = 500
MAX_CACHED = 16
PARQUET_SUFFIXES = frozenset({".parquet", ".pq"})
INDEX_NAMES = frozenset({"date", "datetime", "time", "period"})
# Excel writes #N/A for a blank formula, Bloomberg #N/A N/A; Quant Toolbox's cleaning reads both.
MISSING_CELLS = frozenset({"", "na", "n/a", "nan", "null", "none", "#n/a", "#na", "#n/a n/a"})
# The units a dataset's returns may be declared in (decision 0047), and the file that declares them
# for a folder of CSV files.
RETURN_UNITS = ("decimal", "percent")
UNITS_FILE = "units.toml"
# Median days between dates, and the periods per year they mean. Daily is decided separately.
FREQUENCIES = (((6, 8), 52), ((25, 35), 12), ((85, 95), 4), ((175, 190), 2), ((350, 380), 1))
# The name of each count `infer_periods_per_year` gives, as `DatasetInfo.frequency` states it.
FREQUENCY_NAMES = {
    365: "daily, calendar days",
    252: "daily",
    52: "weekly",
    12: "monthly",
    4: "quarterly",
    2: "semiannual",
    1: "annual",
}


class DatasetError(ValueError):
    """Raised when a dataset file is malformed or exceeds the limits."""


class ReturnUnitsError(DatasetError):
    """Raised when a dataset read as returns declares no units, or declares unknown ones."""


class UnknownDatasetError(LookupError):
    """Raised when no dataset has the requested id."""


class UnknownColumnError(LookupError):
    """Raised when a dataset has no column of the requested name."""


class DatasetInfo(BaseModel):
    """What a client needs to choose a dataset and its columns, without the values."""

    id: str
    rows: int
    columns: list[str]
    column_count: int = Field(default=0, description="All columns, when `columns` lists fewer")
    index_name: str | None = None
    first_index: str | None = None
    last_index: str | None = None
    fingerprint: str = Field(description="sha256 of the file; the dataset's data version")
    periods_per_year: int | None = Field(
        default=None, description="Inferred from the dates; None when they do not show it"
    )
    missing_cells: int = 0
    # Context (1.0.4, decision 0039's exception): None when the dates or the store do not say.
    frequency: str | None = Field(default=None, description="The name of periods_per_year")
    source_date: str | None = Field(
        default=None, description="The last date with a value: the latest observation"
    )
    currency: str | None = Field(default=None, description="The currency the values are in")
    vintage: str | None = Field(
        default=None, description="The vintage served: the date the values were known on"
    )
    units: str | None = Field(
        default=None,
        description="The declared units of its returns: decimal (0.012) or percent (1.2); "
        "None when undeclared, and then a tool refuses to read it as returns",
    )


class Dataset(BaseModel):
    """A dataset's values: numeric columns aligned by row (NaN when missing), with an index."""

    id: str
    columns: dict[str, list[float]]
    index_name: str | None = None
    index: list[str] | None = None
    fingerprint: str
    # What the store knows of the source and not the values: ``currency`` and ``vintage``. Private,
    # so the class's signature is unchanged; `info` reports it.
    _context: dict[str, str] = PrivateAttr(default_factory=dict)
    # Whether `as_returns` already divided a percent dataset by 100, so it is never done twice.
    _decimal: bool = PrivateAttr(default=False)

    @property
    def rows(self) -> int:
        """The number of rows."""
        return len(next(iter(self.columns.values()), []))

    @cached_property
    def dates(self) -> list[date] | None:
        """The index as dates, or None when there is no index or a value is not a date.

        Labels that are not ISO are read as day-first or month-first when only one of those reads
        the whole column (see `_column_dates`).
        """
        if not self.index:
            return None
        dates = [parse_date(value) for value in self.index]
        if None not in dates:
            return dates  # type: ignore[return-value]
        return _column_dates(self.index)

    @property
    def periods_per_year(self) -> int | None:
        """The frequency its dates show, or None when they show none."""
        return infer_periods_per_year(self.dates) if self.dates else None

    def column(self, name: str) -> list[float]:
        """Return the values of column ``name``, or raise `UnknownColumnError` naming the others."""
        if name not in self.columns:
            raise UnknownColumnError(
                f"Dataset '{self.id}' has no column '{name}'; its columns are "
                f"{', '.join(self.columns)}."
            )
        return self.columns[name]

    def info(self) -> DatasetInfo:
        """Return the dataset's description without its values."""
        return DatasetInfo(
            id=self.id,
            rows=self.rows,
            columns=list(self.columns),
            column_count=len(self.columns),
            index_name=self.index_name,
            first_index=self.index[0] if self.index else None,
            last_index=self.index[-1] if self.index else None,
            fingerprint=self.fingerprint,
            periods_per_year=self.periods_per_year,
            missing_cells=sum(
                math.isnan(value) for values in self.columns.values() for value in values
            ),
            frequency=FREQUENCY_NAMES.get(self.periods_per_year or 0),
            source_date=self.source_date,
            currency=self._context.get("currency"),
            vintage=self._context.get("vintage"),
            units=self._context.get("units"),
        )

    def as_returns(self) -> Dataset:
        """The dataset as decimal returns, by its declared units (decision 0047).

        ``decimal`` is the dataset itself; ``percent`` is a copy with every value divided by 100.
        Raises `ReturnUnitsError` when no units are declared: the platform never infers units from
        the values, because a money-market fund in percent looks like any fund in decimals.
        """
        units = self._context.get("units")
        if units is None:
            raise ReturnUnitsError(
                f"Dataset '{self.id}' is read as returns, but its units are not declared. Declare "
                "them where the data is configured, as decimal (0.012 for 1.2%) or percent (1.2): "
                'for a folder of CSV files, units.toml beside them with default = "decimal" and a '
                "[datasets] table for any in percent. The platform does not infer units from the "
                "values."
            )
        if units == "decimal" or self._decimal:
            return self
        scaled = Dataset(
            id=self.id,
            columns={
                name: [value / 100.0 for value in values] for name, values in self.columns.items()
            },
            index_name=self.index_name,
            index=self.index,
            fingerprint=self.fingerprint,
        )
        scaled._context = dict(self._context)
        scaled._decimal = True
        return scaled

    @property
    def source_date(self) -> str | None:
        """The last date holding any value; None if no row does or the index holds no dates."""
        if not self.index or self.dates is None:
            return None
        for row in range(self.rows - 1, -1, -1):
            if any(not math.isnan(values[row]) for values in self.columns.values()):
                return self.index[row]
        return None


def check_dataset_id(dataset_id: str) -> str:
    """Return ``dataset_id`` or raise `DatasetError` describing a valid id."""
    if not DATASET_ID.fullmatch(dataset_id):
        raise DatasetError(
            f"Dataset id '{dataset_id}' must be lowercase letters, digits, '.', '_', or '-', "
            "start with a letter or digit, and be at most 64 characters."
        )
    return dataset_id


# An ISO date, and one with a time as pandas and spreadsheets write a date column. Only midnight,
# with no offset or a UTC one, is a date; Quant Toolbox reads the same
# (tests/contract/test_input_rules.py).
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_ISO_STAMP = re.compile(
    r"(\d{4}-\d{2}-\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d+))?)?(?:Z|[+-]00:?00)?"
)
_ISO_DATETIME = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}\S*")


def parse_date(text: str) -> date | None:
    """Return the date ``text`` names, or None; day-first and month-first forms are ambiguous.

    A time of day is never dropped: ``2024-01-09 00:00:00`` (midnight, UTC or no offset) is
    2024-01-09, and any other time or offset is no date (decision 0047).
    """
    text = text.strip()
    if text.isdigit():
        if len(text) not in (6, 8):
            return None
        formats = ["%Y%m%d" if len(text) == 8 else "%Y%m"]
    else:
        formats = ["%Y/%m/%d", "%Y-%m"]
        stamp = _ISO_STAMP.fullmatch(text)
        if stamp is not None and any(int(part or 0) for part in stamp.groups()[1:]):
            return None
        day = stamp.group(1) if stamp is not None else text
        if _ISO_DATE.fullmatch(day):
            try:
                return _plausible(date.fromisoformat(day))
            except ValueError:
                return None
    for pattern in formats:
        try:
            return _plausible(datetime.strptime(text, pattern).date())
        except ValueError:
            continue
    return None


# Text date forms that are not ISO. Each is tried on the whole column, never label by label.
_DAY_FIRST = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y")
_MONTH_FIRST = ("%m/%d/%Y", "%m-%d-%Y", "%m.%d.%Y")


def _column_dates(texts: list[str]) -> list[date] | None:
    """Return the dates of a whole column of day-first or month-first labels, else None.

    Exactly one reading parsing every label is used. When both do, every day is 12 or less and
    the column is ambiguous; that, like neither reading, means None, as before.
    """
    stripped = [text.strip() for text in texts]
    readings: list[list[date]] = []
    for group in (_DAY_FIRST, _MONTH_FIRST):
        parsed: list[date] | None = None
        for pattern in group:
            try:
                found = [_plausible(datetime.strptime(text, pattern).date()) for text in stripped]
            except ValueError:
                continue
            if None not in found:
                parsed = found  # type: ignore[assignment]
                break
        if parsed is not None:
            readings.append(parsed)
    # Both readings (every day 12 or less) is ambiguous: no dates, as for any other labels.
    return readings[0] if len(readings) == 1 else None


def within(table: Dataset, start: date | None, end: date | None) -> Dataset:
    """Return ``table``'s rows from ``start`` to ``end``; with neither, the table as it is.

    The rows outside are never used, so a call reads only its window. The fingerprint stays the
    whole dataset's, and the record notes the dates of the rows kept.
    """
    if start is None and end is None:
        return table
    dates = table.dates
    if dates is None:
        raise ValueError(
            f"Dataset '{table.id}' has no dates, so start and end cannot be applied to it."
        )
    kept = [
        row
        for row, day in enumerate(dates)
        if (start is None or day >= start) and (end is None or day <= end)
    ]
    if not kept:
        raise ValueError(
            f"Dataset '{table.id}' has no rows from {start or 'its start'} to {end or 'its end'}."
        )
    index = table.index or []
    # A new dataset, not a copy: a copy would keep the cached dates of every row.
    window = Dataset(
        id=table.id,
        columns={name: [values[row] for row in kept] for name, values in table.columns.items()},
        index_name=table.index_name,
        index=[index[row] for row in kept],
        fingerprint=table.fingerprint,
    )
    window._context = dict(table._context)  # its source is the same: currency, vintage, units
    window._decimal = table._decimal
    return window


def infer_periods_per_year(dates: list[date]) -> int | None:
    """Return the periods per year sorted ``dates`` show, or None when they show no clear one.

    Daily dates mean 252 periods, or 365 when weekends make up over a tenth of them.
    """
    if len(dates) < 3:
        return None
    median = statistics.median((later - earlier).days for earlier, later in pairwise(dates))
    if 1 <= median <= 4:
        weekends = sum(day.weekday() >= 5 for day in dates)
        return 365 if weekends > len(dates) / 10 else 252
    for (low, high), periods in FREQUENCIES:
        if low <= median <= high:
            return periods
    return None


def parse_dataset(
    dataset_id: str, data: bytes, *, index_column: str | None = None, units: str | None = None
) -> Dataset:
    """Parse CSV ``data`` into a `Dataset`, or raise `DatasetError` naming the bad row.

    ``index_column`` names the index; without it, the first column is the index when it looks
    like one (see the module docstring). ``units`` declares its return units, decimal or percent
    (decision 0047): a firm's own store passes them, as the platform's stores do.
    """
    if len(data) > MAX_FILE_BYTES:
        raise DatasetError(f"Dataset '{dataset_id}' exceeds {MAX_FILE_BYTES} bytes.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise DatasetError(f"Dataset '{dataset_id}' is not UTF-8 text.") from error
    rows = [row for row in csv.reader(io.StringIO(text)) if any(cell.strip() for cell in row)]
    if len(rows) < 2:
        raise DatasetError(f"Dataset '{dataset_id}' needs a header row and at least one row.")
    header, body = [cell.strip() for cell in rows[0]], rows[1:]
    if len(header) == 1 and ";" in header[0]:
        raise DatasetError(_semicolons(dataset_id))
    if len(body) > MAX_ROWS or len(header) > MAX_COLUMNS:
        raise DatasetError(
            f"Dataset '{dataset_id}' exceeds {MAX_ROWS} rows or {MAX_COLUMNS} columns."
        )
    if not all(header) or len(set(header)) != len(header):
        repeated = sorted({name for name in header if name and header.count(name) > 1})
        blank = [str(at) for at, name in enumerate(header, 1) if not name]
        found = []
        if repeated:
            found.append("repeated: " + ", ".join(f"'{name}'" for name in repeated))
        if blank:
            found.append("no name for column " + ", ".join(blank))
        raise DatasetError(
            f"Dataset '{dataset_id}' needs a unique, non-empty name per column "
            f"({'; '.join(found)})."
        )
    _check_widths(dataset_id, header, body)
    position = _index_position(dataset_id, header, body, index_column)
    names = [name for at, name in enumerate(header) if at != position]
    columns: dict[str, list[float]] = {name: [] for name in names}
    for number, row in enumerate(body, start=2):
        cells = [cell for at, cell in enumerate(row) if at != position]
        for name, cell in zip(names, cells, strict=True):
            value = _value(cell)
            if value is None:
                texts = sum(bool(re.search(r"[A-Za-z]", row[header.index(name)])) for row in body)
                raise DatasetError(_bad_cell(dataset_id, number, name, cell, texts * 2 > len(body)))
            columns[name].append(value)
    if not columns:
        raise DatasetError(f"Dataset '{dataset_id}' has no numeric column.")
    index = None if position is None else [row[position].strip() for row in body]
    dataset = Dataset(
        id=dataset_id,
        columns=columns,
        index_name=None if position is None else header[position],
        index=index,
        fingerprint=hashlib.sha256(data).hexdigest(),
    )
    if index is not None:
        _check_index(dataset_id, index, dataset.dates)
    if (unit := declared_units(units, dataset_id)) is not None:
        dataset._context["units"] = unit
    return dataset


UnitsDeclaration = str | Mapping[str, str]
"""Return units for a store: one for every dataset, or by dataset id with ``"*"`` for the rest."""


def declared_units(units: UnitsDeclaration | None, dataset_id: str) -> str | None:
    """The units ``units`` declares for ``dataset_id``, or None; refuses an unknown unit."""
    if units is None:
        return None
    found = units if isinstance(units, str) else units.get(dataset_id, units.get("*"))
    if found is not None and found not in RETURN_UNITS:
        raise ReturnUnitsError(
            f"The units declared for dataset '{dataset_id}' are {found!r}; declare decimal or "
            "percent."
        )
    return found


def read_units_file(path: Path) -> dict[str, str] | None:
    """The declaration in a ``units.toml``, or None when there is no such file.

    The file has ``default = "decimal"`` (or ``"percent"``), for every dataset in the folder, and
    a ``[datasets]`` table naming any that differ. Raises `ReturnUnitsError` for a file that cannot
    be read, an unknown key, or an unknown unit, so a broken declaration is never ignored.
    """
    if not path.is_file():
        return None
    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ReturnUnitsError(f"{path} cannot be read: {error}") from error
    unknown = sorted(set(document) - {"default", "datasets"})
    datasets = document.get("datasets", {})
    if unknown or not isinstance(datasets, dict):
        raise ReturnUnitsError(
            f'{path} takes default = "decimal" or "percent" and a [datasets] table; '
            f"it has {', '.join(unknown) or 'a datasets value that is not a table'}."
        )
    declared = {str(key): str(value) for key, value in datasets.items()}
    if "default" in document:
        declared["*"] = str(document["default"])
    for dataset_id, value in declared.items():
        if value not in RETURN_UNITS:
            name = "default" if dataset_id == "*" else f"datasets.{dataset_id}"
            raise ReturnUnitsError(f"{path}: {name} is {value!r}; declare decimal or percent.")
    return declared


def write_units(root: Path, units: str, dataset_id: str | None = None) -> Path:
    """Declare return units in ``root``'s ``units.toml``: the default, or one dataset's.

    Keeps the file's other declarations; raises `ReturnUnitsError` for an unknown unit or a file
    that cannot be read. Returns the file's path.
    """
    if units not in RETURN_UNITS:
        raise ReturnUnitsError(f"Units {units!r} are not decimal or percent.")
    path = root / UNITS_FILE
    declared = read_units_file(path) or {}
    if dataset_id is None:
        declared["*"] = units
    else:
        declared[check_dataset_id(dataset_id)] = units
    lines = [
        "# Return units of the datasets here (decision 0047): decimal (0.012) or percent (1.2)."
    ]
    if "*" in declared:
        lines.append(f'default = "{declared["*"]}"')
    named = sorted(key for key in declared if key != "*")
    if named:
        lines += ["", "[datasets]", *(f'{key} = "{declared[key]}"' for key in named)]
    root.mkdir(parents=True, exist_ok=True)
    _replace(path, ("\n".join(lines) + "\n").encode("utf-8"))
    return path


class DatasetStore(Protocol):
    """Where tools read datasets from."""

    def get(self, dataset_id: str) -> Dataset:
        """Return a dataset or raise `UnknownDatasetError`."""
        ...

    def ids(self) -> list[str]:
        """Return every dataset id, sorted."""
        ...


@runtime_checkable
class CheckableDatasetStore(Protocol):
    """A dataset store that can prove it is readable now: `/readyz` calls ``check``.

    A store should define it. Without it, readiness calls ``ids``, which a store may answer from a
    list it declared or cached, so it can stay ready after its files or database are gone.
    """

    def check(self) -> None:
        """Read the store's source once, without a cache, and raise if it cannot be read."""
        ...


def readiness_probe(store: DatasetStore) -> Callable[[], object]:
    """Return the read `/readyz` makes of ``store``: its ``check`` when it has one, else ``ids``."""
    if isinstance(store, CheckableDatasetStore):
        return store.check
    return store.ids


_READ_ATTEMPTS = 3  # reads of a dataset tried again while a write changes it


class DirectoryDatasetStore:
    """Datasets as ``<id>.csv`` files in one directory."""

    def __init__(self, root: Path, *, units: UnitsDeclaration | None = None) -> None:
        """``units`` declares the datasets' return units (decision 0047); without it, the folder's
        ``units.toml`` does, read on every call so an edit takes effect without a restart."""
        self.root = root
        self.units = units
        self._parsed: dict[str, tuple[str | None, Dataset]] = {}

    def put(self, dataset_id: str, source: Path, *, index_column: str | None = None) -> DatasetInfo:
        """Validate ``source`` and store it as ``dataset_id``, replacing any earlier version.

        ``index_column`` names the index column and is kept beside the file. A CSV file stays
        exactly as given, so its fingerprint matches the source; a Parquet file is stored as CSV.
        """
        check_dataset_id(dataset_id)
        if source.suffix.lower() in PARQUET_SUFFIXES:
            data, own_index = _frame_csv(dataset_id, _read_parquet(dataset_id, source))
            index_column = index_column or own_index
        else:
            data = source.read_bytes()
        dataset = parse_dataset(dataset_id, data, index_column=index_column)
        self.root.mkdir(parents=True, exist_ok=True)
        with _dataset_lock(self.root, dataset_id):
            _replace(self.root / f"{dataset_id}.csv", data)
            marker = self._index_marker(dataset_id)
            if index_column is None:
                marker.unlink(missing_ok=True)
            else:
                _replace(marker, index_column.encode("utf-8"))
        return dataset.info()

    def get(self, dataset_id: str) -> Dataset:
        """Return dataset ``dataset_id``, or raise `UnknownDatasetError` naming the others."""
        path = self.root / f"{check_dataset_id(dataset_id)}.csv"
        if not path.is_file():
            raise _unknown_dataset(dataset_id, self.ids())
        data, index_column = self._read_consistent(dataset_id, path)
        cached_column, cached = self._parsed.get(dataset_id, (None, None))
        if (
            cached is not None
            and cached_column == index_column
            and cached.fingerprint == hashlib.sha256(data).hexdigest()
        ):
            return self._declare(cached)
        dataset = parse_dataset(dataset_id, data, index_column=index_column)
        if len(self._parsed) >= MAX_CACHED:
            self._parsed.pop(next(iter(self._parsed)), None)
        self._parsed[dataset_id] = (index_column, dataset)
        return self._declare(dataset)

    def _declare(self, dataset: Dataset) -> Dataset:
        units = self.units if self.units is not None else read_units_file(self.root / UNITS_FILE)
        found = declared_units(units, dataset.id)
        if found is None:
            dataset._context.pop("units", None)
        else:
            dataset._context["units"] = found
        return dataset

    def ids(self) -> list[str]:
        """Return every dataset id, sorted."""
        if not self.root.is_dir():
            return []
        return sorted(
            path.stem for path in self.root.glob("*.csv") if DATASET_ID.fullmatch(path.stem)
        )

    def check(self) -> None:
        """Raise `OSError` unless the directory exists and can be listed. It reads no dataset."""
        if not self.root.is_dir():
            raise FileNotFoundError(f"{self.root} is not a directory")
        next(self.root.iterdir(), None)

    def _index_marker(self, dataset_id: str) -> Path:
        return self.root / f"{dataset_id}.index"

    def _read_consistent(self, dataset_id: str, path: Path) -> tuple[bytes, str | None]:
        """Return the file's bytes and its index column, read without the write lock.

        The marker, the file's size and modification time, the data, and the marker again are
        read in turn. A change between the two reads means a write happened meanwhile, so the
        read is retried, up to ``_READ_ATTEMPTS`` times, then refused.
        """
        for _ in range(_READ_ATTEMPTS):
            before_marker = self._marker_text(dataset_id)
            before = path.stat()
            data = path.read_bytes()
            after = path.stat()
            if self._marker_text(dataset_id) == before_marker and (
                before.st_size,
                before.st_mtime_ns,
            ) == (after.st_size, after.st_mtime_ns):
                return data, before_marker
        raise DatasetError(
            f"Dataset '{dataset_id}' is being changed by another command; try again in a moment."
        )

    def _marker_text(self, dataset_id: str) -> str | None:
        marker = self._index_marker(dataset_id)
        return marker.read_text(encoding="utf-8") if marker.is_file() else None


class MemoryDatasetStore:
    """Datasets from pandas objects, kept for this session in front of an optional ``base`` store.

    Nothing is written to disk, and an id here hides the same id in ``base``. A result's data
    version is the fingerprint of the frame as CSV, so a run records which data it used, though
    only the session that made it can read that data again.
    """

    def __init__(
        self, base: DatasetStore | None = None, *, units: UnitsDeclaration | None = None
    ) -> None:
        """``units`` declares the return units of the datasets put here (decision 0047)."""
        self.base = base
        self.units = units
        self._datasets: dict[str, Dataset] = {}

    def put(self, dataset_id: str, frame: Any, *, units: str | None = None) -> DatasetInfo:
        """Validate a DataFrame or Series and keep a copy as ``dataset_id``, replacing any other.

        Its index is the dataset's index, except an unnamed row counter, which is no index at all:
        a date column must then come first. Raises `DatasetError` as for a CSV file, for example
        when a column is not numeric or the dates are out of order. ``units`` (decimal or percent)
        declares its return units, over the store's ``units``.
        """
        check_dataset_id(dataset_id)
        data, index_column = _frame_csv(dataset_id, frame)
        dataset = parse_dataset(dataset_id, data, index_column=index_column)
        found = declared_units(units if units is not None else self.units, dataset_id)
        if found is not None:
            dataset._context["units"] = found
        self._datasets[dataset_id] = dataset
        return dataset.info()

    def get(self, dataset_id: str) -> Dataset:
        """Return dataset ``dataset_id``, or raise `UnknownDatasetError` naming the others."""
        if dataset_id in self._datasets:
            return self._datasets[dataset_id]
        if self.base is not None and dataset_id in self.base.ids():
            return self.base.get(dataset_id)
        raise _unknown_dataset(dataset_id, self.ids())

    def ids(self) -> list[str]:
        """Return every dataset id, here and in the base store, sorted."""
        below = self.base.ids() if self.base is not None else []
        return sorted({*self._datasets, *below})

    def check(self) -> None:
        """Check the base store, if there is one: the datasets kept here need no read."""
        if self.base is not None:
            readiness_probe(self.base)()


class GuardedDatasetStore:
    """A store that shows the current caller only what an access policy allows (decision 0021).

    A refused dataset answers exactly as a missing one does, and an error names only permitted
    datasets, so a caller cannot learn what else exists. An auditor sees the refusal on the call's
    record. A firm's tools must read through this store too, not the one it wraps.
    """

    def __init__(self, store: DatasetStore, access: AccessPolicy) -> None:
        self.store = store
        self.access = access

    def get(self, dataset_id: str) -> Dataset:
        """Return dataset ``dataset_id``, or raise `UnknownDatasetError` if refused or missing."""
        if not permits(self.access, "dataset.read", dataset_id):
            note_refusal("dataset.read", dataset_id)
            raise _unknown_dataset(dataset_id, self.ids())
        try:
            return self.store.get(dataset_id)
        except UnknownDatasetError:  # the wrapped store's message may name refused datasets
            raise _unknown_dataset(dataset_id, self.ids()) from None

    def ids(self) -> list[str]:
        """Return the dataset ids the current caller may read, sorted."""
        return [item for item in self.store.ids() if permits(self.access, "dataset.read", item)]

    def check(self) -> None:
        """Check the wrapped store. Readiness has no caller, so the access policy does not apply."""
        readiness_probe(self.store)()


_LOCK_TIMEOUT_SECONDS = 10.0
_O_BINARY = getattr(os, "O_BINARY", 0)  # Windows would otherwise translate line endings


@contextmanager
def _dataset_lock(
    root: Path, dataset_id: str, timeout: float = _LOCK_TIMEOUT_SECONDS
) -> Iterator[None]:
    """Hold an exclusive lock on one dataset, so a file and its index marker change together."""
    lock = root / f"{dataset_id}.lock"
    deadline = time.monotonic() + timeout
    while True:
        try:
            handle = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            pass
        except PermissionError:
            if os.name != "nt":  # Windows: a lock still being deleted; elsewhere a real refusal
                raise DatasetError(
                    f"Dataset {dataset_id!r} cannot be added: no permission to write in {root}."
                ) from None
        if time.monotonic() >= deadline:
            raise DatasetError(
                f"Dataset {dataset_id!r} is being added by another command (lock {lock}); try "
                "again, or remove the lock file if no other command is running."
            )
        time.sleep(0.05)
    try:
        yield
    finally:
        os.close(handle)
        lock.unlink(missing_ok=True)


def _replace(target: Path, data: bytes) -> None:
    """Write ``data`` to a file of this writer's own, then move it onto ``target``.

    The file is created as a plain write would create it, so the umask, not this code, sets who may
    read it.
    """
    partial = str(target.parent / f".{target.name}.{uuid.uuid4().hex}.partial")
    handle = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_BINARY, 0o666)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.replace(partial, target)
    except BaseException:
        Path(partial).unlink(missing_ok=True)
        raise


def _unknown_dataset(dataset_id: str, known: list[str]) -> UnknownDatasetError:
    return UnknownDatasetError(
        f"No dataset '{dataset_id}'; "
        + (f"the datasets are {', '.join(known)}." if known else "none have been added.")
    )


def _read_parquet(dataset_id: str, source: Path) -> Any:
    """Return a Parquet file as a DataFrame, checking its size before decoding any of it."""
    if source.stat().st_size > MAX_FILE_BYTES:
        raise DatasetError(f"Dataset '{dataset_id}' exceeds {MAX_FILE_BYTES} bytes.")
    try:
        import pandas  # noqa: F401  # to_pandas needs it; a missing one is reported here
        import pyarrow
        from pyarrow import parquet
    except ImportError as error:
        raise DatasetError(
            f"Dataset '{dataset_id}' is a Parquet file, which needs the parquet extra: install "
            "quant-agent-os[parquet], or add it as CSV."
        ) from error
    try:
        shape = parquet.read_metadata(source)
        if shape.num_rows > MAX_ROWS or shape.num_columns > MAX_COLUMNS:
            raise DatasetError(
                f"Dataset '{dataset_id}' exceeds {MAX_ROWS} rows or {MAX_COLUMNS} columns."
            )
        return parquet.read_table(source).to_pandas()
    except pyarrow.ArrowException as error:
        raise DatasetError(f"Dataset '{dataset_id}' cannot be read as Parquet: {error}") from error


def _frame_csv(dataset_id: str, frame: Any) -> tuple[bytes, str | None]:
    """Return a pandas object as CSV, and the column holding its index if it has one."""
    if hasattr(frame, "to_frame") and hasattr(frame, "name"):
        frame = frame.to_frame(dataset_id if frame.name is None else frame.name)
    if not all(hasattr(frame, name) for name in ("to_csv", "index", "columns")):
        raise DatasetError(
            f"Dataset '{dataset_id}' must be a pandas DataFrame or Series, not "
            f"{type(frame).__name__}. Add a file with `qaos data add`."
        )
    index = frame.index
    if index.nlevels > 1 or frame.columns.nlevels > 1:
        raise DatasetError(
            f"Dataset '{dataset_id}' has several index or column levels; it needs one date index "
            "and one column per series. Flatten it first, with `reset_index` or `pivot`."
        )
    # Written out, because a line of blank cells would read as no row at all.
    missing = "NaN"
    row_numbers = index.name is None and index.dtype.kind in "iu"
    if row_numbers and not all(parse_date(str(value)) for value in index):
        return frame.to_csv(index=False, na_rep=missing).encode("utf-8"), None
    unnamed = "date" if index.dtype.kind == "M" else "index"
    label = unnamed if index.name is None else str(index.name)
    return frame.to_csv(index_label=label, na_rep=missing).encode("utf-8"), label


def _plausible(day: date) -> date | None:
    return day if 1800 <= day.year <= 2200 else None


def _index_position(
    dataset_id: str, header: list[str], body: list[list[str]], index_column: str | None
) -> int | None:
    if index_column is not None:
        if index_column not in header:
            raise DatasetError(
                f"Dataset '{dataset_id}' has no column '{index_column}' to use as its index; its "
                f"columns are {', '.join(header)}."
            )
        return header.index(index_column)
    first = [row[0].strip() for row in body]
    named = header[0].lower() in INDEX_NAMES
    compact = all(cell.isdigit() and parse_date(cell) is not None for cell in first)
    return 0 if named or compact or not all(_value(cell) is not None for cell in first) else None


def _check_widths(dataset_id: str, header: list[str], body: list[list[str]]) -> None:
    """Refuse the first row whose cell count is not the header's, naming a title or a footer.

    The data's own width is the one most rows have. A short row above the first row of that width
    is a title, and a one-cell row below the last is a footer; either is named as one.
    """
    data_width = Counter(len(row) for row in body).most_common(1)[0][0]
    fitting = [at for at, row in enumerate(body) if len(row) == data_width]
    for at, row in enumerate(body):
        if len(row) == len(header):
            continue
        number, text = at + 2, ",".join(row).strip()
        if fitting and at < fitting[0]:
            raise DatasetError(
                f"Dataset '{dataset_id}' line {number}, '{text}', looks like a title above the "
                "header; remove the lines above the header."
            )
        if fitting and at > fitting[-1] and len(row) == 1 and re.search(r"[A-Za-z]", text):
            raise DatasetError(
                f"Dataset '{dataset_id}' line {number}, '{text}', looks like a footer below the "
                "data; remove the lines below the data."
            )
        if sum(";" in ",".join(line) for line in body) * 2 > len(body):
            raise DatasetError(_semicolons(dataset_id))
        raise DatasetError(
            f"Dataset '{dataset_id}' line {number} has {len(row)} cells, not {len(header)}."
        )


def _semicolons(dataset_id: str) -> str:
    return (
        f"Dataset '{dataset_id}' is separated by semicolons (a European export, often with "
        "decimal commas); save it comma-separated with decimal points."
    )


def _accounting_negative(cell: str) -> str | None:
    """Return the negative a parenthesised number such as ``(0.53%)`` or ``(0.6432)`` means."""
    match = re.fullmatch(r"\(\s*(\d+(?:\.\d+)?)\s*(%?)\s*\)", cell.strip())
    if match is None:
        return None
    value = float(match.group(1)) / (100 if match.group(2) else 1)
    return f"-{value:.10g}"


def _bad_cell(dataset_id: str, number: int, name: str, cell: str, text_column: bool) -> str:
    """Say what a cell that is neither a number nor a missing value most likely is.

    ``text_column`` is true when most of the column's cells are text, such as a sector name, so
    the column is a text column rather than one bad cell in a numeric one.
    """
    where = f"Dataset '{dataset_id}' line {number}, column '{name}'"
    negative = _accounting_negative(cell)
    if negative is not None:
        return (
            f"{where}: '{cell}' is not a number or a missing value; accounting parentheses are "
            f"for a negative: write it as {negative}."
        )
    if cell.strip().endswith("%"):
        return (
            f"{where}: '{cell}' is not a number or a missing value; it is percent text: write it "
            "as a fraction (0.015 for 1.5%)."
        )
    if text_column:
        return (
            f"{where} holds text ('{cell.strip()}'); the file needs numbers only, so move text "
            "columns to their own file."
        )
    return (
        f"{where}: '{cell}' is not a number or a missing value; write a missing value blank or as "
        "NA, N/A, NaN, #N/A, null, or none."
    )


def excel_serial_example(index: list[str] | None) -> str | None:
    """Return "46356 = 2026-11-30" when every label is an Excel serial day, else None.

    Serial days are whole numbers from 20000 to 80000 (1954 to 2119): five digits, so they never
    read as the compact dates (six or eight digits) the parser takes.
    """
    if not index or not all(
        label.isascii() and label.isdigit() and 20_000 <= int(label) <= 80_000 for label in index
    ):
        return None
    day = date(1899, 12, 30) + timedelta(days=int(index[0]))
    return f"{index[0]} = {day.isoformat()}"


def _check_index(dataset_id: str, index: list[str], dates: list[date] | None) -> None:
    if not all(index):
        line = index.index("") + 2
        raise DatasetError(f"Dataset '{dataset_id}' line {line} has no index value.")
    for number, value in enumerate(index, start=2):
        if _ISO_DATETIME.fullmatch(value) and parse_date(value) is None:
            raise DatasetError(
                f"Dataset '{dataset_id}' line {number} has '{value}', which has a time of day; "
                f"a dataset takes one row per date: write the date alone ({value[:10]}). Only "
                "midnight, with no offset or UTC, is read as the date; another time is refused, "
                "never dropped."
            )
    if len(set(index)) != len(index):
        lines: dict[str, list[int]] = {}
        for number, value in enumerate(index, start=2):
            lines.setdefault(value, []).append(number)
        value, found = next((v, n) for v, n in lines.items() if len(n) > 1)
        if parse_date(value) is not None:
            named = ", ".join(str(number) for number in found[:-1]) + f" and {found[-1]}"
            others = "the other" if len(found) == 2 else "the others"
            raise DatasetError(
                f"Dataset '{dataset_id}' repeats index values: {value} is on lines {named}; a "
                f"restatement? keep the row that is right and remove {others}."
            )
        raise DatasetError(
            f"Dataset '{dataset_id}' repeats index values; it needs one row per date with one "
            "column per series."
        )
    if dates is None:
        labels = [value for value in index if parse_date(value) is None]
        if 0 < len(labels) <= 3 and len(index) >= 10 * len(labels) and labels[0].isalpha():
            line = index.index(labels[0]) + 2
            raise DatasetError(
                f"Dataset '{dataset_id}' line {line} has '{labels[0]}' among its dates; if it is a "
                "summary row (a total, an average), remove it, since every row is read as a period."
            )
    if dates is not None and len(dates) > 1 and dates == sorted(dates, reverse=True):
        raise DatasetError(
            f"Dataset '{dataset_id}' is newest first; reverse its rows so the oldest is first, "
            "because returns compound in row order."
        )
    if dates is not None and dates != sorted(dates):
        raise DatasetError(
            f"Dataset '{dataset_id}' is not in date order; sort it oldest first, because returns "
            "compound in row order."
        )


def _value(cell: str) -> float | None:
    """Return a cell's number, NaN for a missing value, or None when it is neither."""
    text = cell.strip()
    if text.lower() in MISSING_CELLS:
        return math.nan
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None
