"""examples/mock-funds/census: the 20 scenarios, each judged by scenarios.toml, offline.

A scenario changes a fund's market or how its files arrive; the platform must give the changed
market's known answers, answer as without a delivery scenario, or refuse naming the cause. The
default suite runs every scenario at six funds chosen for their habits; ``census_eval.py
--scenarios all`` runs all 125.
"""

import json
import re
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import census_build  # noqa: E402
import census_eval  # noqa: E402
from census_scenarios import SCENARIOS  # noqa: E402

PLATFORM = re.compile(r"^\s*(from|import)\s+(quant_agent_os|quant_platform|quant_research)\b", re.M)
FUNDS = {spec.slug: spec for spec in census_build.load_funds()}
# Percent units, a levered crash, a daily signal, title lines with percent text (monthly), a
# weights column, and a late asset: the habits the scenarios meet differently.
SAMPLE = ["ulverston", "westleigh", "tidewater", "grinton", "whitlock", "brackenridge"]


def test_there_are_20_scenarios_half_market_half_delivery_and_no_platform_import() -> None:
    kinds = [scenario.kind for scenario in SCENARIOS.values()]
    assert len(SCENARIOS) == 20
    assert kinds.count("market") == kinds.count("delivery") == 10
    assert not PLATFORM.search((ROOT / "census_scenarios.py").read_text())


def test_the_scenario_manifest_lists_each_scenario_with_its_kinds_expectation() -> None:
    entries = census_eval.load_scenarios()
    expectations = {entry["expect"] for entry in entries.values()}
    assert expectations == {"judged", "invariant", "refused"}
    for entry in entries.values():
        for outcome in entry.get("outcome", []):
            assert outcome["fund"] == "*" or outcome["fund"] in FUNDS, outcome
            if outcome["status"] == "refused":
                assert outcome["error_contains"] and outcome["reason"], outcome


def test_a_market_scenario_changes_the_known_answers(tmp_path: Path) -> None:
    spec = FUNDS["tidewater"]
    plain = census_build.build_fund(spec, tmp_path / "plain")
    crash = census_build.build_fund(spec, tmp_path / "gfc", market=SCENARIOS["gfc_drawdown"].market)
    short = census_build.build_fund(spec, tmp_path / "s", market=SCENARIOS["short_history"].market)

    assert crash["max_drawdown"] < min(plain["max_drawdown"], -0.45)
    assert short["rows"] == 40


def test_a_delivery_scenario_changes_only_the_files(tmp_path: Path) -> None:
    spec = FUNDS["tidewater"]
    census_build.build_fund(spec, tmp_path)
    before = json.loads((tmp_path / "tidewater" / "known_answers.json").read_text())
    SCENARIOS["datetime_stamps"].deliver(tmp_path / "tidewater")  # type: ignore[misc]

    nav = (tmp_path / "tidewater" / "tidewater_nav.csv").read_text().splitlines()
    assert nav[1].split(",")[0].endswith(" 00:00:00")
    assert json.loads((tmp_path / "tidewater" / "known_answers.json").read_text()) == before
    vendor = (tmp_path / "tidewater" / "tidewater_vendor_returns.csv").read_text()
    assert " 00:00:00" not in vendor  # a second vendor's file is not the runner's


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_every_outcome_of_a_scenario_is_classified(tmp_path: Path, name: str) -> None:
    entries = census_eval.load_scenarios()
    verdicts, _ = census_eval.run_seed(
        census_build.DEFAULT_SEED,
        census_eval.load_manifest(),
        tmp_path,
        {name: entries[name]},
        SAMPLE,
    )
    judged = [v for v in verdicts if v.scenario == name]
    bad = [v for v in judged if v.verdict in ("unclassified", "defect")]

    assert judged and not bad, [(v.fund, v.call, v.figure, v.detail[:200]) for v in bad[:5]]


def test_a_refused_scenario_names_its_cause_at_every_fund(tmp_path: Path) -> None:
    entries = census_eval.load_scenarios()
    verdicts, _ = census_eval.run_seed(
        census_build.DEFAULT_SEED,
        census_eval.load_manifest(),
        tmp_path,
        {"european_csv": entries["european_csv"]},
        ["grinton", "tidewater"],
    )
    refused = {
        (v.fund, v.call) for v in verdicts if v.scenario and v.detail == "refused, naming the cause"
    }
    # Grinton's file has title lines and percent text; the separator is named all the same.
    assert ("grinton", "analyze_performance") in refused
    assert ("tidewater", "analyze_risk") in refused


def test_the_tbill_scale_hides_percent_units_from_any_check(tmp_path: Path) -> None:
    """SC-06: at a money-market fund's size, returns in percent look like ordinary fractions, so
    the file cannot tell; the adopter's declaration does (decision 0047, `declared_units`)."""
    spec = FUNDS["ulverston"]
    census_build.build_fund(spec, tmp_path, market=SCENARIOS["tbill_scale"].market)
    nav = np.genfromtxt(tmp_path / "ulverston" / "ulverston_nav.csv", delimiter=",", skip_header=1)
    typical = float(np.median(np.abs(nav[:, 1])))

    assert 0.001 < typical < 0.02  # the size of an ordinary fund's daily return, as a fraction
