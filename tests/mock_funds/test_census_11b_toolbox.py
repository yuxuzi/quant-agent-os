import sys
from pathlib import Path

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402

# Round 1.1b ran at the first 50 funds; round 1.1c's 25 are in findings-11c/.
FUNDS = {spec.slug: spec for spec in census_build.load_funds()[:50]}

import json  # noqa: E402
import time  # noqa: E402
from typing import Any  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from quant_toolbox.quality import QualityError  # noqa: E402
from quant_toolbox.quality import frame as qf  # noqa: E402

# Round 1.1b, group T (toolbox): Quant Toolbox's data quality on pandas, `check` and `fix`, on the
# raw files of all 50 census funds, read with pandas.read_csv(..., index_col=0).

TAILS = {"fat_tails", "jumps", "crash", "positive_skew"}
FAULTS = {
    "gaps",
    "late_asset",
    "cash_asset",
    "stale_asset",
    "early_end",
    "percent_units",
    "repeated_date",
    "day_first_dates",
    "outlier",
    "delisting",
    "duplicate_column",
}
GAP_FUNDS = sorted(slug for slug, spec in FUNDS.items() if "gaps" in spec.quirks)
TAIL_FUNDS = sorted(
    slug
    for slug, spec in FUNDS.items()
    if set(spec.quirks) & TAILS and not set(spec.quirks) & FAULTS
)
CLEAN_FUNDS = sorted(
    slug for slug, spec in FUNDS.items() if not set(spec.quirks) & (TAILS | FAULTS)
)


@pytest.fixture(scope="module")
def census(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Every census fund's files, built once under a module temporary directory."""
    root = tmp_path_factory.mktemp("census_11b_toolbox")
    for spec in FUNDS.values():
        census_build.build_fund(spec, root)
    return root


def raw(root: Path, slug: str, kind: str = "returns") -> Any:
    """A census file as pandas reads it, dates as the index, the frame named for its fund."""
    frame = pd.read_csv(root / slug / f"{slug}_{kind}.csv", index_col=0)
    frame.attrs["name"] = slug
    return frame


def findings(report: Any, check: str | None = None, column: str | None = None) -> list[Any]:
    """The report's finding rows, optionally for one check and one column."""
    rows = report.findings.to_dict("records")
    return [
        row
        for row in rows
        if (check is None or row["check"] == check) and (column is None or row["column"] == column)
    ]


def interior_blanks(frame: Any, column: str) -> int:
    """Blank cells between a column's first and last value (what missing_values counts)."""
    values = frame[column]
    first, last = values.first_valid_index(), values.last_valid_index()
    if first is None:
        return 0
    return int(values.loc[first:last].isna().sum())


def trailing_blanks(frame: Any, column: str) -> int:
    """Blank cells after a column's last value."""
    values = frame[column]
    last = values.last_valid_index()
    return int(values.loc[last:].iloc[1:].isna().sum()) if last is not None else 0


def named_blanks(report: Any) -> dict[str, int]:
    """The blank counts missing_values reports, by column."""
    return {row["column"]: int(row["count"]) for row in findings(report, "missing_values")}


# --- 1. Habits: does check name each one, at every fund that has it -------------------------


@pytest.mark.parametrize("slug", GAP_FUNDS)
def test_gaps_are_named_as_missing_values(census: Path, slug: str) -> None:
    frame = raw(census, slug)
    report = qf.check(frame)
    named = sum(named_blanks(report).values())
    interior = sum(interior_blanks(frame, column) for column in frame.columns)
    assert named == interior
    assert interior > 0


@pytest.mark.parametrize("slug", ["fenwick", "rosscarbery", "upwood"])
def test_early_end_blanks_are_named(census: Path, slug: str) -> None:
    """The blanks after an asset's last value are named by early_end, one finding per column
    that ends early, counting its trailing blank dates (T-2, fixed in 1.1 step 2)."""
    frame = raw(census, slug)
    report = qf.check(frame)
    ended = [column for column in frame.columns if trailing_blanks(frame, column) > 0]
    assert ended
    for column in ended:
        hits = findings(report, "early_end", column)
        assert len(hits) == 1
        assert hits[0]["count"] == trailing_blanks(frame, column)


@pytest.mark.parametrize("slug", ["northam", "inglewood"])
def test_stale_last_asset_is_named(census: Path, slug: str) -> None:
    """The last asset's final period is blank: early_end names the one trailing blank as a
    possibly late report (T-3, fixed in 1.1 step 2)."""
    frame = raw(census, slug)
    last = frame.columns[-1]
    assert frame[last].isna().iloc[-1]
    hits = findings(qf.check(frame), "early_end", last)
    assert len(hits) == 1
    assert "its last period is blank: reported late?" in hits[0]["message"]


@pytest.mark.parametrize("slug", ["brackenridge", "elmstead", "inglewood", "oakhanger"])
def test_late_asset_is_named_as_a_late_start(census: Path, slug: str) -> None:
    """A late asset (blank before its start) is named by late_start (T-4, fixed in 1.1 step 2).
    The as-of `late` check still needs an as-of date, so it stays silent here."""
    frame = raw(census, slug)
    late = [c for c in frame.columns if frame[c].first_valid_index() != frame.index[0]]
    assert late
    report = qf.check(frame)
    assert findings(report, "late") == []
    for column in late:
        hits = findings(report, "late_start", column)
        assert len(hits) == 1
        assert "starts" in hits[0]["message"]


def test_the_late_check_still_needs_an_as_of_date_with_late_periods(census: Path) -> None:
    """Fixed in 1.1 step 2 (T-4) by `late_start`, which names the late asset (tested above). The
    as-of `late` check, given only a late_periods mapping, still names nothing, as designed."""
    frame = raw(census, "brackenridge")
    late_column = frame.columns[-1]
    report = qf.check(frame, "late", late_periods={late_column: 0})
    assert findings(report, "late") == []


@pytest.mark.parametrize("slug", ["dunmore", "quarrington", "varley", "zetland"])
def test_cash_asset_is_named_as_constant(census: Path, slug: str) -> None:
    cash = {"dunmore": "DUN007", "quarrington": "QUA007", "varley": "VAR005", "zetland": "ZET008"}
    report = qf.check(raw(census, slug))
    assert findings(report, "constant_column", cash[slug])


@pytest.mark.parametrize("slug", ["dovercourt", "hartsdown", "redhill"])
def test_planted_outlier_is_named(census: Path, slug: str) -> None:
    frame = raw(census, slug)
    values = frame.to_numpy(dtype=float)
    median = np.nanmedian(values, axis=0)
    mad = np.nanmedian(np.abs(values - median), axis=0) * 1.4826
    score = np.abs(values - median) / mad
    row, column = np.unravel_index(np.nanargmax(score), score.shape)
    hits = findings(qf.check(frame), "outliers", frame.columns[column])
    planted = pd.Timestamp(frame.index[row]).date()
    assert any(planted in hit["dates"] for hit in hits)
    assert score[row, column] > 40


@pytest.mark.parametrize("slug", ["ulverston"])
def test_percent_units_on_daily_nav_is_named(census: Path, slug: str) -> None:
    """Daily percent returns (0.1 for 0.1%): the implied volatility is 100 times the stated one in
    known_answers.json, and check, scaling its threshold to the daily dates, names them (T-7)."""
    nav = raw(census, slug, "nav")
    hits = findings(qf.check(nav), "percent_units")
    assert {hit["column"] for hit in hits} == set(nav.columns)
    assert "percentages" in hits[0]["message"]
    known = json.loads((census / slug / "known_answers.json").read_text())
    implied = float(nav["fund"].std() * np.sqrt(known["periods_per_year"]))
    assert implied == pytest.approx(100 * known["annualized_volatility"], rel=0.05)


def test_percent_units_on_monthly_nav_is_named(census: Path) -> None:
    report = qf.check(raw(census, "penhallow", "nav"))
    hits = findings(report, "percent_units")
    assert hits
    assert "percentages" in hits[0]["message"]


@pytest.mark.parametrize("slug", ["vellacott", "yarrowby"])
def test_repeated_date_is_named(census: Path, slug: str) -> None:
    report = qf.check(raw(census, slug, "nav"))
    hits = findings(report, "duplicate_dates")
    assert hits
    assert "more than one row" in hits[0]["message"]


def test_day_first_dates_are_read_day_first(census: Path) -> None:
    """juniper's NAV dates are day first. pandas' guess misreads 754 of them; check reads every one
    day first, so the dates are in order and nothing is found (T-10)."""
    nav = raw(census, "juniper", "nav")
    assert findings(qf.check(nav)) == []
    month_first = pd.to_datetime(nav.index, format="%Y-%m-%d", errors="coerce")
    assert pd.isna(month_first).all()  # the file is not ISO, so the strings are day first
    read = [pd.Timestamp(text) for text in nav.index]
    true = pd.to_datetime(nav.index, format="%d/%m/%Y")
    assert sum(a.date() != b.date() for a, b in zip(read, true, strict=True)) == 754


def test_dates_that_read_both_ways_are_refused(census: Path) -> None:
    """Rows whose day is 12 or less read day first and month first alike; check refuses them."""
    nav = raw(census, "juniper", "nav")
    ambiguous = nav[[int(text.split("/")[0]) <= 12 for text in nav.index]]
    with pytest.raises(QualityError, match="both day first and month first"):
        qf.check(ambiguous)


@pytest.mark.parametrize("slug", ["langridge", "zetland"])
def test_duplicate_column_is_named(census: Path, slug: str) -> None:
    """The returns file repeats its first asset at the end (pandas renames it NAME.1), and
    duplicate_column names the repeat (T-12, fixed in 1.1 step 2)."""
    frame = raw(census, slug)
    duplicate = frame.columns[-1]
    assert duplicate.endswith(".1")
    original = duplicate[:-2]
    assert np.array_equal(
        frame[duplicate].to_numpy(dtype=float),
        frame[original].to_numpy(dtype=float),
        equal_nan=True,
    )
    hits = findings(qf.check(frame), "duplicate_column", duplicate)
    assert len(hits) == 1
    assert f"repeats {original} cell for cell" in hits[0]["message"]


@pytest.mark.parametrize("slug", ["yelverton", "zennor"])
def test_text_column_refusal_names_the_column(census: Path, slug: str) -> None:
    holdings = pd.read_csv(census / slug / f"{slug}_holdings.csv", index_col=0)
    with pytest.raises(QualityError, match="column 'sector' is not numeric"):
        qf.check(holdings)


@pytest.mark.parametrize("slug", ["trevose", "whitlock"])
def test_weights_as_a_column_are_refused_with_how_to_date_them(census: Path, slug: str) -> None:
    weights = pd.read_csv(census / slug / f"{slug}_weights.csv", index_col=0)
    with pytest.raises(QualityError, match="index must hold dates") as refused:
        qf.check(weights, kind="weights")
    assert "weights filed as a column" in str(refused.value)


@pytest.mark.parametrize("slug", ["kelsall", "moorcroft"])
def test_delisting_loss_is_named_as_a_total_loss(census: Path, slug: str) -> None:
    """The delisted asset is the last column; its -100% is a real loss, not a typo (T-15)."""
    frame = raw(census, slug)
    column = frame.columns[-1]
    assert np.nanmin(frame[column].to_numpy(dtype=float)) == pytest.approx(-1.0)
    hits = findings(qf.check(frame), "outliers", column)
    assert len(hits) == 1
    assert "a total loss" in hits[0]["message"]
    assert "mistyped" not in hits[0]["message"]


@pytest.mark.parametrize("slug", ["kelsall", "moorcroft"])
def test_delisted_blanks_after_the_loss_are_named(census: Path, slug: str) -> None:
    """The blanks after a total loss are named by early_end as a delisting, not as missing data
    (T-16, fixed in 1.1 step 2)."""
    frame = raw(census, slug)
    column = frame.columns[-1]
    assert trailing_blanks(frame, column) > 0
    hits = findings(qf.check(frame), "early_end", column)
    assert len(hits) == 1
    assert hits[0]["count"] == trailing_blanks(frame, column)
    assert "(a delisting)" in hits[0]["message"]


# --- 2. False alarms -----------------------------------------------------------------------


@pytest.mark.parametrize("slug", CLEAN_FUNDS)
def test_clean_funds_have_no_findings(census: Path, slug: str) -> None:
    """Funds with no data fault and no real tail event; check should find nothing."""
    report = qf.check(raw(census, slug))
    assert findings(report) == []


@pytest.mark.parametrize("slug", TAIL_FUNDS)
def test_real_tails_are_named_as_real_moves(census: Path, slug: str) -> None:
    """Fat tails, jumps, and crashes have no data fault. outliers may still flag their extreme
    moves, always as real moves to confirm (T-18). Only a move further out than fat tails reach
    (a trial readout's jump) also names a mistyped value, as distance cannot tell them apart."""
    report = qf.check(raw(census, slug))
    for row in findings(report, "outliers"):
        assert "a real move" in row["message"]
        if "mistyped" in row["message"]:
            assert "further than fat tails usually reach" in row["message"]
            assert "jumps" in FUNDS[slug].quirks


# --- 3. fix ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("slug", "kind", "fixes", "options"),
    [
        ("dovercourt", "returns", ("drop_flagged_rows",), {}),
        ("dovercourt", "returns", ("ffill",), {}),
        ("calloway", "returns", ("ffill",), {}),
        ("penhallow", "nav", ("percent_to_decimal",), {}),
    ],
)
def test_lossy_or_semantic_fix_is_refused_without_allow(
    census: Path, slug: str, kind: str, fixes: tuple[str, ...], options: dict[str, Any]
) -> None:
    frame = raw(census, slug, kind)
    report = qf.check(frame)
    with pytest.raises(QualityError, match="off until allowed"):
        qf.fix(frame, *fixes, on=report, **options)


def test_drop_flagged_rows_logs_every_removed_cell(census: Path) -> None:
    frame = raw(census, "dovercourt")
    before = frame.copy(deep=True)
    report = qf.check(frame)
    fixed = qf.fix(frame, "drop_flagged_rows", on=report, allow=("lossy",))
    flagged_rows = int(report.mask.to_numpy(dtype=bool).any(axis=1).sum())
    assert fixed.dropped == flagged_rows == len(frame) - len(fixed.frame)
    assert len(fixed.changes) == fixed.dropped * frame.shape[1]
    pd.testing.assert_frame_equal(frame, before)


def test_ffill_changes_one_entry_per_filled_blank(census: Path) -> None:
    frame = raw(census, "calloway")
    before = frame.copy(deep=True)
    fixed = qf.fix(frame, "ffill", allow=("lossy",))
    filled = int(frame.isna().sum().sum() - fixed.frame.isna().sum().sum())
    assert len(fixed.changes) == filled > 0
    pd.testing.assert_frame_equal(frame, before)


def test_percent_to_decimal_on_the_report_changes_every_flagged_cell(census: Path) -> None:
    nav = raw(census, "penhallow", "nav")
    before = nav.copy(deep=True)
    report = qf.check(nav)
    fixed = qf.fix(nav, "percent_to_decimal", on=report, allow=("semantic",))
    assert len(fixed.changes) == int(report.mask.to_numpy(dtype=bool).sum()) == nav.size
    assert float(np.nanmedian(np.abs(fixed.frame.to_numpy(dtype=float)))) < 0.05
    pd.testing.assert_frame_equal(nav, before)


def test_percent_fix_on_daily_nav_changes_every_flagged_cell(census: Path) -> None:
    """check now names ulverston's daily percent (T-7), so the fix on its report divides every
    value by 100 (T-25)."""
    nav = raw(census, "ulverston", "nav")
    report = qf.check(nav)
    fixed = qf.fix(nav, "percent_to_decimal", on=report, allow=("semantic",))
    assert len(fixed.changes) == int(nav.notna().to_numpy().sum())
    assert findings(qf.check(fixed.frame), "percent_units") == []


@pytest.mark.parametrize("slug", CLEAN_FUNDS[:1])
def test_a_fix_on_a_report_that_flags_nothing_says_so(census: Path, slug: str) -> None:
    frame = raw(census, slug)
    report = qf.check(frame)
    with pytest.warns(UserWarning, match="on= flags no cell"):
        fixed = qf.fix(frame, "percent_to_decimal", on=report, allow=("semantic",))
    assert len(fixed.changes) == 0


@pytest.mark.parametrize("slug", ["vellacott", "yarrowby"])
def test_drop_repeated_rows_removes_each_identical_repeat(census: Path, slug: str) -> None:
    nav = raw(census, slug, "nav")
    fixed = qf.fix(nav, "drop_repeated_rows")
    identical = int(nav.duplicated(keep="first").sum())
    assert fixed.dropped == identical
    assert len(fixed.changes) == identical * nav.shape[1]


def test_sort_dates_on_day_first_text_sorts_by_date(census: Path) -> None:
    """sort_dates orders the dates as check reads them, day first, not the text labels (T-27):
    juniper's file is already in order, and a shuffled copy sorts back into it."""
    nav = raw(census, "juniper", "nav")
    assert qf.fix(nav, "sort_dates").moved == 0
    shuffled = nav.sample(frac=1.0, random_state=0)
    fixed = qf.fix(shuffled, "sort_dates")
    assert fixed.moved > 0
    assert list(fixed.frame.index) == list(nav.index)


def test_clip_changes_only_the_cells_beyond_the_bounds(census: Path) -> None:
    frame = raw(census, "dovercourt")
    fixed = qf.fix(frame, "clip", lower=-0.5, upper=0.5, allow=("lossy",))
    values = frame.to_numpy(dtype=float)
    beyond = int(((values < -0.5) | (values > 0.5)).sum())
    assert beyond > 0
    assert len(fixed.changes) == beyond


# --- 4. Timing ---------------------------------------------------------------------------------


@pytest.mark.parametrize("slug", ["lowther", "langridge"])
def test_check_takes_under_six_seconds_on_wide_funds(census: Path, slug: str) -> None:
    frame = raw(census, slug)
    assert frame.shape[1] >= 300
    started = time.perf_counter()
    qf.check(frame)
    assert time.perf_counter() - started < 6.0  # loose, as CI machines are often loaded
