"""Corvane's datasets served by the mapping preview (1.0.4 plan step 3, round 6), offline.

Each dataset id the custom store serves is checked against the mapped store, over the SQL mapping
and over the CSV mapping. A gap is a strict xfail that names why. The fund's own tools run on the
mapped store, and a deliberate mistake in each mapping is refused before anything is served.
"""

import math
import shutil
import sys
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

SOURCE = "corvane"
GAP_BENCH_W = (
    "holdings requires a quantity column, and a benchmark has weights but no shares; the mapping "
    "cannot leave a required column empty, and a constant 0 would be invented (see the "
    "round-6 finding R6-C2)"
)
GAP_MANDATE = (
    "a mapped dataset is always indexed by date (to_wide), but mandate flags are indexed by "
    "security_id (finding R6-C3)"
)
GAP_REF = (
    "ref_security is indexed by security and holds integer codes; the standard tables index by "
    "date and hold securities' attributes as text (finding R6-C4)"
)
GAPS: dict[str, str] = {
    "bench_w_bm_us300": GAP_BENCH_W,
    "bench_w_bm_global200": GAP_BENCH_W,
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


@pytest.mark.xfail(
    strict=True,
    reason="list_datasets reads every dataset on each call, and each mapped read re-runs its "
    "queries (0.3 to 1.0 s, measured), so 20 reads pass the tool's 10 s timeout (finding R6-C5)",
)
def test_list_datasets_lists_every_mapped_dataset_within_the_tool_timeout(
    stores: dict[str, MappedDatasetStore],
) -> None:
    listing = _run(corvane_server.build_catalog(stores["sql"], PermissionPolicy()), "list_datasets")
    assert listing.status == "ok"
    assert {d["id"] for d in listing.output["datasets"]} == set(stores["sql"].ids())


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


def test_a_benchmark_has_no_quantity_so_holdings_refuses_it() -> None:
    """The evidence for the bench_w gap: a required column with no source is refused by name."""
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
    with pytest.raises(MappingError) as caught:
        parse_mapping(data, Path("."))
    assert "required column 'quantity' is not mapped" in str(caught.value)
