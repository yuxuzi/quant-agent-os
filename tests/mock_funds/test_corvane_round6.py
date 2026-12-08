"""Corvane's datasets served by the mapping preview (1.0.4 plan step 3, round 6), offline.

Each dataset id the custom store serves is checked against the mapped store, over the SQL mapping
and over the CSV mapping. A gap is a strict xfail that names why. The fund's own tools run on the
mapped store, and a deliberate mistake in each mapping is refused before anything is served.
"""

import math
import shutil
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("duckdb_engine")
pytest.importorskip("sqlalchemy")
pytest.importorskip("empyrical")

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "corvane"
for sub in ("facility/warehouse", "facility/gateway", "site"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

import corvane_mapped  # noqa: E402
import corvane_server  # noqa: E402
from build_corvane import build  # noqa: E402
from corvane_mapped import MAPPING_FILES, MAPPING_SQL  # noqa: E402
from corvane_store import CorvaneDatasetStore, connect  # noqa: E402

from quant_agent_os.data import Dataset  # noqa: E402
from quant_agent_os.runtime import ToolCall, ToolExecutor  # noqa: E402
from quant_agent_os.tools import PermissionPolicy, ToolRegistry  # noqa: E402
from quant_platform._mapping import MappedDatasetStore, MappingError, load_mapping, parse_mapping  # noqa: E402
from quant_toolbox.data import model  # noqa: E402

SOURCE = "corvane"
# The tool timeout (tools/contracts.py, timeout_seconds) that a full list_datasets must meet.
TOOL_TIMEOUT_SECONDS = 10.0
GAP_MANDATE = (
    "a mandate flag is indexed by security_id, and every standard table keys on a date (securities "
    "on valid_from); the security master and the mandate rules hold no date, so a mapping would "
    "invent one (finding R6-C3)"
)
GAP_REF = (
    "ref_security is indexed by security_id, and every standard table keys on a date (securities "
    "on valid_from), which the security master does not hold; its codes are the fund's own "
    "(findings R6-C3 and R6-C4)"
)
GAPS: dict[str, str] = {
    "mandate_flags_gq": GAP_MANDATE,
    "mandate_flags_lcc": GAP_MANDATE,
    "mandate_flags_sma_fnd_b": GAP_MANDATE,
    "mandate_flags_sma_pen_a": GAP_MANDATE,
    "mandate_flags_sma_swf_c": GAP_MANDATE,
    "ref_security": GAP_REF,
}


@pytest.fixture(scope="module")
def estate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("corvane6") / "estate"
    build(path)
    return path


@pytest.fixture(scope="module")
def engine(estate: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Any]:
    folder = tmp_path_factory.mktemp("database")
    engine = corvane_mapped.build_database(estate, folder / "corvane.duckdb")
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def csv_mapping(engine: Any, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The CSV mapping, copied beside the files the SQL mapping's queries export."""
    folder = tmp_path_factory.mktemp("csv_site")
    corvane_mapped.export_csv(engine, MAPPING_SQL, folder / "corvane_csv")
    shutil.copy(MAPPING_FILES, folder / MAPPING_FILES.name)
    return folder / MAPPING_FILES.name


@pytest.fixture(scope="module")
def custom(estate: Path) -> CorvaneDatasetStore:
    return CorvaneDatasetStore(connect({"CORVANE_SQL_URL": f"estate://{estate}"}))


@pytest.fixture(scope="module")
def stores(engine: Any, csv_mapping: Path) -> dict[str, MappedDatasetStore]:
    return {
        "sql": corvane_mapped.sql_store(engine),
        "csv": corvane_mapped.csv_store(csv_mapping),
    }


def _run(catalog: Any, tool: str, **arguments: Any) -> Any:
    executor = ToolExecutor(ToolRegistry(catalog.tools), catalog.policy)
    return executor.execute(ToolCall(tool=tool, arguments=arguments))


def _same(expected: Dataset, got: Dataset) -> None:
    """Same index, same columns, same values; NaN where NaN, and float order within 1e-12."""
    assert got.index == expected.index
    assert list(got.columns) == list(expected.columns)
    for name, values in expected.columns.items():
        for want, have in zip(values, got.columns[name], strict=True):
            if math.isnan(want) or math.isnan(have):
                assert math.isnan(want) and math.isnan(have), name
            else:
                assert have == pytest.approx(want, rel=1e-12, abs=1e-15), name


def _ids() -> list[Any]:
    return [
        pytest.param(gap, marks=pytest.mark.xfail(strict=True, reason=GAPS[gap]))
        if gap in GAPS
        else gap
        for gap in CUSTOM_IDS
    ]


# The ids the custom store serves on the offline estate (checked by test_the_custom_store_ids).
CUSTOM_IDS = [
    "adv_usd", "bench_ret", "bench_w_bm_global200", "bench_w_bm_us300", "fx_ret",
    "mandate_flags_gq", "mandate_flags_lcc", "mandate_flags_sma_fnd_b", "mandate_flags_sma_pen_a",
    "mandate_flags_sma_swf_c", "perf_gq", "perf_lcc", "perf_sma_fnd_b", "perf_sma_pen_a",
    "perf_sma_swf_c", "px_close_local", "px_ret_local", "px_ret_usd", "ref_security",
    "scores_lowvol", "scores_momentum", "scores_quality", "scores_value", "weights_gq",
    "weights_lcc", "weights_sma_fnd_b", "weights_sma_pen_a", "weights_sma_swf_c",
]  # fmt: skip


def test_the_custom_store_ids(custom: CorvaneDatasetStore) -> None:
    assert custom.ids() == CUSTOM_IDS


@pytest.mark.parametrize("kind", ["sql", "csv"])
def test_the_mapping_serves_the_same_ids_as_the_custom_store(
    kind: str, stores: dict[str, MappedDatasetStore]
) -> None:
    assert stores[kind].ids() == [i for i in CUSTOM_IDS if i not in GAPS]


@pytest.mark.parametrize("kind", ["sql", "csv"])
@pytest.mark.parametrize("dataset_id", _ids())
def test_every_dataset_the_custom_store_serves_has_the_same_values(
    kind: str, dataset_id: str, custom: CorvaneDatasetStore, stores: dict[str, MappedDatasetStore]
) -> None:
    _same(custom.get(dataset_id), stores[kind].get(dataset_id))


def test_the_funds_tools_run_on_the_mapped_store(
    custom: CorvaneDatasetStore, stores: dict[str, MappedDatasetStore]
) -> None:
    mapped = corvane_server.build_catalog(stores["sql"], PermissionPolicy())
    fund = corvane_server.build_catalog(custom, PermissionPolicy())
    one = _run(mapped, "list_datasets", dataset_id="px_ret_usd")
    assert one.status == "ok" and one.output["datasets"][0]["id"] == "px_ret_usd"

    def performance(catalog: Any) -> Any:
        return _run(
            catalog, "analyze_performance",
            returns={"dataset": "perf_lcc", "column": "gross"},
            benchmark={"dataset": "bench_ret", "column": "BM_US300"},
        )  # fmt: skip

    def risk(catalog: Any) -> Any:
        return _run(
            catalog, "analyze_risk", portfolio_id="lcc",
            weights_ref={"dataset": "weights_lcc", "as_of": "2026-05-15"},
            asset_returns={"dataset": "px_ret_usd"},
        )  # fmt: skip

    perf, risk_result = performance(mapped), risk(mapped)
    assert perf.status == "ok" and risk_result.status == "ok"
    assert risk_result.output["periods"] == 109
    # The same numbers as the custom store gives, to float precision.
    expected = performance(fund).output["metrics"]
    for name, value in perf.output["metrics"].items():
        assert value == pytest.approx(expected[name], rel=1e-9, abs=1e-12), name


def test_list_datasets_lists_every_mapped_dataset_within_the_tool_timeout(engine: Any) -> None:
    """After `validate()`, which an operator runs before serving and which fills the cache, the
    full list stays within 10 s. Cold, it took 4.7 s here and over 10 s on a CI runner (round 6b)."""
    store = corvane_mapped.sql_store(engine)
    assert store.validate() == []
    catalog = corvane_server.build_catalog(store, PermissionPolicy())
    started = time.perf_counter()
    listing = _run(catalog, "list_datasets")
    elapsed = time.perf_counter() - started
    assert listing.status == "ok"
    assert {d["id"] for d in listing.output["datasets"]} == set(store.ids())
    assert elapsed < TOOL_TIMEOUT_SECONDS, f"list_datasets took {elapsed:.1f} s"


def test_a_mapped_store_validates_with_no_problem(stores: dict[str, MappedDatasetStore]) -> None:
    assert stores["sql"].validate() == []
    assert stores["csv"].validate() == []


def _mutate(text: str, old: str, new: str) -> str:
    assert text.count(old) >= 1, old
    return text.replace(old, new, 1)


def test_a_column_the_sql_source_lacks_is_refused_naming_table_and_column(
    tmp_path: Path, engine: Any
) -> None:
    path = tmp_path / "mapping.toml"
    path.write_text(
        _mutate(MAPPING_SQL.read_text(encoding="utf-8"), 'value = "value" }', 'value = "usd" }'),
        encoding="utf-8",
    )
    store = corvane_mapped.sql_store(engine, path)
    with pytest.raises(MappingError) as caught:
        store.get("px_ret_usd")
    message = str(caught.value)
    assert "Table prices" in message and "'usd'" in message and "its columns are" in message


@pytest.mark.xfail(
    strict=True,
    reason="check() only pings sources and finds CSV files, so a missing source column is found "
    "by the first read (finding R6-C6)",
)
def test_check_refuses_a_missing_source_column_before_anything_is_read(
    tmp_path: Path, csv_mapping: Path
) -> None:
    folder = csv_mapping.parent
    path = tmp_path / MAPPING_FILES.name
    text = _mutate(csv_mapping.read_text(encoding="utf-8"), 'value = "value" }', 'value = "usd" }')
    path.write_text(text, encoding="utf-8")
    shutil.copytree(folder / "corvane_csv", tmp_path / "corvane_csv")
    with pytest.raises(MappingError):
        corvane_mapped.csv_store(path).check()


def test_a_misspelt_setting_is_refused_before_anything_is_served(tmp_path: Path) -> None:
    path = tmp_path / "mapping.toml"
    path.write_text(
        _mutate(MAPPING_SQL.read_text(encoding="utf-8"), 'source = "corvane"', 'sourc = "corvane"'),
        encoding="utf-8",
    )
    with pytest.raises(MappingError) as caught:
        load_mapping(path, [SOURCE])
    assert "Table prices, part 1" in str(caught.value) and "'sourc'" in str(caught.value)


def test_a_misspelt_setting_is_refused_in_the_csv_mapping(
    tmp_path: Path, csv_mapping: Path
) -> None:
    path = tmp_path / MAPPING_FILES.name
    path.write_text(
        _mutate(csv_mapping.read_text(encoding="utf-8"), 'path = "corvane_csv/returns_1.csv"',
                'paht = "corvane_csv/returns_1.csv"'),
        encoding="utf-8",
    )  # fmt: skip
    with pytest.raises(MappingError) as caught:
        load_mapping(path)
    message = str(caught.value)
    assert "Table returns, part 1" in message and "'paht'" in message
    assert "needs the path of its CSV file" in message


def test_a_benchmark_has_no_quantity_and_holdings_takes_its_weight_alone() -> None:
    """R6-C2, closed: holdings needs one of quantity, market_value, or weight, not quantity."""
    data: dict[str, Any] = {
        "tables": {
            "holdings": [
                {
                    "adapter": "csv",
                    "path": "bench.csv",
                    "columns": {"book": "b", "instrument": "i", "date": "d", "weight": "w"},
                }
            ]
        },
        "datasets": {
            "bench_w_bm": {
                "table": "holdings",
                "where": {"book": "BM"},
                "wide_by": "instrument",
                "value": "weight",
            }
        },
    }
    assert set(parse_mapping(data, Path(".")).datasets) == {"bench_w_bm"}
    weights = {"book": ["BM"], "instrument": ["AAA"], "date": ["2026-01-02"], "weight": [0.5]}
    assert model.validate("holdings", weights) == []
    no_measure = {k: v for k, v in weights.items() if k != "weight"}
    assert model.validate("holdings", no_measure) == [
        "holdings needs at least one of quantity, market_value, weight."
    ]


def _planted(engine: Any, tmp_path: Path, old: str, new: str) -> list[str]:
    path = tmp_path / "mapping.toml"
    path.write_text(_mutate(MAPPING_SQL.read_text(encoding="utf-8"), old, new), encoding="utf-8")
    return corvane_mapped.sql_store(engine, path).validate()


def test_validate_names_a_planted_source_mistake(tmp_path: Path, engine: Any) -> None:
    problems = _planted(engine, tmp_path, 'value = "value" }', 'value = "usd" }')
    assert any("Table prices, part 1" in p and "'usd'" in p for p in problems), problems


def test_validate_names_a_planted_where_that_matches_nothing(tmp_path: Path, engine: Any) -> None:
    problems = _planted(
        engine, tmp_path, 'where = { measure = "quality" }', 'where = { measure = "QUALITY" }'
    )
    assert any(
        "Dataset 'scores_quality'" in p and "where measure = 'QUALITY'" in p for p in problems
    ), problems
