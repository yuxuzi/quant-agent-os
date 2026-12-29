"""Decision 0037's mapping: standard tables filled from SQL or CSV, served as datasets (1.1).

A fund writes one TOML file. Each ``[[tables.<name>]]`` part fills a standard table from a SQL
source or a CSV file, naming which source column holds each standard column, and ``constants`` fill
a column with one value.
Each ``[datasets.<id>]`` serves one wide dataset from a table, under the id the fund already uses:

```toml
[[tables.prices]]
adapter = "sql"
source = "warehouse"
query = "SELECT DT, SECURITY_ID, RET_USD FROM SERVING.V_RET_USD"
columns = { date = "DT", instrument = "SECURITY_ID", value = "RET_USD" }
constants = { field = "total_return_usd", source = "vendor" }

[datasets.px_ret_usd]
table = "prices"
where = { field = "total_return_usd" }
wide_by = "instrument"
```

Mistakes are refused, never served partly: `load_mapping` names every problem in the file (an
unknown table, setting, or column; a required column left unmapped), and a read names a column a
source lacks and every problem `quant_toolbox.data.model.validate` finds. Extra columns in a
source are ignored, so a fund keeps its own terms beside the standard ones. A name a standard
table lacks is a fund column: it is kept on the rows, and a dataset may filter or pivot on it. A
dataset is labelled by ``date`` unless ``index`` names another column; ``values`` serves columns
as they are, one row per index value. A table with an ``as_of`` column serves, per key, the latest
vintage known on ``known_on`` (default: all of them). `MappedDatasetStore.validate` reads everything
and returns every problem; each table's read is reused for ``ttl_seconds``, and a CSV file is
re-read when it changes. Connections and their secrets stay in the fund's code, as for
`SqlDatasetStore`; `qaos mapping check` and `qaos mapping preview` take each source's URL from an
environment variable instead.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import math
import threading
import time
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from quant_agent_os.data import (
    RETURN_UNITS,
    Dataset,
    DatasetError,
    UnknownDatasetError,
    parse_dataset,
)
from quant_agent_os.data.datasets import check_dataset_id
from quant_platform.sql_store import DatasetReadError, _database_errors
from quant_toolbox.data import SqlError, TableError, fetch_rows, model, parse_date

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

_TOP_KEYS = {"tables", "datasets", "units"}
_PART_KEYS = {"adapter", "source", "query", "path", "columns", "constants", "date_format"}
_DATASET_KEYS = {
    "table",
    "where",
    "wide_by",
    "values",
    "value",
    "index",
    "date",
    "known_on",
    "quality",
    "units",
}
# How many of a table's problems a refusal lists before it says how many more there are.
_SHOWN_PROBLEMS = 10
# How many distinct values a `where` that matches nothing lists.
_SHOWN_VALUES = 10
# The cache's clock; a test replaces it to move time without waiting.
_clock = time.monotonic

Columns = dict[str, list[Any]]


class MappingError(ValueError):
    """A mapping file, or what it reads, is wrong; the message names every problem found."""


@dataclass(frozen=True)
class Part:
    """One source of a standard table: SQL on a named source, or a CSV file."""

    table: str
    adapter: str
    columns: dict[str, str]
    constants: dict[str, object] = field(default_factory=dict)
    source: str | None = None
    query: str | None = None
    path: Path | None = None
    date_format: str | None = None  # how the source writes its dates, as for strptime


@dataclass(frozen=True)
class MappedDataset:
    """One served dataset: a standard table's rows, filtered, then pivoted or served as they are.

    ``wide_by`` pivots ``index`` by that column's values; ``values`` serves those columns one
    per dataset column, one row per index value. ``index`` labels the rows: a date column is
    parsed as a date, any other column is labelled by its text.
    """

    id: str
    table: str
    wide_by: str | None = None
    values: tuple[str, ...] = ()
    where: dict[str, object] = field(default_factory=dict)
    value: str = "value"
    index: str = "date"
    known_on: dt.date | None = None
    units: str | None = None  # the declared return units, decimal or percent (decision 0047)
    quality: Path | None = None  # saved quality rules, applied on every read
    rules: Any = None  # the rules read from ``quality``, checked when the mapping is loaded


@dataclass(frozen=True)
class MappingFile:
    """A checked mapping: the parts of each table and the datasets served from them."""

    parts: tuple[Part, ...]
    datasets: dict[str, MappedDataset]


def load_mapping(path: Path, sources: Iterable[str] = ()) -> MappingFile:
    """Read and check the mapping file at ``path``; CSV paths in it are relative to its folder.

    ``sources`` names the SQL sources the fund's code will pass. Raises `MappingError` naming
    every problem, so one run shows them all.
    """
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise MappingError(f"Mapping file {path} cannot be read: {error}") from error
    return parse_mapping(data, path.parent, sources)


def parse_mapping(data: Mapping[str, Any], base: Path, sources: Iterable[str] = ()) -> MappingFile:
    """Check a mapping already read from TOML; see `load_mapping`."""
    known_sources = set(sources)
    problems = [
        f"Unknown setting '{key}'; a mapping has tables, datasets, and units."
        for key in data
        if key not in _TOP_KEYS
    ]
    parts: list[Part] = []
    tables = data.get("tables", {})
    if not isinstance(tables, dict):
        problems.append("'tables' must be a table of [[tables.<name>]] parts.")
        tables = {}
    for name, entries in tables.items():
        spec = model.TABLES.get(name)
        if spec is None:
            problems.append(
                f"No standard table '{name}'; the tables are {', '.join(model.TABLES)}."
            )
            continue
        if not isinstance(entries, list) or not entries:
            problems.append(f"Table {name} needs one or more [[tables.{name}]] parts.")
            continue
        for number, entry in enumerate(entries, 1):
            part = _part(spec, number, entry, base, known_sources, problems)
            if part is not None:
                parts.append(part)
    datasets: dict[str, MappedDataset] = {}
    raw = data.get("datasets", {})
    if not isinstance(raw, dict):
        problems.append("'datasets' must be a table of [datasets.<id>] entries.")
        raw = {}
    mapped: dict[str, set[str]] = {}
    for part in parts:
        mapped.setdefault(part.table, set()).update({*part.columns, *part.constants})
    default_units = data.get("units")  # every dataset's return units, unless it names its own
    if default_units is not None and default_units not in RETURN_UNITS:
        problems.append(f"units must be decimal or percent, not {default_units!r}.")
        default_units = None
    for dataset_id, entry in _expanded(raw, problems):
        if default_units is not None and isinstance(entry, dict):
            entry = {"units": default_units, **entry}
        dataset = _dataset(dataset_id, entry, mapped, problems, base)
        if dataset is not None:
            datasets[dataset.id] = dataset
    if not datasets and not problems:
        problems.append("The mapping serves no dataset; add a [datasets.<id>] entry.")
    if problems:
        raise MappingError("The mapping is refused:\n- " + "\n- ".join(problems))
    return MappingFile(tuple(parts), datasets)


def _part(
    spec: model.TableSpec,
    number: int,
    entry: object,
    base: Path,
    sources: set[str],
    problems: list[str],
) -> Part | None:
    where = f"Table {spec.name}, part {number}"
    if not isinstance(entry, dict):
        problems.append(f"{where} must be a table of settings.")
        return None
    count = len(problems)
    problems.extend(f"{where}: unknown setting '{key}'." for key in entry if key not in _PART_KEYS)
    adapter = entry.get("adapter")
    if adapter == "sql":
        source = entry.get("source")
        if source is None and len(sources) == 1:
            source = next(iter(sources))
        if source not in sources:
            named = ", ".join(sorted(sources)) or "none"
            problems.append(f"{where} reads source {source!r}; the sources are {named}.")
        if not isinstance(entry.get("query"), str) or not entry["query"].strip():
            problems.append(f"{where} needs a query.")
        if "path" in entry:
            problems.append(f"{where} reads SQL, so it takes no path.")
    elif adapter == "csv":
        if not isinstance(entry.get("path"), str):
            problems.append(f"{where} needs the path of its CSV file.")
        problems.extend(
            f"{where} reads a CSV file, so it takes no {key}."
            for key in ("source", "query")
            if key in entry
        )
    else:
        problems.append(f"{where}: adapter must be 'sql' or 'csv', not {adapter!r}.")
    columns = entry.get("columns", {})
    constants = entry.get("constants", {})
    if not isinstance(columns, dict) or not isinstance(constants, dict):
        problems.append(f"{where}: columns and constants must be tables.")
        return None
    # A name the standard table lacks is a fund column: read and kept, never type-checked.
    for name, source_column in columns.items():
        if not isinstance(source_column, str):
            problems.append(f"{where}: column '{name}' must name a source column.")
    for name in constants:
        if name in columns:
            problems.append(f"{where}: column '{name}' is both mapped and a constant.")
    for column in spec.columns:
        if column.required and column.name not in columns and column.name not in constants:
            problems.append(f"{where}: required column '{column.name}' is not mapped.")
    date_format = entry.get("date_format")
    if date_format is not None and not _date_format_ok(date_format):
        problems.append(
            f"{where}: date_format must be a strptime format with a day, month, and year, such "
            f"as '%d/%m/%Y'; got {date_format!r}."
        )
    if len(problems) > count:
        return None
    return Part(
        table=spec.name,
        adapter=str(adapter),
        columns=dict(columns),
        constants=dict(constants),
        source=entry.get("source") or (next(iter(sources)) if adapter == "sql" else None),
        query=entry.get("query"),
        path=base / entry["path"] if adapter == "csv" else None,
        date_format=date_format,
    )


def _date_format_ok(text: object) -> bool:
    """Whether ``text`` reads a whole date back: a format missing the day, month, or year fails."""
    if not isinstance(text, str):
        return False
    sample = dt.date(2019, 11, 30)
    try:
        return dt.datetime.strptime(sample.strftime(text), text).date() == sample
    except ValueError:
        return False


def _expanded(raw: Mapping[str, Any], problems: list[str]) -> list[tuple[str, object]]:
    """Each dataset entry, with an ``each`` entry made into one entry per value.

    ``[datasets."weights_{book}"]`` with ``each = { book = ["GQ", "LCC"] }`` serves
    ``weights_gq`` and ``weights_lcc``: ``{book}`` becomes each value, lower case in the id (ids
    are lower case) and as written in every other setting. An id that two entries make is refused.
    """
    entries: list[tuple[str, object]] = []
    for dataset_id, entry in raw.items():
        name = str(dataset_id)
        if not isinstance(entry, dict) or "each" not in entry:
            entries.append((name, entry))
            continue
        each = entry["each"]
        where = f"Dataset {name}"
        if not (isinstance(each, dict) and len(each) == 1):
            problems.append(
                f"{where}: each names one placeholder and its values, such as "
                'each = { book = ["GQ", "LCC"] }.'
            )
            continue
        ((key, values),) = each.items()
        token = "{" + str(key) + "}"
        if not (isinstance(values, list) and values and all(isinstance(v, str) for v in values)):
            problems.append(f"{where}: each.{key} must be a list of text values.")
            continue
        if token not in name:
            problems.append(f"{where}: the id must contain {token}, so each value has its own id.")
            continue
        rest = {setting: value for setting, value in entry.items() if setting != "each"}
        for value in values:
            entries.append((name.replace(token, value.lower()), _filled(rest, token, value)))
    seen: set[str] = set()
    for name, _ in entries:
        if name in seen:
            problems.append(f"Dataset {name} is made twice; give each dataset one entry.")
        seen.add(name)
    return entries


def _filled(value: object, token: str, text: str) -> object:
    """``value`` with ``token`` replaced by ``text`` in every string, keys included."""
    if isinstance(value, str):
        return value.replace(token, text)
    if isinstance(value, list):
        return [_filled(item, token, text) for item in value]
    if isinstance(value, dict):
        return {str(_filled(k, token, text)): _filled(v, token, text) for k, v in value.items()}
    return value


def _dataset(
    dataset_id: str,
    entry: object,
    mapped: Mapping[str, set[str]],
    problems: list[str],
    base: Path,
) -> MappedDataset | None:
    where = f"Dataset {dataset_id}"
    if not isinstance(entry, dict):
        problems.append(f"{where} must be a table of settings.")
        return None
    count = len(problems)
    try:
        check_dataset_id(dataset_id)
    except DatasetError as error:
        problems.append(str(error))
    problems.extend(
        f"{where}: unknown setting '{key}'." for key in entry if key not in _DATASET_KEYS
    )
    table = entry.get("table")
    spec = model.TABLES.get(table) if isinstance(table, str) else None
    if not isinstance(table, str) or spec is None or table not in mapped:
        problems.append(f"{where} reads table {table!r}, which the mapping does not fill.")
        return None
    columns = mapped[table]
    if "date" in entry and "index" in entry:
        problems.append(f"{where}: give index or date, not both (date is the older name).")
    index = entry.get("index", entry.get("date", "date"))
    _name(problems, where, "index", index, None, table, columns)
    filters = entry.get("where", {})
    if not isinstance(filters, dict):
        problems.append(f"{where}: where must be a table of column = value.")
        filters = {}
    for name in filters:
        _name(problems, where, "where", name, None, table, columns)
    values = entry.get("values")
    wide_by = entry.get("wide_by")
    if values is not None and wide_by is not None:
        problems.append(f"{where}: wide_by and values are exclusive; give one of them.")
    elif values is None and wide_by is None:
        problems.append(f"{where} needs wide_by or values, naming its series.")
    if values is not None:
        if "value" in entry:
            problems.append(f"{where}: value applies to wide_by; with values, name the columns.")
        if not isinstance(values, list) or not values:
            problems.append(f"{where}: values must be a list of column names.")
        else:
            for name in values:
                _name(problems, where, "values", name, "number", table, columns)
    elif wide_by is not None:
        _name(problems, where, "wide_by", wide_by, "text", table, columns)
        _name(problems, where, "value", entry.get("value", "value"), "number", table, columns)
    known_on = entry.get("known_on")
    if known_on is not None:
        if spec.column("as_of") is None:
            problems.append(f"{where}: known_on needs a table with vintages; {table} has none.")
        else:
            try:
                known_on = parse_date(known_on)
            except TableError:
                problems.append(f"{where}: known_on must be a date as YYYY-MM-DD.")
    units = entry.get("units")
    if units is not None and units not in RETURN_UNITS:
        problems.append(f"{where}: units must be decimal or percent, not {units!r}.")
    quality, rules = _quality(
        where, entry.get("quality"), base, dated=_is_date(table, str(index)), problems=problems
    )
    if len(problems) > count:
        return None
    return MappedDataset(
        id=dataset_id,
        table=table,
        wide_by=wide_by,
        values=tuple(values) if values is not None else (),
        where=dict(filters),
        value=entry.get("value", "value"),
        index=str(index),
        known_on=known_on,
        units=units,
        quality=quality,
        rules=rules,
    )


def _quality(
    where: str, value: object, base: Path, *, dated: bool, problems: list[str]
) -> tuple[Path | None, Any]:
    """The saved quality rules a dataset names, read now so a bad file refuses the mapping."""
    if value is None:
        return None, None
    if not isinstance(value, str):
        problems.append(f"{where}: quality must name a rules file, such as 'quality/{where}.toml'.")
        return None, None
    if not dated:
        problems.append(
            f"{where}: quality rules check dates by series, so the index must be dates."
        )
        return None, None
    try:
        from quant_toolbox.quality import QualityError
        from quant_toolbox.quality import frame as qf
    except ImportError:  # pragma: no cover - the analytics extra brings pandas
        problems.append(f"{where}: quality rules need pandas (the analytics extra).")
        return None, None
    path = base / value
    try:
        rules = qf.Rules.from_toml(path)
    except QualityError as error:
        problems.append(f"{where}: quality: {error}")
        return None, None
    if any(step.id == "compare" for step in rules.check_steps):
        problems.append(
            f"{where}: quality rules cannot [compare]; a served dataset has one source."
        )
        return None, None
    return path, rules


def _name(
    problems: list[str],
    where: str,
    setting: str,
    name: object,
    kind: str | None,
    table: str,
    columns: set[str],
) -> None:
    """Refuse ``name`` unless the table's parts map it; a standard column must be of ``kind``."""
    if not isinstance(name, str):
        problems.append(f"{where}: {setting} must name a column of {table}, not {name!r}.")
        return
    if name not in columns:
        mapped = ", ".join(sorted(columns)) or "none"
        problems.append(
            f"{where}: {setting} '{name}' is not mapped in {table}; "
            f"its mapped columns are {mapped}."
        )
        return
    column = model.TABLES[table].column(name)
    if kind is not None and column is not None and column.type != kind:
        problems.append(f"{where}: {setting} must name a {kind} column of {table}, not {name!r}.")


class _Read:
    """One table's checked columns, with when and from what files it was read."""

    def __init__(self, at: float, stamps: tuple[int | None, ...], columns: Columns) -> None:
        self.at = at
        self.stamps = stamps
        self.columns = columns
        # The datasets built from this read, so a second `get` of one does not pivot again.
        self.datasets: dict[str, Dataset] = {}


class MappedDatasetStore:
    """Datasets served from a mapping's standard tables, each table's read reused for a while."""

    def __init__(
        self,
        mapping: MappingFile,
        sources: Mapping[str, Engine] | None = None,
        *,
        ttl_seconds: float = 300.0,
    ) -> None:
        """Serve ``mapping`` over ``sources``, the SQL engines its parts name.

        ``ttl_seconds`` is how long a standard table's read is reused; 0 reads every time. A CSV
        part's table is re-read at once when its file's modification time changes.
        Raises `MappingError` when a part names a source not given.
        """
        self.mapping = mapping
        self.sources = dict(sources or {})
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._cache: dict[str, _Read] = {}
        if missing := sorted(
            {part.source for part in mapping.parts if part.source} - set(self.sources)
        ):
            raise MappingError(f"No engine for source {', '.join(map(str, missing))}.")

    def ids(self) -> list[str]:
        """Return every dataset id, sorted."""
        return sorted(self.mapping.datasets)

    def check(self) -> None:
        """Run ``SELECT 1`` on every source, and find every CSV file and its mapped columns.

        Raises `ConnectionError`, `FileNotFoundError`, or `MappingError` (a CSV header without a
        mapped column, finding R6-C6). A SQL part's columns are checked on its first read: a
        query's columns cannot be read without running it on every database.
        """
        for name, engine in self.sources.items():
            try:
                fetch_rows(engine, "SELECT 1")
            except Exception as error:  # the message names the source only, never the host
                raise ConnectionError(f"source not answering: {name}") from error
        parts: dict[str, int] = {}
        for part in self.mapping.parts:
            number = parts[part.table] = parts.get(part.table, 0) + 1
            if part.path is None:
                continue
            if not part.path.is_file():
                raise FileNotFoundError(f"table {part.table} has no CSV file at {part.path.name}")
            with part.path.open(encoding="utf-8-sig", newline="") as handle:
                names = next(csv.reader(handle), [])
            if missing := [source for source in part.columns.values() if source not in names]:
                raise MappingError(
                    f"Table {part.table}, part {number}: the source has no column "
                    f"{', '.join(repr(m) for m in missing)}; its columns are {', '.join(names)}."
                )

    def validate(self) -> list[str]:
        """Read every table and every dataset; return one message per problem, [] when all is well.

        Reads skip the cache and refresh it. A table that fails is named once, not once per
        dataset it serves. Never raises for data problems.
        """
        problems: list[str] = []
        broken: set[str] = set()
        for name in sorted({part.table for part in self.mapping.parts}):
            columns, failures, table_problems = self._load(name, fresh=True)
            if columns is None:
                broken.add(name)
            problems.extend(str(failure) for failure in failures)
            problems.extend(table_problems)
        for dataset_id in self.ids():
            if self.mapping.datasets[dataset_id].table in broken:
                continue
            try:
                self.get(dataset_id)
            except (MappingError, DatasetReadError, DatasetError) as error:
                problems.append(str(error))
        return problems

    def get(self, dataset_id: str) -> Dataset:
        """Return dataset ``dataset_id``, or raise `UnknownDatasetError` naming the others.

        Raises `MappingError` when a source lacks a mapped column, the table fails validation, or
        the rows cannot make the dataset (no row matches its ``where``, or a value is not a number),
        and `DatasetReadError` when a database cannot run a part's query.
        """
        item = self.mapping.datasets.get(dataset_id)
        if item is None:
            raise UnknownDatasetError(
                f"No dataset '{dataset_id}'; the datasets are {', '.join(self.ids())}."
            )
        columns = self.table(item.table)
        read = self._cache.get(item.table)
        if read is not None and read.columns is columns and dataset_id in read.datasets:
            return read.datasets[dataset_id]
        dataset = self._build(dataset_id, item, columns)
        if read is not None and read.columns is columns:
            read.datasets[dataset_id] = dataset
        return dataset

    def _build(self, dataset_id: str, item: MappedDataset, columns: Columns) -> Dataset:
        """Build dataset ``dataset_id`` from its table's checked columns."""
        rows = _as_rows(columns)
        matching = [row for row in rows if _matches(row, item.where)]
        if not matching:
            raise MappingError(_no_match(dataset_id, item.table, rows, item.where))
        rows = matching
        if "as_of" in columns:
            key = [name for name in model.TABLES[item.table].key if name != "as_of"]
            rows = model.as_of(rows, item.known_on or dt.date.max, key=key)
        if not rows:
            raise MappingError(f"Dataset '{dataset_id}' has no rows in table {item.table}.")
        dated = _is_date(item.table, item.index)
        if item.wide_by is not None and (
            blank := next((row for row in rows if row.get(item.wide_by) in (None, "")), None)
        ):
            raise MappingError(
                f"Dataset '{dataset_id}' has no {item.wide_by} at {item.index} "
                f"{str(blank.get(item.index))!r}, so that value has no column to go in."
            )
        if item.wide_by is not None and dated:
            try:
                wide = model.to_wide(
                    _as_columns(rows), names=item.wide_by, value=item.value, date=item.index
                )
            except TableError as error:
                raise MappingError(f"Dataset '{dataset_id}': {error}") from error
            text = _wide_csv(item.index, wide)
        else:
            text = _long_csv(dataset_id, item, rows, dated)
        dataset = parse_dataset(dataset_id, text.encode("utf-8"), index_column=item.index)
        context = _context(rows, item.known_on)
        if item.units is not None:
            context["units"] = item.units
        if item.rules is not None:
            dataset, context["quality"] = _apply_rules(dataset, item)
        dataset._context = context
        return dataset

    def table(self, name: str) -> Columns:
        """Read every part of standard table ``name`` and return its checked columns.

        Raises the first read error (`MappingError` or `DatasetReadError`), or `MappingError`
        naming every problem `quant_toolbox.data.model.validate` finds.
        """
        columns, failures, problems = self._load(name, fresh=False)
        if failures:
            raise failures[0]
        if columns is None:
            shown = problems[:_SHOWN_PROBLEMS]
            more = len(problems) - len(shown)
            tail = f"\n- and {more} more" if more else ""
            raise MappingError(f"Table {name} is refused:\n- " + "\n- ".join(shown) + tail)
        return columns

    def _load(self, name: str, *, fresh: bool) -> tuple[Columns | None, list[Exception], list[str]]:
        """Return a table's columns when every part reads and validates, else the problems.

        A clean read is cached until ``ttl_seconds`` pass or a CSV part's file changes. The lock
        is held only to check and store the cache, never while a table is read.
        """
        with self._lock:
            stamps = self._stamps(name)
            hit = self._cache.get(name)
            if (
                not fresh
                and hit is not None
                and hit.stamps == stamps
                and _clock() - hit.at < self.ttl_seconds
            ):
                return hit.columns, [], []
        columns, failures, problems = self._read_table(name)
        with self._lock:
            if failures or problems:
                self._cache.pop(name, None)
                return None, failures, problems
            self._cache[name] = _Read(_clock(), stamps, columns)
        return columns, [], []

    def _read_table(self, name: str) -> tuple[Columns, list[Exception], list[str]]:
        """Read each part of ``name`` in turn; a part that fails is skipped and reported."""
        columns: Columns = {}
        failures: list[Exception] = []
        parts = [part for part in self.mapping.parts if part.table == name]
        for number, part in enumerate(parts, 1):
            try:
                read = self._read_part(part, number)
            except (MappingError, DatasetReadError) as error:
                failures.append(error)
                continue
            before, added = _length(columns), _length(read)
            for column in {*columns, *read}:  # a column one part lacks is empty in its rows
                columns.setdefault(column, [None] * before)
                columns[column].extend(read.get(column, [None] * added))
        if failures:
            return columns, failures, []
        return columns, [], model.validate(name, columns)

    def _stamps(self, name: str) -> tuple[int | None, ...]:
        """The modification time of each CSV file of table ``name``; None when it is missing."""
        stamps: list[int | None] = []
        for part in self.mapping.parts:
            if part.table == name and part.path is not None:
                try:
                    stamps.append(part.path.stat().st_mtime_ns)
                except OSError:
                    stamps.append(None)
        return tuple(stamps)

    def _read_part(self, part: Part, number: int) -> Columns:
        where = f"Table {part.table}, part {number}"
        if part.adapter == "sql":
            assert part.source is not None and part.query is not None
            try:
                result = fetch_rows(self.sources[part.source], part.query)
            except _database_errors() as error:  # never the SQL or the driver's text
                raise DatasetReadError(
                    f"{where} could not be read: the database could not run its query."
                ) from error
            except SqlError as error:  # the result's shape, such as colliding column names
                raise MappingError(f"{where}: {error}") from error
            names = list(result.columns)
            rows: list[list[object]] = [list(row) for row in result.rows]
            lookup = {name: at for at, name in enumerate(names)}
            wanted = {standard: source.lower() for standard, source in part.columns.items()}
        else:
            assert part.path is not None
            try:
                text = part.path.read_text(encoding="utf-8-sig")
            except OSError as error:
                raise MappingError(f"{where}: no CSV file at {part.path.name}.") from error
            reader = csv.reader(io.StringIO(text))
            names = next(reader, [])
            rows = []
            for row in reader:
                if not any(cell.strip() for cell in row):
                    continue
                if len(row) != len(names):
                    raise MappingError(
                        f"{where}: line {reader.line_num} of {part.path.name} has {len(row)} "
                        f"cells; its header has {len(names)}."
                    )
                rows.append(list(row))
            lookup = {name: at for at, name in enumerate(names)}
            wanted = dict(part.columns)
        if missing := [source for source in wanted.values() if source not in lookup]:
            raise MappingError(
                f"{where}: the source has no column {', '.join(repr(m) for m in missing)}; "
                f"its columns are {', '.join(names)}."
            )
        spec = model.TABLES[part.table]
        out: Columns = {}
        for standard, source in wanted.items():
            column = spec.column(standard)
            kind = column.type if column is not None else "text"  # a fund column is kept as read
            out[standard] = [_value(row[lookup[source]], kind) for row in rows]
            if kind == "date" and part.date_format is not None:
                out[standard] = _dates(where, standard, out[standard], part.date_format)
        for standard, constant in part.constants.items():
            out[standard] = [constant] * len(rows)
        return out


def _context(rows: list[dict[str, Any]], known_on: dt.date | None) -> dict[str, str]:
    """What the served rows say of their source: their currency, and the vintage served.

    Several currencies are listed, sorted, so a mixed dataset never reads as one currency. The
    vintage is ``known_on`` when the dataset names one, else the latest ``as_of`` among the rows.
    """
    context: dict[str, str] = {}
    currencies = sorted({str(row["currency"]) for row in rows if row.get("currency")})
    if currencies:
        context["currency"] = ", ".join(currencies)
    vintages = [parse_date(row["as_of"]) for row in rows if row.get("as_of")]
    if known_on is not None and vintages:
        context["vintage"] = known_on.isoformat()
    elif vintages:
        context["vintage"] = max(vintages).isoformat()
    return context


def _value(cell: object, kind: str) -> object:
    """A source cell as the standard table holds it: missing is None, numbers are floats."""
    if cell is None or (isinstance(cell, str) and not cell.strip()):
        return None
    if isinstance(cell, float) and math.isnan(cell):
        return math.nan if kind == "number" else None
    if kind == "number" and isinstance(cell, str):
        try:
            return float(cell)
        except ValueError:
            return cell  # left as text, so validate names the row
    if kind == "date" and isinstance(cell, dt.date):
        return cell.isoformat()
    return cell


def _dates(where: str, column: str, cells: list[Any], date_format: str) -> list[Any]:
    """Read text dates by the part's ``date_format``; refuse the first that does not match."""
    read: list[Any] = []
    for number, cell in enumerate(cells, 1):
        if isinstance(cell, str):
            try:
                cell = dt.datetime.strptime(cell.strip(), date_format).date().isoformat()
            except ValueError:
                raise MappingError(
                    f"{where}: row {number}, column '{column}': {cell!r} does not match "
                    f"date_format {date_format!r}."
                ) from None
        read.append(cell)
    return read


def _length(columns: Columns) -> int:
    return len(next(iter(columns.values()), []))


def _as_rows(columns: Columns) -> list[dict[str, Any]]:
    names = list(columns)
    return [dict(zip(names, values, strict=True)) for values in zip(*columns.values(), strict=True)]


def _as_columns(rows: list[dict[str, Any]]) -> Columns:
    return {name: [row[name] for row in rows] for name in rows[0]}


def _matches(row: Mapping[str, Any], where: Mapping[str, object]) -> bool:
    return all(row.get(name) == value for name, value in where.items())


def _is_date(table: str, index: str) -> bool:
    column = model.TABLES[table].column(index)
    return column is not None and column.type == "date"


def _no_match(
    dataset_id: str, table: str, rows: list[dict[str, Any]], where: Mapping[str, object]
) -> str:
    """Name the first condition no row meets, with the values its column does hold."""
    if not rows:
        return f"Dataset '{dataset_id}' has no rows in table {table}."
    for name, value in where.items():
        if any(row.get(name) == value for row in rows):
            continue
        held = sorted({row[name] for row in rows if row.get(name) is not None}, key=str)
        shown = ", ".join(repr(item) for item in held[:_SHOWN_VALUES])
        more = len(held) - _SHOWN_VALUES
        tail = f", and {more} more" if more > 0 else ""
        return (
            f"Dataset '{dataset_id}': no rows of table {table} where {name} = {value!r}; "
            f"{name} has {shown or 'no values'}{tail}."
        )
    conditions = " and ".join(f"{name} = {value!r}" for name, value in where.items())
    return f"Dataset '{dataset_id}': no rows of table {table} where {conditions}."


def _index_label(dataset_id: str, item: MappedDataset, value: object, dated: bool) -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise MappingError(f"Dataset '{dataset_id}' has a row with no {item.index} value.")
    if not dated:
        return str(value)
    try:
        return parse_date(value).isoformat()
    except TableError as error:
        raise MappingError(f"Dataset '{dataset_id}': {item.index} {error}") from error


def _number(dataset_id: str, column: str, label: str, cell: object) -> float:
    """A cell as a number; blank is missing (NaN). Anything else is named, never served."""
    if cell is None:
        return math.nan
    if isinstance(cell, bool):
        pass  # refused below: a flag is not a number
    elif isinstance(cell, int | float):
        return float(cell)
    elif isinstance(cell, str):
        if not cell.strip():
            return math.nan
        try:
            return float(cell)
        except ValueError:
            pass
    raise MappingError(
        f"Dataset '{dataset_id}': column '{column}' at {label} is {cell!r}, not a number."
    )


def _long_csv(dataset_id: str, item: MappedDataset, rows: list[dict[str, Any]], dated: bool) -> str:
    """Rows labelled by ``item.index``, one column per ``values`` name or per ``wide_by`` name."""
    if item.wide_by is None:
        names = list(item.values)
        grid: dict[str, dict[str, float]] = {}
        for row in rows:
            label = _index_label(dataset_id, item, row.get(item.index), dated)
            if label in grid:
                raise MappingError(
                    f"Dataset '{dataset_id}' repeats {item.index} {label!r}; "
                    "it needs one row per index value."
                )
            grid[label] = {
                name: _number(dataset_id, name, f"{item.index} {label!r}", row.get(name))
                for name in names
            }
    else:
        grid = {}
        for row in rows:
            label = _index_label(dataset_id, item, row.get(item.index), dated)
            name = str(row.get(item.wide_by))
            cell = _number(dataset_id, item.value, f"{item.index} {label!r}", row.get(item.value))
            cells = grid.setdefault(label, {})
            if name in cells:
                raise MappingError(
                    f"Dataset '{dataset_id}' repeats {item.index} {label!r} and "
                    f"{item.wide_by} {name!r}; a pivot would overwrite one of them."
                )
            cells[name] = cell
        names = sorted({name for cells in grid.values() for name in cells})
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([item.index, *names])
    for label in sorted(grid):
        values = [grid[label].get(name, math.nan) for name in names]
        writer.writerow([label, *(_cell(v) for v in values)])
    return buffer.getvalue()


def _apply_rules(dataset: Dataset, item: MappedDataset) -> tuple[Dataset, str]:
    """``dataset`` with the saved rules applied, and a note of what they changed.

    The source never changes: the rules run on the dataset as built, on every read. A rule that
    fails refuses the dataset, never serves it unchecked.
    """
    import pandas as pd

    from quant_toolbox.quality import QualityError
    from quant_toolbox.quality import frame as qf

    assert item.quality is not None and dataset.dates is not None  # checked at load
    frame = pd.DataFrame(
        {name: [float(value) for value in values] for name, values in dataset.columns.items()},
        index=pd.DatetimeIndex([pd.Timestamp(day) for day in dataset.dates]),
    )
    try:
        run = qf.run(frame, item.rules)
    except QualityError as error:
        raise MappingError(
            f"Dataset '{item.id}': quality rules {item.quality.name}: {error}"
        ) from error
    changes = run.fixed.changes if run.fixed is not None else None
    changed = 0 if changes is None else int((~changes["dropped"]).sum())
    dropped = len(frame) - len(run.frame)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([item.index, *run.frame.columns])
    for day, values in zip(run.frame.index, run.frame.to_numpy().tolist(), strict=True):
        writer.writerow([day.date().isoformat(), *(_cell(v) for v in values)])
    fixed = parse_dataset(item.id, buffer.getvalue().encode("utf-8"), index_column=item.index)
    left = len(run.report.findings)
    note = (
        f"rules {item.quality.name} applied on read: {changed} cells changed, {dropped} rows "
        f"dropped; {left} findings before the fixes"
    )
    return fixed, note


def _wide_csv(index: str, table: Any) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([index, *table.columns])
    for day, values in zip(table.dates, table.values.tolist(), strict=True):
        writer.writerow([day.isoformat(), *(_cell(v) for v in values)])
    return buffer.getvalue()


def _cell(value: float) -> str:
    """One number as the platform's other writers write it: shortest-exact, a missing one ``NaN``.

    The same numbers then have the same fingerprint whichever store served them (finding R6-F2).
    """
    return "NaN" if math.isnan(value) else repr(value)
