import sys
from pathlib import Path

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}

import dataclasses  # noqa: E402
import time  # noqa: E402
from collections.abc import Callable  # noqa: E402
from typing import Any  # noqa: E402

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from quant_toolbox.quality import QualityError  # noqa: E402
from quant_toolbox.quality import frame as qf  # noqa: E402

NEW_FUNDS = [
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
# Columns of a signal file that the percent check names (a count of its findings).
PERCENT_NAMED_ON_SIGNAL = {"polperro": 22, "wendens": 11}
# The rules every test of the saved-rules path uses: five checks, three fixes.
RULES = (
    qf.Rules(kind="returns")
    .check("outliers")
    .check("split_like")
    .check("id_change")
    .check("zeros_for_missing")
    .check("stale_values")
    .fix("join_ids")
    .fix("adjust_split")
    .fix("zeros_to_missing")
    .allow("semantic", "lossy")
)


@pytest.fixture(scope="module")
def out(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The 25 new funds, built once under a temporary directory."""
    root = tmp_path_factory.mktemp("census_11d_toolbox")
    for slug in NEW_FUNDS:
        census_build.build_fund(FUNDS[slug], root)
    return root


@pytest.fixture(scope="module")
def clean(tmp_path_factory: pytest.TempPathFactory) -> Callable[[str, tuple[str, ...]], Path]:
    """Rebuilds a fund with some of its quirks removed, once per (fund, quirks) pair.

    The truth a test compares with: the same generator, with the habit taken out of the spec.
    """
    root = tmp_path_factory.mktemp("clean_11d_toolbox")
    built: dict[tuple[str, tuple[str, ...]], Path] = {}

    def build(slug: str, drop: tuple[str, ...]) -> Path:
        key = (slug, drop)
        if key not in built:
            spec = FUNDS[slug]
            quirks = tuple(quirk for quirk in spec.quirks if quirk not in drop)
            folder = root / f"{slug}_{len(built)}"
            census_build.build_fund(dataclasses.replace(spec, quirks=quirks), folder)
            built[key] = folder
        return built[key]

    return build


def load(root: Path, slug: str, kind: str = "returns") -> pd.DataFrame:
    """One fund's raw file, read the way the round reads it: index_col=0, no parsing."""
    return pd.read_csv(root / slug / f"{slug}_{kind}.csv", index_col=0)


def truth(
    clean: Callable[[str, tuple[str, ...]], Path],
    slug: str,
    drop: tuple[str, ...],
    kind: str = "returns",
) -> Any:
    """The fund's file of ``kind`` with ``drop`` quirks removed from its spec: the clean frame."""
    return load(clean(slug, drop), slug, kind)


def messages(result: Any, check: str | None = None, column: str | None = None) -> list[str]:
    """The finding messages of a report, filtered by check id and column."""
    rows = result.findings.to_dict("records")
    return [
        row["message"]
        for row in rows
        if (check is None or row["check"] == check) and (column is None or row["column"] == column)
    ]


def differences(left: pd.DataFrame, right: pd.DataFrame) -> int:
    """Cells that differ after aligning both frames; two blanks are the same."""
    left, right = left.align(right, join="outer")
    same = (left == right) | (left.isna() & right.isna())
    return int((~same).sum().sum())


def largest_gap(left: pd.DataFrame, right: pd.DataFrame) -> float:
    """The largest absolute difference between two frames with the same labels."""
    return float((left - right).abs().max().max())


# Ticker changes: a chain of two changes, and an overlapping change.


@pytest.mark.parametrize(("slug", "old"), [("aldwincle", "ALD039"), ("zelston", "ZEL039")])
def test_ticker_chain_is_named_as_two_id_changes(out: Path, slug: str, old: str) -> None:
    [first, second] = messages(qf.check(load(out, slug)), "id_change")
    assert f"{old} ends" in first and f"{old}N starts" in first
    assert f"{old}N ends" in second and f"{old}NN starts" in second


@pytest.mark.parametrize(
    ("slug", "old", "newest"),
    [
        ("aldwincle", "ALD039", "ALD039NN"),
        ("zelston", "ZEL039", "ZEL039NN"),
        ("polperro", "POL019", "POL019NN"),
    ],
)
def test_ticker_chain_joins_to_one_column_with_the_last_id(
    out: Path, clean: Callable[[str, tuple[str, ...]], Path], slug: str, old: str, newest: str
) -> None:
    raw = load(out, slug)
    fixed = qf.fix(raw, "join_ids", on=qf.check(raw), allow=("semantic",)).frame
    assert newest in fixed.columns and old not in fixed.columns
    assert not any("." in str(column) for column in fixed.columns)
    assert (
        differences(fixed.rename(columns={newest: old}), truth(clean, slug, ("ticker_chain",))) == 0
    )


@pytest.mark.parametrize(
    ("slug", "old", "new"),
    [
        ("fotheringhay", "FOT046", "FOT046N"),
        ("ravenglass", "RAV032", "RAV032N"),
        ("buckden", "BUC031", "BUC031N"),
    ],
)
def test_ticker_overlap_joins_with_no_doubled_period(
    out: Path, clean: Callable[[str, tuple[str, ...]], Path], slug: str, old: str, new: str
) -> None:
    raw = load(out, slug)
    [finding] = [m for m in messages(qf.check(raw), "id_change") if m.startswith(old)]
    assert "starts" in finding and "one asset whose identifier changed" in finding
    fixed = qf.fix(raw, "join_ids", on=qf.check(raw), allow=("semantic",)).frame
    assert new in fixed.columns and old not in fixed.columns
    assert not any("." in str(column) for column in fixed.columns)
    assert (
        differences(fixed.rename(columns={new: old}), truth(clean, slug, ("ticker_overlap",))) == 0
    )


@pytest.mark.parametrize(("slug", "old", "new"), [("kersey", "KER044", "KER044N")])
def test_ticker_change_joins_to_the_new_id(
    out: Path, clean: Callable[[str, tuple[str, ...]], Path], slug: str, old: str, new: str
) -> None:
    raw = load(out, slug)
    fixed = qf.fix(raw, "join_ids", on=qf.check(raw), allow=("semantic",)).frame
    assert (
        differences(fixed.rename(columns={new: old}), truth(clean, slug, ("ticker_change",))) == 0
    )


def test_ticker_change_with_a_reverse_split_joins_and_adjusts_to_the_truth(
    out: Path, clean: Callable[[str, tuple[str, ...]], Path]
) -> None:
    # wendens: a 1-for-10 reverse split (WEN002) and a ticker change (WEN041 to WEN041N).
    raw = load(out, "wendens")
    report = qf.check(raw)
    fixed = qf.fix(raw, "join_ids", "adjust_split", on=report, allow=("semantic",)).frame
    expected = truth(clean, "wendens", ("reverse_split", "ticker_change"))
    # Equal to float rounding (one cell differs by 4e-17 from the truth's own rebuild).
    assert largest_gap(fixed.rename(columns={"WEN041N": "WEN041"}), expected) < 1e-9


def test_join_advice_omits_allow_and_the_call_it_gives_is_refused_today(out: Path) -> None:
    # Bug, low: the id_change message says to join with qf.fix(..., 'join_ids'); that call
    # is refused, since join_ids is semantic and needs allow=('semantic',).
    raw = load(out, "aldwincle")
    report = qf.check(raw)
    [advice] = [m for m in messages(report, "id_change") if m.startswith("ALD039 ends")]
    assert "Join them with qf.fix(..., 'join_ids')" in advice
    with pytest.raises(QualityError, match="off until allowed"):
        qf.fix(raw, "join_ids", on=report)


@pytest.mark.parametrize(
    ("slug", "old", "new"),
    [
        ("kersey", "KER044", "KER044N"),
        ("fotheringhay", "FOT046", "FOT046N"),
        ("buckden", "BUC031", "BUC031N"),
    ],
)
def test_signal_ticker_change_is_two_findings_today(
    out: Path, slug: str, old: str, new: str
) -> None:
    # Gap, medium: on a signal file the trailing window leaves the new id blank for ~60 periods,
    # so the gap is beyond id_change_gap and the change reads as an exit plus a late listing.
    report = qf.check(load(out, slug, "signal"))
    assert not messages(report, "id_change", old)
    assert any(
        row["check"] == "early_end" and row["column"] == old
        for row in report.findings.to_dict("records")
    )
    assert any(
        row["check"] == "late_start" and row["column"] == new
        for row in report.findings.to_dict("records")
    )


# Reverse and unadjusted splits.


@pytest.mark.parametrize(
    ("slug", "column"), [("chedworth", "CHE002"), ("minstead", "MIN002"), ("wendens", "WEN002")]
)
def test_reverse_split_is_named_one_for_ten(out: Path, slug: str, column: str) -> None:
    [advice] = messages(qf.check(load(out, slug)), "split_like", column)
    assert "1-for-10 reverse split" in advice and "adjust the bar" in advice


def test_split_unadjusted_is_named_two_for_one(out: Path) -> None:
    [advice] = messages(qf.check(load(out, "minstead")), "split_like", "MIN001")
    assert "-50.7%" in advice and "unadjusted 2-for-1 split" in advice


@pytest.mark.parametrize(
    ("slug", "drop", "columns"),
    [
        ("chedworth", ("reverse_split",), ["CHE002"]),
        ("minstead", ("reverse_split", "split_unadjusted"), ["MIN001", "MIN002"]),
    ],
)
def test_adjust_split_restores_the_clean_returns(
    out: Path,
    clean: Callable[[str, tuple[str, ...]], Path],
    slug: str,
    drop: tuple[str, ...],
    columns: list[str],
) -> None:
    raw = load(out, slug)
    fixed = qf.fix(raw, "adjust_split", on=qf.check(raw), allow=("semantic",)).frame
    expected = truth(clean, slug, drop)
    assert largest_gap(fixed, expected) < 1e-9


# Holiday zeros and zero-for-missing.


@pytest.mark.parametrize("slug", ["chedworth", "kersey", "shilstone"])
def test_holiday_zeros_are_not_called_missing(out: Path, slug: str) -> None:
    raw = load(out, slug)
    assert int((raw == 0).sum().sum()) > 0
    assert not messages(qf.check(raw), "zeros_for_missing")


def test_holiday_zeros_inside_a_stale_run_are_blanked_today(
    out: Path, clean: Callable[[str, tuple[str, ...]], Path]
) -> None:
    # Bug, low: shilstone's stale run (78 zeros, one asset) holds 3 true holiday zeros; the
    # stale_to_missing fix blanks them with the rest.
    raw = load(out, "shilstone")
    report = qf.check(raw)
    assert messages(report, "stale_values", "SHI000") == [
        "SHI000 has 78 zero returns in a row, from 2022-11-30; "
        "check whether prices were carried forward."
    ]
    fixed = qf.fix(raw, "stale_to_missing", on=report, allow=("lossy",)).frame
    expected = truth(clean, "shilstone", ("stale_run",))
    assert int(fixed["SHI000"].isna().sum()) == 78
    assert int((fixed["SHI000"].isna() & (expected["SHI000"] == 0)).sum()) == 3
    assert differences(fixed.drop(columns="SHI000"), expected.drop(columns="SHI000")) == 0


@pytest.mark.parametrize("slug", ["fotheringhay", "zelston"])
def test_zero_for_missing_names_every_zero_cell(out: Path, slug: str) -> None:
    raw = load(out, slug)
    counts = [
        row["count"]
        for row in qf.check(raw).findings.to_dict("records")
        if row["check"] == "zeros_for_missing"
    ]
    assert sum(counts) == int((raw == 0).sum().sum())


@pytest.mark.parametrize(
    ("slug", "join"), [("fotheringhay", ("FOT046", "FOT046N")), ("zelston", ("ZEL039", "ZEL039NN"))]
)
def test_zeros_to_missing_blanks_exactly_the_zero_cells(
    out: Path, clean: Callable[[str, tuple[str, ...]], Path], slug: str, join: tuple[str, str]
) -> None:
    old, newest = join
    raw = load(out, slug)
    once = qf.fix(raw, "join_ids", on=qf.check(raw), allow=("semantic",)).frame
    zeroed = qf.fix(once, "zeros_to_missing", on=qf.check(once), allow=("lossy",)).frame
    drop = ("zero_for_missing", "ticker_overlap" if slug == "fotheringhay" else "ticker_chain")
    expected = truth(clean, slug, drop)
    named = zeroed.rename(columns={newest: old})
    assert int(named.isna().sum().sum()) == int((once == 0).sum().sum())
    kept = named.notna()
    gap = (named.where(kept) - expected.where(kept)).abs()
    assert int((gap > 1e-12).sum().sum()) == 0


# Stale runs.


def test_stale_run_is_named_and_blanked_with_nothing_else_moved(
    out: Path, clean: Callable[[str, tuple[str, ...]], Path]
) -> None:
    raw = load(out, "shilstone")
    report = qf.check(raw)
    assert len(messages(report, "stale_values", "SHI000")) == 1
    fixed = qf.fix(raw, "stale_to_missing", on=report, allow=("lossy",)).frame
    assert int(fixed["SHI000"].isna().sum()) == 78
    assert (
        differences(
            fixed.drop(columns="SHI000"),
            truth(clean, "shilstone", ("stale_run",)).drop(columns="SHI000"),
        )
        == 0
    )


# Outliers, total losses, and percent units.


def test_a_return_below_minus_one_is_named_a_total_loss_today(
    out: Path, clean: Callable[[str, tuple[str, ...]], Path]
) -> None:
    # Bug, high: polperro's POL010 on 2024-11-30 is -153.6%, a 100x fat finger of -1.54%. A simple
    # return cannot fall below -100%, yet the check says "a total loss ... end the series there".
    raw = load(out, "polperro")
    [message] = [m for m in messages(qf.check(raw), "outliers", "POL010") if "total loss" in m]
    assert "loses 154% on 2024-11-30, a total loss" in message
    assert float(raw.loc["2024-11-30", "POL010"]) < -1.0
    assert float(truth(clean, "polperro", ("outlier",)).loc["2024-11-30", "POL010"]) > -0.5


def test_a_total_loss_of_minus_one_hundred_is_named_as_one(out: Path) -> None:
    # Holds: ravenglass's delisting is a -100% return, and the blanks after it are not missing.
    report = qf.check(load(out, "ravenglass"))
    [loss] = [m for m in messages(report, "outliers", "RAV033") if "loses 100%" in m]
    assert "a total loss" in loss
    [ends] = messages(report, "early_end", "RAV033")
    assert "the blanks after it are not missing data" in ends


def test_percent_units_is_named_on_a_percent_nav_with_its_advice(out: Path) -> None:
    # Holds: eyam's NAV returns are in percent (0.63 for 0.63%), and the check says so.
    nav = load(out, "eyam", "nav")
    nav.index = pd.to_datetime(pd.Series(nav.index), unit="D", origin="1899-12-30").dt.date
    report = qf.check(nav)
    advice = messages(report, "percent_units", "fund")
    assert len(advice) == 1 and "fractions are expected, 0.01 for 1%" in advice[0]


@pytest.mark.parametrize("slug", ["polperro", "wendens"])
def test_signal_scores_are_named_as_percent_units_today(out: Path, slug: str) -> None:
    # Bug, medium: a trailing-return score (median size 0.07 to 0.12) is not a daily percent
    # return, yet the check names each column as percentages. kind= has no score value.
    signal = load(out, slug, "signal")
    named = messages(qf.check(signal), "percent_units")
    assert len(named) == PERCENT_NAMED_ON_SIGNAL[slug]
    assert all("returns look like percentages" in m for m in named)


def test_nav_levels_are_named_as_percent_units_today(out: Path) -> None:
    # Bug, medium: barnack's NAV holds levels (100.9, 100.8), not returns, and the check names
    # them as percentages with the advice to divide by 100. percent_to_decimal then gives
    # 1.009, which is a level, not a return.
    nav = load(out, "barnack", "nav")
    named = messages(qf.check(nav), "percent_units")
    assert len(named) == 2 and all("typical size 11" in m for m in named)
    fixed = qf.fix(nav, "percent_to_decimal", allow=("semantic",)).frame
    assert float(fixed.iloc[0, 0]) > 1.0


@pytest.mark.parametrize("slug", ["ilmington", "quenington"])
def test_nav_levels_on_other_funds_are_named_as_percent_units_today(out: Path, slug: str) -> None:
    # Bug, medium: the same misnaming on ilmington (quarterly) and quenington (its NAV file has a
    # title and a Source line; the Source line is removed first).
    nav = pd.read_csv(out / slug / f"{slug}_nav.csv", index_col=0, skiprows=2).iloc[:-1]
    assert any("typical size" in m for m in messages(qf.check(nav), "percent_units"))


# Excel dates, header notes, restated rows, percent text, summary rows.


@pytest.mark.parametrize("slug", ["eyam", "nunney", "uffington"])
def test_excel_serial_dates_are_read_as_1970_dates_today(out: Path, slug: str) -> None:
    # Bug, medium: the NAV dates are Excel serials (42704). pandas reads an integer index as
    # nanoseconds since 1970, so every row lands on 1970-01-01 and the check reports a repeat.
    nav = load(out, slug, "nav")
    assert nav.index.dtype.kind in "iu"
    [repeat] = [m for m in messages(qf.check(nav), "duplicate_dates")]
    assert "the first 1970-01-01" in repeat


def test_excel_serial_dates_convert_to_the_right_dates(out: Path) -> None:
    # Holds, once the user converts them: the serials are days since 1899-12-30.
    nav = load(out, "eyam", "nav")
    dates = pd.to_datetime(pd.Series(nav.index), unit="D", origin="1899-12-30")
    assert dates.iloc[0] == pd.Timestamp("2016-11-30") and dates.iloc[-1] == pd.Timestamp(
        "2026-11-30"
    )


@pytest.mark.parametrize("slug", ["grinton", "orford", "quenington", "alfriston"])
def test_header_notes_stop_pandas_before_qf_sees_the_file(out: Path, slug: str) -> None:
    # Gap, medium: the title lines break pandas' default read with a tokenizer error that names
    # no title. qf has no hook to read the file, and its docs do not say to pass skiprows.
    with pytest.raises(pd.errors.ParserError, match="Expected 2 fields"):
        pd.read_csv(out / slug / f"{slug}_nav.csv", index_col=0)


@pytest.mark.parametrize("slug", ["orford", "quenington", "alfriston"])
def test_the_source_line_after_skiprows_is_refused_by_name(out: Path, slug: str) -> None:
    nav = pd.read_csv(out / slug / f"{slug}_nav.csv", index_col=0, skiprows=2)
    with pytest.raises(QualityError, match="Source: fund administrator"):
        qf.check(nav)


@pytest.mark.parametrize(
    ("slug", "drop", "summary"),
    [
        ("dunsford", ("paren_negatives", "summary_row"), True),
        ("yoxford", ("paren_negatives", "summary_row"), True),
        ("lavenham", ("paren_negatives",), False),
    ],
)
def test_percent_text_and_summary_row_are_repaired_by_the_fixes(
    out: Path,
    clean: Callable[[str, tuple[str, ...]], Path],
    slug: str,
    drop: tuple[str, ...],
    summary: bool,
) -> None:
    nav = load(out, slug, "nav")
    fixes = ("drop_summary_rows", "percent_text") if summary else ("percent_text",)
    fixed = qf.fix(nav, *fixes).frame
    expected = truth(clean, slug, drop, "nav")
    # The truth is text only where a percent quirk is kept; without paren_negatives it is numeric.
    numeric = (
        expected
        if expected.dtypes.map(lambda d: d.kind == "f").all()
        else expected.apply(lambda column: column.str.rstrip("%").astype(float) / 100)
    )
    # The NAV file keeps 4 decimals of percent, so the rounding of the truth is 5e-7 at most.
    assert largest_gap(fixed, numeric) < 1e-6
    assert len(qf.check(fixed).findings) == 0
    if summary:
        assert "Total" not in fixed.index


@pytest.mark.parametrize("slug", ["dunsford", "yoxford", "lavenham", "tideswell"])
def test_parenthesised_percent_text_is_refused_with_generic_advice_today(
    out: Path, slug: str
) -> None:
    # Gap, medium: a refusal of "(0.7406%)" says only "no column is numeric; convert the values to
    # numbers first". It does not name percent text, parentheses, or the percent_text fix.
    nav = load(out, slug, "nav")
    with pytest.raises(QualityError) as caught:
        qf.check(nav)
    message = str(caught.value)
    assert "not numeric" in message
    assert "percent_text" not in message and "parenthes" not in message.lower()


def test_grinton_percent_text_after_skiprows_is_repaired(out: Path) -> None:
    nav = pd.read_csv(out / "grinton" / "grinton_nav.csv", index_col=0, skiprows=2).iloc[:-1]
    fixed = qf.fix(nav, "percent_text").frame
    assert fixed.iloc[0].tolist() == pytest.approx([-0.003337, -0.00319])
    assert len(qf.check(fixed).findings) == 0


@pytest.mark.parametrize("slug", ["hartington", "buckden"])
def test_restated_row_is_named_but_not_repaired_today(out: Path, slug: str) -> None:
    # Gap, medium: the check names the repeated date, but its advice ("keep one row per date") has
    # no fix behind it. drop_repeated_rows drops only exact repeats, so the wrong row stays.
    nav = load(out, slug, "nav")
    assert messages(qf.check(nav), "duplicate_dates")
    fixed = qf.fix(nav, "drop_repeated_rows").frame
    assert int(fixed.index.duplicated().sum()) == 1


def test_restated_row_after_the_text_fix_is_still_a_repeat(out: Path) -> None:
    # Gap, medium: tideswell's restated row shows only after its percent text is read.
    fixed = qf.fix(load(out, "tideswell", "nav"), "percent_text").frame
    [repeat] = messages(qf.check(fixed), "duplicate_dates")
    assert "the first 2022-05-31" in repeat
    assert int(qf.fix(fixed, "drop_repeated_rows").frame.index.duplicated().sum()) == 1


# False alarms: findings only on the columns that carry a habit.


@pytest.mark.parametrize(
    ("slug", "columns"),
    [
        ("kersey", {"KER044"}),
        ("chedworth", {"CHE002"}),
        ("shilstone", {"SHI000"}),
        ("wendens", {"WEN002", "WEN041"}),
        ("ravenglass", {"RAV032", "RAV033"}),
    ],
)
def test_findings_fall_only_on_habit_columns(out: Path, slug: str, columns: set[str]) -> None:
    rows = qf.check(load(out, slug)).findings.to_dict("records")
    assert {row["column"] for row in rows} <= columns
    assert rows


# Saved rules.


@pytest.mark.parametrize("slug", ["wendens", "fotheringhay", "zelston"])
def test_saved_rules_run_equals_the_notebook_calls(out: Path, tmp_path: Path, slug: str) -> None:
    raw = load(out, slug)
    path = tmp_path / f"{slug}.toml"
    RULES.to_toml(path)
    assert qf.Rules.from_toml(path) == RULES
    result = qf.run(raw, qf.Rules.from_toml(path))
    report = qf.check(
        raw, "outliers", "split_like", "id_change", "zeros_for_missing", "stale_values"
    )
    assert result.report.findings.equals(report.findings)
    notebook = qf.fix(
        raw, "join_ids", "adjust_split", "zeros_to_missing", on=report, allow=("semantic", "lossy")
    )
    assert differences(result.frame, notebook.frame) == 0
    assert result.fixed is not None and result.fixed.headline() == notebook.headline()


def test_explicit_successors_cannot_be_saved_in_a_rules_file_today() -> None:
    # Gap, medium: join_ids takes successors= as a dict, but a rule holds only scalars and lists,
    # so an explicit old-to-new pair cannot be written to a rules file.
    with pytest.raises(QualityError, match="must be a str, int, float, bool"):
        qf.Rules().fix("join_ids", successors={"ALD039": "ALD039N"})


# Timing.


def test_check_and_run_on_fotheringhay_are_fast(out: Path) -> None:
    raw = load(out, "fotheringhay")
    assert raw.shape == (1305, 49)
    start = time.perf_counter()
    qf.check(raw)
    check_seconds = time.perf_counter() - start
    start = time.perf_counter()
    qf.check(raw, "outliers", "split_like", "id_change", "zeros_for_missing", "stale_values")
    qf.run(raw, RULES)
    run_seconds = time.perf_counter() - start
    assert check_seconds < 2.0
    assert run_seconds < 2.0
