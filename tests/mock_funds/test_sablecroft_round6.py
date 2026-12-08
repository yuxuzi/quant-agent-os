"""Round 6: Sablecroft's datasets through `MappedDatasetStore` (1.0.4 plan, step 3 and W5).

Offline and fast. Three things are proved: every dataset id the custom store serves is served the
same by the mapping (or is an xfail naming the gap); the fund's own server runs on the mapped
store; and a wrong mapping is refused, naming the table and the column, before it serves anything.
The findings these tests document are in examples/mock-funds/sablecroft/FINDINGS.md, "Round 6".
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("duckdb_engine")

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "sablecroft"
for _folder in ("site", "facility/warehouse"):
    sys.path.insert(0, str(ROOT / _folder))

import build_sablecroft as build_module  # noqa: E402
import sablecroft_mapped as mapped  # noqa: E402
import sablecroft_server as server  # noqa: E402
from sablecroft_store import ENTRIES, STRATEGIES, SablecroftStore  # noqa: E402
from sablecroft_warehouse import LocalDeltaWarehouse  # noqa: E402

from quant_agent_os.data import Dataset, UnknownDatasetError  # noqa: E402
from quant_agent_os.runtime import ToolCall, ToolExecutor  # noqa: E402
from quant_agent_os.tools import Permission, PermissionPolicy, ToolRegistry  # noqa: E402
from quant_agent_os.tools.access import acting_as  # noqa: E402
from quant_platform._mapping import (  # noqa: E402
    MappedDatasetStore,
    MappingError,
    load_mapping,
    parse_mapping,
)
from quant_toolbox.data import model  # noqa: E402

STRATEGY_CSV_GAP = (
    "the CSV source mgr_returns has no strategy column; the strategy is in ref.managers, which "
    "the export does not join (R6-S1)"
)
SQL_GAPS: dict[str, str] = {
    "mgr_terms": (
        "a term row has no date, and every standard table keeps one; the investment date would "
        "make a term valid from the day invested, which the source does not say, and nav_usd is "
        "the latest figure, not that day's (R6-A1)"
    ),
    "pm_terms": "a fund's terms have no date at all, and every standard table keeps one (R6-A1)",
}
FILES_GAPS: dict[str, str] = {
    **{f"{base}_{s}": STRATEGY_CSV_GAP for base in ("ret_final", "ret_est") for s in STRATEGIES},
    **SQL_GAPS,
    "ret_usd": "derived in SQL: an EUR figure times the FX ratio; a CSV file holds no conversion "
    "(R6-D1)",
    "fof_weights": (
        "derived in SQL: each manager's value over the period's total; the raw positions file has "
        "no weight, and a mapping cannot divide (R6-D1)"
    ),
    "fof_weights_m": "derived in SQL, as fof_weights (R6-D1)",
    "ops_recon_diff_usd": "a difference of two columns; a mapping cannot subtract (R6-D1)",
    "pm_calls": "daily sums of flows; one row per flow repeats the key (R6-F1)",
    "pm_distributions": "daily sums of flows; one row per flow repeats the key (R6-F1)",
}


def _params(gaps: dict[str, str]) -> list[Any]:
    return [
        pytest.param(i, marks=pytest.mark.xfail(reason=gaps[i], strict=True)) if i in gaps else i
        for i in sorted(ENTRIES)
    ]


@pytest.fixture(scope="module")
def lake(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("sablecroft-r6")
    build_module.build(path)
    return path


@pytest.fixture(scope="module")
def custom(lake: Path) -> SablecroftStore:
    return SablecroftStore(LocalDeltaWarehouse(lake))


@pytest.fixture(scope="module")
def engine(lake: Path, tmp_path_factory: pytest.TempPathFactory) -> Any:
    engine = mapped.open_database(lake, tmp_path_factory.mktemp("sablecroft-r6-db"))
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def exported(engine: Any, tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("sablecroft-r6-csv")
    mapped.export_csv(engine, folder)
    return folder


@pytest.fixture(scope="module")
def sql_store(engine: Any) -> MappedDatasetStore:
    return mapped.sql_store(engine)


@pytest.fixture(scope="module")
def files_store(exported: Path) -> MappedDatasetStore:
    return mapped.files_store(exported)


def _same(expected: Dataset, actual: Dataset) -> None:
    """The same columns, rows, and values, NaN where NaN.

    Values agree to 1e-12 relative (1e-15 absolute), not bit for bit: the mapping and the custom
    store run the same views on two DuckDB instances, and a window SUM can round in another order
    (measured: fof_weights_m differs by at most 5.6e-17 in 409 cells; no other dataset differs).
    """
    assert list(actual.columns) == list(expected.columns)
    assert actual.index == expected.index
    for name, values in expected.columns.items():
        other = actual.columns[name]
        assert len(other) == len(values), name
        for want, got in zip(values, other, strict=True):
            if math.isnan(want):
                assert math.isnan(got), name
            else:
                assert math.isclose(got, want, rel_tol=1e-12, abs_tol=1e-15), name


def _without_versions(output: Any) -> Any:
    """A tool's output without ``data_versions``, which hash the CSV text (see the xfail below).

    Each dataset's ``vintage`` is dropped too: the mapping reads it from the table's ``as_of``
    column, which the custom store does not have.
    """
    kept = {k: v for k, v in output.items() if k != "data_versions"}
    if "data_context" in kept:
        kept["data_context"] = [
            {k: v for k, v in item.items() if k != "vintage"} for item in kept["data_context"]
        ]
    return kept


# ---- every dataset id the custom store serves ---------------------------------------------------


@pytest.mark.parametrize("dataset_id", _params(SQL_GAPS))
def test_the_sql_mapping_serves_each_custom_dataset_with_the_same_values(
    dataset_id: str, custom: SablecroftStore, sql_store: MappedDatasetStore
) -> None:
    _same(custom.get(dataset_id), sql_store.get(dataset_id))


@pytest.mark.parametrize("dataset_id", _params(FILES_GAPS))
def test_the_csv_mapping_serves_each_custom_dataset_with_the_same_values(
    dataset_id: str, custom: SablecroftStore, files_store: MappedDatasetStore
) -> None:
    _same(custom.get(dataset_id), files_store.get(dataset_id))


def test_the_mappings_serve_no_id_the_custom_store_lacks(
    custom: SablecroftStore, sql_store: MappedDatasetStore, files_store: MappedDatasetStore
) -> None:
    assert set(sql_store.ids()) <= set(custom.ids())
    assert set(files_store.ids()) <= set(custom.ids())
    assert set(sql_store.ids()) | set(SQL_GAPS) == set(ENTRIES)
    assert set(files_store.ids()) | set(FILES_GAPS) == set(ENTRIES)


# ---- the fund's own server, on the mapped store ------------------------------------------------


def _run(catalog: Any, tool: str, arguments: dict[str, Any]) -> Any:
    executor = ToolExecutor(ToolRegistry(catalog.tools), catalog.policy, access=catalog.access)
    with acting_as(None):
        return executor.execute(ToolCall(tool=tool, arguments=arguments))


def _catalog(store: Any) -> Any:
    policy = PermissionPolicy(granted=PermissionPolicy().granted | {Permission.READ_LOCAL_DATA})
    return server.build_catalog(store, policy)


PERFORMANCE = {"returns": {"dataset": "ret_est", "column": "EV02"}}
RISK = {
    "portfolio_id": "fund",
    "asset_returns": {"dataset": "ret_usd"},
    "weights_ref": {"dataset": "fof_weights_m"},
}


def test_the_funds_tools_run_on_the_mapped_store_with_the_custom_store_numbers(
    custom: SablecroftStore, sql_store: MappedDatasetStore
) -> None:
    listed = _run(_catalog(sql_store), "list_datasets", {})
    assert listed.status == "ok"
    for tool, arguments in (
        ("analyze_performance", PERFORMANCE),
        ("analyze_performance", {"returns": {"dataset": "ret_final_q", "column": "IC02"}}),
        ("analyze_risk", RISK),
    ):
        mine = _run(_catalog(sql_store), tool, arguments)
        theirs = _run(_catalog(custom), tool, arguments)
        assert mine.status == "ok", mine.error
        assert _without_versions(mine.output) == _without_versions(theirs.output), tool


def test_the_funds_tools_run_on_the_csv_mapping_for_the_datasets_it_serves(
    custom: SablecroftStore, files_store: MappedDatasetStore
) -> None:
    for arguments in (PERFORMANCE, {"returns": {"dataset": "ret_final", "column": "EV02"}}):
        mine = _run(_catalog(files_store), "analyze_performance", arguments)
        theirs = _run(_catalog(custom), "analyze_performance", arguments)
        assert mine.status == "ok", mine.error
        assert _without_versions(mine.output) == _without_versions(theirs.output)


@pytest.mark.xfail(
    strict=True,
    reason="the fingerprint hashes the CSV text: the custom store writes a missing cell as NaN, "
    "the mapping writes it empty, so the same numbers have two data versions (R6-F2)",
)
def test_the_same_numbers_have_the_same_data_version_in_both_stores(
    custom: SablecroftStore, sql_store: MappedDatasetStore
) -> None:
    assert sql_store.get("ret_est").fingerprint == custom.get("ret_est").fingerprint


# ---- a wrong mapping is refused, naming the table and the column -------------------------------


def _mapping_text(text_old: str, text_new: str) -> str:
    sql = mapped.SQL_MAPPING.read_text(encoding="utf-8")
    assert sql.count(text_old) == 1, text_old
    return sql.replace(text_old, text_new)


def test_a_column_the_source_lacks_is_refused_on_read_naming_table_and_column(
    tmp_path: Path, engine: Any
) -> None:
    path = tmp_path / "mapping.toml"
    path.write_text(
        _mapping_text(
            'value = "return_local", strategy = "strategy" }\nconstants = { frequency',
            'value = "return_loc", strategy = "strategy" }\nconstants = { frequency',
        ),
        encoding="utf-8",
    )
    store = MappedDatasetStore(load_mapping(path, ["warehouse"]), {"warehouse": engine})
    with pytest.raises(MappingError, match=r"Table returns, part 1.*'return_loc'"):
        store.get("ret_final")
    # The gap: check() reads only SELECT 1 and the CSV files, so a wrong column passes it.
    store.check()


def test_an_unknown_setting_is_refused_at_load_naming_the_table(tmp_path: Path) -> None:
    path = tmp_path / "mapping.toml"
    path.write_text(
        _mapping_text(
            'constants = { frequency = "M" }', 'constants = { frequency = "M" }\ncolour = "red"'
        ),
        encoding="utf-8",
    )
    with pytest.raises(MappingError, match="Table returns, part 1: unknown setting 'colour'"):
        load_mapping(path, ["warehouse"])


def test_a_fund_column_of_a_standard_table_loads_and_is_kept(tmp_path: Path) -> None:
    """R6-S1, closed: a name a standard table lacks is a fund column, read and kept."""
    path = tmp_path / "mapping.toml"
    path.write_text(
        _mapping_text(
            'columns = { entity = "manager_id", date = "period_end", as_of = "published_date",'
            " basis",
            'columns = { entity = "manager_id", flavour = "strategy", date = "period_end",'
            ' as_of = "published_date", basis',
        ),
        encoding="utf-8",
    )
    mapping = load_mapping(path, ["warehouse"])
    assert any(
        p.columns.get("flavour") == "strategy" for p in mapping.parts if p.table == "returns"
    )


def test_a_csv_column_the_file_lacks_is_refused_on_read(tmp_path: Path, exported: Path) -> None:
    text = mapped.FILES_MAPPING.read_text(encoding="utf-8")
    old = 'columns = { name = "pair", date = "period_end", value = "rate" }'
    assert text.count(old) == 1
    data = _toml(text.replace(old, old.replace('"rate"', '"fx_rate"')))
    store = MappedDatasetStore(parse_mapping(data, exported))
    with pytest.raises(MappingError, match=r"Table reference, part 1.*'fx_rate'"):
        store.get("fx_eurusd")


def test_a_dataset_without_wide_by_is_refused_at_load(tmp_path: Path) -> None:
    sql = mapped.SQL_MAPPING.read_text(encoding="utf-8")
    old = 'where = { basis = "estimate", frequency = "M" }\nwide_by = "entity"'
    assert sql.count(old) == 1
    path = tmp_path / "mapping.toml"
    path.write_text(
        sql.replace(old, 'where = { basis = "estimate", frequency = "M" }'), encoding="utf-8"
    )
    with pytest.raises(
        MappingError, match=r"Dataset ret_est needs wide_by or values, naming its series\."
    ):
        load_mapping(path, ["warehouse"])


def test_a_dataset_of_an_unfilled_table_is_refused_at_load(tmp_path: Path) -> None:
    path = tmp_path / "mapping.toml"
    path.write_text(
        _mapping_text(
            'table = "reference"\nwhere = { kind = "fx" }',
            'table = "holdings"\nwhere = { kind = "fx" }',
        ),
        encoding="utf-8",
    )
    with pytest.raises(
        MappingError, match="reads table 'holdings', which the mapping does not fill"
    ):
        load_mapping(path, ["warehouse"])


def test_an_unmapped_id_reads_as_unknown_not_as_unmapped(sql_store: MappedDatasetStore) -> None:
    # The gap: a dataset the fund serves but the mapping leaves out looks like a missing one.
    with pytest.raises(UnknownDatasetError, match="No dataset 'mgr_terms'"):
        sql_store.get("mgr_terms")


# ---- the gaps, as the preview reports them -------------------------------------------------------


def test_a_strategy_is_a_fund_column_that_a_dataset_filters_on() -> None:
    """R6-S1, closed: the SQL mapping names strategy and each strategy dataset filters on it."""
    mapping = load_mapping(mapped.SQL_MAPPING, ["warehouse"])
    assert mapping.datasets["ret_final_eq_ls"].where == {
        "basis": "final",
        "frequency": "M",
        "strategy": "eq_ls",
    }


def test_holdings_take_a_weight_alone_and_name_a_book_with_no_measure(exported: Path) -> None:
    """R6-H1, closed: holdings needs one of quantity, market_value, or weight, not quantity."""
    data = {
        "tables": {
            "holdings": [
                {
                    "adapter": "csv",
                    "path": "fof_positions.csv",
                    "columns": {
                        "book": "manager_id",
                        "instrument": "manager_id",
                        "date": "period_end",
                        "weight": "value_usd",
                    },
                }
            ]
        },
        "datasets": {
            "fof_weights": {"table": "holdings", "wide_by": "instrument", "value": "weight"}
        },
    }
    assert "fof_weights" in parse_mapping(data, exported).datasets
    keys = {"book": ["M"], "instrument": ["M"], "date": ["2026-01-31"]}
    assert model.validate("holdings", {**keys, "weight": [1.0]}) == []
    assert model.validate("holdings", keys) == [
        "holdings needs at least one of quantity, market_value, weight."
    ]


def test_flows_repeat_the_key_when_one_row_is_one_flow(exported: Path) -> None:
    data = {
        "tables": {
            "reference": [
                {
                    "adapter": "csv",
                    "path": "pm_cashflows.csv",
                    "columns": {"name": "fund_id", "date": "flow_date", "value": "amount_local"},
                    "constants": {"kind": "pm_calls"},
                }
            ]
        },
        "datasets": {
            "pm_calls": {"table": "reference", "where": {"kind": "pm_calls"}, "wide_by": "name"}
        },
    }
    with pytest.raises(MappingError, match="repeats the key"):
        MappedDatasetStore(parse_mapping(data, exported)).get("pm_calls")


def _toml(text: str) -> dict[str, Any]:
    import tomllib

    loaded: dict[str, Any] = tomllib.loads(text)
    return loaded


# ---- validate(): the real mappings are clean, and a planted mistake is named -------------------


def test_the_real_mappings_validate_with_no_problem(
    sql_store: MappedDatasetStore, files_store: MappedDatasetStore
) -> None:
    assert sql_store.validate() == []
    assert files_store.validate() == []


def test_validate_names_a_planted_source_column_mistake(tmp_path: Path, engine: Any) -> None:
    path = tmp_path / "mapping.toml"
    path.write_text(
        _mapping_text(
            'value = "return_local", strategy = "strategy" }\nconstants = { frequency',
            'value = "return_loc", strategy = "strategy" }\nconstants = { frequency',
        ),
        encoding="utf-8",
    )
    problems = MappedDatasetStore(
        load_mapping(path, ["warehouse"]), {"warehouse": engine}
    ).validate()
    assert any("Table returns, part 1" in p and "'return_loc'" in p for p in problems), problems


def test_validate_names_a_planted_where_that_matches_nothing(tmp_path: Path, engine: Any) -> None:
    path = tmp_path / "mapping.toml"
    path.write_text(
        _mapping_text(
            'where = { basis = "final", frequency = "M", strategy = "eq_ls" }',
            'where = { basis = "final", frequency = "M", strategy = "EQ_LS" }',
        ),
        encoding="utf-8",
    )
    problems = MappedDatasetStore(
        load_mapping(path, ["warehouse"]), {"warehouse": engine}
    ).validate()
    assert any(
        "Dataset 'ret_final_eq_ls'" in p and "where strategy = 'EQ_LS'" in p for p in problems
    ), problems
