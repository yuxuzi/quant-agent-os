"""The mapping preview (decision 0037, 1.0.4 plan W1 and W2): standard tables served as datasets."""

from __future__ import annotations

import math
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from quant_agent_os.data import UnknownDatasetError
from quant_platform import mapping as _mapping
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


def _store(mapping: Path, engine: Any, **options: Any) -> MappedDatasetStore:
    return MappedDatasetStore(
        load_mapping(mapping, ["warehouse"]), {"warehouse": engine}, **options
    )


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
                    "columns": {"book": "B", "instrument": "I", "qty": "Q"},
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
        "required column 'date' is not mapped",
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
    assert "where 'feild' is not mapped in prices" in message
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


def _write(folder: Path, name: str, text: str) -> Path:
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def test_a_name_the_table_lacks_is_the_funds_own_column_and_filters_datasets(
    tmp_path: Path, engine: Any
) -> None:
    path = _write(
        tmp_path,
        "desk.toml",
        """
[[tables.prices]]
adapter = "sql"
source = "warehouse"
query = "SELECT DT, SECURITY_ID, RET_USD, DESK FROM ret_usd"
columns = { date = "DT", instrument = "SECURITY_ID", value = "RET_USD", desk = "DESK" }
constants = { field = "total_return_usd", source = "vendor" }

[datasets.px_eq]
table = "prices"
where = { desk = "eq" }
wide_by = "instrument"
""",
    )
    eq = _store(path, engine).get("px_eq")

    assert eq.index == ["2024-01-31", "2024-02-29"]
    assert eq.columns["AAA"] == pytest.approx([0.01, -0.02])


def test_a_dataset_indexed_by_text_pivots_or_serves_fund_columns(tmp_path: Path) -> None:
    (tmp_path / "secs.csv").write_text(
        "instrument,valid_from,ccy,mcap\nAAA,2024-01-01,USD,10\nBBB,2024-01-01,EUR,20\n",
        encoding="utf-8",
    )
    path = _write(
        tmp_path,
        "secs.toml",
        """
[[tables.securities]]
adapter = "csv"
path = "secs.csv"
columns = { instrument = "instrument", valid_from = "valid_from", currency = "ccy", mcap = "mcap" }

[datasets.mcap_by_name]
table = "securities"
index = "instrument"
values = ["mcap"]

[datasets.mcap_by_ccy]
table = "securities"
index = "instrument"
wide_by = "currency"
value = "mcap"
""",
    )
    store = MappedDatasetStore(load_mapping(path))

    by_name = store.get("mcap_by_name")
    assert by_name.index == ["AAA", "BBB"]
    assert by_name.columns["mcap"] == pytest.approx([10.0, 20.0])
    by_ccy = store.get("mcap_by_ccy")
    assert by_ccy.index == ["AAA", "BBB"]
    assert list(by_ccy.columns) == ["EUR", "USD"]
    assert by_ccy.columns["USD"][0] == pytest.approx(10.0)
    assert math.isnan(by_ccy.columns["USD"][1])


def test_a_repeated_index_value_or_a_cell_that_is_not_a_number_is_named(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "secs.toml",
        """
[[tables.securities]]
adapter = "csv"
path = "secs.csv"
columns = { instrument = "instrument", valid_from = "valid_from", currency = "ccy", mcap = "mcap" }

[datasets.mcap_by_name]
table = "securities"
index = "instrument"
values = ["mcap"]

[datasets.mcap_by_ccy]
table = "securities"
index = "instrument"
wide_by = "currency"
value = "mcap"
""",
    )
    (tmp_path / "secs.csv").write_text(
        "instrument,valid_from,ccy,mcap\nAAA,2024-01-01,USD,10\nAAA,2024-06-01,USD,11\n",
        encoding="utf-8",
    )
    store = MappedDatasetStore(load_mapping(path))
    with pytest.raises(
        MappingError, match="repeats instrument 'AAA'; it needs one row per index value"
    ):
        store.get("mcap_by_name")
    with pytest.raises(MappingError, match="repeats instrument 'AAA' and currency 'USD'"):
        store.get("mcap_by_ccy")

    (tmp_path / "secs.csv").write_text(
        "instrument,valid_from,ccy,mcap\nAAA,2024-01-01,USD,n/a\nBBB,2024-01-01,EUR,20\n",
        encoding="utf-8",
    )
    with pytest.raises(MappingError) as caught:
        MappedDatasetStore(load_mapping(path)).get("mcap_by_name")
    assert (
        "Dataset 'mcap_by_name': column 'mcap' at instrument 'AAA' is 'n/a', not a number."
        in str(caught.value)
    )


def test_a_date_index_serves_values_one_row_per_date(mapping: Path, engine: Any) -> None:
    mapping.write_text(
        mapping.read_text(encoding="utf-8")
        + """
[datasets.close_only]
table = "prices"
where = { field = "close", instrument = "AAA" }
values = ["value"]
""",
        encoding="utf-8",
    )
    close = _store(mapping, engine).get("close_only")

    assert close.index == ["2024-01-31", "2024-02-29"]
    assert close.columns["value"] == pytest.approx([10.5, 11.0])


def test_a_where_that_matches_nothing_names_the_values_its_column_holds(
    mapping: Path, engine: Any
) -> None:
    mapping.write_text(
        mapping.read_text(encoding="utf-8")
        + """
[datasets.px_none]
table = "prices"
where = { field = "nope" }
wide_by = "instrument"
""",
        encoding="utf-8",
    )
    with pytest.raises(MappingError) as caught:
        _store(mapping, engine).get("px_none")

    assert (
        "Dataset 'px_none': no rows of table prices where field = 'nope'; "
        "field has 'close', 'total_return_usd'." in str(caught.value)
    )


def test_a_wide_by_no_part_maps_is_named_as_not_mapped(mapping: Path) -> None:
    mapping.write_text(
        mapping.read_text(encoding="utf-8")
        + """
[datasets.px_bad]
table = "prices"
wide_by = "sector"
""",
        encoding="utf-8",
    )
    with pytest.raises(MappingError) as caught:
        load_mapping(mapping, ["warehouse"])

    assert "Dataset px_bad: wide_by 'sector' is not mapped in prices" in str(caught.value)


def test_validate_is_empty_when_all_is_well_and_names_a_broken_table_once(
    mapping: Path, engine: Any
) -> None:
    assert _store(mapping, engine).validate() == []

    (mapping.parent / "close.csv").write_text("day,symbol,px\n2024-01-31,AAA,10.5\n")
    problems = _store(mapping, engine).validate()

    assert len(problems) == 1  # prices is broken once, not once per dataset it serves
    assert "part 2: the source has no column 'ticker'" in problems[0]


def test_validate_collects_every_table_problem_as_one_message(mapping: Path, engine: Any) -> None:
    (mapping.parent / "close.csv").write_text(
        "day,ticker,px\n2024-01-31,AAA,n/a\n2024-01-31,AAA,10\n", encoding="utf-8"
    )
    problems = _store(mapping, engine).validate()

    assert any("column 'value': expected a number, got 'n/a'" in problem for problem in problems)
    assert any("repeats the key" in problem for problem in problems)


def test_a_zero_ttl_reads_every_time_and_a_positive_ttl_reuses_until_it_passes(
    mapping: Path, engine: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    original = _mapping.fetch_rows

    def counting(source: Any, query: str) -> Any:
        calls.append(query)
        return original(source, query)

    monkeypatch.setattr(_mapping, "fetch_rows", counting)
    fresh = _store(mapping, engine, ttl_seconds=0)
    fresh.get("px_ret_usd")
    fresh.get("px_ret_usd")
    assert len(calls) == 2

    now = [0.0]
    monkeypatch.setattr(_mapping, "_clock", lambda: now[0])
    cached = _store(mapping, engine, ttl_seconds=300)
    calls.clear()
    cached.get("px_ret_usd")
    cached.get("px_ret_usd")
    assert len(calls) == 1
    now[0] = 301.0
    cached.get("px_ret_usd")
    assert len(calls) == 2


def test_a_csv_rewritten_is_read_again_even_within_the_ttl(mapping: Path, engine: Any) -> None:
    store = _store(mapping, engine, ttl_seconds=300)
    assert store.get("px_close").columns["AAA"] == pytest.approx([10.5, 11.0])

    path = mapping.parent / "close.csv"
    path.write_text("day,ticker,px,vendor_note\n2024-01-31,AAA,99,ok\n", encoding="utf-8")
    stamp = path.stat().st_mtime_ns + 10**9
    os.utime(path, ns=(stamp, stamp))

    assert store.get("px_close").columns["AAA"] == pytest.approx([99.0])


def test_a_dataset_is_built_once_per_table_read(tmp_path: Path) -> None:
    (tmp_path / "close.csv").write_text("day,ticker,px\n2024-01-31,AAA,10.5\n", encoding="utf-8")
    path = tmp_path / "mapping.toml"
    path.write_text(
        '[[tables.prices]]\nadapter = "csv"\npath = "close.csv"\n'
        'columns = { date = "day", instrument = "ticker", value = "px" }\n'
        'constants = { field = "close", source = "vendor" }\n\n'
        '[datasets.px_close]\ntable = "prices"\nwide_by = "instrument"\n',
        encoding="utf-8",
    )
    store = MappedDatasetStore(load_mapping(path))
    first = store.get("px_close")
    assert store.get("px_close") is first  # the same read: not built again
    (tmp_path / "close.csv").write_text("day,ticker,px\n2024-01-31,AAA,11\n", encoding="utf-8")
    os.utime(tmp_path / "close.csv", (1, 1))  # a changed file is read again
    rebuilt = store.get("px_close")
    assert rebuilt is not first and rebuilt.columns["AAA"] == [11.0]


def test_a_csv_row_short_of_its_header_is_named_not_raised(mapping: Path, engine: Any) -> None:
    (mapping.parent / "close.csv").write_text("day,ticker,px\n2024-01-31,AAA\n", encoding="utf-8")

    problems = _store(mapping, engine).validate()

    assert any("line 2 of close.csv has 2 cells; its header has 3" in p for p in problems)


def test_a_query_whose_columns_collide_is_named_not_raised(mapping: Path, engine: Any) -> None:
    mapping.write_text(
        mapping.read_text(encoding="utf-8").replace(
            "SELECT DT, SECURITY_ID, RET_USD, DESK FROM ret_usd",
            "SELECT DT, SECURITY_ID, RET_USD, DESK, DESK AS desk FROM ret_usd",
        ),
        encoding="utf-8",
    )

    problems = _store(mapping, engine).validate()

    assert any("collide once lower-cased" in p for p in problems)


def test_a_blank_fund_column_pivoted_on_is_refused_not_served_as_none(tmp_path: Path) -> None:
    (tmp_path / "close.csv").write_text(
        "day,ticker,px,desk\n2024-01-31,AAA,10.5,alpha\n2024-02-29,AAA,11,\n", encoding="utf-8"
    )
    path = tmp_path / "mapping.toml"
    path.write_text(
        """
[[tables.prices]]
adapter = "csv"
path = "close.csv"
columns = { date = "day", instrument = "ticker", value = "px", desk = "desk" }
constants = { field = "close", source = "vendor" }

[datasets.px_by_desk]
table = "prices"
wide_by = "desk"
""",
        encoding="utf-8",
    )
    store = MappedDatasetStore(load_mapping(path, []), {})

    with pytest.raises(MappingError) as caught:
        store.get("px_by_desk")

    assert "has no desk at date '2024-02-29'" in str(caught.value)
    assert any("has no desk" in p for p in store.validate())


def test_a_dataset_id_the_file_store_would_refuse_is_refused(mapping: Path) -> None:
    mapping.write_text(
        mapping.read_text(encoding="utf-8") + '\n[datasets."Px Ret!"]\ntable = "prices"\n'
        'wide_by = "instrument"\n',
        encoding="utf-8",
    )
    with pytest.raises(MappingError) as caught:
        load_mapping(mapping, ["warehouse"])

    assert "Dataset id 'Px Ret!' must be lowercase" in str(caught.value)


def test_a_part_reads_its_dates_by_its_date_format(tmp_path: Path) -> None:
    (tmp_path / "nav.csv").write_text("day,fund\n30/11/2018,0.01\n03/12/2018,-0.02\n")
    part = {
        "adapter": "csv",
        "path": "nav.csv",
        "columns": {"date": "day", "value": "fund"},
        "constants": {"instrument": "fund", "field": "close", "source": "fund"},
    }
    served = {"nav": {"table": "prices", "wide_by": "instrument"}}

    def store(date_format: str) -> MappedDatasetStore:
        data = {"tables": {"prices": [{**part, "date_format": date_format}]}, "datasets": served}
        return MappedDatasetStore(parse_mapping(data, tmp_path))

    assert [str(day) for day in store("%d/%m/%Y").get("nav").dates or []] == [
        "2018-11-30",
        "2018-12-03",
    ]
    with pytest.raises(MappingError, match="row 1, column 'date': '30/11/2018' does not match"):
        store("%m/%d/%Y").get("nav")
    with pytest.raises(MappingError, match="date_format must be a strptime format"):
        store("%d/%m")  # no year: it would read every date as 1900


def test_the_weights_table_serves_assets_as_rows_with_or_without_dates(tmp_path: Path) -> None:
    (tmp_path / "w.csv").write_text("asset,w\nAAA,0.6\nBBB,0.4\n")
    data = {
        "tables": {
            "weights": [
                {
                    "adapter": "csv",
                    "path": "w.csv",
                    "columns": {"instrument": "asset", "weight": "w"},
                }
            ]
        },
        "datasets": {"book": {"table": "weights", "index": "instrument", "values": ["weight"]}},
    }

    served = MappedDatasetStore(parse_mapping(data, tmp_path)).get("book")

    assert (served.index, served.columns["weight"]) == (["AAA", "BBB"], [0.6, 0.4])
    (tmp_path / "w.csv").write_text("asset,w\nAAA,0.6\nAAA,0.4\n")
    with pytest.raises(MappingError, match=r"repeats the key \(instrument\) = \(AAA\)"):
        MappedDatasetStore(parse_mapping(data, tmp_path)).get("book")


def test_an_each_entry_serves_one_dataset_per_value(tmp_path: Path) -> None:
    (tmp_path / "w.csv").write_text(
        "book,asset,w,day\nGQ,AAA,0.6,2024-01-02\nLCC,AAA,1.0,2024-01-02\n"
    )
    part = {
        "adapter": "csv",
        "path": "w.csv",
        "columns": {"book": "book", "instrument": "asset", "weight": "w", "date": "day"},
    }
    entry = {
        "each": {"book": ["GQ", "LCC"]},
        "table": "holdings",
        "where": {"book": "{book}"},
        "wide_by": "instrument",
        "value": "weight",
    }
    data = {"tables": {"holdings": [part]}, "datasets": {"weights_{book}": entry}}

    mapping = parse_mapping(data, tmp_path)

    assert sorted(mapping.datasets) == ["weights_gq", "weights_lcc"]
    assert mapping.datasets["weights_lcc"].where == {"book": "LCC"}
    store = MappedDatasetStore(mapping)
    assert store.get("weights_gq").columns["AAA"] == [0.6]
    clash = {**data, "datasets": {"weights_{book}": entry, "weights_gq": dict(entry, each=None)}}
    clash["datasets"]["weights_gq"].pop("each")
    with pytest.raises(MappingError, match="weights_gq is made twice"):
        parse_mapping(clash, tmp_path)
    with pytest.raises(MappingError, match=r"must contain \{book\}"):
        parse_mapping({**data, "datasets": {"weights": entry}}, tmp_path)
