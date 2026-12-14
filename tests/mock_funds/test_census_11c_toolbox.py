import sys
from pathlib import Path

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}

import time  # noqa: E402
from typing import Any  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from quant_toolbox._zeros import SCATTERED_SHARE  # noqa: E402
from quant_toolbox.data import infer_frequency, parse_dates  # noqa: E402
from quant_toolbox.quality import QualityError  # noqa: E402
from quant_toolbox.quality import frame as qf  # noqa: E402

NEW_FUNDS = [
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

STALE_FUNDS = {
    "ambleforth": 15,
    "hollinsclough": 5,
    "stainmore": 78,
    "treborough": 65,
    "cotterstock": 104,
}
SPLIT_FUNDS = ("deverell", "ickworth", "pennard", "wolvercote", "cotterstock")
TICKER_PAIRS = {
    "ickworth": ("ICK149", "ICK149N"),
    "stainmore": ("STA025", "STA025N"),
    "yarcombe": ("YAR049", "YAR049N"),
    "cotterstock": ("COT034", "COT034N"),
}
ZERO_FUNDS = ("glenmorris", "norbury", "abbotsbury", "treborough", "lindridge")
NAV_PERCENT = ("brantwick", "fallowfield", "ottercombe", "undercliffe", "beckhampton")
NAV_TOTAL = ("edgecote", "merriott", "wolvercote", "zeals")
NAV_MONTH_START = ("carrowmore", "hollinsclough", "kilnsey")
SHORT_STALE = {"carrowmore": "CAR000", "zeals": "ZEA000"}
SHORT_RUN_LIMIT = 4


@pytest.fixture(scope="module")
def out(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The 25 new funds, built once under a temporary directory."""
    root = tmp_path_factory.mktemp("census_11c_toolbox")
    for slug in NEW_FUNDS:
        census_build.build_fund(FUNDS[slug], root)
    return root


def load(out: Path, slug: str, kind: str) -> Any:
    """One fund's raw file, read the way the round reads it: index_col=0, no parsing."""
    return pd.read_csv(out / slug / f"{slug}_{kind}.csv", index_col=0)


def findings_on(result: Any, column: str) -> list[dict[str, Any]]:
    """The findings a check reported on one column, as records."""
    rows = result.findings.to_dict("records")
    return [row for row in rows if row["column"] == column]


def zero_cells_in_short_runs(values: np.ndarray, limit: int = SHORT_RUN_LIMIT) -> np.ndarray:
    """True on exact zeros that sit in a run of ``limit`` or fewer, column by column."""
    mask = np.zeros(values.shape, dtype=bool)
    for j in range(values.shape[1]):
        column = values[:, j]
        i = 0
        while i < len(column):
            if column[i] == 0.0:
                end = i
                while end < len(column) and column[end] == 0.0:
                    end += 1
                if end - i <= limit:
                    mask[i:end, j] = True
                i = end
            else:
                i += 1
    return mask


# Stale run: a run of exact zeros on one asset.


@pytest.mark.parametrize("slug", sorted(STALE_FUNDS))
def test_stale_run_is_named_as_stale_values_on_the_first_asset(out: Path, slug: str) -> None:
    result = qf.check(load(out, slug, "returns"))
    column = f"{slug[:3].upper()}000"
    stale = [row for row in findings_on(result, column) if row["check"] == "stale_values"]
    assert len(stale) == 1
    assert stale[0]["count"] == STALE_FUNDS[slug]
    assert stale[0]["message"].endswith("check whether prices were carried forward.")
    assert "zero returns in a row" in stale[0]["message"]


@pytest.mark.parametrize("slug", sorted(SHORT_STALE))
def test_a_four_period_stale_run_is_named_at_monthly_and_quarterly(out: Path, slug: str) -> None:
    # Fixed (T-2, 1.1 step 2b): carrowmore (monthly) and zeals (quarterly) each have a run of 4
    # exact zeros on the first asset. A monthly or quarterly run of 3 is stale now, so 4 is named.
    data = load(out, slug, "returns")
    column = SHORT_STALE[slug]
    assert int((data[column] == 0.0).sum()) == 4
    result = qf.check(data)
    [row] = [row for row in findings_on(result, column) if row["check"] == "stale_values"]
    assert row["count"] == 4


# Split unadjusted: one -50% bar, filed unadjusted.


@pytest.mark.parametrize("slug", SPLIT_FUNDS)
def test_split_bar_is_named_as_split_sized(out: Path, slug: str) -> None:
    """Fixed (T-3): before, the bar was named only as an outlier."""
    data = load(out, slug, "returns")
    column = f"{slug[:3].upper()}001"
    values = data[column].to_numpy(dtype=float)
    bar = int(np.nanargmin(values))
    assert -0.56 < values[bar] < -0.44
    rows = [row for row in findings_on(qf.check(data), column) if row["check"] == "outliers"]
    assert rows, "the split bar should be flagged at all"
    assert str(data.index[bar]) in [str(day) for day in rows[0]["dates"]]
    assert "the size of a split" in " ".join(row["message"] for row in rows)


@pytest.mark.parametrize("slug", SPLIT_FUNDS)
def test_split_like_names_the_split_bar_on_returns(out: Path, slug: str) -> None:
    # Fixed (T-3, T-4, 1.1 step 2b): split_like runs on returns, so the bar that is the size of
    # an unadjusted 2-for-1 split is named as one, not only as an outlier; the check is not skipped.
    data = load(out, slug, "returns")
    column = f"{slug[:3].upper()}001"
    bar = int(np.nanargmin(data[column].to_numpy(dtype=float)))
    result = qf.check(data, "split_like")
    assert "split_like" in result.report.checked
    [row] = findings_on(result, column)
    assert row["check"] == "split_like"
    assert str(data.index[bar]) in [str(day) for day in row["dates"]]
    assert "the size of an unadjusted 2-for-1 split" in row["message"]


# Ticker change: the old id blank after 60% of the history, the new id blank before.


@pytest.mark.parametrize("slug", sorted(TICKER_PAIRS))
def test_ticker_change_is_named_as_one_asset_under_two_ids(out: Path, slug: str) -> None:
    # Fixed (T-5, 1.1 step 2b): the old id ends where the new one starts, so `id_change` names the
    # pair on the old id. The pair leaves no early_end on the old id and no late_start on the new
    # one. (Yarcombe's old id also starts late, a planted late_asset: that late_start is its own.)
    old, new = TICKER_PAIRS[slug]
    data = load(out, slug, "returns")
    assert int(data[old].isna().sum()) > 0 and int(data[new].isna().sum()) > 0
    result = qf.check(data)
    assert "id_change" in {row["check"] for row in findings_on(result, old)}
    assert "early_end" not in {row["check"] for row in findings_on(result, old)}
    assert "late_start" not in {row["check"] for row in findings_on(result, new)}
    named = next(row for row in findings_on(result, old) if row["check"] == "id_change")["message"]
    assert f"{old} ends " in named and f"{new} starts " in named


def test_ticker_change_on_rushmere_names_the_pair_beside_the_crash(out: Path) -> None:
    # Rushmere's ticker change (RUS019 to RUS019N): the pair is named as one asset. The crash the
    # fund also carries (four periods from 2024-03-29) is still the only finding on RUS019N.
    result = qf.check(load(out, "rushmere", "returns"))
    assert {row["check"] for row in findings_on(result, "RUS019")} == {"id_change"}
    rows = findings_on(result, "RUS019N")
    assert {row["check"] for row in rows} == {"outliers"}
    outliers = [row for row in rows if row["check"] == "outliers"]
    days = [str(day) for day in outliers[0]["dates"]]
    assert days[0] == "2024-03-29" and days[-1] == "2024-04-19" and len(days) == 4


# Zero for missing: about 2% exact zeros where the file should be blank.


@pytest.mark.parametrize("slug", ZERO_FUNDS)
def test_scattered_zeros_for_missing_are_flagged(out: Path, slug: str) -> None:
    # Fixed (T-6, 1.1 step 2b): in a column whose zeros are more than the scattered share of its
    # values, every zero in a short run is flagged. A column with one or two zeros is below that
    # share and stays silent (lindridge has such columns); the stale run of treborough is
    # stale_values' finding, not this one.
    data = load(out, slug, "returns")
    values = data.to_numpy(dtype=float)
    short = zero_cells_in_short_runs(values)
    assert short.sum() > 0
    flagged = np.asarray(qf.check(data).mask, dtype=bool)
    busy = short.sum(axis=0) > SCATTERED_SHARE * len(values)
    assert busy.any()
    assert flagged[:, busy][short[:, busy]].all()


@pytest.mark.parametrize("slug", ZERO_FUNDS)
def test_zeros_are_named_as_missing_values_in_their_own_finding(out: Path, slug: str) -> None:
    # Fixed (T-6): the scattered zeros are named as missing values written as 0, on the dates they
    # fall on; a stale run stays stale_values' finding.
    result = qf.check(load(out, slug, "returns"))
    rows = [
        row for row in result.findings.to_dict("records") if row["check"] == "zeros_for_missing"
    ]
    assert rows
    for row in rows:
        assert "exact zeros" in row["message"] and "a missing value written as 0" in row["message"]
        assert row["dates"]


# Month-start dates: the NAV file is dated the first of each month, the returns at period end.


@pytest.mark.parametrize("slug", NAV_MONTH_START)
def test_month_start_nav_keeps_its_frequency_and_is_not_named(out: Path, slug: str) -> None:
    nav = load(out, slug, "nav")
    returns = load(out, slug, "returns")
    nav_frequency = infer_frequency(sorted(set(parse_dates(list(nav.index)))))
    returns_frequency = infer_frequency(sorted(set(parse_dates(list(returns.index)))))
    assert nav_frequency.periods_per_year == returns_frequency.periods_per_year
    assert str(nav.index[0])[-2:] == "01"  # first of the month
    assert qf.check(nav).findings.empty


# Percent text: "1.2454%" in the NAV file.


@pytest.mark.parametrize("slug", NAV_PERCENT)
def test_percent_text_is_refused_naming_the_percent_and_how_to_convert(
    out: Path, slug: str
) -> None:
    """Fixed (T-8): before, the refusal never said percent and advised select_dtypes."""
    nav = load(out, slug, "nav")
    with pytest.raises(QualityError) as refused:
        qf.check(nav)
    message = str(refused.value)
    assert "it holds percent text such as" in message
    assert ".str.rstrip('%').astype(float) / 100" in message and "select_dtypes" not in message


@pytest.mark.parametrize("slug", ("brantwick", "ottercombe", "undercliffe"))
def test_a_frame_with_no_columns_is_refused_not_passed(out: Path, slug: str) -> None:
    """Fixed (T-8): before, select_dtypes left no column and check reported a pass."""
    numeric = load(out, slug, "nav").select_dtypes("number")
    assert numeric.shape[1] == 0
    with pytest.raises(QualityError, match="has no columns to check"):
        qf.check(numeric)


@pytest.mark.parametrize("slug", ("fallowfield", "beckhampton"))
def test_the_advice_on_a_percent_file_with_a_total_leads_to_the_total(out: Path, slug: str) -> None:
    """Following the percent advice, the next refusal names the Total row and how to drop it."""
    nav = load(out, slug, "nav")
    converted = nav.apply(lambda column: column.str.rstrip("%").astype(float) / 100)
    with pytest.raises(QualityError, match=r"'Total' is not one.*frame\.drop\(index=\['Total'\]\)"):
        qf.check(converted)
    assert qf.check(converted.drop(index=["Total"])).report.name


def test_fix_refuses_percent_text_with_the_same_advice_today(out: Path) -> None:
    with pytest.raises(QualityError, match="is not numeric"):
        qf.fix(load(out, "brantwick", "nav"), "percent_to_decimal", allow=("semantic",))


# Summary row: a "Total" line under the dates.


@pytest.mark.parametrize("slug", NAV_TOTAL)
def test_summary_row_is_refused_by_name_with_how_to_drop_it(out: Path, slug: str) -> None:
    """Fixed (T-9): before, the refusal named the row but gave no advice."""
    nav = load(out, slug, "nav")
    with pytest.raises(QualityError) as refused:
        qf.check(nav)
    message = str(refused.value)
    assert "'Total' is not one" in message
    assert "frame.drop(index=['Total'])" in message


@pytest.mark.parametrize("slug", ("merriott", "zeals"))
def test_drop_summary_rows_removes_the_total_row(out: Path, slug: str) -> None:
    # Fixed (T-10, 1.1 step 2b): drop_summary_rows drops the Total row before any date is read, so
    # the total is no longer a return; drop_repeated_rows keeps it, as before.
    nav = load(out, slug, "nav")
    fixed = qf.fix(nav, "drop_summary_rows")
    assert "Total" not in fixed.frame.index
    assert fixed.dropped == 1
    body = nav.drop(index="Total")
    assert list(fixed.frame.index) == list(body.index)
    assert float(nav.loc["Total", "fund"]) == pytest.approx(float(body["fund"].sum()))
    assert "Total" in qf.fix(nav, "drop_repeated_rows").frame.index


@pytest.mark.parametrize("slug", NAV_PERCENT)
def test_percent_text_fix_reads_each_percent_cell_as_a_fraction(out: Path, slug: str) -> None:
    # Fixed (T-8, 1.1 step 2b): percent_text turns each "1.2454%" (and accounting "(0.53%)") into
    # its fraction, and the change table lists each one.
    nav = load(out, slug, "nav")
    percent_cells = int(
        nav.map(lambda value: isinstance(value, str) and value.endswith("%")).sum().sum()
    )
    fixed = qf.fix(nav, "percent_text")
    assert len(fixed.changes) == percent_cells
    first = nav.index[0]
    column = nav.columns[0]
    assert float(fixed.frame.loc[first, column]) == pytest.approx(
        float(str(nav.loc[first, column]).rstrip("%")) / 100.0
    )


# Fixes.


def test_stale_to_missing_blanks_the_run_on_its_asset_only(out: Path) -> None:
    # Fixed (T-11, 1.1 step 2b): the stale run is 15 dates on one asset. stale_to_missing blanks
    # those 15 cells on AMB000 and changes no other cell or date; drop_flagged_rows would drop 17
    # whole dates, with 408 changed cells.
    data = load(out, "ambleforth", "returns")
    report = qf.check(data)
    fixed = qf.fix(data, "stale_to_missing", on=report, allow=("lossy",))
    assert fixed.dropped == 0 and len(fixed.frame) == len(data)
    assert set(fixed.changes["column"]) == {"AMB000"}
    assert len(fixed.changes) == STALE_FUNDS["ambleforth"]
    assert int(fixed.frame["AMB000"].isna().sum()) == int(data["AMB000"].isna().sum()) + 15
    other = [column for column in data.columns if column != "AMB000"]
    assert fixed.frame[other].equals(data[other])


def test_adjust_split_gives_the_split_adjusted_return(out: Path) -> None:
    # Fixed (T-12, 1.1 step 2b): adjust_split sets the bar to (1 + r) x 2 - 1, the adjusted return.
    # scale, which gave 2 x (-0.51) = -1.02, is unchanged and still not the fix for a split.
    data = load(out, "deverell", "returns")
    report = qf.check(data)
    fixed = qf.fix(data, "adjust_split", on=report, allow=("semantic",))
    before = float(data.loc["2023-12-13", "DEV001"])
    after = float(fixed.frame.loc["2023-12-13", "DEV001"])
    assert before == pytest.approx(-0.512, abs=0.001)
    assert after == pytest.approx(-0.0230, abs=0.001)
    assert list(fixed.changes["column"]) == ["DEV001"]
    assert set(fixed.changes["fix"]) == {"adjust_split"}


def test_zeros_to_missing_blanks_the_flagged_zeros_and_nothing_else(out: Path) -> None:
    # Fixed (T-13, 1.1 step 2b): norbury's scattered zeros become blank; each changed cell is a zero
    # the report flagged, and a zero that is a market closure stays.
    data = load(out, "norbury", "returns")
    report = qf.check(data)
    flagged = sum(row["count"] for row in report.findings.to_dict("records"))
    fixed = qf.fix(data, "zeros_to_missing", on=report, allow=("lossy",))
    assert len(fixed.changes) == flagged
    assert set(fixed.changes["fix"]) == {"zeros_to_missing"}
    assert int((fixed.frame == 0.0).sum().sum()) == int((data == 0.0).sum().sum()) - flagged
    assert int(fixed.frame.isna().sum().sum()) == int(data.isna().sum().sum()) + flagged


def test_zeros_to_missing_is_refused_without_the_report(out: Path) -> None:
    with pytest.raises(QualityError, match="zeros_to_missing needs on="):
        qf.fix(load(out, "norbury", "returns"), "zeros_to_missing", allow=("lossy",))


def test_lossy_fix_is_refused_without_allow(out: Path) -> None:
    with pytest.raises(QualityError, match="lossy"):
        qf.fix(load(out, "ambleforth", "returns"), "clip", lower=-0.2, upper=0.2)


def test_fix_leaves_the_input_and_lists_every_changed_cell(out: Path) -> None:
    data = load(out, "ambleforth", "returns")
    original = data.copy(deep=True)
    fixed = qf.fix(data, "flip_sign", allow=("semantic",))
    pd.testing.assert_frame_equal(data, original)
    changed = int((fixed.frame.to_numpy() != data.to_numpy()).sum())
    assert changed == len(fixed.changes)
    assert set(fixed.changes["fix"]) == {"flip_sign"}


# Timing.


def test_check_on_ickworth_is_under_six_seconds(out: Path) -> None:
    data = load(out, "ickworth", "returns")
    assert data.shape == (1826, 151)
    started = time.perf_counter()
    qf.check(data)
    elapsed = time.perf_counter() - started
    assert elapsed < 6.0  # loose, as CI machines are often loaded


# False alarms: every finding on a fund with no planted cause for it.

EXPECTED_BY_QUIRK = {
    "outliers": {"fat_tails", "jumps", "crash", "split_unadjusted", "outlier"},
    "stale_values": {"stale_run"},
    "missing_values": {"gaps", "early_end", "late_asset", "delisting", "stale_asset"},
    # A ticker change ends one identifier and starts another; a blank at the edge of a gap-prone
    # fund is a gap too, so `gaps` explains an edge blank that early_end or late_start names.
    "zeros_for_missing": {"zero_for_missing", "stale_run"},
    "split_like": {"split_unadjusted", "jumps"},  # a jump of about -50% is the size of a split
    "early_end": {"early_end", "delisting", "stale_asset", "gaps"},
    "late_start": {"late_asset", "gaps"},
    "id_change": {"ticker_change"},
    "duplicate_column": {"duplicate_column"},
}


@pytest.mark.parametrize("slug", NEW_FUNDS)
def test_every_finding_has_a_planted_cause(out: Path, slug: str) -> None:
    quirks = set(FUNDS[slug].quirks)
    result = qf.check(load(out, slug, "returns"))
    unexplained = sorted(
        {
            (row["check"], row["column"])
            for row in result.findings.to_dict("records")
            if not quirks & EXPECTED_BY_QUIRK.get(row["check"], set())
        }
    )
    assert unexplained == []
