"""examples/mock-funds/census: 125 funds' files served and called as a client would, offline.

Each assertion is a census finding kept true: a figure that matches the generator's numpy-only
known answer, or a data habit the platform must name rather than hide.
"""

import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import census_build  # noqa: E402
import census_eval  # noqa: E402
import census_run  # noqa: E402
from census_run import Observation  # noqa: E402

PLATFORM = re.compile(r"^\s*(from|import)\s+(quant_agent_os|quant_platform|quant_research)\b", re.M)
FUNDS = {spec.slug: spec for spec in census_build.load_funds()}
EXACT = 1e-9  # relative error allowed between a tool's figure and the known answer
OUTPUT_LIMIT = 100_000  # bytes: a client's context, not the analytics tools' 500 KB cap
# Habits added with the census's second 25 funds; what the platform does with them is recorded in
# findings-11/ (round 1.1b), so the exact-answer tests below leave those funds out.
ROUND_B = {"day_first_dates", "outlier", "delisting", "duplicate_column"}
# Round 1.1c's habits (the third 25 funds), recorded in findings-11c/.
ROUND_C = {
    "stale_run",
    "split_unadjusted",
    "ticker_change",
    "zero_for_missing",
    "month_start_dates",
    "percent_text",
    "summary_row",
}
# Round 1.1d's habits (the fourth 25 funds), recorded in findings-11d/.
ROUND_D = {
    "ticker_chain",
    "ticker_overlap",
    "reverse_split",
    "holiday_zeros",
    "nav_levels",
    "paren_negatives",
    "excel_serial_dates",
    "header_notes",
    "restated_row",
}


def _plain(*habits: str) -> list[str]:
    """Funds with none of the given habits and none of rounds 1.1b's, 1.1c's, and 1.1d's."""
    return sorted(
        s
        for s, spec in FUNDS.items()
        if not (ROUND_B | ROUND_C | ROUND_D | set(habits)) & set(spec.quirks)
    )


@pytest.fixture(scope="module")
def estate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("census")
    census_build.build(path)
    return path


@pytest.fixture(scope="module")
def results(estate: Path) -> dict[str, dict[str, Observation]]:
    return {
        slug: {item.call: item for item in census_run.run_fund(spec, estate)}
        for slug, spec in FUNDS.items()
    }


def _known(estate: Path, slug: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((estate / slug / "known_answers.json").read_text())
    return loaded


def test_the_census_has_125_distinct_funds_and_imports_no_platform_in_its_generator() -> None:
    assert len(FUNDS) == 125
    assert len({spec.kind for spec in FUNDS.values()}) == 125
    assert not PLATFORM.search((ROOT / "census_build.py").read_text())


def test_the_estate_is_deterministic_and_small(tmp_path: Path, estate: Path) -> None:
    census_build.build_fund(FUNDS["kittering"], tmp_path)
    assert (tmp_path / "kittering" / "known_answers.json").read_text() == (
        estate / "kittering" / "known_answers.json"
    ).read_text()
    size = sum(path.stat().st_size for path in estate.rglob("*.csv"))
    assert (
        size < 150_000_000
    )  # 140 MB at 125 funds (101.7 MB at 100); the guard grew with the census


@pytest.mark.parametrize("slug", _plain())
def test_every_fund_lists_its_datasets_and_infers_its_frequency(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    listed = results[slug]["list_datasets"]
    assert listed.status == "ok", listed.error
    nav = listed.figures.get(f"{slug}_nav")
    if "repeated_date" not in FUNDS[slug].quirks:
        assert nav == FUNDS[slug].periods_per_year


@pytest.mark.parametrize(
    ("slug", "dataset", "error"),
    [
        ("yarrowby", "yarrowby_nav", "repeats index values"),
        ("zennor", "zennor_holdings", "holds text ('Energy')"),
    ],
)
def test_an_unreadable_file_is_named_and_the_rest_still_serve(
    results: dict[str, dict[str, Observation]], slug: str, dataset: str, error: str
) -> None:
    (named,) = [w for w in results[slug]["list_datasets"].warnings if dataset in w]
    assert named.startswith("Not listed, since it cannot be read:") and error in named
    assert results[slug]["analyze_risk"].status == "ok"


def test_a_repeated_date_is_refused_with_its_reason(
    results: dict[str, dict[str, Observation]],
) -> None:
    refused = results["yarrowby"]["analyze_performance"]
    assert refused.status == "error" and "repeats index values" in (refused.error or "")


@pytest.mark.parametrize("slug", _plain("repeated_date", "percent_units"))
def test_performance_matches_the_known_answers(
    results: dict[str, dict[str, Observation]], estate: Path, slug: str
) -> None:
    item = results[slug]["analyze_performance"]
    assert item.status == "ok", item.error
    errors = census_run.compare(item, _known(estate, slug))
    assert set(errors) == {"annualized_return", "annualized_volatility", "max_drawdown"}
    assert max(errors.values()) < EXACT, errors


def test_returns_filed_in_percent_are_read_by_their_declared_units(
    results: dict[str, dict[str, Observation]], estate: Path
) -> None:
    """Ulverston files 0.12 for 0.12%; its adopter declares the NAV percent (decision 0047), so
    the figures are exact and nothing is guessed from the values."""
    assert census_run.declared_units(FUNDS["ulverston"]) == {
        "*": "decimal",
        "ulverston_nav": "percent",
    }
    item = results["ulverston"]["analyze_performance"]
    assert item.status == "ok"
    assert not any("look like percentages" in warning for warning in item.warnings)
    assert max(census_run.compare(item, _known(estate, "ulverston")).values()) < EXACT


@pytest.mark.parametrize("slug", ["eyam", "uffington"])
def test_tear_sheet_names_excel_serial_dates_like_performance_does(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    performance = results[slug]["analyze_performance"]
    tear_sheet = results[slug]["tear_sheet"]

    assert performance.status == "error" and "Excel serial numbers" in (performance.error or "")
    assert tear_sheet.status == "error" and "Excel serial numbers" in (tear_sheet.error or "")


def test_tear_sheet_refuses_nav_return_below_minus_100_percent_like_performance_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Penhallow's percent NAV declared decimal (a wrong declaration, never second-guessed): a
    monthly loss reads below -100%, and the tool and the tear sheet both refuse it."""
    spec = FUNDS["penhallow"]
    census_build.build_fund(spec, tmp_path)
    monkeypatch.setattr(census_run, "declared_units", lambda spec: {"*": "decimal"})
    calls = {item.call: item for item in census_run.run_fund(spec, tmp_path)}

    performance, tear_sheet = calls["analyze_performance"], calls["tear_sheet"]
    assert performance.status == "error" and "above -1" in (performance.error or "")
    assert tear_sheet.status == "error" and "-100%" in (tear_sheet.error or "")


@pytest.mark.parametrize("slug", sorted(FUNDS))
def test_all_125_funds_have_consistent_nav_acceptance_in_analysis_and_report(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    performance = results[slug]["analyze_performance"]
    tear_sheet = results[slug]["tear_sheet"]

    assert performance.status == tear_sheet.status, (
        f"{slug}: analyze_performance={performance.status} ({performance.error}); "
        f"tear_sheet={tear_sheet.status} ({tear_sheet.error})"
    )


@pytest.mark.parametrize("slug", sorted(FUNDS))
def test_data_quality_outlier_check_runs_on_each_of_the_125_funds(estate: Path, slug: str) -> None:
    pd = pytest.importorskip("pandas")
    from quant_toolbox.data import parse_dates
    from quant_toolbox.quality import frame as qf

    frame = pd.read_csv(estate / slug / f"{slug}_returns.csv", index_col=0)
    frame.index = parse_dates(list(frame.index))
    checked = qf.check(
        frame,
        "outliers",
        kind="returns",
        periods_per_year=FUNDS[slug].periods_per_year,
    )

    assert checked.report.checked == ("outliers",)
    assert checked.mask.shape == frame.shape


@pytest.mark.parametrize(
    "slug",
    _plain("gaps", "late_asset", "stale_asset", "early_end"),
)
def test_risk_matches_the_known_answers(
    results: dict[str, dict[str, Observation]], estate: Path, slug: str
) -> None:
    item = results[slug]["analyze_risk"]
    assert item.status == "ok", item.error
    errors = census_run.compare(item, _known(estate, slug))
    assert set(errors) == {"volatility", "gross_exposure"}
    assert max(errors.values()) < EXACT, errors


@pytest.mark.parametrize(
    ("slug", "weight"),
    [("brackenridge", "7.65%"), ("oakhanger", "9.01%"), ("rosscarbery", "15.09%")],
)
def test_an_asset_left_out_of_risk_is_named_with_its_weight(
    results: dict[str, dict[str, Observation]], slug: str, weight: str
) -> None:
    warnings = results[slug]["analyze_risk"].warnings
    assert any("Left out" in w and f"weight of {weight}" in w for w in warnings), warnings


@pytest.mark.parametrize("slug", ["dunmore", "varley"])
def test_a_cash_sleeve_is_not_called_only_a_stale_price(
    results: dict[str, dict[str, Observation]], slug: str
) -> None:
    (cash,) = [w for w in results[slug]["analyze_risk"].warnings if "every date" in w]
    assert "a cash sleeve, or a price that never updates" in cash


def test_every_answer_fits_a_clients_context(results: dict[str, dict[str, Observation]]) -> None:
    sizes = {
        (slug, call): item.output_bytes
        for slug, calls in results.items()
        for call, item in calls.items()
        if call != "tear_sheet"
    }
    assert max(sizes.values()) < OUTPUT_LIMIT, max(sizes.items(), key=lambda pair: pair[1])


@pytest.mark.parametrize("slug", sorted(set(_plain("repeated_date")) - {"penhallow"}))
def test_every_fund_writes_its_branded_tear_sheet(
    results: dict[str, dict[str, Observation]], estate: Path, slug: str
) -> None:
    item = results[slug]["tear_sheet"]
    assert item.status == "ok", item.error
    page = (estate / slug / "tear-sheet.html").read_text(encoding="utf-8")
    assert FUNDS[slug].accent in page and "Table 1." in page


def _judge(
    estate: Path, results: dict[str, dict[str, Observation]], manifest: dict[str, Any] | None = None
) -> list[census_eval.Verdict]:
    manifest = manifest or census_eval.load_manifest()
    verdicts: list[census_eval.Verdict] = []
    for slug, calls in results.items():
        verdicts += census_eval.evaluate_fund(
            census_build.DEFAULT_SEED, list(calls.values()), _known(estate, slug), manifest
        )
    return verdicts


def test_every_census_outcome_is_classified_by_the_expected_manifest(
    results: dict[str, dict[str, Observation]], estate: Path
) -> None:
    verdicts = _judge(estate, results)
    bad = [v for v in verdicts if v.verdict in ("unclassified", "defect")]
    assert not bad, [(v.fund, v.call, v.figure, v.detail) for v in bad[:5]]
    assert {v.disposition for v in verdicts if v.verdict == "classified"} <= {
        "refused_by_design",
        "known_limitation",
        "expected_difference",
    }


def test_the_manifest_names_only_census_funds_and_dispositions() -> None:
    manifest = census_eval.load_manifest()
    allowed = {"refused_by_design", "known_limitation", "expected_difference"}
    for item in manifest["outcome"]:
        assert item["fund"] in FUNDS, item
        assert item["call"] in {"list_datasets", *manifest["exact_figures"], "analyze_signal"} | {
            "run_backtest",
            "tear_sheet",
        }
        for entry in [item, *item.get("difference", [])]:
            if "disposition" in entry:
                assert entry["disposition"] in allowed
                assert (
                    entry["reason"]
                    and entry["citation"]
                    and entry["habit"] in FUNDS[item["fund"]].quirks
                ), entry


def test_an_injected_unclassified_difference_fails_the_evaluator(
    results: dict[str, dict[str, Observation]], estate: Path
) -> None:
    clean = results["tidewater"]["analyze_performance"]
    broken = Observation(
        **{**clean.__dict__, "figures": {**clean.figures, "annualized_return": 0.5}}
    )
    verdicts = census_eval.evaluate_fund(
        census_build.DEFAULT_SEED,
        [broken],
        _known(estate, "tidewater"),
        census_eval.load_manifest(),
    )
    assert [(v.figure, v.verdict) for v in verdicts if v.verdict != "exact"] == [
        ("annualized_return", "unclassified")
    ]


def test_an_unexpected_refusal_and_an_expected_refusal_that_succeeds_both_fail(
    results: dict[str, dict[str, Observation]], estate: Path
) -> None:
    manifest = census_eval.load_manifest()
    clean = results["tidewater"]["analyze_performance"]
    refused = Observation(**{**clean.__dict__, "status": "error", "error": "boom"})
    (verdict,) = census_eval.evaluate_fund(
        census_build.DEFAULT_SEED, [refused], _known(estate, "tidewater"), manifest
    )
    assert verdict.verdict == "unclassified" and verdict.detail == "unexpected refusal"
    served = results["yarrowby"]["analyze_performance"]
    now_ok = Observation(**{**served.__dict__, "status": "ok", "error": None, "figures": {}})
    (verdict,) = census_eval.evaluate_fund(
        census_build.DEFAULT_SEED, [now_ok], _known(estate, "yarrowby"), manifest
    )
    assert verdict.verdict == "unclassified" and "now succeeds" in verdict.detail


def test_a_listed_defect_is_never_accepted(
    results: dict[str, dict[str, Observation]], estate: Path
) -> None:
    manifest = census_eval.load_manifest()
    manifest["defect"] = [
        {
            "fund": "ilmington",
            "call": "analyze_performance",
            "figure": "annualized_return",
            "defect": True,
            "reproduction": "test",
        }
    ]
    verdicts = _judge(estate, {"ilmington": results["ilmington"]}, manifest)
    assert [v.figure for v in verdicts if v.verdict == "defect"] == ["annualized_return"]


def test_an_inflated_known_difference_fails_its_bound(
    results: dict[str, dict[str, Observation]], estate: Path
) -> None:
    clean = results["ilmington"]["analyze_performance"]  # NAV levels: a bounded difference
    inflated = Observation(
        **{**clean.__dict__, "figures": {**clean.figures, "annualized_return": 1e30}}
    )
    verdicts = census_eval.evaluate_fund(
        census_build.DEFAULT_SEED,
        [inflated],
        _known(estate, "ilmington"),
        census_eval.load_manifest(),
    )
    (bad,) = [v for v in verdicts if v.verdict == "unclassified"]
    assert bad.figure == "annualized_return" and "exceeds the bound" in bad.detail
