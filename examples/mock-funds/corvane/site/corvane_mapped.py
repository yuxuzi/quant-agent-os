"""Corvane's datasets served by the mapping preview (1.0.4 plan step 3, round 6): the glue.

Three things the fund's code does for the preview: build the stand-in as a DuckDB file that a
SQLAlchemy engine can open, export the SQL parts of the mapping as CSV files for the CSV mapping,
and build the store. The stand-in's ``EstateConnection`` keeps an in-memory database that no
engine can share, so its setup statements are repeated here, in the same order.
"""

from __future__ import annotations

import csv
import json
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from corvane_store import LAKE, SCHEMAS, STAGED, VIEWS

from quant_platform._mapping import MappedDatasetStore, load_mapping

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

SITE = Path(__file__).resolve().parent
SOURCE = "corvane"
MAPPING_SQL = SITE / "corvane_mapping.toml"
MAPPING_FILES = SITE / "corvane_mapping_files.toml"


def build_database(estate: Path, path: Path) -> Engine:
    """Run the stand-in's setup once into the DuckDB file ``path`` and return an engine on it.

    The file's name sets its catalog, so ``path`` must be named ``corvane.duckdb``: the views
    name ``CORVANE.SERVING``, as they do in the stand-in and in Snowflake.
    """
    import duckdb
    from sqlalchemy import create_engine

    if path.name != "corvane.duckdb":
        raise ValueError(f"The database file must be named corvane.duckdb, not {path.name}.")
    path.unlink(missing_ok=True)
    db = duckdb.connect(str(path))
    try:
        mapping: dict[str, str] = json.loads((estate / "s3_map.json").read_text())
        curated = estate / mapping["s3://corvane-curated"] / "curated"
        for schema in SCHEMAS:
            db.execute(f"CREATE SCHEMA CORVANE.{schema}")
        for table, schema in STAGED.items():
            files = estate / "snowflake_stage" / table / "*.parquet"
            db.execute(
                f"CREATE TABLE CORVANE.{schema}.{table} AS SELECT * FROM read_parquet('{files}')"
            )
        for name in LAKE:
            files = curated / name / "*" / "*.parquet"
            db.execute(
                f"CREATE VIEW CORVANE.CURATED.{name.upper()}_EXT AS "
                f"SELECT * FROM read_parquet('{files}', hive_partitioning = true)"
            )
        for statement in VIEWS.read_text().split("\n--;\n"):
            db.execute(statement)
    finally:
        db.close()
    return create_engine(f"duckdb:///{path}")


def export_csv(engine: Engine, mapping: Path, folder: Path) -> list[Path]:
    """Write each SQL part of ``mapping`` to ``folder`` as ``<table>_<n>.csv``, in file order.

    The CSV mapping names these files and their columns, which are the query's column names.
    """
    from quant_toolbox.data import fetch_rows

    data = tomllib.loads(mapping.read_text(encoding="utf-8"))
    folder.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for table, entries in data["tables"].items():
        for number, entry in enumerate(entries, 1):
            result = fetch_rows(engine, entry["query"])
            path = folder / f"{table}_{number}.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(result.columns)
                writer.writerows(
                    ["" if cell is None else cell for cell in row] for row in result.rows
                )
            written.append(path)
    return written


def sql_store(engine: Engine, mapping: Path = MAPPING_SQL) -> MappedDatasetStore:
    """Serve ``mapping`` (SQL parts) over ``engine``, the fund's one source."""
    return MappedDatasetStore(load_mapping(mapping, [SOURCE]), {SOURCE: engine})


def csv_store(mapping: Path = MAPPING_FILES) -> MappedDatasetStore:
    """Serve the CSV mapping; its paths are relative to the mapping file's folder."""
    return MappedDatasetStore(load_mapping(mapping, []))
