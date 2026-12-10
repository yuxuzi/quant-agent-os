import sys
from pathlib import Path

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}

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
def test_early_end_blanks_are_not_counted_today(census: Path, slug: str) -> None:
    """missing_values counts blanks between first and last value only; the blanks after an
    asset's end are never named, so an early end is silent."""
    frame = raw(census, slug)
    report = qf.check(frame)
    counts = named_blanks(report)
    ended = [column for column in frame.columns if trailing_blanks(frame, column) > 0]
    assert ended
    for column in ended:
        assert counts.get(column, 0) == interior_blanks(frame, column)
        assert trailing_blanks(frame, column) > 0


@pytest.mark.parametrize("slug", ["northam", "inglewood"])
def test_stale_last_asset_is_silent_today(census: Path, slug: str) -> None:
    """The last asset's final period is blank; no built-in check names one trailing blank."""
    frame = raw(census, slug)
    last = frame.columns[-1]
    assert frame[last].isna().iloc[-1]
    report = qf.check(frame)
    assert findings(report, column=last) == []


@pytest.mark.parametrize("slug", ["brackenridge", "elmstead", "inglewood", "oakhanger"])
def test_late_asset_is_silent_today(census: Path, slug: str) -> None:
    """A late asset (blank before its start) is not named by the default checks."""
    frame = raw(census, slug)
    late = [c for c in frame.columns if frame[c].first_valid_index() != frame.index[0]]
    assert late
    report = qf.check(frame)
    assert findings(report, "late") == []
    for column in late:
        assert findings(report, column=column) == []


def test_late_periods_option_does_not_name_the_late_asset_today(census: Path) -> None:
    """Workaround tried: check's late check with a late_periods mapping still names nothing."""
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
def test_percent_units_on_daily_nav_is_silent_today(census: Path, slug: str) -> None:
    """Daily percent returns (0.1 for 0.1%) pass as decimals; the implied volatility is 100 times
    the stated one in known_answers.json."""
    nav = raw(census, slug, "nav")
    assert findings(qf.check(nav)) == []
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


def test_day_first_dates_are_named_as_unordered_today(census: Path) -> None:
    """juniper's NAV dates are day first; check reads them month first, reports the result as
    dates running backwards, and advises a sort that cannot fix the reading."""
    nav = raw(census, "juniper", "nav")
    report = qf.check(nav)
    hits = findings(report, "unordered_dates")
    assert hits
    assert "sort the rows by date" in hits[0]["message"]
    month_first = pd.to_datetime(nav.index, format="%Y-%m-%d", errors="coerce")
    assert pd.isna(month_first).all()  # the file is not ISO, so the strings are day first
    read = [pd.Timestamp(text) for text in nav.index]
    true = pd.to_datetime(nav.index, format="%d/%m/%Y")
    assert sum(a.date() != b.date() for a, b in zip(read, true, strict=True)) == 754


@pytest.mark.parametrize("slug", ["langridge", "zetland"])
def test_duplicate_column_is_silent_today(census: Path, slug: str) -> None:
    """The returns file repeats its first asset at the end (pandas renames it NAME.1)."""
    frame = raw(census, slug)
    duplicate = frame.columns[-1]
    assert duplicate.endswith(".1")
    original = duplicate[:-2]
    assert np.array_equal(
        frame[duplicate].to_numpy(dtype=float),
        frame[original].to_numpy(dtype=float),
        equal_nan=True,
    )
    report = qf.check(frame)
    assert findings(report, column=duplicate) == []


@pytest.mark.parametrize("slug", ["yelverton", "zennor"])
def test_text_column_refusal_does_not_name_the_column_today(census: Path, slug: str) -> None:
    holdings = pd.read_csv(census / slug / f"{slug}_holdings.csv", index_col=0)
    with pytest.raises(QualityError, match="not numeric") as refused:
        qf.check(holdings)
    message = str(refused.value)
    assert "sector" not in message


@pytest.mark.parametrize("slug", ["trevose", "whitlock"])
def test_weights_as_a_column_are_refused_as_a_bad_index_today(census: Path, slug: str) -> None:
    weights = pd.read_csv(census / slug / f"{slug}_weights.csv", index_col=0)
    with pytest.raises(QualityError, match="index must hold dates"):
        qf.check(weights, kind="weights")


@pytest.mark.parametrize("slug", ["kelsall", "moorcroft"])
def test_delisting_loss_is_named_as_a_mistyped_value_today(census: Path, slug: str) -> None:
    """The delisted asset is the last column; its -100% is a real loss, not a typo."""
    frame = raw(census, slug)
    column = frame.columns[-1]
    assert np.nanmin(frame[column].to_numpy(dtype=float)) == pytest.approx(-1.0)
    hits = findings(qf.check(frame), "outliers", column)
    assert hits
    assert "mistyped" in hits[0]["message"]


@pytest.mark.parametrize("slug", ["kelsall", "moorcroft"])
def test_delisted_blanks_after_the_loss_are_silent_today(census: Path, slug: str) -> None:
    frame = raw(census, slug)
    column = frame.columns[-1]
    assert trailing_blanks(frame, column) > 0
    assert named_blanks(qf.check(frame)).get(column, 0) == interior_blanks(frame, column)


# --- 2. False alarms -----------------------------------------------------------------------


@pytest.mark.parametrize("slug", CLEAN_FUNDS)
def test_clean_funds_have_no_findings(census: Path, slug: str) -> None:
    """Funds with no data fault and no real tail event; check should find nothing."""
    report = qf.check(raw(census, slug))
    assert findings(report) == []


@pytest.mark.parametrize("slug", TAIL_FUNDS)
def test_real_tails_are_flagged_as_mistyped_today(census: Path, slug: str) -> None:
    """Fat tails, jumps, and crashes have no data fault, yet outliers flags them and tells the
    user to check for a mistyped value. Counted per fund, for the report."""
    report = qf.check(raw(census, slug))
    outliers = findings(report, "outliers")
    for row in outliers:
        assert "mistyped" in row["message"]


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


def test_percent_fix_on_daily_nav_changes_nothing_because_check_misses_it_today(
    census: Path,
) -> None:
    nav = raw(census, "ulverston", "nav")
    report = qf.check(nav)
    fixed = qf.fix(nav, "percent_to_decimal", on=report, allow=("semantic",))
    assert len(fixed.changes) == 0


@pytest.mark.parametrize("slug", ["vellacott", "yarrowby"])
def test_drop_repeated_rows_removes_each_identical_repeat(census: Path, slug: str) -> None:
    nav = raw(census, slug, "nav")
    fixed = qf.fix(nav, "drop_repeated_rows")
    identical = int(nav.duplicated(keep="first").sum())
    assert fixed.dropped == identical
    assert len(fixed.changes) == identical * nav.shape[1]


def test_sort_dates_on_day_first_text_scrambles_the_rows_today(census: Path) -> None:
    """sort_dates orders the text labels, so day-first text sorts by day, not by date."""
    nav = raw(census, "juniper", "nav")
    fixed = qf.fix(nav, "sort_dates")
    real = pd.to_datetime(fixed.frame.index, format="%d/%m/%Y")
    assert fixed.moved > 0
    assert not real.is_monotonic_increasing


def test_clip_changes_only_the_cells_beyond_the_bounds(census: Path) -> None:
    frame = raw(census, "dovercourt")
    fixed = qf.fix(frame, "clip", lower=-0.5, upper=0.5, allow=("lossy",))
    values = frame.to_numpy(dtype=float)
    beyond = int(((values < -0.5) | (values > 0.5)).sum())
    assert beyond > 0
    assert len(fixed.changes) == beyond


# --- 4. Timing ---------------------------------------------------------------------------------


@pytest.mark.parametrize("slug", ["lowther", "langridge"])
def test_check_takes_under_two_seconds_on_wide_funds(census: Path, slug: str) -> None:
    frame = raw(census, slug)
    assert frame.shape[1] >= 300
    started = time.perf_counter()
    qf.check(frame)
    assert time.perf_counter() - started < 2.0
