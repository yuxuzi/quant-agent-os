import sys
from pathlib import Path

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import census_build  # type: ignore[import-not-found]  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}

# Census round 1.1d, group A (`released`): the 25 new funds through the tools a 1.0.6 user has.
# Each test states what a user sees at a fund with one of the nine new data habits. A bug or gap
# is kept true: the test passes on today's behavior and says so in its name.

import dataclasses  # noqa: E402
import datetime as dt  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
from collections.abc import Callable  # noqa: E402
from typing import Any  # noqa: E402

import census_run  # type: ignore[import-not-found]  # noqa: E402
import pytest  # noqa: E402
from census_run import Observation  # noqa: E402

from quant_agent_os.data import DirectoryDatasetStore  # noqa: E402
from quant_agent_os.runtime import ToolCall, ToolExecutor  # noqa: E402
from quant_agent_os.tools import PermissionPolicy, ToolRegistry  # noqa: E402
from quant_platform import compose  # noqa: E402

NEW = [
    "aldwincle",
    "barnack",
    "chedworth",
    "dunsford",
    "eyam",
    "fotheringhay",
    "grinton",
    "hartington",
    "ilmington",
    "kersey",
    "lavenham",
    "minstead",
    "nunney",
    "orford",
    "polperro",
    "quenington",
    "ravenglass",
    "shilstone",
    "tideswell",
    "uffington",
    "wendens",
    "yoxford",
    "zelston",
    "alfriston",
    "buckden",
]
EXACT = 1e-9  # relative error allowed between a tool's figure and the known answer
# Funds whose analyze_performance figure is the fund's own return, so no habit corrupts it.
PLAIN_PERFORMANCE = [
    "aldwincle",
    "chedworth",
    "fotheringhay",
    "kersey",
    "minstead",
    "ravenglass",
    "shilstone",
    "wendens",
    "zelston",
]


@pytest.fixture(scope="module")
def estate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("census_11d_released")
    for slug in NEW:
        census_build.build_fund(FUNDS[slug], path)
    return path


@pytest.fixture(scope="module")
def results(estate: Path) -> dict[str, dict[str, Observation]]:
    return {
        slug: {item.call: item for item in census_run.run_fund(FUNDS[slug], estate)} for slug in NEW
    }


def _known(folder: Path, slug: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((folder / slug / "known_answers.json").read_text())
    return loaded


def _executor(folder: Path) -> ToolExecutor:
    catalog = compose(policy=PermissionPolicy(), datasets=DirectoryDatasetStore(folder))
    return ToolExecutor(ToolRegistry(catalog.tools), catalog.policy)


def _warnings_with(warnings: list[str], *parts: str) -> list[str]:
    return [w for w in warnings if all(part in w for part in parts)]


def _perf(folder: Path, nav: str) -> Any:
    """analyze_performance on a NAV dataset, as a client passes it (fund against benchmark)."""
    return _executor(folder).execute(
        ToolCall(
            tool="analyze_performance",
            arguments={
                "returns": {"dataset": nav, "column": "fund"},
                "benchmark": {"dataset": nav, "column": "benchmark"},
            },
        )
    )


def _risk(folder: Path, slug: str) -> Any:
    """analyze_risk on the book's weights and the asset returns, as a client passes them."""
    return _executor(folder).execute(
        ToolCall(
            tool="analyze_risk",
            arguments={
                "portfolio_id": slug,
                "weights_ref": {"dataset": f"{slug}_weights"},
                "asset_returns": {"dataset": f"{slug}_returns"},
            },
        )
    )


def _copy_with_nav(
    estate: Path,
    slug: str,
    factory: pytest.TempPathFactory,
    transform: Callable[[list[str]], list[str]],
) -> Path:
    """A copy of one fund's folder with its NAV file rewritten by ``transform`` (the user's fix)."""
    folder = factory.mktemp(f"{slug}_by_hand")
    for path in (estate / slug).iterdir():
        if path.name == f"{slug}_nav.csv":
            lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
            (folder / path.name).write_text("".join(transform(lines)), encoding="utf-8")
        else:
            shutil.copy(path, folder / path.name)
    return folder


def _drop_title_and_source(lines: list[str]) -> list[str]:
    """Take out the two title lines above the header and the Source line below the rows."""
    return [line for i, line in enumerate(lines) if i >= 2 and not line.startswith("Source:")]


def _drop_title_only(lines: list[str]) -> list[str]:
    return [line for i, line in enumerate(lines) if i >= 2]


def _drop_total(lines: list[str]) -> list[str]:
    return [line for line in lines if not line.startswith("Total")]


def _serial_to_iso(lines: list[str]) -> list[str]:
    """Excel serial day numbers (42704) written as ISO dates, by hand."""
    out = []
    for line in lines:
        cells = line.split(",", 1)
        if cells[0].isdigit() and len(cells[0]) == 5:
            day = dt.date(1899, 12, 30) + dt.timedelta(days=int(cells[0]))
            line = ",".join([day.isoformat(), *cells[1:]])
        out.append(line)
    return out


def _percent_to_fraction(lines: list[str]) -> list[str]:
    """Percent text ("0.6089%", accounting "(0.7406%)") written as fractions, by hand."""

    def convert(cell: str) -> str:
        negative = re.fullmatch(r"\((.*)%\)", cell)
        if negative:
            return str(-float(negative.group(1)) / 100)
        if cell.endswith("%"):
            return str(float(cell[:-1]) / 100)
        return cell

    out = []
    for line in lines:
        if line.startswith("date") or "," not in line:
            out.append(line)
            continue
        cells = line.rstrip("\n").split(",")
        out.append(",".join([cells[0], *(convert(cell) for cell in cells[1:])]) + "\n")
    return out


def _divide_by_100(lines: list[str]) -> list[str]:
    """Percent units (1.5 for 1.5%) written as fractions, by hand."""
    out = []
    for line in lines:
        if line.startswith("date") or "," not in line:
            out.append(line)
            continue
        cells = line.rstrip("\n").split(",")
        out.append(",".join([cells[0], *(str(float(cell) / 100) for cell in cells[1:])]) + "\n")
    return out


def _one_row_per_date(keep: str) -> Callable[[list[str]], list[str]]:
    """Keep the first or the last of each repeated date, by hand."""

    def run(lines: list[str]) -> list[str]:
        groups: dict[str, list[str]] = {}
        for line in lines[1:]:
            if line[:4].isdigit():
                groups.setdefault(line.split(",")[0], []).append(line)
        return [lines[0]] + [rows[0] if keep == "first" else rows[-1] for rows in groups.values()]

    return run


def _isolated(
    slug: str, quirks: tuple[str, ...], factory: pytest.TempPathFactory
) -> tuple[Path, dict[str, Any]]:
    """One fund built with only the given habits: the habit's effect, alone."""
    spec = dataclasses.replace(FUNDS[slug], quirks=quirks)
    folder = factory.mktemp(f"{slug}_only")
    known = census_build.build_fund(spec, folder)
    return folder / slug, known


def _relative(got: float, want: float) -> float:
    return abs(got - want) / abs(want)


# 1. nav_levels: the NAV file holds each column's level (100 at the start), not its return.

NAV_LEVELS = ["barnack", "ilmington"]


@pytest.mark.parametrize("slug", NAV_LEVELS)
def test_nav_levels_are_named_as_levels_not_percentages_with_absurd_figures(
    results: dict[str, dict[str, Observation]], estate: Path, slug: str
) -> None:
    """Gap: status ok, and the annualized return is 1e20 or more. Release 1.0.7 (R-1): the warning
    now says the values look like levels (a NAV or a price), not percentages."""
    item = results[slug]["analyze_performance"]
    assert item.status == "ok", item.error
    assert item.figures["annualized_return"] > 1e6
    assert (
        _relative(item.figures["annualized_return"], _known(estate, slug)["annualized_return"]) > 1
    )
    assert _warnings_with(item.warnings, "look like levels (a NAV or a price", f"{slug}_nav.fund")
    assert _warnings_with(item.warnings, "convert them with pct_change")
    assert not _warnings_with(item.warnings, "look like percentages", f"{slug}_nav.fund")


def test_nav_levels_after_header_is_fixed_by_hand_are_named_as_levels(
    estate: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Quenington's levels, once its header is cleaned, still give an annualized return of 3e8
    (status ok). Release 1.0.7 (R-1): the warning names them as levels, not percentages."""
    folder = _copy_with_nav(estate, "quenington", tmp_path_factory, _drop_title_and_source)
    record = _perf(folder, "quenington_nav")
    assert record.status == "ok", record.error
    assert record.output["metrics"]["annualized_return"] > 1e6
    assert _warnings_with(record.output["warnings"], "look like levels")
    assert not _warnings_with(record.output["warnings"], "look like percentages")


# 2. paren_negatives: accounting parentheses in percent text, "(0.5300%)".


@pytest.mark.parametrize("slug", ["lavenham", "tideswell"])
def test_paren_negatives_are_refused_not_misread_and_do_not_say_percent_today(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    """Refused, not misread (holds). Gap: the message says 'is not a number' and never names
    percent text or parentheses, unlike the percent message at the positive-percent funds."""
    item = results[slug]["analyze_performance"]
    assert item.status == "error"
    assert f"Dataset '{slug}_nav' line 2, column 'fund': '(" in (item.error or "")
    assert "is not a number or a missing value." in (item.error or "")
    assert "percent" not in (item.error or "")
    assert "parenthes" not in (item.error or "")


def test_paren_negatives_at_a_percent_text_fund_name_percent_text_today(
    results: dict[str, dict[str, Observation]],
) -> None:
    """Holds: dunsford's percent text (its first value, 0.6089%, is positive) gets the 1.0.6
    percent message with the fraction fix."""
    item = results["dunsford"]["analyze_performance"]
    assert item.status == "error"
    assert "it is percent text: write it as a fraction (0.015 for 1.5%)" in (item.error or "")


# 3. excel_serial_dates: the NAV file's dates are Excel serial numbers (42704).


@pytest.mark.parametrize("slug", ["eyam", "uffington"])
def test_serial_date_nav_is_listed_with_no_frequency_and_no_warning_today(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    """Gap: list_datasets lists the NAV with no periods per year and no warning that its dates
    are unreadable."""
    listed = results[slug]["list_datasets"]
    assert f"{slug}_nav" in listed.figures
    assert listed.figures[f"{slug}_nav"] is None
    assert not _warnings_with(listed.warnings, f"{slug}_nav")


@pytest.mark.parametrize("slug", ["eyam", "uffington"])
def test_serial_date_nav_analysis_says_no_frequency_not_serial_dates_today(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    """Gap: the refusal says the dates show no frequency; it never names the serial numbers."""
    item = results[slug]["analyze_performance"]
    assert item.status == "error"
    assert "The dates do not show a frequency; pass periods_per_year" in (item.error or "")
    assert not re.search(r"\b4[0-9]{4}\b", item.error or "")


def test_serial_date_tear_sheet_names_the_value_today(
    results: dict[str, dict[str, Observation]],
) -> None:
    """Holds: the tear sheet names the value and the fix (write ISO dates)."""
    item = results["eyam"]["tear_sheet"]
    assert item.status == "error"
    assert "'42704' is not an ISO date; write dates as YYYY-MM-DD" in (item.error or "")


def test_serial_dates_converted_by_hand_and_percent_units_give_the_known_answers(
    estate: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Holds: eyam's dates made ISO and its percent units divided by 100 give the known answer."""
    folder = _copy_with_nav(
        estate,
        "eyam",
        tmp_path_factory,
        lambda lines: _divide_by_100(_serial_to_iso(lines)),
    )
    record = _perf(folder, "eyam_nav")
    assert record.status == "ok", record.error
    known = _known(estate, "eyam")
    assert (
        _relative(record.output["metrics"]["annualized_return"], known["annualized_return"]) < EXACT
    )


def test_serial_dates_fixed_but_percent_units_are_refused_with_the_fix_today(
    estate: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Holds: eyam with ISO dates but percent units is refused at the first value, and the
    message names the value and the fix."""
    folder = _copy_with_nav(estate, "eyam", tmp_path_factory, _serial_to_iso)
    record = _perf(folder, "eyam_nav")
    assert record.status == "error"
    assert "the series looks like percentages" in (record.error or "")
    assert "give them as fractions" in (record.error or "")


# 4. header_notes: two title lines above the header, a Source line below the rows.


@pytest.mark.parametrize("slug", ["grinton", "orford", "quenington", "alfriston"])
def test_header_notes_are_refused_at_line_2_with_a_cell_count_today(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    """Gap: the refusal names line 2 and 'has 2 cells, not 1'. It does not say that line is a
    title above the header, or name the header."""
    item = results[slug]["analyze_performance"]
    assert item.status == "error"
    assert f"Dataset '{slug}_nav' line 2 has 2 cells, not 1." in (item.error or "")
    assert "title" not in (item.error or "").lower()
    assert "header" not in (item.error or "").lower()


def test_header_notes_source_line_is_refused_at_a_row_number_today(
    estate: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Gap: with the title lines removed, the Source footer is refused as 'line N has 1 cells,
    not 3', a row number the user must find; the message does not name the footer."""
    folder = _copy_with_nav(estate, "orford", tmp_path_factory, _drop_title_only)
    record = _perf(folder, "orford_nav")
    assert record.status == "error"
    assert re.search(r"Dataset 'orford_nav' line \d+ has 1 cells, not 3\.", record.error or "")
    assert "Source" not in (record.error or "")


def test_header_notes_removed_by_hand_name_percent_text_at_grinton_today(
    estate: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Holds: once the title and Source lines are gone, grinton's percent text gets the 1.0.6
    percent message."""
    folder = _copy_with_nav(estate, "grinton", tmp_path_factory, _drop_title_and_source)
    record = _perf(folder, "grinton_nav")
    assert record.status == "error"
    assert "it is percent text: write it as a fraction (0.015 for 1.5%)" in (record.error or "")


def test_header_notes_removed_and_percent_fixed_by_hand_give_grinton_known_answers(
    estate: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Holds to the rounding of the four-decimal percent text (relative error under 1e-4)."""
    folder = _copy_with_nav(
        estate,
        "grinton",
        tmp_path_factory,
        lambda lines: _percent_to_fraction(_drop_title_and_source(lines)),
    )
    record = _perf(folder, "grinton_nav")
    assert record.status == "ok", record.error
    known = _known(estate, "grinton")
    got = record.output["metrics"]["annualized_return"]
    assert _relative(got, known["annualized_return"]) < 1e-4


# 5. restated_row: the NAV file repeats one date, a wrong value then the restatement.


@pytest.mark.parametrize("slug", ["hartington", "buckden"])
def test_repeated_date_nav_is_refused_without_naming_the_date_today(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    """Gap: the refusal says the index repeats; it names no date and no line, so the user cannot
    see which row is the restatement."""
    item = results[slug]["analyze_performance"]
    assert item.status == "error"
    assert item.error is not None
    assert "repeats index values; it needs one row per date" in item.error
    assert not re.search(r"\d{4}-\d{2}-\d{2}", item.error)
    assert "line" not in item.error


def test_repeated_date_with_header_fixed_by_hand_is_refused_with_no_date_today(
    estate: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Gap: orford's restated row, once its header is cleaned, is refused the same way."""
    folder = _copy_with_nav(estate, "orford", tmp_path_factory, _drop_title_and_source)
    record = _perf(folder, "orford_nav")
    assert record.status == "error"
    assert "repeats index values; it needs one row per date" in (record.error or "")
    assert not re.search(r"\d{4}-\d{2}-\d{2}", record.error or "")


def test_repeated_date_kept_first_is_a_silent_wrong_figure_today(
    estate: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Gap: keeping the first (wrong) row of hartington's repeated date gives an annualized return
    about 4% off the known answer, with status ok and no warning. Keeping the last (the
    restatement) gives the known answer exactly."""
    known = _known(estate, "hartington")["annualized_return"]
    first = _copy_with_nav(estate, "hartington", tmp_path_factory, _one_row_per_date("first"))
    record = _perf(first, "hartington_nav")
    assert record.status == "ok", record.error
    assert not record.output.get("warnings")
    assert _relative(record.output["metrics"]["annualized_return"], known) > 0.01

    last = _copy_with_nav(estate, "hartington", tmp_path_factory, _one_row_per_date("last"))
    record = _perf(last, "hartington_nav")
    assert record.status == "ok", record.error
    assert _relative(record.output["metrics"]["annualized_return"], known) < EXACT


# 6. reverse_split: a 1-for-10 reverse split filed unadjusted, about +900% in one bar.


@pytest.mark.parametrize(
    ("slug", "asset", "size"),
    [("chedworth", "CHE002", "888.97%"), ("wendens", "WEN002", "906.89%")],
)
def test_reverse_split_is_named_as_a_reverse_split(
    results: dict[str, dict[str, Observation]], slug: str, asset: str, size: str
) -> None:
    """Release 1.0.7 (R-6): the risk warning names the asset and the +900% bar as the size of a
    1-for-10 reverse split, not as a percent among fractions."""
    item = results[slug]["analyze_risk"]
    assert item.status == "ok", item.error
    named = _warnings_with(
        item.warnings, asset, size, "more than 40 robust standard deviations", "1-for-10 reverse"
    )
    assert named
    assert not any("percent among fractions" in w for w in item.warnings)


@pytest.mark.parametrize("slug", ["chedworth", "wendens"])
def test_reverse_split_alone_moves_the_risk_volatility_by_a_fifth_today(
    estate: Path, tmp_path_factory: pytest.TempPathFactory, slug: str
) -> None:
    """Gap: with only the reverse split, the book's volatility is about 22-25% over the known
    answer, and the risk call still returns status ok."""
    folder, known = _isolated(slug, ("reverse_split",), tmp_path_factory)
    record = _risk(folder, slug)
    assert record.status == "ok", record.error
    error = _relative(record.output["volatility"], known["portfolio_volatility"])
    assert error > 0.15


# 7. holiday_zeros: Tokyo's fixed holidays return exactly 0.0; these zeros are true.


@pytest.mark.parametrize("slug", ["chedworth", "kersey"])
def test_holiday_zeros_are_not_named_as_carried_forward_prices(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    """Release 1.0.7 (R-7): the true holiday zeros, on dates when the Tokyo assets are all zero
    together, are a market closure and are no longer called carried-forward prices."""
    item = results[slug]["analyze_risk"]
    assert item.status == "ok", item.error
    assert not _warnings_with(item.warnings, "carried-forward prices")
    assert not _warnings_with(item.warnings, "exact zero")


def test_holiday_zeros_alone_keep_the_risk_figure_exact_and_are_not_warned_about(
    estate: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """The figure stays exact (holds). Release 1.0.7 (R-7): the false alarm beside it is gone."""
    folder, known = _isolated("chedworth", ("holiday_zeros",), tmp_path_factory)
    record = _risk(folder, "chedworth")
    assert record.status == "ok", record.error
    assert _relative(record.output["volatility"], known["portfolio_volatility"]) < EXACT
    assert not _warnings_with(record.output["warnings"], "carried-forward prices")


def test_holiday_zeros_leave_the_real_stale_run_at_shilstone_named(
    results: dict[str, dict[str, Observation]],
) -> None:
    """Release 1.0.7 (R-7): shilstone's first asset has a real stale run of 78 periods. The
    warning used to count its 132 zeros, holiday zeros included; now the 54 holiday zeros that
    sit in short runs are left out, and the 78 of the stale run are counted."""
    item = results["shilstone"]["analyze_risk"]
    assert item.status == "ok", item.error
    assert _warnings_with(item.warnings, "SHI000 (78 of 1566 exact zero, longest run 78)")


# 8. ticker habits: an identifier change puts the newest id in the weights file, and the older
#    ids in the returns file. Risk drops the newest id and names it.


@pytest.mark.parametrize(
    ("slug", "newest"),
    [
        ("aldwincle", "ALD039NN"),
        ("zelston", "ZEL039NN"),
        ("fotheringhay", "FOT046N"),
        ("kersey", "KER044N"),
        ("wendens", "WEN041N"),
        ("ravenglass", "RAV032N"),
    ],
)
def test_newest_id_is_left_out_of_risk_with_its_weight_named_today(
    results: dict[str, dict[str, Observation]], slug: str, newest: str
) -> None:
    """Gap: the weight of the newest id is dropped from the book, and the warning names the id
    and its weight, but never says that a ticker changed or was joined to the old id."""
    item = results[slug]["analyze_risk"]
    assert item.status == "ok", item.error
    assert _warnings_with(item.warnings, "Left out", newest, "is not in the risk figures")
    assert not any(
        word in w.lower() for w in item.warnings for word in ("ticker", "renamed", "identifier")
    )


def test_ticker_chain_alone_understates_the_book_today(
    estate: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Gap: zelston with only its ticker chain. The newest id's 3% weight is dropped: the
    volatility is about 3% under the known answer and gross exposure about 0.97."""
    folder, known = _isolated("zelston", ("ticker_chain",), tmp_path_factory)
    record = _risk(folder, "zelston")
    assert record.status == "ok", record.error
    assert _relative(record.output["volatility"], known["portfolio_volatility"]) > 0.01
    assert record.output["gross_exposure"] < 0.99


def test_ticker_overlap_alone_drops_the_new_id_today(
    estate: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Gap: fotheringhay with only its ticker overlap. Both ids carry the return for three
    periods, and the new id's weight is still dropped from the book."""
    folder, known = _isolated("fotheringhay", ("ticker_overlap",), tmp_path_factory)
    record = _risk(folder, "fotheringhay")
    assert record.status == "ok", record.error
    assert _relative(record.output["volatility"], known["portfolio_volatility"]) > 0.01
    assert record.output["gross_exposure"] < 0.99
    assert _warnings_with(record.output["warnings"], "Left out", "FOT046N")


def test_ticker_chain_old_ids_are_called_delisted_and_lose_30_percent_today(
    results: dict[str, dict[str, Observation]],
) -> None:
    """Gap, high: aldwincle's old ids (ALD039, ALD039N) are blank after their change, so the
    signal and backtest treat them as delisted, each with a -30% loss. The warning does not say
    that a ticker changed."""
    for call in ("analyze_signal", "run_backtest"):
        item = results["aldwincle"][call]
        assert item.status == "ok", item.error
        named = _warnings_with(item.warnings, "Returns stop before the last date", "ALD039N")
        assert named, call
        assert "delisted and earns -30% once" in named[0]
        assert not any("ticker" in w.lower() for w in item.warnings)


def test_one_outlier_cell_refuses_the_whole_risk_book_today(
    results: dict[str, dict[str, Observation]],
) -> None:
    """Gap, low: polperro's one 100x cell (POL010, period 732) refuses the whole risk call with
    the cell named, but the message says 'the series looks like percentages'."""
    item = results["polperro"]["analyze_risk"]
    assert item.status == "error"
    assert "'POL010' has -1.53644 at period 732" in (item.error or "")
    assert "the series looks like percentages" in (item.error or "")


# 9. Holds: zero_for_missing, percent text, percent units.


@pytest.mark.parametrize("slug", ["fotheringhay", "zelston"])
def test_zero_for_missing_is_named_as_scattered_exact_zeros_holds(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    item = results[slug]["analyze_risk"]
    assert item.status == "ok", item.error
    assert _warnings_with(item.warnings, "scattered exact zero returns")


@pytest.mark.parametrize("slug", ["alfriston"])
def test_percent_units_after_header_are_refused_with_the_fix_holds(
    estate: Path, tmp_path_factory: pytest.TempPathFactory, slug: str
) -> None:
    folder = _copy_with_nav(estate, slug, tmp_path_factory, _drop_title_and_source)
    record = _perf(folder, f"{slug}_nav")
    assert record.status == "error"
    assert "the series looks like percentages" in (record.error or "")


# 10. Figures: the fund's own return matches the known answers at every plain fund.


@pytest.mark.parametrize("slug", PLAIN_PERFORMANCE)
def test_fund_return_matches_the_known_answers_exactly_holds(
    results: dict[str, dict[str, Observation]], estate: Path, slug: str
) -> None:
    item = results[slug]["analyze_performance"]
    assert item.status == "ok", item.error
    errors = census_run.compare(item, _known(estate, slug))
    assert max(errors.values()) < EXACT, errors


# 11. text_column: the holdings file carries a sector name per asset.


def test_text_column_holdings_are_not_listed_and_called_not_a_number_today(
    results: dict[str, dict[str, Observation]],
) -> None:
    """Gap, low: yoxford's holdings file (a sector text column) is not listed, and the reason is
    'is not a number', which is wrong for a sector name."""
    listed = results["yoxford"]["list_datasets"]
    assert "yoxford_holdings" not in listed.figures
    named = _warnings_with(
        listed.warnings, "yoxford_holdings", "column 'sector'", "'Energy' is not a number"
    )
    assert named
