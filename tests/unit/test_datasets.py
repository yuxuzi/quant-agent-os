"""Datasets (plan step P2.3): CSV tables that tools read by id, with a fingerprint per version."""

import hashlib
import json
import math
import os
import stat
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from quant_agent_os.data import (
    CheckableDatasetStore,
    DatasetError,
    DirectoryDatasetStore,
    GuardedDatasetStore,
    MemoryDatasetStore,
    UnknownColumnError,
    UnknownDatasetError,
    dataset_resources,
    dataset_tools,
    infer_periods_per_year,
    parse_dataset,
    parse_date,
    readiness_probe,
)
from quant_agent_os.data import datasets as datasets_module
from quant_agent_os.mcp import read_resource
from quant_agent_os.runtime import ToolExecutor
from quant_agent_os.testing import check_tool
from quant_agent_os.tools import PermissionPolicy, ToolRegistry
from quant_platform.cli import app

PRICES = b"date,fund,market\n2024-01-02,0.01,0.005\n2024-01-03,-0.02,-0.01\n2024-01-04,0.03,0.02\n"


def _store(tmp_path: Path) -> DirectoryDatasetStore:
    source = tmp_path / "returns.csv"
    source.write_bytes(PRICES)
    store = DirectoryDatasetStore(tmp_path / "datasets")
    store.put("returns", source)
    return store


def test_a_text_first_column_is_the_index_and_the_rest_are_numbers() -> None:
    dataset = parse_dataset("returns", PRICES)

    assert dataset.index_name == "date" and dataset.index == [
        "2024-01-02",
        "2024-01-03",
        "2024-01-04",
    ]
    assert dataset.column("fund") == [0.01, -0.02, 0.03]
    assert dataset.rows == 3
    assert dataset.fingerprint == hashlib.sha256(PRICES).hexdigest()


def test_a_one_row_table_is_a_dataset() -> None:
    """A collateral or holdings table can hold one account; a tool that needs a series refuses."""
    dataset = parse_dataset("collateral", b"account,cash,gilts\nCSA-1,120.5,880.0\n")

    assert dataset.rows == 1 and dataset.index == ["CSA-1"]


def test_an_all_numeric_table_has_no_index() -> None:
    dataset = parse_dataset("plain", b"a,b\n1,2\n3,4\n")

    assert dataset.index is None and list(dataset.columns) == ["a", "b"]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"a,b\n", "at least one row"),
        (b"a,a\n1,2\n3,4\n", "unique"),
        (b"d,a\nx,1\ny,oops\n", "line 3, column 'a': 'oops'"),
        (b"a,b\n1,2\n3\n", "line 3 has 1 cells"),
        (b"a,b\n1,inf\n3,4\n", "not a number or a missing value"),
        (b"date,a\n,1\n2024-01-03,2\n", "line 2 has no index value"),
        (b"date,a\n2024-01-02,1\n2024-01-02,2\n", "repeats index values"),
        (b"date,a\n2024-01-03,1\n2024-01-02,2\n", "is newest first; reverse its rows"),
        (b"date,a\n2024-01-02,1\n2024-01-04,2\n2024-01-03,3\n", "not in date order"),
        (b"date;a\n2024-01-02;0,1\n2024-01-03;0,2\n", "separated by semicolons"),
        (b"date;a\n2024-01-02;0.1\n2024-01-03;0.2\n", "separated by semicolons"),
        (b"Fund A\ndate;a;b\n2024-01-02;0,1;0,2\n2024-01-03;0,2;0,3\n", "separated by semicolons"),
        (b"date,a\n2024-01-02,-\n2024-01-03,0.2\n", "missing value blank or as NA, N/A"),
    ],
)
def test_a_malformed_table_names_the_problem(data: bytes, message: str) -> None:
    with pytest.raises(DatasetError, match=message):
        parse_dataset("bad", data)


@pytest.mark.parametrize(
    "data",
    [
        b"date,fund\n20240102,0.01\n20240103,0.02\n20240104,0.03\n",  # CRSP style
        b"anything,fund\n20240102,0.01\n20240103,0.02\n20240104,0.03\n",
    ],
)
def test_compact_dates_are_the_index_and_never_a_data_column(data: bytes) -> None:
    dataset = parse_dataset("crsp", data)

    assert list(dataset.columns) == ["fund"]
    assert dataset.dates == [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)]


def test_year_month_integers_are_dates_as_in_french_factor_files() -> None:
    dataset = parse_dataset("ff", b"ym,mkt\n199201,0.01\n199202,0.02\n199203,0.03\n")

    assert dataset.index_name == "ym" and dataset.periods_per_year == 12


def test_a_first_column_named_like_a_date_is_the_index_even_when_numeric() -> None:
    dataset = parse_dataset("t", b"period,a\n1,0.1\n2,0.2\n3,0.3\n")

    assert dataset.index == ["1", "2", "3"] and dataset.dates is None
    assert list(dataset.columns) == ["a"]


def test_index_column_names_any_column_and_a_wrong_name_is_refused() -> None:
    data = b"fund,obs\n0.1,1\n0.2,2\n0.3,3\n"

    assert parse_dataset("x", data, index_column="obs").index == ["1", "2", "3"]
    assert list(parse_dataset("x", data, index_column="obs").columns) == ["fund"]
    with pytest.raises(DatasetError, match=r"no column 'day'.*fund, obs"):
        parse_dataset("x", data, index_column="day")


@pytest.mark.parametrize(
    "cell", [b"", b"NaN", b"nan", b"NA", b"n/a", b"null", b" ", b"#N/A", b"#N/A N/A", b"#NA"]
)
def test_missing_cells_are_kept_as_nan_and_counted(cell: bytes) -> None:
    data = b"date,a,b\n2024-01-02,0.01," + cell + b"\n2024-01-03,0.02,0.03\n2024-01-04,0.01,0.01\n"

    dataset = parse_dataset("gaps", data)

    assert math.isnan(dataset.column("b")[0]) and dataset.column("b")[1:] == [0.03, 0.01]
    assert dataset.info().missing_cells == 1


def test_a_missing_value_in_a_numeric_first_column_does_not_make_it_an_index() -> None:
    dataset = parse_dataset("plain", b"a,b\n1,2\n,4\n5,6\n")

    assert dataset.index is None and math.isnan(dataset.column("a")[1])


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2024-01-31", date(2024, 1, 31)),
        ("2024/01/31", date(2024, 1, 31)),
        ("2024-01-31T16:00:00", None),  # a time of day is refused, never dropped (decision 0047)
        ("2024-01-31T00:00:00", date(2024, 1, 31)),
        ("20240131", date(2024, 1, 31)),
        ("2024-01", date(2024, 1, 1)),
        ("202401", date(2024, 1, 1)),
        ("01/02/2024", None),  # day-first or month-first: ambiguous, so not guessed
        ("20241301", None),
        ("123456", None),
        ("2024", None),
        ("fund-a", None),
    ],
)
def test_parse_date_reads_unambiguous_forms_only(text: str, expected: date | None) -> None:
    assert parse_date(text) == expected


def _every(days: int, count: int = 30) -> list[date]:
    return [date(2020, 1, 6) + timedelta(days=days * step) for step in range(count)]


def _business_days(count: int = 60) -> list[date]:
    days = (date(2020, 1, 6) + timedelta(days=step) for step in range(count * 2))
    return [day for day in days if day.weekday() < 5][:count]


@pytest.mark.parametrize(
    ("dates", "expected"),
    [
        (_business_days(), 252),
        (_every(1), 365),  # weekends trade: crypto, say
        (_every(7), 52),
        (_every(30), 12),
        (_every(91), 4),
        (_every(182), 2),
        (_every(365), 1),
        (_every(14), None),  # no standard frequency, so the caller must say
        (_every(1, count=2), None),
    ],
)
def test_the_frequency_comes_from_the_dates(dates: list[date], expected: int | None) -> None:
    assert infer_periods_per_year(dates) == expected


def test_the_store_keeps_an_index_choice_and_the_file_unchanged(tmp_path: Path) -> None:
    source = tmp_path / "t.csv"
    source.write_bytes(b"fund,obs\n0.1,1\n0.2,2\n0.3,3\n")
    store = DirectoryDatasetStore(tmp_path / "datasets")

    store.put("t", source, index_column="obs")
    assert store.get("t").index == ["1", "2", "3"]
    assert DirectoryDatasetStore(tmp_path / "datasets").get("t").index_name == "obs"
    assert store.get("t").fingerprint == hashlib.sha256(source.read_bytes()).hexdigest()
    assert store.ids() == ["t"]

    store.put("t", source)
    assert store.get("t").index is None


def test_concurrent_adds_store_one_writers_file_with_its_own_index(tmp_path: Path) -> None:
    by_obs, by_date = tmp_path / "a.csv", tmp_path / "b.csv"
    by_obs.write_bytes(b"fund,obs\n0.1,1\n0.2,2\n0.3,3\n")
    by_date.write_bytes(PRICES)
    root = tmp_path / "datasets"
    adds = [(by_obs, "obs"), (by_date, None)] * 8

    with ThreadPoolExecutor(max_workers=4) as pool:
        infos = list(
            pool.map(
                lambda add: DirectoryDatasetStore(root).put("t", add[0], index_column=add[1]),
                adds,
            )
        )

    stored = DirectoryDatasetStore(root).get("t")
    assert stored.fingerprint in {info.fingerprint for info in infos}
    expected = by_obs if stored.index_name == "obs" else by_date
    assert stored.fingerprint == hashlib.sha256(expected.read_bytes()).hexdigest()
    assert {path.name for path in root.iterdir()} <= {"t.csv", "t.index"}  # no partial or lock


def test_an_add_waits_for_another_and_then_names_the_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _store(tmp_path)
    lock = tmp_path / "datasets" / "returns.lock"
    lock.touch()
    monkeypatch.setattr(datasets_module, "_LOCK_TIMEOUT_SECONDS", 0.1)
    source = tmp_path / "new.csv"
    source.write_bytes(PRICES)

    with pytest.raises(DatasetError, match="being added by another command"):
        store.put("returns", source)
    lock.unlink()
    store.put("returns", source)
    assert not lock.exists()


def test_the_store_reuses_a_parse_until_the_file_changes(tmp_path: Path) -> None:
    store = _store(tmp_path)

    first = store.get("returns")
    assert store.get("returns") is first

    (tmp_path / "datasets" / "returns.csv").write_bytes(PRICES + b"2024-01-05,0.01,0.01\n")
    assert store.get("returns").rows == 4


def test_the_store_adds_replaces_and_finds_datasets(tmp_path: Path) -> None:
    store = _store(tmp_path)

    assert store.ids() == ["returns"]
    assert store.get("returns").info().columns == ["fund", "market"]
    with pytest.raises(UnknownDatasetError, match="the datasets are returns"):
        store.get("prices")
    with pytest.raises(UnknownColumnError, match="its columns are fund, market"):
        store.get("returns").column("bench")
    with pytest.raises(DatasetError, match="Dataset id"):
        store.get("../secrets")


def test_a_bad_file_is_refused_and_leaves_the_earlier_version(tmp_path: Path) -> None:
    store = _store(tmp_path)
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,x\n2,3\n")

    with pytest.raises(DatasetError):
        store.put("returns", bad)
    assert store.get("returns").fingerprint == hashlib.sha256(PRICES).hexdigest()


def test_list_datasets_describes_without_values_and_honours_the_contract(tmp_path: Path) -> None:
    (spec,) = dataset_tools(_store(tmp_path))

    record = check_tool(spec, {})
    assert record.output is not None
    (info,) = record.output["datasets"]
    assert info["columns"] == ["fund", "market"] and info["last_index"] == "2024-01-04"
    assert record.data_versions == {"dataset:returns": hashlib.sha256(PRICES).hexdigest()}
    assert check_tool(spec, {"dataset_id": "nope"}, expect="error").error


def test_list_datasets_shortens_wide_datasets_and_filters_by_prefix(tmp_path: Path) -> None:
    store = DirectoryDatasetStore(tmp_path / "datasets")
    names = [f"c{n:02d}" for n in range(30)]
    wide = tmp_path / "wide.csv"
    wide.write_text(
        "date,"
        + ",".join(names)
        + "\n"
        + "".join(f"2024-01-0{day}," + ",".join("1" for _ in names) + "\n" for day in (2, 3, 4)),
        "utf-8",
    )
    prices = tmp_path / "returns.csv"
    prices.write_bytes(PRICES)
    store.put("par_deal_a", wide)
    store.put("par_deal_b", wide)
    store.put("returns", prices)
    (spec,) = dataset_tools(store)

    listed = check_tool(spec, {}).output
    narrowed = check_tool(spec, {"prefix": "par_"}).output
    one = check_tool(spec, {"dataset_id": "par_deal_a"}).output
    assert listed is not None and narrowed is not None and one is not None

    by_id = {info["id"]: info for info in listed["datasets"]}
    assert by_id["par_deal_a"]["columns"] == names[:20]
    assert by_id["par_deal_a"]["column_count"] == 30
    assert by_id["returns"]["columns"] == ["fund", "market"]
    assert "2 datasets have more than 20 columns" in listed["warnings"][0]
    assert [info["id"] for info in narrowed["datasets"]] == ["par_deal_a", "par_deal_b"]
    assert one["datasets"][0]["columns"] == names and not one["warnings"]
    empty = check_tool(spec, {"prefix": "zz"}).output
    assert empty is not None and empty["warnings"] == ["No dataset id starts with 'zz'."]


def test_one_unreadable_file_is_named_and_hides_no_other_dataset(tmp_path: Path) -> None:
    """Census finding: a repeated date or a text column in one file failed the whole listing."""
    store = _store(tmp_path)
    folder = tmp_path / "datasets"
    (folder / "holdings.csv").write_text("asset,weight,sector\nA,0.5,Energy\nB,0.5,Tech\n")
    (folder / "nav.csv").write_text("date,fund\n2024-01-02,0.1\n2024-01-02,0.2\n")
    (spec,) = dataset_tools(store)

    listed = check_tool(spec, {}).output
    assert listed is not None
    assert [info["id"] for info in listed["datasets"]] == ["returns"]
    holdings, nav = listed["warnings"]
    assert holdings.startswith("Not listed, since it cannot be read: Dataset 'holdings'")
    assert "holds text ('Energy')" in holdings
    assert nav.startswith("Not listed, since it cannot be read: Dataset 'nav'")
    assert "repeats index values" in nav
    assert check_tool(spec, {"dataset_id": "nav"}, expect="error").error


def test_the_dataset_resource_reads_through_list_datasets(tmp_path: Path) -> None:
    executor = ToolExecutor(ToolRegistry(dataset_tools(_store(tmp_path))), PermissionPolicy())

    contents = read_resource(executor, dataset_resources(), "qaos://dataset/returns")

    assert json.loads(contents["text"])["datasets"][0]["id"] == "returns"


def test_the_cli_pushes_and_lists_datasets(tmp_path: Path) -> None:
    source = tmp_path / "returns.csv"
    source.write_bytes(PRICES)
    directory = tmp_path / "datasets"

    pushed = CliRunner().invoke(
        app, ["data", "add", str(source), "--id", "returns", "--dir", str(directory)]
    )
    listed = CliRunner().invoke(app, ["data", "list", "--dir", str(directory)])
    refused = CliRunner().invoke(
        app, ["data", "add", str(source), "--id", "Bad Id", "--dir", str(directory)]
    )

    assert pushed.exit_code == 0 and "3 rows, columns fund, market" in pushed.output
    assert listed.exit_code == 0 and "returns" in listed.output
    assert refused.exit_code == 1


def test_the_cli_reports_the_frequency_or_warns_and_takes_an_index(tmp_path: Path) -> None:
    source = tmp_path / "t.csv"
    source.write_text("fund,day\n0.1,20240102\n,20240103\n0.3,20240104\n")
    directory = ["--dir", str(tmp_path / "datasets")]

    undated = CliRunner().invoke(app, ["data", "add", str(source), "--id", "t", *directory])
    dated = CliRunner().invoke(
        app, ["data", "add", str(source), "--id", "t", "--index", "day", *directory]
    )

    assert "no dates showing a frequency" in undated.output
    assert "252 periods per year" in dated.output and "1 cells are missing" in dated.output


def test_the_cli_keeps_each_tenants_datasets_apart(tmp_path: Path) -> None:
    source = tmp_path / "returns.csv"
    source.write_bytes(PRICES)
    root = ["--dir", str(tmp_path / "datasets")]

    pushed = CliRunner().invoke(
        app, ["data", "add", str(source), "--id", "returns", "--tenant", "acme", *root]
    )
    refused = CliRunner().invoke(
        app, ["data", "add", str(source), "--id", "returns", "--tenant", "../x", *root]
    )

    assert pushed.exit_code == 0
    assert DirectoryDatasetStore(tmp_path / "datasets" / "acme").ids() == ["returns"]
    assert DirectoryDatasetStore(tmp_path / "datasets").ids() == []
    assert refused.exit_code == 1 and "Tenant id" in refused.output


DAY_LABELS = ["2024-01-02", "2024-01-03"]


def _frame(**columns: list[float]) -> Any:
    pandas = pytest.importorskip("pandas")
    days = pandas.date_range("2024-01-02", periods=len(next(iter(columns.values()))), freq="B")
    return pandas.DataFrame(columns, index=days)


def test_memory_store_reads_a_frame_like_a_csv_file(tmp_path: Path) -> None:
    source = tmp_path / "fund.csv"
    source.write_text("date,fund\n2024-01-02,0.1\n2024-01-03,-0.2\n2024-01-04,0.05\n")
    from_file = parse_dataset("fund", source.read_bytes())
    store = MemoryDatasetStore()

    info = store.put("fund", _frame(fund=[0.1, -0.2, 0.05]))

    assert store.get("fund").columns == from_file.columns
    assert store.get("fund").dates == from_file.dates
    assert info.periods_per_year == 252
    assert info.index_name == "date"
    assert store.ids() == ["fund"]


def test_memory_store_keeps_a_copy_of_the_frame() -> None:
    frame = _frame(fund=[0.1, -0.2, 0.05])
    store = MemoryDatasetStore()
    store.put("fund", frame)

    frame.iloc[0, 0] = 9.0

    assert store.get("fund").column("fund")[0] == 0.1


def test_memory_store_keeps_values_exactly_and_rows_with_nothing_in_them() -> None:
    frame = _frame(fund=[0.1 + 0.2, math.nan, 1e-17], other=[1.0, math.nan, 2.0])
    store = MemoryDatasetStore()

    info = store.put("fund", frame)

    assert store.get("fund").rows == 3
    assert store.get("fund").column("fund")[0] == 0.1 + 0.2
    assert store.get("fund").column("fund")[2] == 1e-17
    assert info.missing_cells == 2


def test_memory_store_keeps_a_missing_row_of_a_frame_without_an_index() -> None:
    pandas = pytest.importorskip("pandas")
    store = MemoryDatasetStore()

    info = store.put("fund", pandas.Series([0.1, math.nan, 0.2], name="fund"))

    assert info.rows == 3
    assert info.missing_cells == 1
    assert info.index_name is None


def test_memory_store_names_an_unnamed_series_after_the_dataset() -> None:
    pandas = pytest.importorskip("pandas")
    days = pandas.date_range("2024-01-31", periods=3, freq="ME")
    store = MemoryDatasetStore()

    info = store.put("fund", pandas.Series([0.1, 0.2, 0.3], index=days))

    assert info.columns == ["fund"]
    assert info.periods_per_year == 12


def test_memory_store_finds_the_date_column_of_a_frame_without_an_index() -> None:
    pandas = pytest.importorskip("pandas")
    frame = pandas.DataFrame({"date": ["2024-01-02", "2024-01-03"], "fund": [0.1, 0.2]})

    info = MemoryDatasetStore().put("fund", frame)

    assert info.index_name == "date"
    assert info.columns == ["fund"]


def test_memory_store_reads_an_unnamed_integer_index_of_compact_dates_as_dates() -> None:
    pandas = pytest.importorskip("pandas")
    frame = pandas.DataFrame({"fund": [0.1, 0.2, 0.3]}, index=[20240102, 20240103, 20240104])

    info = MemoryDatasetStore().put("fund", frame)

    assert info.first_index == "20240102"
    assert info.periods_per_year == 252


def test_memory_store_does_not_treat_row_numbers_left_by_a_filter_as_an_index() -> None:
    pandas = pytest.importorskip("pandas")
    frame = pandas.DataFrame({"fund": [0.1, -0.2, 0.3, 0.4]})

    info = MemoryDatasetStore().put("fund", frame[frame["fund"] > 0])

    assert info.index_name is None
    assert info.rows == 3


def test_memory_store_keeps_a_named_index_that_is_not_dates() -> None:
    pandas = pytest.importorskip("pandas")
    frame = pandas.DataFrame({"fund": [0.1, 0.2]}, index=pandas.Index([7, 9], name="period_id"))

    info = MemoryDatasetStore().put("fund", frame)

    assert info.index_name == "period_id"
    assert info.first_index == "7"


@pytest.mark.parametrize(
    ("build", "message"),
    [
        (lambda pd: pd.DataFrame({"fund": ["a", "b"]}), "no numeric column"),
        (lambda pd: pd.DataFrame({"fund": ["a", "b"]}, index=DAY_LABELS), "holds text"),
        (lambda pd: pd.DataFrame({"fund": [0.1, math.inf]}, index=DAY_LABELS), "not a number"),
        (lambda pd: pd.DataFrame({"fund": []}, dtype=float), "at least one row"),
        (
            lambda pd: pd.DataFrame(
                {"fund": [0.1, 0.2]}, index=pd.to_datetime(["2024-01-03", "2024-01-02"])
            ),
            "newest first",
        ),
        (
            lambda pd: pd.DataFrame(
                {"fund": [0.1, 0.2]},
                index=pd.MultiIndex.from_tuples([("a", 1), ("b", 2)], names=["x", "y"]),
            ),
            "Flatten",
        ),
        (lambda pd: [0.1, 0.2], "pandas DataFrame or Series, not list"),
    ],
)
def test_memory_store_refuses_what_a_file_would_be_refused_for(
    build: Callable[[Any], Any], message: str
) -> None:
    pandas = pytest.importorskip("pandas")

    with pytest.raises(DatasetError, match=message):
        MemoryDatasetStore().put("fund", build(pandas))


def test_memory_store_refuses_a_bad_id() -> None:
    with pytest.raises(DatasetError, match="lowercase"):
        MemoryDatasetStore().put("../fund", _frame(fund=[0.1, 0.2, 0.3]))


def test_memory_store_sits_in_front_of_its_base(tmp_path: Path) -> None:
    source = tmp_path / "source.csv"
    source.write_text("date,fund\n2024-01-02,0.5\n2024-01-03,0.6\n2024-01-04,0.7\n")
    base = DirectoryDatasetStore(tmp_path / "datasets")
    base.put("kept", source)
    base.put("fund", source)
    store = MemoryDatasetStore(base)

    store.put("fund", _frame(fund=[0.1, 0.2, 0.3]))
    store.put("session", _frame(fund=[0.1, 0.2, 0.3]))

    assert store.ids() == ["fund", "kept", "session"]
    assert store.get("kept").column("fund")[0] == 0.5
    assert store.get("fund").column("fund")[0] == 0.1
    assert base.ids() == ["fund", "kept"]
    assert base.get("fund").column("fund")[0] == 0.5
    with pytest.raises(UnknownDatasetError, match="fund, kept, session"):
        store.get("absent")


class _NoCallerMayRead:
    """An access policy that refuses every dataset, as a caller with no groups would."""

    def allows(self, caller: object, action: object, resource: str) -> bool:
        return False


def test_a_directory_store_checks_its_folder_without_reading_a_dataset(tmp_path: Path) -> None:
    store = DirectoryDatasetStore(tmp_path / "datasets")
    assert isinstance(store, CheckableDatasetStore)
    with pytest.raises(FileNotFoundError):
        store.check()  # a missing folder is a missing store, not an empty one

    (tmp_path / "datasets").mkdir()
    store.check()  # an empty folder is readable
    assert store.ids() == []


def test_readiness_uses_check_when_a_store_has_it_and_ids_otherwise(tmp_path: Path) -> None:
    class DeclaredOnly:
        def get(self, dataset_id: str) -> object:
            raise KeyError(dataset_id)

        def ids(self) -> list[str]:
            return ["declared"]

    declared = DeclaredOnly()
    assert readiness_probe(declared) == declared.ids  # type: ignore[arg-type]
    folder = DirectoryDatasetStore(tmp_path / "datasets")
    assert readiness_probe(folder) == folder.check


def test_guarded_and_memory_stores_check_the_store_they_wrap(tmp_path: Path) -> None:
    folder = DirectoryDatasetStore(tmp_path / "datasets")
    guarded = GuardedDatasetStore(folder, _NoCallerMayRead())  # type: ignore[arg-type]
    with pytest.raises(FileNotFoundError):
        guarded.check()  # readiness has no caller, so refusals do not hide a missing store
    (tmp_path / "datasets").mkdir()
    guarded.check()

    wrapped = MemoryDatasetStore(DirectoryDatasetStore(tmp_path / "gone"))
    with pytest.raises(FileNotFoundError):
        wrapped.check()
    MemoryDatasetStore().check()  # nothing underneath to read


def test_a_file_the_server_cannot_open_is_named_like_a_malformed_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review finding: a PermissionError on one file still failed the whole listing."""
    store = _store(tmp_path)
    (tmp_path / "datasets" / "locked.csv").write_text("date,fund\n2024-01-02,0.1\n")
    read = store.get

    def get(dataset_id: str) -> Any:
        if dataset_id == "locked":
            raise PermissionError(13, "Permission denied", "locked.csv")
        return read(dataset_id)

    monkeypatch.setattr(store, "get", get)
    (spec,) = dataset_tools(store)
    listed = check_tool(spec, {}).output
    assert listed is not None and [info["id"] for info in listed["datasets"]] == ["returns"]
    assert listed["warnings"] == [
        "Not listed, since it cannot be read: [Errno 13] Permission denied: 'locked.csv'"
    ]


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_an_added_dataset_is_as_readable_as_the_umask_allows(tmp_path: Path) -> None:
    old = os.umask(0o022)
    try:
        _store(tmp_path).put("indexed", tmp_path / "returns.csv", index_column="date")
    finally:
        os.umask(old)
    for name in ("returns.csv", "indexed.csv", "indexed.index"):
        assert stat.S_IMODE((tmp_path / "datasets" / name).stat().st_mode) == 0o644


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_a_folder_it_cannot_write_is_named_not_waited_on(tmp_path: Path) -> None:
    store = _store(tmp_path)
    (tmp_path / "datasets").chmod(0o555)
    try:
        with pytest.raises(DatasetError, match="no permission to write"):
            store.put("returns", tmp_path / "returns.csv")
    finally:
        (tmp_path / "datasets").chmod(0o755)


def test_a_listing_that_runs_out_of_time_lists_the_rest_by_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cold store whose every read is slow still answers inside the tool's limit (1.1 step 5)."""
    import time as clock

    from quant_agent_os.data import tools as data_tools

    store = _store(tmp_path)
    for name in ("b_book", "c_book"):
        prices = tmp_path / f"{name}.csv"
        prices.write_bytes(PRICES)
        store.put(name, prices)
    real_get = store.get

    def slow_get(dataset_id: str) -> Any:
        clock.sleep(0.05)
        return real_get(dataset_id)

    monkeypatch.setattr(store, "get", slow_get)
    monkeypatch.setattr(data_tools, "LISTING_BUDGET_SECONDS", 0.01)
    (spec,) = dataset_tools(store)

    listed = check_tool(spec, {}).output
    assert listed is not None
    assert len(listed["datasets"]) == 1 and listed["unread"] == ["c_book", "returns"]
    assert any("not read within" in warning for warning in listed["warnings"])
    one = check_tool(spec, {"dataset_id": "returns"}).output
    assert one is not None and one["unread"] == []
