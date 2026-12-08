"""A preview of decision 0037's mapping: standard tables filled from SQL or CSV, served as datasets.

Not promised. The file format and every name here may change before 1.1, which decides whether to
promote `MappedDatasetStore` into `quant_platform` (the 1.0.4 plan, W1). A fund writes one TOML
file. Each ``[[tables.<name>]]`` part fills a standard table from a SQL source or a CSV file, naming
which source column holds each standard column, and ``constants`` fill a column with one value.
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
source are ignored, so a fund keeps its own terms beside the standard ones. A table with an
``as_of`` column serves, per key, the latest vintage known on ``known_on`` (default: all of them).
Connections and their secrets stay in the fund's code, as for `SqlDatasetStore`.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import math
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from quant_agent_os.data import Dataset, UnknownDatasetError, parse_dataset
from quant_platform.sql_store import DatasetReadError, _database_errors
from quant_toolbox.data import TableError, fetch_rows, model, parse_date

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

_TOP_KEYS = {"tables", "datasets"}
_PART_KEYS = {"adapter", "source", "query", "path", "columns", "constants"}
_DATASET_KEYS = {"table", "where", "wide_by", "value", "date", "known_on"}
# How many of a table's problems a refusal lists before it says how many more there are.
_SHOWN_PROBLEMS = 10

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


@dataclass(frozen=True)
class MappedDataset:
    """One served dataset: a standard table's rows, filtered, pivoted wide by one column."""

    id: str
    table: str
    wide_by: str
    where: dict[str, object] = field(default_factory=dict)
    value: str = "value"
    date: str = "date"
    known_on: dt.date | None = None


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
        f"Unknown setting '{key}'; a mapping has tables and datasets."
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
    mapped = {part.table for part in parts}
    for dataset_id, entry in raw.items():
        dataset = _dataset(str(dataset_id), entry, mapped, problems)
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
    for name, source_column in columns.items():
        if spec.column(name) is None:
            problems.append(f"{where}: {spec.name} has no column '{name}'.")
        elif not isinstance(source_column, str):
            problems.append(f"{where}: column '{name}' must name a source column.")
    for name in constants:
        if spec.column(name) is None:
            problems.append(f"{where}: {spec.name} has no column '{name}' to fill.")
        elif name in columns:
            problems.append(f"{where}: column '{name}' is both mapped and a constant.")
    for column in spec.columns:
        if column.required and column.name not in columns and column.name not in constants:
            problems.append(f"{where}: required column '{column.name}' is not mapped.")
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
    )


def _dataset(
    dataset_id: str, entry: object, mapped: set[str], problems: list[str]
) -> MappedDataset | None:
    where = f"Dataset {dataset_id}"
    if not isinstance(entry, dict):
        problems.append(f"{where} must be a table of settings.")
        return None
    count = len(problems)
    problems.extend(
        f"{where}: unknown setting '{key}'." for key in entry if key not in _DATASET_KEYS
    )
    table = entry.get("table")
    spec = model.TABLES.get(table) if isinstance(table, str) else None
    if spec is None or table not in mapped:
        problems.append(f"{where} reads table {table!r}, which the mapping does not fill.")
        return None
    kinds = {
        "wide_by": ("text", entry.get("wide_by")),
        "value": ("number", entry.get("value", "value")),
        "date": ("date", entry.get("date", "date")),
    }
    for setting, (kind, name) in kinds.items():
        column = spec.column(name) if isinstance(name, str) else None
        if column is None or column.type != kind:
            problems.append(
                f"{where}: {setting} must name a {kind} column of {table}, not {name!r}."
            )
    filters = entry.get("where", {})
    if not isinstance(filters, dict):
        problems.append(f"{where}: where must be a table of column = value.")
        filters = {}
    problems.extend(
        f"{where}: where names '{name}', which {table} does not have."
        for name in filters
        if spec.column(name) is None
    )
    known_on = entry.get("known_on")
    if known_on is not None:
        if spec.column("as_of") is None:
            problems.append(f"{where}: known_on needs a table with vintages; {table} has none.")
        else:
            try:
                known_on = parse_date(known_on)
            except TableError:
                problems.append(f"{where}: known_on must be a date as YYYY-MM-DD.")
    if len(problems) > count:
        return None
    return MappedDataset(
        id=dataset_id,
        table=table,
        wide_by=entry["wide_by"],
        where=dict(filters),
        value=entry.get("value", "value"),
        date=entry.get("date", "date"),
        known_on=known_on,
    )


class MappedDatasetStore:
    """Datasets served from standard tables a mapping fills; read on every call, never cached."""

    def __init__(self, mapping: MappingFile, sources: Mapping[str, Engine] | None = None) -> None:
        """Serve ``mapping`` over ``sources``, the SQL engines its parts name.

        Raises `MappingError` when a part names a source not given.
        """
        self.mapping = mapping
        self.sources = dict(sources or {})
        if missing := sorted(
            {part.source for part in mapping.parts if part.source} - set(self.sources)
        ):
            raise MappingError(f"No engine for source {', '.join(map(str, missing))}.")

    def ids(self) -> list[str]:
        """Return every dataset id, sorted."""
        return sorted(self.mapping.datasets)

    def check(self) -> None:
        """Run ``SELECT 1`` on every source and find every CSV file; raise if one fails."""
        for name, engine in self.sources.items():
            try:
                fetch_rows(engine, "SELECT 1")
            except Exception as error:  # the message names the source only, never the host
                raise ConnectionError(f"source not answering: {name}") from error
        for part in self.mapping.parts:
            if part.path is not None and not part.path.is_file():
                raise FileNotFoundError(f"table {part.table} has no CSV file at {part.path.name}")

    def get(self, dataset_id: str) -> Dataset:
        """Return dataset ``dataset_id``, or raise `UnknownDatasetError` naming the others.

        Raises `MappingError` when a source lacks a mapped column or the table fails validation,
        and `DatasetReadError` when a database cannot run a part's query.
        """
        item = self.mapping.datasets.get(dataset_id)
        if item is None:
            raise UnknownDatasetError(
                f"No dataset '{dataset_id}'; the datasets are {', '.join(self.ids())}."
            )
        columns = self.table(item.table)
        rows = [
            row
            for row in _as_rows(columns)
            if all(row.get(name) == value for name, value in item.where.items())
        ]
        if "as_of" in columns:
            key = [name for name in model.TABLES[item.table].key if name != "as_of"]
            rows = model.as_of(rows, item.known_on or dt.date.max, key=key)
        if not rows:
            raise MappingError(f"Dataset '{dataset_id}' has no rows in table {item.table}.")
        try:
            wide = model.to_wide(
                _as_columns(rows), names=item.wide_by, value=item.value, date=item.date
            )
        except TableError as error:
            raise MappingError(f"Dataset '{dataset_id}': {error}") from error
        dataset = parse_dataset(dataset_id, _wide_csv(item.date, wide).encode("utf-8"))
        dataset._context = _context(rows, item.known_on)
        return dataset

    def table(self, name: str) -> Columns:
        """Read every part of standard table ``name`` and return its checked columns."""
        columns: Columns = {}
        spec = model.TABLES[name]
        parts = [part for part in self.mapping.parts if part.table == name]
        for number, part in enumerate(parts, 1):
            read = self._read(part, number)
            before, added = _length(columns), _length(read)
            for column in {*columns, *read}:  # a column one part lacks is empty in its rows
                columns.setdefault(column, [None] * before)
                columns[column].extend(read.get(column, [None] * added))
        problems = model.validate(name, columns)
        if problems:
            shown = problems[:_SHOWN_PROBLEMS]
            more = len(problems) - len(shown)
            tail = f"\n- and {more} more" if more else ""
            raise MappingError(f"Table {spec.name} is refused:\n- " + "\n- ".join(shown) + tail)
        return columns

    def _read(self, part: Part, number: int) -> Columns:
        where = f"Table {part.table}, part {number}"
        if part.adapter == "sql":
            assert part.source is not None and part.query is not None
            try:
                result = fetch_rows(self.sources[part.source], part.query)
            except _database_errors() as error:  # never the SQL or the driver's text
                raise DatasetReadError(
                    f"{where} could not be read: the database could not run its query."
                ) from error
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
            rows = [list(row) for row in reader if any(cell.strip() for cell in row)]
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
            kind = spec.column(standard).type  # type: ignore[union-attr]
            out[standard] = [_value(row[lookup[source]], kind) for row in rows]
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


def _length(columns: Columns) -> int:
    return len(next(iter(columns.values()), []))


def _as_rows(columns: Columns) -> list[dict[str, Any]]:
    names = list(columns)
    return [dict(zip(names, values, strict=True)) for values in zip(*columns.values(), strict=True)]


def _as_columns(rows: list[dict[str, Any]]) -> Columns:
    return {name: [row[name] for row in rows] for name in rows[0]}


def _wide_csv(index: str, table: Any) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([index, *table.columns])
    for day, values in zip(table.dates, table.values.tolist(), strict=True):
        writer.writerow([day.isoformat(), *("" if math.isnan(v) else repr(v) for v in values)])
    return buffer.getvalue()
