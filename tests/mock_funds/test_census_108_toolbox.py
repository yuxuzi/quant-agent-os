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
# pairs. Each test records what happened today. Tests named *_is_missed_today pass on today's
# behaviour, which is the gap or bug the findings in findings-108/toolbox.md describe.

PAIR_SLUGS = sorted(PLAN)
RESTATED = tuple(s for s in PAIR_SLUGS if "restated_date" in PLAN[s])
MONTHLY = tuple(s for s in PAIR_SLUGS if FUNDS[s].frequency == "M")
KIND = {
    "scale": "percent_units",
    "lag": "one_day_lag",
    "restatement": "restated_date",
    "offset": "offset",
    "levels": "levels",
    "sign": "sign",
}
Pair = namedtuple("Pair", "named found others zero_notes")
# What the best call (ids=, to_wide duplicates='last' where restated, dates='period' where
# monthly, normalize=True) scored today: causes named (kinds), planted breaks found of 5, other
# break cells, and how many of those carry the zero-for-blank note.
EXPECT: dict[str, Pair] = {
    "alderbury": Pair(("percent_units",), 5, 0, 0),
    "ashwell": Pair(("percent_units",), 5, 16, 16),
    "bramhope": Pair((), 5, 0, 0),
    "calloway": Pair((), 5, 682, 682),
    "chillington": Pair((), 5, 54770, 0),
    "dalbury": Pair((), 5, 0, 0),
    "easthorpe": Pair(("percent_units",), 5, 20, 20),
    "eskerfield": Pair(("percent_units",), 5, 0, 0),
    "fairlight": Pair((), 5, 0, 0),
    "gatcombe": Pair(("percent_units",), 5, 222, 222),
    "hendon": Pair(("one_day_lag",), 5, 60, 0),
    "ilkley": Pair(("percent_units",), 5, 25, 25),
    "ivelmoor": Pair((), 5, 0, 0),
    "kirkby": Pair((), 5, 0, 0),
    "langthwaite": Pair(("percent_units",), 5, 1, 1),
    "marlowe": Pair(("percent_units",), 5, 0, 0),
    "meldreth": Pair((), 5, 0, 0),
    "northcote": Pair((), 5, 67855, 23),
    "oakhanger": Pair((), 5, 84, 84),
    "orby": Pair((), 5, 14, 14),
    "pickering": Pair(("percent_units",), 5, 38, 38),
    "quenby": Pair((), 5, 15640, 0),
    "quorndon": Pair((), 5, 0, 0),
    "riddlesden": Pair(("percent_units",), 5, 0, 0),
    "saltash": Pair((), 5, 0, 0),
    "sawley": Pair((), 5, 0, 0),
    "tidewater": Pair((), 5, 46945, 0),
    "tollerton": Pair((), 5, 17527, 0),
    "ulverston": Pair(("percent_units",), 5, 0, 0),
    "uplyme": Pair((), 5, 648, 648),
    "varley": Pair(("one_day_lag",), 4, 6, 0),
    "vobster": Pair(("percent_units",), 5, 18, 18),
    "wrington": Pair((), 5, 0, 0),
    "yealmpton": Pair(("offset", "percent_units"), 0, 81, 0),
    "zouch": Pair((), 5, 783, 783),
}
# The restated date is named only when the first posting is kept and nothing else dilutes it.
RESTATED_NAMED_FIRST = frozenset(
    {
        "dalbury",
        "fairlight",
        "ivelmoor",
        "kirkby",
        "meldreth",
        "quorndon",
        "saltash",
        "sawley",
        "wrington",
    }
)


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
def test_best_call_scores_each_pair_as_measured_today(
    slug: str, best: dict[str, tuple[Any, Pair]]
) -> None:
    """Causes named, planted breaks found of 5, other breaks, and zero-note breaks, per pair."""
    assert best[slug][1] == EXPECT[slug], slug


def test_planted_causes_named_and_breaks_found_totals_today(
    built: tuple[Path, dict[str, dict[str, Any]]], best: dict[str, tuple[Any, Pair]]
) -> None:
    """Across 35 pairs: 72 planted causes, 15 named as causes; 169 of 175 breaks found; 205,435
    other break cells."""
    _, answers = built
    planted = 0
    named = 0
    for slug in PAIR_SLUGS:
        score = best[slug][1]
        for cause in PLAN[slug]:
            planted += 1
            key = {
                "percent_units": "percent_units",
                "one_day_lag": "one_day_lag",
                "restated_date": "restated_date",
            }.get(cause)
            if key is not None and key in score.named:
                named += 1
    assert (planted, named) == (72, 15)
    assert sum(score.found for _, score in best.values()) == 169
    assert sum(score.others for _, score in best.values()) == 205435
    assert sum(len(answers[s]["breaks"]) for s in PAIR_SLUGS) == 175


def test_first_call_gives_no_comparison_at_any_pair_is_missed_today(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """The first call, with no argument, either refuses (a restated pair) or finds no shared
    column (every pair: the ids differ)."""
    root, _ = built
    refused = 0
    no_cells = 0
    for slug in PAIR_SLUGS:
        ours, vendor = _files(root, slug)
        try:
            comparison = qf.compare(ours, vendor, value="value")
        except QualityError:
            refused += 1
            continue
        assert comparison.headline() == "no cells on both sides: nothing to compare", slug
        no_cells += 1
    assert refused == len(RESTATED)
    assert refused + no_cells == len(PAIR_SLUGS)


def test_hendon_first_call_names_neither_the_lag_nor_the_renames_is_missed_today(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """Hendon is one day late and renamed; the first call's lines say neither, and no ids= hint."""
    root, _ = built
    ours, vendor = _files(root, "hendon")
    lines = qf.compare(ours, vendor, value="value").structure.lines()
    assert not any("probable rename" in line or "ids=" in line for line in lines)
    assert not any("lag" in line or "period" in line for line in lines)
    assert "dates: 1304 on both sides, 1 only left, 0 only right" in lines[2]


def test_restated_refusal_names_an_argument_compare_does_not_take_is_missed_today(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """The refusal tells the user to pass duplicates='last', which compare does not accept."""
    root, _ = built
    ours, vendor = _files(root, "calloway")
    with pytest.raises(QualityError) as caught:
        qf.compare(ours, vendor, value="value")
    assert "duplicates='last'" in str(caught.value)
    assert "duplicates" not in inspect.signature(qf.compare).parameters
    assert "duplicates" in inspect.signature(qf.to_wide).parameters


def test_restated_pairs_need_to_wide_before_compare_correction(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """Each of the 24 restated pairs needs a to_wide(duplicates=) step the tool did not suggest."""
    root, answers = built
    assert len(RESTATED) == 24
    for slug in RESTATED:
        ours, vendor = _files(root, slug)
        with pytest.raises(QualityError):
            qf.compare(ours, vendor, value="value")
        wide = qf.to_wide(vendor, value="value", duplicates="last")
        assert not wide.index.duplicated().any()
        comparison = qf.compare(ours, wide, ids=_ids(vendor, answers[slug]))
        assert comparison.headline()


def test_suffix_pairs_get_no_probable_rename_is_missed_today(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """All 18 suffix pairs also plant percent units, and rename detection compares raw values, so
    no rename is suggested for any of them."""
    root, answers = built
    suffix = [s for s in PAIR_SLUGS if answers[s]["renames"]["style"] == "suffix"]
    assert len(suffix) == 18
    for slug in suffix:
        assert "percent_units" in answers[slug]["planted"], slug
        ours, vendor = _files(root, slug)
        kwargs: dict[str, Any] = {"dates": "period"} if slug in MONTHLY else {}
        comparison = qf.compare(ours, _wide(slug, vendor, "last"), **kwargs)
        assert comparison.structure.renames == (), slug


def test_code_pairs_get_their_true_rename_and_false_ones_on_constant_returns_is_missed_today(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """Each of the 17 code pairs has its true rename among the suggestions. Positive-skew funds
    repeat one steady return, so other columns match it: fairlight gets 255 wrong suggestions
    of 270, varley 20 of 25."""
    root, answers = built
    code = [s for s in PAIR_SLUGS if answers[s]["renames"]["style"] == "code"]
    assert len(code) == 17
    wrong: dict[str, tuple[int, int]] = {}
    for slug in code:
        ours, vendor = _files(root, slug)
        kwargs: dict[str, Any] = {"dates": "period"} if slug in MONTHLY else {}
        renames = qf.compare(ours, _wide(slug, vendor, "last"), **kwargs).structure.renames
        bad = sum(1 for left, right, _, _ in renames if right != "V" + left)
        if bad:
            wrong[slug] = (bad, len(renames))
        if "one_day_lag" not in PLAN[slug]:  # a lagged pair's values do not match (hendon)
            assert any(right == "V" + left for left, right, _, _ in renames), slug
    assert wrong == {"fairlight": (255, 270), "varley": (20, 25)}


def test_monthly_pairs_need_dates_period_and_the_first_call_says_nothing_correction(
    built: tuple[Path, dict[str, dict[str, Any]]], best: dict[str, tuple[Any, Pair]]
) -> None:
    """Nine monthly pairs: with the default dates= nothing overlaps, and no line says why or
    suggests dates='period'. With dates='period' all their planted breaks are found."""
    root, answers = built
    assert len(MONTHLY) == 9
    for slug in MONTHLY:
        ours, vendor = _files(root, slug)
        exact = qf.compare(ours, _wide(slug, vendor, "last"), ids=_ids(vendor, answers[slug]))
        assert exact.structure.dates_both == 0, slug
        assert not any("period" in line for line in exact.structure.lines()), slug
        assert best[slug][1].found == 5, slug


def test_percent_and_lag_together_name_no_cause_is_missed_today(
    best: dict[str, tuple[Any, Pair]],
) -> None:
    """A vendor in percent and one day late: compare names neither cause, and agrees on no cell
    (tidewater 46,950 breaks in 30 columns)."""
    for slug in ("tidewater", "quenby", "chillington", "tollerton", "northcote"):
        comparison = best[slug][0]
        assert comparison.causes == (), slug
        assert comparison.headline().startswith("0 of "), slug
    assert len(best["tidewater"][0].breaks) == 46950


def test_yealmpton_names_a_fee_offset_and_its_breaks_land_a_day_late_is_missed_today(
    built: tuple[Path, dict[str, dict[str, Any]]], best: dict[str, tuple[Any, Pair]]
) -> None:
    """A percent-and-lag pair: an offset 'a fee, a spread, or a different basis' is named, the lag
    is not, and each of the five planted breaks sits on the vendor's date, not ours."""
    _, answers = built
    comparison = best["yealmpton"][0]
    offsets = [c for c in comparison.causes if c.kind == "offset"]
    assert offsets and not offsets[0].applied
    assert "a fee, a spread, or a different basis" in offsets[0].text
    assert not any(c.kind == "lag" for c in comparison.causes)
    cells = set(_cells(comparison, "yealmpton"))
    on_vendor_date = sum(
        1 for h in answers["yealmpton"]["breaks"] if (h["vendor_date"], h["asset"]) in cells
    )
    assert on_vendor_date == 5


def test_restated_date_is_not_named_under_percent_units_is_missed_today(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """Alderbury (percent units, restated date), keeping the first posting: the restated date
    breaks on all 16 columns, yet no restatement is named. The restatement is judged before
    normalize, when percent breaks every cell."""
    root, answers = built
    ours, vendor = _files(root, "alderbury")
    comparison = qf.compare(
        ours,
        _wide("alderbury", vendor, "first"),
        ids=_ids(vendor, answers["alderbury"]),
        normalize=True,
    )
    assert not any(c.kind == "restatement" for c in comparison.causes)
    restated_date = answers["alderbury"]["restated_date"]["date"]
    on_date = [cell for cell in _cells(comparison, "alderbury") if cell[0] == restated_date]
    assert len(on_date) == 16


def test_restated_date_named_only_when_first_is_kept_and_nothing_dilutes_is_missed_today(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """With duplicates='last' (the truth) no restatement is named at any of the 24 pairs. With
    'first', nine are named; the rest are not, most of them because percent units or zeros
    for blanks hide the restated date."""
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
    assert last_named == set()
    assert first_named == RESTATED_NAMED_FIRST


def test_zeros_dilute_the_restatement_at_calloway_is_missed_today(
    built: tuple[Path, dict[str, dict[str, Any]]],
) -> None:
    """Calloway keeps the first posting: 25 restated-date breaks sit among 712 breaks, zero-for-
    blank cells supply 682 of them, and the restatement is below the half-of-breaks rule."""
    root, answers = built
    ours, vendor = _files(root, "calloway")
    comparison = qf.compare(
        ours,
        _wide("calloway", vendor, "first"),
        ids=_ids(vendor, answers["calloway"]),
        normalize=True,
    )
    assert len(comparison.breaks) == 712
    restated_date = answers["calloway"]["restated_date"]["date"]
    assert sum(1 for cell in _cells(comparison, "calloway") if cell[0] == restated_date) == 25
    assert not any(c.kind == "restatement" for c in comparison.causes)


def test_zero_for_blank_cells_show_as_breaks_with_a_note_only_is_missed_today(
    built: tuple[Path, dict[str, dict[str, Any]]], best: dict[str, tuple[Any, Pair]]
) -> None:
    """Uplyme: 653 breaks, of which 648 are zeros written for blanks. They are not a cause, and
    normalize cannot move them; the only sign is a note on each break."""
    _, answers = built
    comparison = best["uplyme"][0]
    assert answers["uplyme"]["zeros_for_blanks"]["count"] == 648
    assert len(comparison.breaks) == 653
    assert comparison.causes == ()
    assert set(comparison.breaks["kind"]) == {"missing_left", "differ"}
    assert comparison.breaks["note"].astype(str).str.len().gt(0).sum() == 648


def test_notice_repeats_one_cause_per_column_and_crowds_out_the_breaks_is_missed_today(
    built: tuple[Path, dict[str, dict[str, Any]]], best: dict[str, tuple[Any, Pair]]
) -> None:
    """to_notice shows ten facts. Hendon's ten are the same lag cause, 60 times; eskerfield's ten
    are the same scale cause; riddlesden's ten are nine scale causes and one break. The notice
    title counts a cause per column: '60 cause(s)' for one planted lag."""
    notes = {
        slug: best[slug][0].to_notice(name=slug) for slug in ("hendon", "eskerfield", "riddlesden")
    }
    hendon, eskerfield, riddlesden = notes["hendon"], notes["eskerfield"], notes["riddlesden"]
    assert "60 cause(s)" in hendon.subject
    assert all(label == "cause lag" for label, _ in hendon.facts[:10])
    assert not any(label.startswith("breaks in") for label, _ in hendon.facts[:10])
    assert all(label == "cause scale" for label, _ in eskerfield.facts[:10])
    assert not any(label.startswith("breaks in") for label, _ in eskerfield.facts[:10])
    assert "15 cause(s)" in eskerfield.subject
    labels = [label for label, _ in riddlesden.facts[:10]]
    assert labels[:9] == ["cause scale"] * 9
    assert labels[9] == "breaks in RID000"


def test_normalize_leaves_a_break_on_the_last_date_of_each_lagged_column_is_missed_today(
    best: dict[str, tuple[Any, Pair]],
) -> None:
    """Hendon, after normalize: the vendor's values move back one date, so each column's last date
    is blank on the vendor side. That is 60 breaks the headline counts (65 in 60 columns)."""
    comparison = best["hendon"][0]
    last = str(comparison.left.index[-1])[:10]
    edge = comparison.breaks[comparison.breaks["date"].astype(str).str[:10] == last]
    assert len(edge) == 60
    assert set(edge["kind"]) == {"missing_right"}
    assert (
        comparison.headline() == "78,175 of 78,240 cells agree; 60 causes; 65 breaks in 60 columns"
    )


def test_a_flat_lagged_column_keeps_its_planted_break_a_day_late_is_missed_today(
    best: dict[str, tuple[Any, Pair]],
) -> None:
    """Varley's cash column is exactly zero, so the lag is not named for it, and its planted break
    is reported on the vendor's date: four of five breaks found after the lag."""
    cells = _cells(best["varley"][0], "varley")
    assert ("2022-12-06", "VAR005") in cells
    assert ("2022-12-05", "VAR005") not in cells
    assert best["varley"][1].found == 4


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
    """What a user had to add to reach the best call: ids= at every pair (a suffix rule at 18, a
    mapping at 17, since IdRules has no prefix rule), duplicates at 24 restated pairs, dates=
    'period' at 9 monthly pairs, and normalize=True at the 20 with percent units or a lag."""
    _, answers = built
    ids_mapping = [s for s in PAIR_SLUGS if answers[s]["renames"]["style"] == "code"]
    assert len(ids_mapping) == 17
    needs_normalize = [s for s in PAIR_SLUGS if {"percent_units", "one_day_lag"} & set(PLAN[s])]
    assert len(needs_normalize) == 20
    total = len(PAIR_SLUGS) + len(RESTATED) + len(MONTHLY) + len(needs_normalize)
    assert total == 88
