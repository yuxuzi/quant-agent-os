import sys
from pathlib import Path

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}
PLAN = census_build.vendor_plan()

import inspect  # noqa: E402
import time  # noqa: E402
from collections import namedtuple  # noqa: E402
from typing import Any  # noqa: E402

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from quant_toolbox.quality import frame as qf  # noqa: E402
from quant_toolbox.quality._model import QualityError  # noqa: E402

# Census round 1.0.8, group T (toolbox): a notebook user runs qf.compare on each of the 35 vendor
# pairs. Each test records what happens. Tests named *_holds were *_is_missed_today in round K5 and
# pass since the compare fix round, which fixed the gaps and bugs findings-108/toolbox.md describes;
# *_correction tests record what a user must still add.

PAIR_SLUGS = sorted(PLAN)
RESTATED = tuple(s for s in PAIR_SLUGS if "restated_date" in PLAN[s])
MONTHLY = tuple(s for s in PAIR_SLUGS if FUNDS[s].frequency == "M")
KIND = {
    "scale": "percent_units",
    "lag": "one_day_lag",
    "restatement": "restated_date",
    "zeros": "zeros_for_blanks",
    "dates": "month_start_dates",
    "offset": "offset",
    "levels": "levels",
    "sign": "sign",
}
Pair = namedtuple("Pair", "named found others zero_notes")
# What the best call (ids=, to_wide duplicates='last' where restated, dates='period' where
# monthly, normalize=True) scores: every planted cause named, the five planted breaks found, no
# other break, and no zero-for-blank cell left to carry a note.
EXPECT: dict[str, Pair] = {slug: Pair(tuple(sorted(PLAN[slug])), 5, 0, 0) for slug in sorted(PLAN)}


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, dict[str, Any]]]:
    """The 35 vendor pairs' files, built once; each pair's planted answers."""
    root = tmp_path_factory.mktemp("census_108_toolbox")
    answers: dict[str, dict[str, Any]] = {}
    for slug in PAIR_SLUGS:
        answers[slug] = census_build.build_fund(FUNDS[slug], root)["vendor_pair"]
    return root, answers


def _files(root: Path, slug: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """A user's pandas reads: our wide returns and the vendor's long file."""
    folder = root / slug
    ours = pd.read_csv(folder / f"{slug}_returns.csv", index_col=0, parse_dates=True)
    vendor = pd.read_csv(folder / f"{slug}_vendor_returns.csv")
    return ours, vendor


def _ids(vendor: pd.DataFrame, answers: dict[str, Any]) -> dict[str, str]:
    """The mapping a user writes for ids=: strip the suffix, or drop the V prefix."""
    names = sorted(vendor["id"].unique())
    if answers["renames"]["style"] == "suffix":
        return {name: name.removesuffix(" US Equity") for name in names}
    return {name: name[1:] for name in names}


def _wide(slug: str, vendor: pd.DataFrame, duplicates: str = "refuse") -> pd.DataFrame:
    """The vendor file pivoted. A restated pair needs duplicates= here, not in compare."""
    return qf.to_wide(
        vendor, value="value", duplicates=duplicates if slug in RESTATED else "refuse"
    )


def _best(root: Path, slug: str, answers: dict[str, Any], *, duplicates: str = "last") -> Any:
    """The best call a user reaches with the docs: ids=, duplicates, dates, normalize."""
    ours, vendor = _files(root, slug)
    kwargs: dict[str, Any] = {"ids": _ids(vendor, answers), "normalize": True}
    if slug in MONTHLY:
        kwargs["dates"] = "period"
    return qf.compare(ours, _wide(slug, vendor, duplicates), **kwargs)


def _cells(comparison: Any, slug: str) -> list[tuple[str, str]]:
    """Each break as (date, column), the date cut to a month for a monthly pair."""
    n = 7 if slug in MONTHLY else 10
    breaks = comparison.breaks
    return [(str(d)[:n], str(c)) for d, c in zip(breaks["date"], breaks["column"], strict=True)]


def _score(comparison: Any, slug: str, answers: dict[str, Any]) -> Pair:
    n = 7 if slug in MONTHLY else 10
    cells = _cells(comparison, slug)
    planted = [(h["date"][:n], h["asset"]) for h in answers["breaks"]]
    planted_set = set(planted)
    found = sum(1 for cell in planted if cell in set(cells))
    others = sum(1 for cell in cells if cell not in planted_set)
    zero_notes = int((comparison.breaks["note"].astype(str).str.len() > 0).sum())
    named = tuple(sorted({KIND[c.kind] for c in comparison.causes}))
    return Pair(named, found, others, zero_notes)


@pytest.fixture(scope="module")
def best(built: tuple[Path, dict[str, dict[str, Any]]]) -> dict[str, tuple[Any, Pair]]:
    """Each pair's best-call comparison and its score, computed once."""
    root, answers = built
    out: dict[str, tuple[Any, Pair]] = {}
    for slug in PAIR_SLUGS:
        comparison = _best(root, slug, answers[slug])
        out[slug] = (comparison, _score(comparison, slug, answers[slug]))
    return out


@pytest.mark.parametrize("slug", PAIR_SLUGS)
def test_best_call_names_every_cause_and_finds_every_break_holds(
    slug: str, best: dict[str, tuple[Any, Pair]]
) -> None:
    """Causes named, planted breaks found of 5, other breaks, and zero-note breaks, per pair."""
    assert best[slug][1] == EXPECT[slug], slug


def test_planted_causes_named_and_breaks_found_totals_holds(
    built: tuple[Path, dict[str, dict[str, Any]]], best: dict[str, tuple[Any, Pair]]
) -> None:
    """Across 35 pairs: 72 planted causes, all 72 named; 175 of 175 breaks found; no other break
    cell (round K5: 15 named, 169 found, 205,435 others)."""
    _, answers = built
    planted = sum(len(PLAN[slug]) for slug in PAIR_SLUGS)
    named = sum(1 for slug in PAIR_SLUGS for cause in PLAN[slug] if cause in best[slug][1].named)
    assert (planted, named) == (72, 72)
    assert sum(score.found for _, score in best.values()) == 175
    assert sum(score.others for _, score in best.values()) == 0
    assert sum(len(answers[s]["breaks"]) for s in PAIR_SLUGS) == 175


def test_the_long_vendor_file_scores_the_same_without_to_wide_holds(
    built: tuple[Path, dict[str, dict[str, Any]]], best: dict[str, tuple[Any, Pair]]
) -> None:
    """compare reads the vendor's long file as it arrives: a restated date keeps its last posting
    and is named, so every pair scores as the to_wide call does."""
    root, answers = built
    for slug in PAIR_SLUGS:
        ours, vendor = _files(root, slug)
        kwargs: dict[str, Any] = {"ids": _ids(vendor, answers[slug]), "normalize": True}
        if slug in MONTHLY:
            kwargs["dates"] = "period"
        comparison = qf.compare(ours, vendor, value="value", **kwargs)
        assert _score(comparison, slug, answers[slug]) == EXPECT[slug], slug


def test_first_call_says_what_is_missing_at_every_pair_holds(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """The first call, with no argument, refuses no pair. Every headline says what is missing: the
    probable renames and ids= where dates overlap, and dates='period' where they do not."""
    root, _ = built
    for slug in PAIR_SLUGS:
        ours, vendor = _files(root, slug)
        headline = qf.compare(ours, vendor, value="value").headline()
        assert headline.startswith("no cells on both sides: nothing to compare; "), slug
        assert "ids=" in headline, slug
        assert ("dates='period'" in headline) == (slug in MONTHLY), slug


def test_hendon_first_call_names_its_renames_holds(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """Hendon is one day late and renamed; the first call still finds all 60 renames, one period
    apart, and says ids= makes them."""
    root, _ = built
    ours, vendor = _files(root, "hendon")
    comparison = qf.compare(ours, vendor, value="value")
    assert {(left, right) for left, right, _, _ in comparison.structure.renames} == {
        (name, "V" + name) for name in ours.columns
    }
    assert "60 probable renames" in comparison.headline()
    assert "dates: 1304 on both sides, 1 only left, 0 only right" in comparison.structure.lines()[2]


def test_a_restated_long_vendor_keeps_its_last_posting_and_names_it_holds(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """compare no longer refuses a long file with a date posted twice, nor suggests an argument it
    does not take: it keeps the last posting and names the restatement. to_wide still refuses
    unless told which posting to keep, and its message names its own duplicates=."""
    root, answers = built
    ours, vendor = _files(root, "calloway")
    comparison = qf.compare(ours, vendor, value="value", ids=_ids(vendor, answers["calloway"]))
    restated = [c for c in comparison.causes if c.kind == "restatement"]
    assert len(restated) == 1 and restated[0].applied
    assert answers["calloway"]["restated_date"]["date"] in restated[0].text
    assert "last posting" in restated[0].text
    assert "duplicates" not in inspect.signature(qf.compare).parameters
    with pytest.raises(QualityError, match="duplicates='last'"):
        qf.to_wide(vendor, value="value")


def test_restated_pairs_compare_without_to_wide_holds(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """Each of the 24 restated pairs compares as it arrives, with the restatement named."""
    root, answers = built
    assert len(RESTATED) == 24
    for slug in RESTATED:
        ours, vendor = _files(root, slug)
        kwargs: dict[str, Any] = {"ids": _ids(vendor, answers[slug])}
        if slug in MONTHLY:
            kwargs["dates"] = "period"
        comparison = qf.compare(ours, vendor, value="value", **kwargs)
        assert any(c.kind == "restatement" for c in comparison.causes), slug


def test_suffix_pairs_get_their_probable_renames_under_percent_units_holds(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """All 18 suffix pairs also plant percent units; renames are tested under the scale too, so
    each pair gets its true renames and no other."""
    root, answers = built
    suffix = [s for s in PAIR_SLUGS if answers[s]["renames"]["style"] == "suffix"]
    assert len(suffix) == 18
    for slug in suffix:
        assert "percent_units" in answers[slug]["planted"], slug
        ours, vendor = _files(root, slug)
        kwargs: dict[str, Any] = {"dates": "period"} if slug in MONTHLY else {}
        comparison = qf.compare(ours, _wide(slug, vendor, "last"), **kwargs)
        found = {(left, right) for left, right, _, _ in comparison.structure.renames}
        assert found == {(name, name + " US Equity") for name in ours.columns}, slug


def test_code_pairs_get_only_true_renames_holds(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """The 17 code pairs get only true renames (round K5: fairlight 255 wrong of 270, varley 20 of
    25). A column that holds one value (or one value on all but a date) gives no evidence, so it
    gets none: dalbury 1, fairlight 5, and varley 1 such columns."""
    root, answers = built
    code = [s for s in PAIR_SLUGS if answers[s]["renames"]["style"] == "code"]
    assert len(code) == 17
    missing: dict[str, int] = {}
    for slug in code:
        ours, vendor = _files(root, slug)
        kwargs: dict[str, Any] = {"dates": "period"} if slug in MONTHLY else {}
        renames = qf.compare(ours, _wide(slug, vendor, "last"), **kwargs).structure.renames
        assert all(right == "V" + left for left, right, _, _ in renames), slug
        if len(renames) < len(ours.columns):
            missing[slug] = len(ours.columns) - len(renames)
    assert missing == {"dalbury": 1, "fairlight": 5, "varley": 1}


def test_monthly_pairs_get_the_dates_period_hint_holds(
    built: tuple[Path, dict[str, dict[str, Any]]], best: dict[str, tuple[Any, Pair]]
) -> None:
    """Nine monthly pairs: with the default dates= nothing overlaps, and a structure line now says
    dates='period' matches them. With dates='period' the month-start dates are named as a cause,
    and all their planted breaks are found."""
    root, answers = built
    assert len(MONTHLY) == 9
    for slug in MONTHLY:
        ours, vendor = _files(root, slug)
        exact = qf.compare(ours, _wide(slug, vendor, "last"), ids=_ids(vendor, answers[slug]))
        assert exact.structure.dates_both == 0, slug
        assert any("dates='period' matches" in line for line in exact.structure.lines()), slug
        assert "month_start_dates" in best[slug][1].named, slug
        assert best[slug][1].found == 5, slug


def test_percent_and_lag_together_name_both_causes_holds(
    best: dict[str, tuple[Any, Pair]],
) -> None:
    """A vendor in percent and one day late: both causes are named and applied, and only the
    planted breaks are left (round K5: no cause, tidewater 46,950 breaks)."""
    for slug in ("tidewater", "quenby", "chillington", "tollerton", "northcote", "yealmpton"):
        comparison = best[slug][0]
        kinds = {c.kind for c in comparison.causes if c.column is not None}
        assert kinds == {"scale", "lag"}, slug
        assert all(c.applied for c in comparison.causes if c.column is not None), slug
        assert len(comparison.breaks) == 5, slug


def test_yealmpton_names_no_fee_offset_and_dates_its_breaks_on_our_dates_holds(
    built: tuple[Path, dict[str, dict[str, Any]]], best: dict[str, tuple[Any, Pair]]
) -> None:
    """A percent-and-lag pair: no offset is named, the lag is, and each of the five planted breaks
    sits on our date."""
    _, answers = built
    comparison = best["yealmpton"][0]
    assert not any(c.kind == "offset" for c in comparison.causes)
    assert any(c.kind == "lag" for c in comparison.causes)
    cells = set(_cells(comparison, "yealmpton"))
    assert all((h["date"], h["asset"]) in cells for h in answers["yealmpton"]["breaks"])


def test_restated_date_is_named_under_percent_units_holds(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """Alderbury (percent units, restated date), keeping the first posting: the restatement is
    named, and the restated date breaks on all 16 columns, since the first posting is the wrong
    one."""
    root, answers = built
    ours, vendor = _files(root, "alderbury")
    comparison = qf.compare(
        ours,
        _wide("alderbury", vendor, "first"),
        ids=_ids(vendor, answers["alderbury"]),
        normalize=True,
    )
    assert any(c.kind == "restatement" for c in comparison.causes)
    restated_date = answers["alderbury"]["restated_date"]["date"]
    on_date = [cell for cell in _cells(comparison, "alderbury") if cell[0] == restated_date]
    assert len(on_date) == 16


def test_restated_date_named_whichever_posting_is_kept_holds(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """With duplicates='last' (the truth) or 'first', the restatement is named at all 24 pairs
    (round K5: none with 'last', nine with 'first')."""
    root, answers = built
    last_named: set[str] = set()
    first_named: set[str] = set()
    for slug in RESTATED:
        ours, vendor = _files(root, slug)
        kwargs: dict[str, Any] = {"ids": _ids(vendor, answers[slug]), "normalize": True}
        if slug in MONTHLY:
            kwargs["dates"] = "period"
        for variant, named in (("last", last_named), ("first", first_named)):
            comparison = qf.compare(ours, _wide(slug, vendor, variant), **kwargs)
            if any(c.kind == "restatement" for c in comparison.causes):
                named.add(slug)
    assert last_named == set(RESTATED)
    assert first_named == set(RESTATED)


def test_zeros_no_longer_dilute_the_restatement_at_calloway_holds(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """Calloway keeps the first posting: the zero-for-blank cells are named and blanked, so the
    breaks are the 25 restated-date cells and the five planted ones, and the restatement is
    named (round K5: 712 breaks, no restatement)."""
    root, answers = built
    ours, vendor = _files(root, "calloway")
    comparison = qf.compare(
        ours,
        _wide("calloway", vendor, "first"),
        ids=_ids(vendor, answers["calloway"]),
        normalize=True,
    )
    assert len(comparison.breaks) == 30
    restated_date = answers["calloway"]["restated_date"]["date"]
    assert sum(1 for cell in _cells(comparison, "calloway") if cell[0] == restated_date) == 25
    assert any(c.kind == "restatement" for c in comparison.causes)
    assert any(c.kind == "zeros" and c.applied for c in comparison.causes)


def test_zero_for_blank_cells_are_a_cause_normalize_applies_holds(
    built: tuple[Path, dict[str, dict[str, Any]]], best: dict[str, tuple[Any, Pair]]
) -> None:
    """Uplyme: 648 zeros written for blanks are one named cause, and normalize blanks them, so
    only the five planted breaks are left (round K5: 653 breaks, a note on each zero)."""
    _, answers = built
    comparison = best["uplyme"][0]
    assert answers["uplyme"]["zeros_for_blanks"]["count"] == 648
    zeros = [c for c in comparison.causes if c.kind == "zeros"]
    assert len(zeros) == 1 and zeros[0].applied and "648 cells" in zeros[0].text
    assert len(comparison.breaks) == 5
    assert set(comparison.breaks["kind"]) == {"differ"}


def test_notice_lists_breaks_first_and_each_cause_once_holds(
    built: tuple[Path, dict[str, dict[str, Any]]], best: dict[str, tuple[Any, Pair]]
) -> None:
    """to_notice shows the breaking columns first, then each cause once with its column count.
    The title counts causes, not columns: '1 cause(s)' for hendon's one lag (round K5: 60)."""
    notes = {
        slug: best[slug][0].to_notice(name=slug) for slug in ("hendon", "eskerfield", "riddlesden")
    }
    hendon, eskerfield, riddlesden = notes["hendon"], notes["eskerfield"], notes["riddlesden"]
    assert "1 cause(s), 5 column(s) with breaks" in hendon.subject
    assert [label for label, _ in hendon.facts] == [
        *(f"breaks in {c}" for c in ("HEN004", "HEN005", "HEN012", "HEN028", "HEN054")),
        "cause lag",
    ]
    assert hendon.facts[-1][1].endswith("(60 columns)")
    assert "2 cause(s)" in eskerfield.subject
    assert [label for label, _ in eskerfield.facts][-2:] == ["cause dates", "cause scale"]
    labels = [label for label, _ in riddlesden.facts]
    assert all(label.startswith("breaks in ") for label in labels[:-1])
    assert labels[-1] == "cause scale"


def test_normalize_leaves_the_lag_edge_out_with_a_note_holds(
    best: dict[str, tuple[Any, Pair]],
) -> None:
    """Hendon, after normalize: the last date has no vendor value to move back, so it is left out
    of the comparison with a note, not counted as 60 breaks."""
    comparison = best["hendon"][0]
    assert comparison.headline() == "78,175 of 78,180 cells agree; 1 cause; 5 breaks in 5 columns"
    assert any(note.startswith("left out: 2026-11-30") for note in comparison.structure.notes)


def test_a_flat_lagged_column_takes_the_files_lag_holds(
    best: dict[str, tuple[Any, Pair]],
) -> None:
    """Varley's cash column is exactly zero, so its own values cannot show the lag; the file's lag
    is applied to it too, and its planted break is reported on our date: five of five found."""
    cells = _cells(best["varley"][0], "varley")
    assert ("2022-12-05", "VAR005") in cells
    assert ("2022-12-06", "VAR005") not in cells
    assert best["varley"][1].found == 5


def test_compare_on_the_widest_pair_under_a_second_holds(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """Hendon has 60 ids: the best-call compare takes well under a second."""
    root, answers = built
    ours, vendor = _files(root, "hendon")
    wide = _wide("hendon", vendor, "last")
    started = time.perf_counter()
    qf.compare(ours, wide, ids=_ids(vendor, answers["hendon"]), normalize=True)
    assert time.perf_counter() - started < 1.0


def test_user_corrections_across_the_pairs_correction(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """What a user still adds to reach the best call: ids= at every pair (a suffix rule at 18, a
    mapping at 17, since IdRules has no prefix rule), dates='period' at 9 monthly pairs, and
    normalize=True at the 25 with percent units, a lag, or zeros for blanks. The 24 restated pairs
    no longer need to_wide (round K5: 88 corrections)."""
    _, answers = built
    ids_mapping = [s for s in PAIR_SLUGS if answers[s]["renames"]["style"] == "code"]
    assert len(ids_mapping) == 17
    needs_normalize = [
        s for s in PAIR_SLUGS if {"percent_units", "one_day_lag", "zeros_for_blanks"} & set(PLAN[s])
    ]
    total = len(PAIR_SLUGS) + len(MONTHLY) + len(needs_normalize)
    assert (len(needs_normalize), total) == (25, 69)
