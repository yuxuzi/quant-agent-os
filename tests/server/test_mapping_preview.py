"""The mapping preview (decision 0037, 1.0.4 plan W1 and W2): standard tables served as datasets."""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from quant_agent_os.data import UnknownDatasetError
from quant_platform.mapping import (
    MappedDatasetStore,
    MappingError,
    load_mapping,
    parse_mapping,
)
from quant_platform.sql_store import DatasetReadError
from quant_toolbox.data import sql

DAYS = ["2024-01-31", "2024-02-29", "2024-03-29"]


@pytest.fixture
def warehouse(tmp_path: Path) -> Path:
    path = tmp_path / "warehouse.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE ret_usd (DT TEXT, SECURITY_ID TEXT, RET_USD REAL, DESK TEXT)")
        db.executemany(
            "INSERT INTO ret_usd VALUES (?, ?, ?, 'eq')",
            [
                ("2024-01-31", "AAA", 0.01),
                ("2024-02-29", "AAA", -0.02),
                ("2024-01-31", "BBB", 0.03),
            ],
        )
        db.execute("CREATE TABLE perf (BOOK TEXT, DT TEXT, KNOWN TEXT, NET REAL)")
        db.executemany(
            "INSERT INTO perf VALUES (?, ?, ?, ?)",
            [
                ("GQ", "2024-01-31", "2024-02-05", 0.010),
                ("GQ", "2024-01-31", "2024-02-20", 0.012),  # restated
                ("GQ", "2024-02-29", "2024-03-05", -0.004),
            ],
        )
        db.commit()
    return path


@pytest.fixture
def mapping(tmp_path: Path) -> Path:
    (tmp_path / "close.csv").write_text(
        "day,ticker,px,vendor_note\n2024-01-31,AAA,10.5,ok\n2024-02-29,AAA,11,\n",
        encoding="utf-8",
    )
    path = tmp_path / "mapping.toml"
    path.write_text(
        """
[[tables.prices]]
adapter = "sql"
source = "warehouse"
query = "SELECT DT, SECURITY_ID, RET_USD, DESK FROM ret_usd"
columns = { date = "DT", instrument = "SECURITY_ID", value = "RET_USD" }
constants = { field = "total_return_usd", source = "vendor" }

[[tables.prices]]
adapter = "csv"
path = "close.csv"
columns = { date = "day", instrument = "ticker", value = "px" }
constants = { field = "close", source = "vendor" }

[[tables.returns]]
adapter = "sql"
source = "warehouse"
query = "SELECT BOOK, DT, KNOWN, NET FROM perf"
columns = { entity = "BOOK", date = "DT", as_of = "KNOWN", value = "NET" }

[datasets.px_ret_usd]
table = "prices"
where = { field = "total_return_usd" }
wide_by = "instrument"

[datasets.px_close]
table = "prices"
where = { field = "close" }
wide_by = "instrument"

[datasets.perf_gq]
table = "returns"
where = { entity = "GQ" }
wide_by = "entity"

[datasets.perf_gq_first]
table = "returns"
where = { entity = "GQ" }
wide_by = "entity"
known_on = "2024-02-10"
""",
        encoding="utf-8",
    )
    return path


@pytest.fixture
def engine(warehouse: Path) -> Iterator[Any]:
    engine = sql.connect(f"sqlite:///{warehouse}")
    yield engine
    engine.dispose()


def _store(mapping: Path, engine: Any) -> MappedDatasetStore:
    return MappedDatasetStore(load_mapping(mapping, ["warehouse"]), {"warehouse": engine})


def test_sql_and_csv_parts_fill_one_table_served_wide_under_the_funds_ids(
    mapping: Path, engine: Any
) -> None:
    store = _store(mapping, engine)

    assert store.ids() == ["perf_gq", "perf_gq_first", "px_close", "px_ret_usd"]
    returns = store.get("px_ret_usd")
    assert returns.index == ["2024-01-31", "2024-02-29"]
    assert returns.columns["AAA"] == pytest.approx([0.01, -0.02])
    assert returns.columns["BBB"][0] == pytest.approx(0.03)
    assert math.isnan(returns.columns["BBB"][1])  # missing stays missing, never zero
    assert store.get("px_close").columns["AAA"] == pytest.approx([10.5, 11.0])
    store.check()


def test_a_restated_figure_serves_its_latest_vintage_unless_known_on_is_earlier(
    mapping: Path, engine: Any
) -> None:
    store = _store(mapping, engine)

    assert store.get("perf_gq").columns["GQ"] == pytest.approx([0.012, -0.004])
    assert store.get("perf_gq_first").columns["GQ"] == pytest.approx([0.010])


def test_the_file_is_refused_with_every_problem_named(tmp_path: Path) -> None:
    data = {
        "table": {},
        "tables": {
            "holdings": [
                {
                    "adapter": "sql",
                    "source": "oms",
                    "query": "SELECT 1",
                    "colums": {},
                    "columns": {"book": "B", "instrument": "I", "date": "D", "qty": "Q"},
                }
            ],
            "positions": [{"adapter": "csv", "path": "p.csv", "columns": {}}],
        },
        "datasets": {
            "w": {"table": "holdings", "where": {"desk": "eq"}, "wide_by": "date"},
            "x": {"table": "prices", "wide_by": "instrument"},
        },
    }

    with pytest.raises(MappingError) as caught:
        parse_mapping(data, tmp_path, ["warehouse"])

    message = str(caught.value)
    for expected in (
        "Unknown setting 'table'",
        "unknown setting 'colums'",
        "reads source 'oms'; the sources are warehouse",
        "holdings has no column 'qty'",
        "required column 'quantity' is not mapped",
        "No standard table 'positions'",
        "Dataset x reads table 'prices', which the mapping does not fill",
    ):
        assert expected in message


def test_dataset_settings_are_checked_against_the_table(mapping: Path, tmp_path: Path) -> None:
    text = mapping.read_text(encoding="utf-8").replace(
        'where = { field = "close" }\nwide_by = "instrument"',
        'where = { feild = "close" }\nwide_by = "value"\nknown_on = "2024-01-01"',
    )
    path = tmp_path / "bad.toml"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(MappingError) as caught:
        load_mapping(path, ["warehouse"])

    message = str(caught.value)
    assert "wide_by must name a text column of prices, not 'value'" in message
    assert "where names 'feild', which prices does not have" in message
    assert "known_on needs a table with vintages; prices has none" in message


def test_a_source_without_a_mapped_column_is_refused_naming_its_columns(
    mapping: Path, engine: Any
) -> None:
    (mapping.parent / "close.csv").write_text("day,symbol,px\n2024-01-31,AAA,10.5\n")
    store = _store(mapping, engine)

    with pytest.raises(
        MappingError,
        match=r"part 2: the source has no column 'ticker'; its "
        r"columns are day, symbol, px",
    ):
        store.get("px_close")


def test_bad_rows_refuse_the_whole_table_never_part_of_it(mapping: Path, engine: Any) -> None:
    (mapping.parent / "close.csv").write_text(
        "day,ticker,px\n2024-01-31,AAA,n/a\n2024-01-31,AAA,10\n", encoding="utf-8"
    )
    store = _store(mapping, engine)

    with pytest.raises(MappingError) as caught:
        store.get("px_ret_usd")  # another dataset of the same table is refused too

    message = str(caught.value)
    assert "Table prices is refused" in message
    assert "column 'value': expected a number, got 'n/a'" in message
    assert "repeats the key" in message


def test_a_query_that_fails_names_the_part_and_not_the_sql(
    mapping: Path, warehouse: Path, engine: Any
) -> None:
    with closing(sqlite3.connect(warehouse)) as db:
        db.execute("DROP TABLE perf")
        db.commit()
    store = _store(mapping, engine)

    with pytest.raises(DatasetReadError) as caught:
        store.get("perf_gq")

    assert "Table returns, part 1 could not be read" in str(caught.value)
    assert "SELECT" not in str(caught.value)


def test_an_unknown_id_names_the_others_and_a_missing_file_fails_readiness(
    mapping: Path, engine: Any
) -> None:
    store = _store(mapping, engine)

    with pytest.raises(UnknownDatasetError, match="the datasets are perf_gq"):
        store.get("px_ret_eur")
    (mapping.parent / "close.csv").unlink()
    with pytest.raises(FileNotFoundError, match=r"close\.csv"):
        store.check()


def test_a_source_the_code_does_not_pass_is_refused(mapping: Path) -> None:
    with pytest.raises(MappingError, match="No engine for source warehouse"):
        MappedDatasetStore(load_mapping(mapping, ["warehouse"]), {})


# `qaos mapping check` and `qaos mapping preview` (1.1 plan, C2).

SECRET_URL_VARIABLE = "QAOS_TEST_WAREHOUSE_URL"


def _qaos(*args: str, env: dict[str, str] | None = None) -> Any:
    from typer.testing import CliRunner

    from quant_platform.cli import app

    return CliRunner().invoke(app, list(args), env=env)


def test_check_names_every_served_dataset_and_reads_the_url_from_the_environment(
    mapping: Path, warehouse: Path
) -> None:
    env = {SECRET_URL_VARIABLE: f"sqlite:///{warehouse}"}

    result = _qaos(
        "mapping", "check", str(mapping), "--source", f"warehouse={SECRET_URL_VARIABLE}", env=env
    )

    assert result.exit_code == 0, result.output
    for dataset_id in ("px_ret_usd", "px_close", "perf_gq", "perf_gq_first"):
        assert f"ok {dataset_id}" in result.output
    assert str(warehouse) not in result.output


def test_check_refuses_a_bad_mapping_and_an_unset_source(mapping: Path, tmp_path: Path) -> None:
    bad = tmp_path / "bad.toml"
    bad.write_text('[datasets.x]\ntable = "nope"\nwide_by = "instrument"\n', encoding="utf-8")

    refused = _qaos("mapping", "check", str(bad))
    unset = _qaos("mapping", "check", str(mapping), "--source", "warehouse=QAOS_NOT_SET_ANYWHERE")
    malformed = _qaos("mapping", "check", str(mapping), "--source", "warehouse")

    assert refused.exit_code == 1 and "The mapping is refused" in refused.output
    assert unset.exit_code == 2 and "QAOS_NOT_SET_ANYWHERE is not set" in unset.output
    assert malformed.exit_code == 2 and "NAME=ENV_VAR" in malformed.output


def test_check_refuses_a_dataset_whose_source_lacks_a_column(
    mapping: Path, warehouse: Path
) -> None:
    with closing(sqlite3.connect(warehouse)) as db:
        db.execute("ALTER TABLE perf RENAME COLUMN NET TO NET_RETURN")
        db.commit()
    env = {SECRET_URL_VARIABLE: f"sqlite:///{warehouse}"}

    result = _qaos(
        "mapping", "check", str(mapping), "--source", f"warehouse={SECRET_URL_VARIABLE}", env=env
    )

    assert result.exit_code == 1
    assert "refused perf_gq" in result.output and "ok px_close" in result.output
    assert "none is served partly" in result.output


def test_preview_prints_bounded_rows_as_tools_would_read_them(
    mapping: Path, warehouse: Path
) -> None:
    env = {SECRET_URL_VARIABLE: f"sqlite:///{warehouse}"}
    source = f"warehouse={SECRET_URL_VARIABLE}"

    shown = _qaos(
        "mapping", "preview", str(mapping), "px_ret_usd", "--rows", "1", "--source", source, env=env
    )
    missing = _qaos("mapping", "preview", str(mapping), "nope", "--source", source, env=env)
    too_many = _qaos(
        "mapping",
        "preview",
        str(mapping),
        "px_ret_usd",
        "--rows",
        "21",
        "--source",
        source,
        env=env,
    )

    assert shown.exit_code == 0, shown.output
    assert "AAA" in shown.output and "1 of 2 rows" in shown.output
    assert "2024-02-29" not in shown.output  # the second row is not shown
    assert missing.exit_code == 1 and "No dataset 'nope'" in missing.output
    assert too_many.exit_code == 2
