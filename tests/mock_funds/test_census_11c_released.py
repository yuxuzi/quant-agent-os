import sys
from pathlib import Path

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import census_build  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}

# Census round 1.1c, group R (`released`): the 25 new funds through the tools a 1.0.5 user has.
# Each test states what a user sees at a fund with a data habit. A bug or gap is kept true: the
# test passes on today's behavior and says so in its name.

import csv  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import shutil  # noqa: E402
import sqlite3  # noqa: E402
from collections.abc import Iterator  # noqa: E402
from contextlib import closing  # noqa: E402
from typing import Any  # noqa: E402

import census_run  # noqa: E402
import pytest  # noqa: E402
from census_run import Observation  # noqa: E402
from typer.testing import CliRunner  # noqa: E402

from quant_agent_os.data import DirectoryDatasetStore  # noqa: E402
from quant_agent_os.runtime import ToolCall, ToolExecutor  # noqa: E402
from quant_agent_os.tools import PermissionPolicy, ToolRegistry  # noqa: E402
from quant_platform import compose  # noqa: E402
from quant_platform.cli import app  # noqa: E402
from quant_platform.mapping import MappedDatasetStore, load_mapping  # noqa: E402
from quant_toolbox.data import sql  # noqa: E402

NEW = [
    "ambleforth",
    "brantwick",
    "carrowmore",
    "deverell",
    "edgecote",
    "fallowfield",
    "glenmorris",
    "hollinsclough",
    "ickworth",
    "kilnsey",
    "lindridge",
    "merriott",
    "norbury",
    "ottercombe",
    "pennard",
    "rushmere",
    "stainmore",
    "treborough",
    "undercliffe",
    "wolvercote",
    "yarcombe",
    "zeals",
    "abbotsbury",
    "beckhampton",
    "cotterstock",
]
EXACT = 1e-9  # relative error allowed between a tool's figure and the known answer
ZERO_RUN = 3  # exact zeros in a row that the platform reads as a carried-forward price


@pytest.fixture(scope="module")
def estate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("census_11c_released")
    for slug in NEW:
        census_build.build_fund(FUNDS[slug], path)
    return path


@pytest.fixture(scope="module")
def results(estate: Path) -> dict[str, dict[str, Observation]]:
    return {
        slug: {item.call: item for item in census_run.run_fund(FUNDS[slug], estate)} for slug in NEW
    }


def _known(estate: Path, slug: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((estate / slug / "known_answers.json").read_text())
    return loaded


def _rows(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))


def _longest_zero_run(path: Path) -> int:
    """The longest run of exact zero returns in any one column of a returns file."""
    table = _rows(path)
    longest = 0
    for at in range(1, len(table[0])):
        run = 0
        for row in table[1:]:
            run = run + 1 if row[at] != "" and float(row[at]) == 0.0 else 0
            longest = max(longest, run)
    return longest


def _zero_count(path: Path) -> int:
    table = _rows(path)
    return sum(1 for row in table[1:] for cell in row[1:] if cell != "" and float(cell) == 0.0)


def _executor(folder: Path) -> ToolExecutor:
    catalog = compose(
        policy=PermissionPolicy(), datasets=DirectoryDatasetStore(folder, units="decimal")
    )
    return ToolExecutor(ToolRegistry(catalog.tools), catalog.policy)


def _warnings_with(warnings: list[str], *parts: str) -> list[str]:
    return [w for w in warnings if all(part in w for part in parts)]


# 1. percent text: the NAV file's returns are text with a percent sign.

PERCENT = ["brantwick", "fallowfield", "ottercombe", "undercliffe", "beckhampton"]


@pytest.mark.parametrize("slug", PERCENT)
def test_percent_text_nav_is_refused_and_its_message_says_percent(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    """Fixed in 1.0.6 (R-1): before, the refusal said "not a number" and never named percent."""
    item = results[slug]["analyze_performance"]
    error = item.error or ""
    assert item.status == "error"
    assert "is not a number or a missing value; it is percent text" in error
    assert "write it as a fraction (0.015 for 1.5%)" in error
    assert f"Dataset '{slug}_nav' line 2, column 'fund': '" in error


@pytest.mark.parametrize("slug", PERCENT)
def test_percent_text_nav_is_not_listed_today_and_the_risk_book_still_serves(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    listed = results[slug]["list_datasets"]
    assert _warnings_with(listed.warnings, "Not listed, since it cannot be read", f"{slug}_nav")
    assert f"{slug}_nav" not in listed.figures
    assert results[slug]["analyze_risk"].status == "ok"


# 2. summary row: the NAV file ends with a `Total` row.

SUMMARY = ["edgecote", "merriott", "wolvercote", "zeals"]


@pytest.mark.parametrize("slug", SUMMARY)
def test_summary_row_refuses_the_tear_sheet_at_the_total_row(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    """Fixed in 1.0.6 (R-3): before, the refusal said 'Total' is not an ISO date, the wrong fix."""
    item = results[slug]["tear_sheet"]
    error = item.error or ""
    assert item.status == "error"
    assert f"Dataset '{slug}_nav' line " in error
    assert "has 'Total' among its dates; if it is a summary row" in error


@pytest.mark.parametrize("slug", SUMMARY)
def test_summary_row_refuses_performance_and_names_the_total_row(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    """Fixed in 1.0.6 (R-4): before, the refusal said the dates show no frequency, not Total."""
    item = results[slug]["analyze_performance"]
    error = item.error or ""
    assert item.status == "error"
    assert f"Dataset '{slug}_nav' line " in error
    assert "has 'Total' among its dates" in error
    assert "do not show a frequency" not in error


PERIODS = {"edgecote": 252, "merriott": 12, "wolvercote": 252, "zeals": 4}


@pytest.mark.parametrize("slug", sorted(PERIODS))
def test_summary_row_with_periods_per_year_is_refused_at_the_total_row(
    estate: Path, slug: str
) -> None:
    """Fixed in 1.0.6 (R-5): before, the Total row was read as one more period, figures wrong."""
    folder = estate / slug
    nav = f"{slug}_nav"
    record = _executor(folder).execute(
        ToolCall(
            tool="analyze_performance",
            arguments={
                "returns": {"dataset": nav, "column": "fund"},
                "benchmark": {"dataset": nav, "column": "benchmark"},
                "periods_per_year": PERIODS[slug],
            },
        )
    )
    assert record.status == "error"
    assert f"Dataset '{nav}' line " in (record.error or "")
    assert "has 'Total' among its dates" in (record.error or "")


def test_edgecote_total_row_is_refused_and_without_it_volatility_is_the_known_answer(
    estate: Path, tmp_path: Path
) -> None:
    """Fixed in 1.0.6 (R-5): before, the Total row made volatility 1.42x the known answer."""
    arguments = {
        "returns": {"dataset": "edgecote_nav", "column": "fund"},
        "benchmark": {"dataset": "edgecote_nav", "column": "benchmark"},
        "periods_per_year": 252,
    }
    refused = _executor(estate / "edgecote").execute(
        ToolCall(tool="analyze_performance", arguments=arguments)
    )
    assert refused.status == "error"
    assert "has 'Total' among its dates" in (refused.error or "")

    # The same file with the Total row taken out: the figures are the fund's own.
    rows = _rows(estate / "edgecote" / "edgecote_nav.csv")
    with (tmp_path / "edgecote_clean_nav.csv").open("w", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerows(row for row in rows if row[0] != "Total")
    clean_args = {
        "returns": {"dataset": "edgecote_clean_nav", "column": "fund"},
        "benchmark": {"dataset": "edgecote_clean_nav", "column": "benchmark"},
        "periods_per_year": 252,
    }
    record = _executor(tmp_path).execute(ToolCall(tool="analyze_performance", arguments=clean_args))
    assert record.status == "ok", record.error
    assert isinstance(record.output, dict)
    volatility = record.output["metrics"]["annualized_volatility"]
    known = _known(estate, "edgecote")["annualized_volatility"]
    assert abs(volatility - known) / known < EXACT


# 3. month-start dates: the NAV file is dated the first of each month; the returns keep period ends.


@pytest.mark.parametrize(
    ("slug", "per_year"), [("carrowmore", 12), ("kilnsey", 4), ("hollinsclough", 12)]
)
def test_month_start_dates_keep_their_frequency_and_match_the_known_answers(
    results: dict[str, dict[str, Observation]], estate: Path, slug: str, per_year: int
) -> None:
    item = results[slug]["analyze_performance"]
    assert item.status == "ok", item.error
    assert item.figures["periods_per_year"] == per_year
    errors = census_run.compare(item, _known(estate, slug))
    assert max(errors.values()) < EXACT, errors


# 4. stale run: a run of exact zeros on one asset.

STALE = [
    "ambleforth",
    "carrowmore",
    "hollinsclough",
    "stainmore",
    "treborough",
    "zeals",
    "cotterstock",
]


@pytest.mark.parametrize("slug", STALE)
def test_stale_run_is_named_by_its_asset_in_the_risk_warnings(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    asset = f"{slug[:3].upper()}000"
    named = _warnings_with(
        results[slug]["analyze_risk"].warnings,
        "Exact zero returns suggest carried-forward prices",
        f"{asset} (",
    )
    assert named, results[slug]["analyze_risk"].warnings


# 5. zero for missing: about 2% of asset returns are missing and the file writes 0.0.

SILENT_ZEROS = {
    "norbury": 0.003,
    "abbotsbury": 0.01,
    "glenmorris": 0.01,
    "lindridge": 0.05,
}


@pytest.mark.parametrize("slug", sorted(SILENT_ZEROS))
def test_zero_for_missing_is_named_in_risk(
    results: dict[str, dict[str, Observation]], estate: Path, slug: str
) -> None:
    """Fixed in 1.0.6 (R-8 to R-11): before, no warning, and the zeros passed silently."""
    risk = results[slug]["analyze_risk"]
    assert risk.status == "ok", risk.error
    named = _warnings_with(
        risk.warnings,
        "exact zero returns, which a computed return almost never is",
        f"{slug[:3].upper()}00",
    )
    assert len(named) == 1, risk.warnings
    assert "the figures use the returns as given" in named[0]
    assert _zero_count(estate / slug / f"{slug}_returns.csv") > 200
    # The figures still use the zeros, so the volatility is still off, as the warning says.
    assert census_run.compare(risk, _known(estate, slug))["volatility"] > SILENT_ZEROS[slug]


@pytest.mark.parametrize("slug", sorted(SILENT_ZEROS))
def test_zero_for_missing_zeros_never_make_a_run_the_platform_reads_as_stale_today(
    estate: Path, slug: str
) -> None:
    """The platform flags a run of ZERO_RUN exact zeros (_carried.py RUN = 3); a blank written as
    0.0 is a run of one or two, so the stale check never sees it."""
    assert _longest_zero_run(estate / slug / f"{slug}_returns.csv") < ZERO_RUN


# 6. unadjusted split: a 2-for-1 split filed unadjusted, about -50% in one bar.


@pytest.mark.parametrize(
    ("slug", "asset"),
    [
        ("deverell", "DEV001"),
        ("ickworth", "ICK001"),
        ("wolvercote", "WOL001"),
        ("cotterstock", "COT001"),
    ],
)
def test_unadjusted_split_is_named_as_a_split_to_check_against_corporate_actions(
    results: dict[str, dict[str, Observation]], slug: str, asset: str
) -> None:
    """Fixed in 1.0.6 (R-12): before, the bar was named a possible mistype, never a split."""
    named = _warnings_with(
        results[slug]["analyze_risk"].warnings,
        f"{asset} has 1 return(s) more than 40 robust standard deviations",
        "check the corporate actions",
    )
    assert len(named) == 1, results[slug]["analyze_risk"].warnings
    assert "is the size of an unadjusted 2-for-1 split (or 1-for-2 reverse split)" in named[0]
    assert "check the corporate actions" in named[0]


def test_pennard_split_bar_is_not_named_in_risk_today(
    results: dict[str, dict[str, Observation]],
) -> None:
    risk = results["pennard"]["analyze_risk"]
    assert not any("PEN001" in w for w in risk.warnings), risk.warnings


# 7. ticker change: the last asset changes its id at 60% of the history.


@pytest.mark.parametrize("slug", ["stainmore", "ickworth", "cotterstock", "yarcombe"])
def test_ticker_change_is_two_columns_in_the_returns_file(estate: Path, slug: str) -> None:
    header = _rows(estate / slug / f"{slug}_returns.csv")[0]
    ids = [column for column in header if column.endswith("N") and column[:-1] in header]
    assert len(ids) == 1, ids


@pytest.mark.parametrize(
    ("slug", "new_id", "weight"),
    [
        ("stainmore", "STA025N", "4.90%"),
        ("ickworth", "ICK149N", "0.43%"),
        ("rushmere", "RUS019N", "5.43%"),
        ("cotterstock", "COT034N", "4.08%"),
        ("yarcombe", "YAR049N", "2.83%"),
    ],
)
def test_risk_leaves_out_the_weights_new_id_and_does_not_say_why_today(
    results: dict[str, dict[str, Observation]], slug: str, new_id: str, weight: str
) -> None:
    risk = results[slug]["analyze_risk"]
    left = _warnings_with(risk.warnings, "Left out", new_id, f"weight of {weight}")
    assert len(left) == 1, risk.warnings
    assert "ticker" not in left[0].lower() and "renamed" not in left[0].lower()


@pytest.mark.parametrize(
    ("slug", "old_id"),
    [
        ("stainmore", "STA025"),
        ("ickworth", "ICK149"),
        ("cotterstock", "COT034"),
        ("yarcombe", "YAR049"),
    ],
)
def test_ticker_change_is_treated_as_a_delisting_that_earns_minus_30_percent_today(
    results: dict[str, dict[str, Observation]], slug: str, old_id: str
) -> None:
    named = _warnings_with(
        results[slug]["analyze_signal"].warnings,
        f"({old_id})",
        "each is treated as delisted and earns -30% once",
    )
    assert len(named) == 1, results[slug]["analyze_signal"].warnings
    assert "ticker" not in named[0].lower()


# 8. the 80-series fund with gaps: risk reads 52 periods a year from the rows it keeps.


def test_pennard_risk_reads_252_from_every_shared_date_and_is_near_the_known_answer(
    results: dict[str, dict[str, Observation]], estate: Path
) -> None:
    """Fixed in 1.0.6 (R-14): before, periods_per_year was 52 and volatility was 53% low."""
    risk = results["pennard"]["analyze_risk"]
    assert risk.status == "ok", risk.error
    assert risk.figures["periods_per_year"] == 252
    assert risk.figures["periods"] == 276  # of 1566 dates: 1290 are dropped, a row each time
    assert _warnings_with(risk.warnings, "Left out rows where any of 80 series is missing")
    assert _warnings_with(risk.warnings, "Only 276 of 1566 dates have a value in every series used")
    errors = census_run.compare(risk, _known(estate, "pennard"))
    assert errors["volatility"] < 0.03, errors


def test_pennard_risk_with_periods_per_year_passed_is_close_today(estate: Path) -> None:
    record = _executor(estate / "pennard").execute(
        ToolCall(
            tool="analyze_risk",
            arguments={
                "portfolio_id": "pennard",
                "weights_ref": {"dataset": "pennard_weights"},
                "asset_returns": {"dataset": "pennard_returns"},
                "periods_per_year": 252,
            },
        )
    )
    assert record.status == "ok", record.error
    assert isinstance(record.output, dict)
    known = _known(estate, "pennard")["portfolio_volatility"]
    assert abs(record.output["volatility"] - known) / known < 0.03


# 9. the mapping file: a mapping for beckhampton and ickworth.


def _mapping_check(folder: Path, toml: str) -> Any:
    path = folder / "mapping.toml"
    path.write_text(toml, encoding="utf-8")
    return CliRunner().invoke(app, ["mapping", "check", str(path)])


def test_mapping_refuses_beckhampton_percent_text_and_its_total_row_by_row_today(
    estate: Path, tmp_path: Path
) -> None:
    shutil.copy(estate / "beckhampton" / "beckhampton_nav.csv", tmp_path / "nav.csv")
    result = _mapping_check(
        tmp_path,
        """
[[tables.returns]]
adapter = "csv"
path = "nav.csv"
columns = { date = "date", value = "fund", as_of = "date" }
constants = { entity = "BEK" }

[datasets.bek_fund]
table = "returns"
where = { entity = "BEK" }
wide_by = "entity"
""",
    )
    assert result.exit_code == 1, result.output
    assert "Row 1, column 'value': expected a number, got '1.4183%'." in result.output
    assert "Row 86, column 'date': expected a date as YYYY-MM-DD, got 'Total'." in result.output


def test_mapping_reads_one_column_of_ickworths_wide_file_and_says_ok_today(
    estate: Path, tmp_path: Path
) -> None:
    shutil.copy(estate / "ickworth" / "ickworth_returns.csv", tmp_path / "returns.csv")
    result = _mapping_check(
        tmp_path,
        """
[[tables.returns]]
adapter = "csv"
path = "returns.csv"
columns = { date = "date", value = "ICK000", as_of = "date" }
constants = { entity = "ICK" }

[datasets.ick_returns]
table = "returns"
where = { entity = "ICK" }
wide_by = "entity"
""",
    )
    assert result.exit_code == 0, result.output
    assert "ok ick_returns" in result.output and "1 columns" in result.output


@pytest.fixture
def ticker_warehouse(estate: Path, tmp_path: Path) -> Iterator[Any]:
    """ICK149 (old id) and ICK149N (new id) as long rows, in a SQLite warehouse."""
    table = _rows(estate / "ickworth" / "ickworth_returns.csv")
    old, new = table[0].index("ICK149"), table[0].index("ICK149N")
    db = tmp_path / "warehouse.db"
    with closing(sqlite3.connect(db)) as connection:
        connection.execute("CREATE TABLE r (DT TEXT, SEC TEXT, RET REAL)")
        rows = [
            (line[0], name, float(line[at]))
            for line in table[1:]
            for at, name in ((old, "ICK149"), (new, "ICK149N"))
            if line[at] != ""
        ]
        connection.executemany("INSERT INTO r VALUES (?, ?, ?)", rows)
        connection.commit()
    engine = sql.connect(f"sqlite:///{db}")
    yield engine
    engine.dispose()


def test_a_sql_mapping_joins_the_two_ids_into_one_asset(
    ticker_warehouse: Any, tmp_path: Path
) -> None:
    path = tmp_path / "join.toml"
    path.write_text(
        """
[[tables.prices]]
adapter = "sql"
source = "warehouse"
query = "SELECT DT, CASE WHEN SEC = 'ICK149N' THEN 'ICK149' ELSE SEC END AS SEC, RET FROM r"
columns = { date = "DT", instrument = "SEC", value = "RET" }
constants = { field = "total_return_usd", source = "vendor" }

[datasets.ick149]
table = "prices"
where = { field = "total_return_usd" }
wide_by = "instrument"
""",
        encoding="utf-8",
    )
    store = MappedDatasetStore(load_mapping(path, ["warehouse"]), {"warehouse": ticker_warehouse})

    joined = store.get("ick149")
    assert list(joined.columns) == ["ICK149"]
    assert len(joined.index or []) == 1826
    assert not any(isinstance(v, float) and math.isnan(v) for v in joined.columns["ICK149"])
    assert store.validate() == []
