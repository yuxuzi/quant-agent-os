import sys
from pathlib import Path

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402

# Round 1.1b ran at the first 50 funds; round 1.1c's 25 are in findings-11c/.
FUNDS = {spec.slug: spec for spec in census_build.load_funds()[:50]}

# Group A (released): what a 1.0.4 user sees at the census's second 25 funds, and the mapping file.
import csv  # noqa: E402
import json  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
from collections.abc import Callable  # noqa: E402
from datetime import date, timedelta  # noqa: E402
from typing import Any  # noqa: E402

import census_run  # type: ignore[import-not-found]  # noqa: E402
import pytest  # noqa: E402
from census_run import Observation  # noqa: E402

from quant_agent_os.data import DirectoryDatasetStore  # noqa: E402
from quant_agent_os.runtime import ToolExecutor  # noqa: E402
from quant_agent_os.tools import PermissionPolicy, ToolRegistry  # noqa: E402
from quant_platform import cli, compose  # noqa: E402

EXACT = 1e-9  # relative error allowed between a tool's figure and the known answer
NEW = list(FUNDS)[25:]  # ashcombe to zetland, in funds.toml order
BUILT = [*NEW, "ulverston"]  # ulverston is the daily percent-units fund, for comparison
# Funds with no round 1.1b habit (outlier, day_first_dates, delisting, duplicate_column).
PLAIN = [
    "ashcombe",
    "bellmoor",
    "cranleigh",
    "elmstead",
    "fenwick",
    "gorsebrook",
    "inglewood",
    "netherby",
    "orrington",
    "penhallow",
    "quarrington",
    "upwood",
    "vellacott",
    "westleigh",
    "yelverton",
]


@pytest.fixture(scope="module")
def estate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("census_11b_released")
    for slug in BUILT:
        census_build.build_fund(FUNDS[slug], path)
    return path


@pytest.fixture(scope="module")
def observed(estate: Path) -> dict[str, dict[str, Observation]]:
    return {
        slug: {item.call: item for item in census_run.run_fund(FUNDS[slug], estate)}
        for slug in BUILT
    }


def _known(estate: Path, slug: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((estate / slug / "known_answers.json").read_text())
    return loaded


def _executor(folder: Path) -> ToolExecutor:
    catalog = compose(policy=PermissionPolicy(), datasets=DirectoryDatasetStore(folder))
    return ToolExecutor(ToolRegistry(catalog.tools), catalog.policy)


def _risk(folder: Path, slug: str, **options: Any) -> Observation:
    return census_run._call(
        _executor(folder),
        slug,
        "analyze_risk",
        portfolio_id=slug,
        weights_ref={"dataset": f"{slug}_weights"},
        asset_returns={"dataset": f"{slug}_returns"},
        **options,
    )


def _performance(folder: Path, slug: str, **options: Any) -> Observation:
    return census_run._call(
        _executor(folder),
        slug,
        "analyze_performance",
        returns={"dataset": f"{slug}_nav", "column": "fund"},
        benchmark={"dataset": f"{slug}_nav", "column": "benchmark"},
        **options,
    )


def _edited_copy(
    estate: Path, tmp_path: Path, slug: str, column: str, row_date: str, edit: Callable[[str], str]
) -> Path:
    """A copy of one fund's folder with one returns cell edited; the census files stay as built."""
    folder = tmp_path / slug
    shutil.copytree(estate / slug, folder)
    path = folder / f"{slug}_returns.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    index = rows[0].index(column)
    for row in rows[1:]:
        if row[0] == row_date:
            row[index] = edit(row[index])
    with path.open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(rows)
    return folder


def _blank_last_print(path: Path) -> set[str]:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    return {name for name, value in zip(rows[0][1:], rows[-1][1:], strict=False) if value == ""}


def test_the_second_25_are_the_last_25_of_the_census() -> None:
    assert len(FUNDS) == 50
    assert NEW[0] == "ashcombe" and NEW[-1] == "zetland" and len(NEW) == 25


# Habit 1: outlier (a return 100 times too large).


def test_outlier_at_dovercourt_is_refused_by_risk_and_names_the_asset_not_the_date(
    observed: dict[str, dict[str, Observation]],
) -> None:
    item = observed["dovercourt"]["analyze_risk"]
    assert item.status == "error"
    assert "DOV030" in (item.error or "") and "above -1" in (item.error or "")
    assert "2024-05-30" not in (item.error or "")  # the date is not given


@pytest.mark.parametrize(
    ("slug", "asset", "day", "value"),
    [
        ("dovercourt", "DOV030", "2024-05-30", "-1.5709"),
        ("redhill", "RED007", "2025-05-31", "-3.47968"),
    ],
)
def test_outlier_is_refused_by_signal_naming_its_asset_and_date(
    observed: dict[str, dict[str, Observation]], slug: str, asset: str, day: str, value: str
) -> None:
    item = observed[slug]["analyze_signal"]
    assert item.status == "error"
    assert f"'{slug}_returns' must be above -1" in (item.error or "")
    assert f"'{asset}' has {value} on {day}" in (item.error or "")
    # One cell far outside the rest of the series: named as a typo, not as percentages (1.0.7).
    assert "that one value is far outside the rest of the series: a typo" in (item.error or "")
    assert "give them as fractions" not in (item.error or "")


def test_outlier_at_redhill_is_named_in_risk_only_as_a_missing_series_today(
    observed: dict[str, dict[str, Observation]],
) -> None:
    item = observed["redhill"]["analyze_risk"]
    assert item.status == "ok"
    (warning,) = [w for w in item.warnings if "RED007" in w]
    # RED007 is named among the series with missing rows; the -348% print is not called an outlier.
    assert warning.startswith("Left out rows where any of 15 series is missing")
    assert not any(word in warning.lower() for word in ("outlier", "mistyped", "100 times"))


def test_outlier_at_redhill_leaves_risk_unchanged_only_because_its_row_is_dropped_today(
    estate: Path, observed: dict[str, dict[str, Observation]], tmp_path: Path
) -> None:
    fixed = _edited_copy(
        estate, tmp_path, "redhill", "RED007", "2025-05-31", lambda cell: str(float(cell) / 100)
    )
    as_built = observed["redhill"]["analyze_risk"].figures["volatility"]
    corrected = _risk(fixed, "redhill")
    assert corrected.status == "ok"
    assert corrected.figures["volatility"] == pytest.approx(as_built, abs=1e-12)
    assert "Left out rows" in " ".join(observed["redhill"]["analyze_risk"].warnings)


def test_outlier_at_hartsdown_is_named_in_every_call(
    observed: dict[str, dict[str, Observation]],
) -> None:
    """Fixed in 1.0.5 (R-10, L-4): before, every call passed with no warning."""
    for call in ("analyze_risk", "analyze_signal", "run_backtest"):
        item = observed["hartsdown"][call]
        assert item.status == "ok", (call, item.error)
        (named,) = [w for w in item.warnings if w.startswith("HAR040 has 1 return(s) more than")]
        assert "-49.51% on 2024-11-26 is the size of an unadjusted 2-for-1 split" in named, (
            call,
            named,
        )


def test_outlier_at_hartsdown_moves_risk_volatility_away_from_the_fund_figure_today(
    estate: Path, observed: dict[str, dict[str, Observation]], tmp_path: Path
) -> None:
    fixed = _edited_copy(
        estate, tmp_path, "hartsdown", "HAR040", "2024-11-26", lambda cell: str(float(cell) / 100)
    )
    as_built = observed["hartsdown"]["analyze_risk"].figures["volatility"]
    corrected = _risk(fixed, "hartsdown").figures["volatility"]
    fund_vol = _known(estate, "hartsdown")["annualized_volatility"]
    # The fund's own return is clean (the NAV agrees with the corrected risk figure), so the
    # risk figure carries the 100-times return: a silent error of about 1.5 parts in 10,000.
    assert corrected == pytest.approx(fund_vol, rel=1e-9)
    assert abs(as_built - corrected) / corrected == pytest.approx(1.5e-4, rel=0.05)


# Habit 2: day-first dates.


@pytest.mark.parametrize(("slug", "periods"), [("juniper", 252), ("selworthy", 12)])
def test_day_first_nav_is_inferred_from_its_day_first_dates(
    estate: Path, observed: dict[str, dict[str, Observation]], slug: str, periods: int
) -> None:
    inferred = observed[slug]["analyze_performance"]
    assert inferred.status == "ok", inferred.error
    errors = census_run.compare(inferred, _known(estate, slug))
    assert max(errors.values()) < EXACT, errors  # the figures are right with no frequency given
    told = _performance(estate / slug, slug, periods_per_year=periods)
    assert told.figures == inferred.figures


def test_day_first_nav_is_listed_with_its_frequency(
    observed: dict[str, dict[str, Observation]],
) -> None:
    listed = observed["juniper"]["list_datasets"]
    assert listed.status == "ok" and "juniper_nav" in listed.figures
    assert listed.figures["juniper_nav"] == 252


def test_day_first_dates_reach_the_tear_sheet_through_parse_dates(
    observed: dict[str, dict[str, Observation]],
) -> None:
    """Since 1.0.5 (R-3), census_run._report reads the NAV's dates with Quant Toolbox's
    `parse_dates`, which reads a column written day first."""
    assert observed["juniper"]["tear_sheet"].status == "ok"
    assert observed["selworthy"]["tear_sheet"].status == "ok"


# Habit 3: delisting (an asset loses 100% and is blank after).


@pytest.mark.parametrize(
    ("slug", "asset", "day"),
    [("kelsall", "KEL029", "2025-03-31"), ("moorcroft", "MOO027", "2024-08-31")],
)
def test_a_total_loss_is_left_out_naming_the_total_loss_and_its_date(
    observed: dict[str, dict[str, Observation]], slug: str, asset: str, day: str
) -> None:
    item = observed[slug]["analyze_risk"]
    assert item.status == "ok", item.error
    left_out = [w for w in item.warnings if asset in w]
    assert len(left_out) == 1 and "fewer than 90% of the dates" in left_out[0]
    assert f"{asset}: its last return is a total loss (-100%) on {day}." in left_out[0]


def test_a_total_loss_in_a_complete_column_is_refused_naming_the_asset_and_period(
    tmp_path: Path,
) -> None:
    rng = random.Random(7)
    start = date(2024, 1, 1)
    days = [(start + timedelta(days=i)).isoformat() for i in range(120)]
    names = ["AAA", "BBB", "CCC"]
    with (tmp_path / "book_returns.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", *names])
        for index, day in enumerate(days):
            values = [f"{rng.gauss(0.0005, 0.01):.8f}" for _ in names]
            if index == 60:
                values[2] = "-1.0"  # CCC loses everything, and is not blank afterwards
            writer.writerow([day, *values])
    (tmp_path / "book_weights.csv").write_text(
        "date,AAA,BBB,CCC\n" + f"{days[0]},0.4,0.4,0.2\n", encoding="utf-8"
    )
    refused = census_run._call(
        _executor(tmp_path),
        "book",
        "analyze_risk",
        portfolio_id="book",
        weights_ref={"dataset": "book_weights"},
        asset_returns={"dataset": "book_returns"},
        periods_per_year=252,
    )
    assert refused.status == "error"
    assert "above -1" in (refused.error or "") and "CCC" in (refused.error or "")
    assert "'CCC' has -1 at period 61" in (refused.error or "")  # row 61: index 60
    assert "a total loss of 100%" in (refused.error or "")


# Habit 4: duplicate_column (the returns file repeats its first asset's column at the end).


@pytest.mark.parametrize(("slug", "column"), [("langridge", "LAN000"), ("zetland", "ZET000")])
def test_a_duplicated_column_is_refused_by_risk_naming_the_repeated_column(
    observed: dict[str, dict[str, Observation]], slug: str, column: str
) -> None:
    item = observed[slug]["analyze_risk"]
    assert item.status == "error"
    assert (
        f"Dataset '{slug}_returns' needs a unique, non-empty name per column "
        f"(repeated: '{column}')." in (item.error or "")
    )
    assert item.figures.get("periods") is None


def test_a_duplicated_column_hides_the_returns_dataset_from_the_listing_today(
    observed: dict[str, dict[str, Observation]],
) -> None:
    listed = observed["langridge"]["list_datasets"]
    assert any(
        "Not listed, since it cannot be read: Dataset 'langridge_returns'" in w
        for w in listed.warnings
    )


# Percent units.


def test_ulverston_daily_percent_returns_are_warned_yet_its_figures_are_wrong_today(
    observed: dict[str, dict[str, Observation]], estate: Path
) -> None:
    item = observed["ulverston"]["analyze_performance"]
    assert item.status == "ok"
    assert any("look like percentages" in w for w in item.warnings)
    # The warning says the results would be wrong; they are returned all the same.
    assert item.figures["annualized_return"] > 1
    assert _known(estate, "ulverston")["annualized_return"] < 0.1


def test_penhallow_monthly_percent_returns_are_refused_naming_the_return_and_the_percent_hint(
    observed: dict[str, dict[str, Observation]],
) -> None:
    item = observed["penhallow"]["analyze_performance"]
    assert item.status == "error"
    assert "above -1 (a loss of more than 100%)" in (item.error or "")
    assert "return 16 is -1.34563" in (item.error or "")
    assert "looks like percentages" in (item.error or "")
    assert "give them as fractions, 0.01 for 1%" in (item.error or "")


def test_penhallow_tear_sheet_refuses_impossible_percent_scaled_returns(
    observed: dict[str, dict[str, Observation]],
) -> None:
    """An impossible NAV return is refused, with the percent-units diagnosis preserved."""
    item = observed["penhallow"]["tear_sheet"]
    assert item.status == "error"
    assert "below -100%" in (item.error or "")
    assert "look like percentages" in (item.error or "")


# Figures at the fifteen funds with no round 1.1b habit.


def test_plain_funds_performance_matches_the_known_answers_or_is_refused_by_name(
    estate: Path, observed: dict[str, dict[str, Observation]]
) -> None:
    refused = {"penhallow", "vellacott"}
    for slug in PLAIN:
        item = observed[slug]["analyze_performance"]
        if slug in refused:
            assert item.status == "error", slug
            continue
        assert item.status == "ok", (slug, item.error)
        errors = census_run.compare(item, _known(estate, slug))
        assert max(errors.values()) < EXACT, (slug, errors)


def test_plain_funds_risk_matches_the_known_answers_unless_a_left_out_asset_is_warned(
    estate: Path, observed: dict[str, dict[str, Observation]]
) -> None:
    for slug in PLAIN:
        if slug in ("yelverton", "vellacott", "penhallow"):
            continue  # checked by the tests that name their own refusals
        item = observed[slug]["analyze_risk"]
        assert item.status == "ok", (slug, item.error)
        left = [w for w in item.warnings if "Left out 1 assets" in w or "Left out 2 assets" in w]
        if not left:
            errors = census_run.compare(item, _known(estate, slug))
            assert max(errors.values(), default=0.0) < EXACT, (slug, errors)


@pytest.mark.parametrize("slug", ["elmstead", "fenwick", "inglewood", "upwood"])
def test_a_left_out_asset_moves_the_exposure_by_exactly_its_warned_weight_today(
    estate: Path, observed: dict[str, dict[str, Observation]], slug: str
) -> None:
    item = observed[slug]["analyze_risk"]
    (warning,) = [w for w in item.warnings if w.startswith("Left out")]
    weight = float(re.search(r"weight of ([\d.]+)%", warning).group(1)) / 100  # type: ignore[union-attr]
    errors = census_run.compare(item, _known(estate, slug))
    assert errors["gross_exposure"] == pytest.approx(weight, abs=1e-4)


def test_yelverton_risk_reads_its_frequency_from_every_date_and_says_how_few_are_used(
    observed: dict[str, dict[str, Observation]],
) -> None:
    """1.0.6 (R-20, census 1.1c R-14): before, the frequency was read from the 85 dates kept."""
    item = observed["yelverton"]["analyze_risk"]
    assert item.status == "ok", item.error
    assert item.figures["periods"] == 85
    assert any(
        w.startswith("Only 85 of 1044 dates have a value in every series used")
        for w in item.warnings
    )


def test_yelverton_risk_keeps_every_date_when_missing_returns_count_as_flat_days(
    estate: Path, observed: dict[str, dict[str, Observation]]
) -> None:
    """Fixed in 1.1 (R-21): before, risk used 85 of 1044 dates, dropping every row where any of 120
    series was missing, and there was no other choice. That stays the default, now named."""
    dropped = _risk(estate / "yelverton", "yelverton", periods_per_year=252)
    assert dropped.status == "ok", dropped.error
    assert dropped.figures["periods"] == 85
    assert any("missing='zero'" in w for w in dropped.warnings)
    kept = _risk(estate / "yelverton", "yelverton", periods_per_year=252, missing="zero")
    assert kept.status == "ok", kept.error
    assert kept.figures["periods"] == 1044
    (note,) = [w for w in kept.warnings if w.startswith("Counted")]
    assert "as 0, flat days" in note and "risk is understated" in note
    with (estate / "yelverton" / "yelverton_returns.csv").open(encoding="utf-8") as handle:
        assert sum(1 for _ in csv.reader(handle)) == 1045  # header and 1044 dates


def test_a_missing_last_print_is_a_late_report_not_a_delisting_at_yelverton(
    estate: Path, observed: dict[str, dict[str, Observation]]
) -> None:
    """Fixed for 1.1 (C-8): before, each blank last print was 'treated as delisted' at -30%."""
    item = observed["yelverton"]["analyze_signal"]
    assert item.status == "ok", item.error
    assert not [w for w in item.warnings if "treated as delisted" in w]
    (warning,) = [w for w in item.warnings if "a late report" in w]
    named = set(re.search(r"\(([^)]*)\)", warning).group(1).split(", "))  # type: ignore[union-attr]
    blank_last = _blank_last_print(estate / "yelverton" / "yelverton_returns.csv")
    assert named == blank_last and len(named) == 6
    assert "not a delisting" in warning


def test_a_real_crash_is_asked_about_as_a_real_move_in_the_tear_sheet(
    observed: dict[str, dict[str, Observation]],
) -> None:
    """Fixed in 1.0.5 (R-18): before, "check for a mistyped value" alone."""
    warnings = observed["fenwick"]["tear_sheet"].warnings
    crashes = [w for w in warnings if "4 value(s) more than 10 median" in w]
    assert crashes
    assert all("check each is a real move (a crash, a default, a deal)" in w for w in crashes)


# Step 4: a mapping file for three folders, checked and previewed as test_mapping_preview does.
# `qaos mapping` came with 1.1, so these skip on a 1.0.x branch.
_NO_MAPPING_COMMAND = pytest.mark.skipif(
    "mapping" not in {group.name for group in cli.app.registered_groups},
    reason="qaos mapping is a 1.1 command",
)


def _mapping(folder: Path, text: str) -> Path:
    path = folder / "mapping.toml"
    path.write_text(text, encoding="utf-8")
    return path


def _long_csv(source: Path, target: Path, instrument: str, value_column: str) -> None:
    with source.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "instrument", "value"])
        for row in rows:
            writer.writerow([row["date"], instrument, row[value_column]])


_PRICES = """
[[tables.prices]]
adapter = "csv"
path = "{file}"
columns = {{ date = "date", instrument = "instrument", value = "value" }}
constants = {{ field = "close", source = "vendor" }}

[datasets.{name}]
table = "prices"
where = {{ field = "close" }}
wide_by = "instrument"
"""


@_NO_MAPPING_COMMAND
def test_the_mapping_serves_juniper_day_first_dates_by_its_date_format(
    estate: Path, tmp_path: Path
) -> None:
    """Fixed in 1.1 (R-4): before, no mapping key said the dates were day-first, so the table was
    refused ("expected a date as YYYY-MM-DD, got '30/11/2018'")."""
    from typer.testing import CliRunner

    from quant_platform.cli import app

    _long_csv(estate / "juniper" / "juniper_nav.csv", tmp_path / "nav.csv", "fund", "fund")
    mapping = _PRICES.format(file="nav.csv", name="juniper_px")
    day_first = mapping.replace('path = "nav.csv"', 'path = "nav.csv"\ndate_format = "%d/%m/%Y"')
    path = _mapping(tmp_path, day_first)
    checked = CliRunner().invoke(app, ["mapping", "check", str(path)])
    assert checked.exit_code == 0, checked.output
    previewed = CliRunner().invoke(app, ["mapping", "preview", str(path), "juniper_px"])
    assert previewed.exit_code == 0 and "2018-11-30" in previewed.output, previewed.output

    month_first = mapping.replace('path = "nav.csv"', 'path = "nav.csv"\ndate_format = "%m/%d/%Y"')
    refused = CliRunner().invoke(app, ["mapping", "check", str(_mapping(tmp_path, month_first))])
    assert refused.exit_code == 1
    assert "'30/11/2018' does not match date_format '%m/%d/%Y'" in refused.output


@_NO_MAPPING_COMMAND
def test_the_mapping_serves_kelsall_quarterly_nav_with_iso_dates(
    estate: Path, tmp_path: Path
) -> None:
    from typer.testing import CliRunner

    from quant_platform.cli import app

    _long_csv(estate / "kelsall" / "kelsall_nav.csv", tmp_path / "nav.csv", "fund", "fund")
    path = _mapping(tmp_path, _PRICES.format(file="nav.csv", name="kelsall_px"))
    checked = CliRunner().invoke(app, ["mapping", "check", str(path)])
    assert checked.exit_code == 0, checked.output
    assert "ok kelsall_px" in checked.output
    previewed = CliRunner().invoke(
        app, ["mapping", "preview", str(path), "kelsall_px", "--rows", "2"]
    )
    assert previewed.exit_code == 0, previewed.output
    assert "2019-12-31" in previewed.output


@_NO_MAPPING_COMMAND
def test_the_mapping_serves_trevose_weights_from_the_weights_table(
    estate: Path, tmp_path: Path
) -> None:
    """Fixed in 1.1 (R-5): before, the mapping had no weights table ("No standard table
    'weights'"), so a fund's weights column could not reach weights_ref."""
    from typer.testing import CliRunner

    from quant_platform import MappedDatasetStore, load_mapping
    from quant_platform.cli import app

    shutil.copy(estate / "trevose" / "trevose_weights.csv", tmp_path / "weights.csv")
    header = (tmp_path / "weights.csv").read_text().splitlines()[0].split(",")
    path = _mapping(
        tmp_path,
        f"""
[[tables.weights]]
adapter = "csv"
path = "weights.csv"
columns = {{ instrument = "{header[0]}", weight = "{header[1]}" }}

[datasets.trevose_weights]
table = "weights"
index = "instrument"
values = ["weight"]
""",
    )
    checked = CliRunner().invoke(app, ["mapping", "check", str(path)])
    assert checked.exit_code == 0, checked.output
    served = MappedDatasetStore(load_mapping(path)).get("trevose_weights")
    assert served.dates is None and served.index[:2] == ["TRE000", "TRE001"]
    assert list(served.columns) == ["weight"]
