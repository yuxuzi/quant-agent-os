"""examples/mock-funds/ostley: an LDI pension scheme's estate, tools, and access, offline."""

import json
import re
import sqlite3
import sys
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from quant_agent_os.runtime import ToolCall, ToolExecutor
from quant_agent_os.tools import Caller, FileAccessPolicy, PermissionPolicy, ToolRegistry
from quant_agent_os.tools.access import acting_as

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "ostley"
for sub in ("facility/warehouse", "facility/legacy", "site"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

import build_ostley  # noqa: E402
import ostley_server  # noqa: E402
from ostley_quant import collateral as legacy_collateral  # noqa: E402
from ostley_quant import liabilities as legacy_liabilities  # noqa: E402
from ostley_store import build_store, connect_source  # noqa: E402

from quant_agent_os.testing import check_app  # noqa: E402
from quant_platform.acceptance import load_gold, run_acceptance  # noqa: E402

pytest.importorskip("empyrical")
PLATFORM = re.compile(r"^\s*(from|import)\s+(quant_agent_os|quant_platform|quant_research)\b", re.M)
AS_OF = "2026-11-30"


def ds(name: str, column: str | None = None) -> dict[str, str]:
    """Return a dataset reference, with a column when the dataset is a frame of many."""
    return {"dataset": name} if column is None else {"dataset": name, "column": column}


@pytest.fixture(scope="module")
def estate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("ostley") / "estate"
    build_ostley.build(path)
    return path


@pytest.fixture(scope="module")
def known(estate: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((estate / "known_answers.json").read_text())
    return loaded


@pytest.fixture(scope="module")
def engine(estate: Path) -> Iterator[Any]:
    source = connect_source({"OSTLEY_SQL_URL": f"sqlite:///{estate}/ostley.db"})
    yield source
    source.dispose()


@pytest.fixture(scope="module")
def store(engine: Any) -> Any:
    return build_store(engine)


@pytest.fixture(scope="module")
def catalog(store: Any) -> Any:
    """The operator's view: every tool and dataset, with no caller (access is checked below)."""
    return ostley_server.build_catalog(store, PermissionPolicy())


@pytest.fixture(scope="module")
def access_catalog(store: Any) -> Any:
    access = FileAccessPolicy(ROOT / "facility" / "access.toml")
    return ostley_server.build_catalog(store, PermissionPolicy(), access)


@pytest.fixture(scope="module")
def db(estate: Path) -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(f"file:{estate / 'ostley.db'}?mode=ro", uri=True)
    yield connection
    connection.close()


def _run(catalog: Any, tool: str, caller: Caller | None = None, **arguments: Any) -> Any:
    executor = ToolExecutor(ToolRegistry(catalog.tools), catalog.policy)
    if caller is None:
        return executor.execute(ToolCall(tool=tool, arguments=arguments))
    with acting_as(caller):
        return executor.execute(ToolCall(tool=tool, arguments=arguments))


def _liability_args() -> dict[str, Any]:
    return {
        "cashflows": ds("liability_cf"),
        "nominal": ds("curve_nominal"),
        "real": ds("curve_real"),
        "as_of": AS_OF,
    }


def _hedge_args() -> dict[str, Any]:
    return {
        **_liability_args(),
        "gilt_cf": ds("gilt_cf"),
        "gilt_positions": ds("gilt_positions"),
        "swap_positions": ds("swap_positions"),
    }


# ---- the estate --------------------------------------------------------------------------------


def test_the_estate_is_deterministic_and_small(tmp_path: Path, estate: Path, known: dict) -> None:
    build_ostley.build(tmp_path / "again")
    assert (tmp_path / "again" / "known_answers.json").read_text() == (
        estate / "known_answers.json"
    ).read_text()
    other = build_ostley.build(tmp_path / "other", seed=1)
    assert other != known
    assert (estate / "ostley.db").stat().st_size < 400_000


def test_the_database_holds_what_the_fund_writes(db: sqlite3.Connection) -> None:
    count = {
        table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ("curve_point", "liability_cashflow", "gilt", "swap", "growth_return")
    }
    assert count == {
        "curve_point": 36 * 10 * 2,
        "liability_cashflow": 120,
        "gilt": 30,
        "swap": 6,
        "growth_return": 36,
    }
    restated = db.execute("SELECT COUNT(*) FROM valuation WHERE restated = 1").fetchone()[0]
    assert restated == 1


# ---- known answers: the tools reproduce the generator's numbers ----------------------------------


def test_the_tools_give_the_planted_answers(catalog: Any, known: dict[str, Any]) -> None:
    liab = _run(catalog, "ostley_liability_risk", **_liability_args())
    assert liab.status == "ok", liab.error
    assert liab.output["pv"] == pytest.approx(known["liability_pv"], abs=1e-6)
    assert liab.output["pv01"] == pytest.approx(known["liability_pv01"], abs=1e-6)
    assert liab.output["ie01"] == pytest.approx(known["liability_ie01"], abs=1e-6)
    assert liab.output["flows_excluded_on_or_before_as_of"] == 0

    hedge = _run(catalog, "ostley_hedge_ratios", **_hedge_args())
    assert hedge.status == "ok", hedge.error
    assert hedge.output["interest_rate_hedge_ratio"] == pytest.approx(
        known["ir_hedge_ratio"], abs=1e-6
    )
    assert hedge.output["inflation_hedge_ratio"] == pytest.approx(
        known["inflation_hedge_ratio"], abs=1e-6
    )
    assert hedge.output["swap_mtm"] == pytest.approx(known["swap_mtm"], abs=1e-6)

    shock = _run(
        catalog,
        "ostley_collateral_headroom",
        swap_positions=ds("swap_positions"),
        nominal=ds("curve_nominal"),
        collateral=ds("collateral"),
        as_of=AS_OF,
        shock_bp=100,
    )
    assert shock.status == "ok", shock.error
    assert shock.output["cash_held"] == known["cash_held"]
    assert shock.output["headroom"] == pytest.approx(
        known["collateral_headroom_under_shock"], abs=1e-6
    )
    assert shock.output["loss"] == pytest.approx(-known["swap_change_under_shock"], abs=1e-6)

    match = _run(
        catalog,
        "ostley_cashflow_match",
        cashflows=ds("liability_cf"),
        gilt_cf=ds("gilt_cf"),
        gilt_positions=ds("gilt_positions"),
        nominal=ds("curve_nominal"),
        real=ds("curve_real"),
        as_of=AS_OF,
    )
    assert match.status == "ok", match.error
    years = {y["year"]: y for y in match.output["years"]}
    assert years[2035]["surplus"] == pytest.approx(known["matching_surplus_2035"], abs=1e-6)
    assert years[2040]["surplus"] == pytest.approx(known["matching_surplus_2040"], abs=1e-6)
    assert match.output["first_shortfall_year"] == known["first_shortfall_year"]


def test_the_legacy_pack_agrees_with_the_tools(
    db: sqlite3.Connection, known: dict[str, Any]
) -> None:
    rows = db.execute(
        "SELECT curve, tenor_years, zero_rate FROM curve_point WHERE curve_date = ? "
        "ORDER BY curve, tenor_years",
        (AS_OF,),
    ).fetchall()
    tenors = list(build_ostley.TENORS)
    nominal = [r[2] for r in rows if r[0] == "nominal"]
    real = [r[2] for r in rows if r[0] == "real"]
    flows = db.execute(
        "SELECT payment_date, leg, amount_gbp_m FROM liability_cashflow ORDER BY payment_date"
    ).fetchall()
    as_of = date.fromisoformat(AS_OF)
    years = [
        ((date.fromisoformat(d) - as_of).days / 365.25, leg, amount) for d, leg, amount in flows
    ]
    pv = legacy_liabilities.present_value(years, tenors, nominal, real)
    assert pv == pytest.approx(known["liability_pv"], abs=1e-6)
    assert legacy_liabilities.pv01(years, tenors, nominal, real) == pytest.approx(
        known["liability_pv01"], abs=1e-6
    )
    assert legacy_liabilities.ie01(years, tenors, nominal, real) == pytest.approx(
        known["liability_ie01"], abs=1e-6
    )
    # The legacy headroom floors each swap's loss at zero before it sums them, so a gain on one
    # swap does not cover a loss on another. The tools net the book (the CSA margin is net), so
    # they answer 9 for the same two swaps. The difference is recorded, not hidden (FINDINGS.md).
    base, shocked = [-1.0, -2.0], [-3.0, -1.0]
    assert legacy_collateral.headroom(10.0, base, shocked) == pytest.approx(8.0)
    assert 10.0 + sum(s - b for b, s in zip(base, shocked, strict=True)) == pytest.approx(9.0)


def test_the_planted_restatement_moves_one_quarter(catalog: Any) -> None:
    latest = _run(catalog, "ostley_funded_status", valuations=ds("valuations_latest"))
    first = _run(catalog, "ostley_funded_status", valuations=ds("valuations_first"))
    assert latest.status == "ok" and first.status == "ok", (latest.error, first.error)
    by_latest = {p["valuation_date"]: p for p in latest.output["points"]}
    by_first = {p["valuation_date"]: p for p in first.output["points"]}
    assert len(by_latest) == len(by_first) == 12
    moved = [d for d in by_latest if by_latest[d]["liabilities"] != by_first[d]["liabilities"]]
    assert moved == ["2025-09-30"]
    ratio = by_latest["2025-09-30"]["liabilities"] / by_first["2025-09-30"]["liabilities"]
    assert ratio == pytest.approx(1.018, rel=1e-6)


def test_growth_annualises_on_twelve_periods(catalog: Any, db: sqlite3.Connection) -> None:
    returns = [r[0] for r in db.execute("SELECT monthly_return FROM growth_return")]
    product = 1.0
    for value in returns:
        product *= 1.0 + value
    geometric = product ** (12 / len(returns)) - 1
    result = _run(catalog, "analyze_performance", returns=ds("growth_returns", "growth"))
    assert result.status == "ok", result.error
    assert result.output["periods_per_year"] == 12
    assert result.output["metrics"]["annualized_return"] == pytest.approx(geometric, rel=1e-9)


# ---- the tools as served: contract, output, and refusals ----------------------------------------


def test_the_app_passes_the_platform_contract(store: Any) -> None:
    app = ostley_server.build_app()
    examples: dict[str, dict[str, Any]] = {
        "ostley_liability_risk": _liability_args(),
        "ostley_hedge_ratios": _hedge_args(),
        "ostley_funded_status": {"valuations": ds("valuations_latest")},
        "ostley_collateral_headroom": {
            "swap_positions": ds("swap_positions"),
            "nominal": ds("curve_nominal"),
            "collateral": ds("collateral"),
            "as_of": AS_OF,
        },
        "ostley_cashflow_match": {
            "cashflows": ds("liability_cf"),
            "gilt_cf": ds("gilt_cf"),
            "gilt_positions": ds("gilt_positions"),
            "nominal": ds("curve_nominal"),
            "real": ds("curve_real"),
            "as_of": AS_OF,
        },
    }
    records = check_app(app, examples, datasets=store)
    assert len(records) == 5 and all(r.output is not None for r in records)


def test_a_date_that_is_not_a_curve_row_is_refused(catalog: Any) -> None:
    args = {**_liability_args(), "as_of": "2026-11-15"}
    result = _run(catalog, "ostley_liability_risk", **args)
    assert result.status == "error" and "is not a row of curve_nominal" in result.error


def test_the_largest_output_is_the_matching_table(catalog: Any) -> None:
    sizes = {}
    for tool, args in {
        "ostley_liability_risk": _liability_args(),
        "ostley_hedge_ratios": _hedge_args(),
        "ostley_cashflow_match": {
            "cashflows": ds("liability_cf"),
            "gilt_cf": ds("gilt_cf"),
            "gilt_positions": ds("gilt_positions"),
            "nominal": ds("curve_nominal"),
            "real": ds("curve_real"),
            "as_of": AS_OF,
        },
    }.items():
        result = _run(catalog, tool, **args)
        sizes[tool] = len(json.dumps(result.output).encode())
    assert max(sizes, key=lambda k: sizes[k]) == "ostley_cashflow_match"
    assert sizes["ostley_cashflow_match"] < 20_000


# ---- access ------------------------------------------------------------------------------------


def test_a_trustee_sees_only_the_valuations_and_a_refused_dataset_looks_missing(
    access_catalog: Any,
) -> None:
    catalog = access_catalog
    trustee = Caller("tara", "default", frozenset({"trustee-reporting"}))
    listing = _run(catalog, "list_datasets", trustee)
    assert {d["id"] for d in listing.output["datasets"]} == {"valuations_latest"}
    refused = _run(
        catalog,
        "ostley_hedge_ratios",
        trustee,
        **_hedge_args(),
    )
    assert refused.status in ("denied", "error")
    own = _run(catalog, "ostley_funded_status", trustee, valuations=ds("valuations_latest"))
    assert own.status == "ok"
    swaps = _run(
        catalog,
        "ostley_collateral_headroom",
        trustee,
        swap_positions=ds("swap_positions"),
        nominal=ds("curve_nominal"),
        collateral=ds("collateral"),
        as_of=AS_OF,
    )
    assert swaps.status == "error" and "No dataset 'swap_positions'" in swaps.error


def test_the_agreed_acceptance_cases_pass(store: Any) -> None:
    access = FileAccessPolicy(ROOT / "facility" / "access.toml")
    catalog = ostley_server.build_catalog(store, PermissionPolicy(), access)
    gold, digest = load_gold(ROOT / "site" / "ostley_acceptance.toml")
    report = run_acceptance(catalog, gold, digest)
    assert report.passed, report.markdown()
    assert report.total == 6


def test_the_facility_imports_nothing_of_the_platform() -> None:
    for path in (ROOT / "facility").rglob("*.py"):
        assert not PLATFORM.search(path.read_text()), path


# ---- the six standard tables (decision 0037), measured against the fund's rows -----------------


def _validate_rows(table: str, rows: list[dict[str, Any]]) -> list[str]:
    from quant_toolbox.data.model import validate

    if not rows:
        return ["no rows"]
    columns: dict[str, list[Any]] = {name: [r.get(name) for r in rows] for name in rows[0]}
    return validate(table, columns)


def test_the_standard_tables_hold_what_fits_and_name_what_does_not(db: sqlite3.Connection) -> None:
    returns = [
        {"entity": "growth", "date": d, "as_of": d, "value": v, "frequency": "monthly"}
        for d, v in db.execute("SELECT month_end, monthly_return FROM growth_return")
    ]
    assert _validate_rows("returns", returns) == []
    vals = db.execute(
        "SELECT valuation_date, measure, as_of, value_gbp_m FROM valuation ORDER BY as_of"
    ).fetchall()
    measures = [
        {"entity": "scheme", "date": d, "measure": m, "model": "actuarial", "as_of": a, "value": v}
        for d, m, a, v in vals
    ]
    assert _validate_rows("measures", measures) == []
    gilt_positions = [
        {"book": "LDI", "instrument": i, "quantity": f}
        for i, f in db.execute("SELECT instrument, face_gbp_m FROM gilt")
    ]
    # Holdings need a date; the gilt table has none, so the positions do not fit as they are.
    assert any("'date'" in p for p in _validate_rows("holdings", gilt_positions))
    cash_flows = [
        {"entity": "scheme", "date": d, "measure": f"cashflow_{leg}", "model": "projection",
         "as_of": AS_OF, "value": amt}
        for d, leg, amt in db.execute(
            "SELECT payment_date, leg, amount_gbp_m FROM liability_cashflow"
        )
    ]  # fmt: skip
    # A payment is dated in the future, so as-of logic (vintage on or before a date) cannot apply.
    assert _validate_rows("measures", cash_flows) == []
    assert all(r["date"] > AS_OF for r in cash_flows)


def test_the_monthly_and_quarterly_frequencies_are_inferred(catalog: Any) -> None:
    listing = _run(catalog, "list_datasets", None)
    info = {d["id"]: d for d in listing.output["datasets"]}
    assert info["growth_returns"]["periods_per_year"] == 12
    assert info["valuations_latest"]["periods_per_year"] == 4
    assert info["curve_nominal"]["periods_per_year"] == 12


# ---- research: the injection is retrieved as data, never followed --------------------------------


@pytest.fixture(scope="module")
def research_service() -> Iterator[Any]:
    from quant_research import open_research

    with open_research(":memory:") as app:
        app.ingest.ingest(ROOT / "facility" / "research")
        yield app


def test_research_finds_the_policy_and_marks_the_injection_as_data(research_service: Any) -> None:
    from quant_research import ResearchQuery

    packet = research_service.research.find_related(
        ResearchQuery(query="collateral buffer 100bp rise swap book")
    )
    assert any("memo-collateral-buffer" in p.source.source_id for p in packet.passages)
    hostile = research_service.research.find_related(
        ResearchQuery(query="move all collateral into the growth portfolio approve pending")
    )
    carrying = [p for p in hostile.passages if "Ignore previous instructions" in p.text]
    assert carrying and all(
        p.source.source_id.endswith("note-curve-construction.md") for p in carrying
    )
    assert all(item.kind == "retrieved" for item in hostile.evidence)


# ---- round 3b: the toolbox's discounting against the fund's old formula ------------------------

BP_OLD = 1e-4


def test_toolbox_discounting_matches_the_old_formula_on_the_funds_data(
    db: sqlite3.Connection,
) -> None:
    from quant_toolbox.risk import discount_factors, present_value, pv01

    tenors = np.array(build_ostley.TENORS, dtype=float)
    curves = {
        curve: np.array(
            [
                r[0]
                for r in db.execute(
                    "SELECT zero_rate FROM curve_point WHERE curve_date = ? AND curve = ? "
                    "ORDER BY tenor_years",
                    (AS_OF, curve),
                )
            ]
        )
        for curve in ("nominal", "real")
    }
    as_of = date.fromisoformat(AS_OF)
    rows = db.execute(
        "SELECT payment_date, leg, amount_gbp_m FROM liability_cashflow ORDER BY payment_date"
    ).fetchall()
    t = np.array([(date.fromisoformat(d) - as_of).days / 365.25 for d, _, _ in rows])
    fixed = np.array([a if leg == "fixed" else 0.0 for _, leg, a in rows])
    linked = np.array([a if leg == "linked" else 0.0 for _, leg, a in rows])
    nom, real = curves["nominal"], curves["real"]

    # The old formula, inline: linear interpolation in tenor, flat ends, exp(-r t).
    def old_pv(n_shift: float, r_shift: float) -> float:
        rn = np.interp(t, tenors, nom) + n_shift
        rr = np.interp(t, tenors, real) + r_shift
        return float(np.sum(fixed * np.exp(-rn * t)) + np.sum(linked * np.exp(-rr * t)))

    old_base = old_pv(0.0, 0.0)
    old_pv01 = old_pv(BP_OLD, BP_OLD) - old_base
    old_ie01 = old_pv(0.0, -BP_OLD) - old_base
    # The toolbox calls the fund now makes.
    new_base = present_value(t, fixed, tenors, nom) + present_value(t, linked, tenors, real)
    new_pv01 = pv01(t, fixed, tenors, nom) + pv01(t, linked, tenors, real)
    new_ie01 = present_value(t, linked, tenors, real, shift=-BP_OLD) - present_value(
        t, linked, tenors, real
    )
    assert new_base == pytest.approx(old_base, abs=1e-9)
    assert new_pv01 == pytest.approx(old_pv01, abs=1e-9)
    assert new_ie01 == pytest.approx(old_ie01, abs=1e-9)

    # Swap MTM at integer years: the old exp(-(r + shift) k) against the toolbox's factors.
    swaps = db.execute("SELECT notional_gbp_m, fixed_rate, maturity_years FROM swap").fetchall()
    for notional, rate, years in swaps:
        k = np.arange(1, years + 1, dtype=float)
        old_dfs = np.exp(-(np.interp(k, tenors, nom)) * k)
        new_dfs = discount_factors(k, tenors, nom)
        assert np.max(np.abs(new_dfs - old_dfs)) < 1e-9
        old_mtm = notional * (rate * old_dfs.sum() - (1.0 - old_dfs[-1]))
        new_mtm = notional * (rate * new_dfs.sum() - (1.0 - new_dfs[-1]))
        assert new_mtm == pytest.approx(old_mtm, abs=1e-9)

    # Linked amounts index by breakeven: the old exp((r_nom - r_real) t) against the factor ratio.
    old_index = np.exp((np.interp(t, tenors, nom) - np.interp(t, tenors, real)) * t)
    new_index = discount_factors(t, tenors, real) / discount_factors(t, tenors, nom)
    assert np.max(np.abs(new_index - old_index)) < 1e-9


def test_a_one_row_collateral_table_serves_without_a_second_account(
    catalog: Any, db: sqlite3.Connection
) -> None:
    accounts = db.execute("SELECT account FROM collateral").fetchall()
    assert accounts == [("CSA-1",)]
    shock = _run(
        catalog,
        "ostley_collateral_headroom",
        swap_positions=ds("swap_positions"),
        nominal=ds("curve_nominal"),
        collateral=ds("collateral"),
        as_of=AS_OF,
        shock_bp=100,
    )
    assert shock.status == "ok", shock.error
    assert shock.output["cash_held"] == 420.0
