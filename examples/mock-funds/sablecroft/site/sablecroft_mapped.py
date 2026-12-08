"""Sablecroft's datasets through `MappedDatasetStore` (round 6 of the mapping rehearsal, 1.0.4 W5).

Glue only: the mapping files say what each source column means, and this module opens the
stand-in's DuckDB as a SQLAlchemy engine, exports its tables as CSV, and builds the two stores.
The fund's tools, ids, and access files are unchanged.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

import duckdb
from sablecroft_warehouse import CATALOG, VIEWS, abfss_to_path, delta_files
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from quant_platform._mapping import MappedDatasetStore, MappingFile, load_mapping, parse_mapping

HERE = Path(__file__).parent
SQL_MAPPING = HERE / "sablecroft_mapping.toml"
FILES_MAPPING = HERE / "sablecroft_mapping_files.toml"
SOURCE = "warehouse"  # the name the SQL mapping gives its one source
DATABASE = "sablecroft.duckdb"  # named for the catalog: the views say sablecroft.curated.<table>


def open_database(lake: Path, folder: Path) -> Engine:
    """Return a SQLAlchemy engine over the stand-in, running its setup once when it is new.

    The setup is the stand-in's own (`LocalDeltaWarehouse.__init__`): one view per Delta table over
    the Parquet files its log lists, then `sablecroft_views.sql`. The database is a file named for
    the catalog, so the views persist and later connections need no ATTACH.
    """
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / DATABASE
    if not path.exists():
        setup = duckdb.connect(str(path))
        try:
            _setup(setup, lake)
        finally:
            setup.close()
    return create_engine(f"duckdb:///{path}")


def _setup(db: duckdb.DuckDBPyConnection, lake: Path) -> None:
    lake_map: dict[str, str] = json.loads((lake / "lake_map.json").read_text())
    account = next(iter(lake_map)).split("@", 1)[1]
    base = abfss_to_path(f"abfss://uc@{account}/{CATALOG}", lake_map, lake)
    for schema in sorted(p for p in base.iterdir() if p.is_dir()):
        db.execute(f"CREATE SCHEMA {CATALOG}.{schema.name}")
        for table in sorted(p for p in schema.iterdir() if (p / "_delta_log").is_dir()):
            files = [str(f) for f in delta_files(table)]
            db.execute(
                f"CREATE VIEW {CATALOG}.{schema.name}.{table.name} AS SELECT * FROM "
                f"read_parquet({files!r}, hive_partitioning = true, union_by_name = true)"
            )
    text = "\n".join(
        line for line in VIEWS.read_text().splitlines() if not line.strip().startswith("--")
    )
    for statement in text.split(";"):
        if statement.strip():
            db.execute(statement)


def export_csv(engine: Engine, folder: Path) -> list[Path]:
    """Write every curated and ref table (views included) to ``folder`` as ``<table>.csv``."""
    folder.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    with engine.connect() as connection:
        names = connection.execute(
            text(
                "SELECT table_schema, table_name FROM information_schema.tables "
                "WHERE table_catalog = :catalog AND table_schema IN ('curated', 'ref') "
                "ORDER BY 1, 2"
            ),
            {"catalog": CATALOG},
        ).fetchall()
        for schema, name in names:
            target = folder / f"{name}.csv"
            connection.execute(
                text(f"COPY (SELECT * FROM {CATALOG}.{schema}.{name}) TO :target (HEADER)"),
                {"target": str(target)},
            )
            written.append(target)
    return written


def sql_store(engine: Engine) -> MappedDatasetStore:
    """The SQL mapping over ``engine``: every dataset the fund's tools use, from the views."""
    return MappedDatasetStore(load_mapping(SQL_MAPPING, [SOURCE]), {SOURCE: engine})


def files_store(folder: Path) -> MappedDatasetStore:
    """The CSV mapping over the exported files in ``folder``.

    The mapping file sits in `site/`, but its CSV paths name the export folder, so this reads the
    file with ``folder`` as its base; `load_mapping` would resolve them beside the mapping instead.
    """
    data: dict[str, Any] = tomllib.loads(FILES_MAPPING.read_text(encoding="utf-8"))
    mapping: MappingFile = parse_mapping(data, folder)
    return MappedDatasetStore(mapping)
