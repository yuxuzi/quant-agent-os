"""examples/mock-funds/brackwater: a multi-asset research and simulation model rebuilt on 1.1.

Each test measures one finding in the fund's FINDINGS.md against the legacy model's reference run.
"""

import dataclasses
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "brackwater"
for sub in ("facility/warehouse", "facility/legacy", "site"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

import brackwater_app  # noqa: E402
import brackwater_rebuild as rb  # noqa: E402
from brackwater_msp import build_pipeline  # noqa: E402
from brackwater_scenarios import SCENARIOS  # noqa: E402
from build_brackwater import DEFAULT_SEED, HOLIDAYS, INSTRUMENTS, build  # noqa: E402

from quant_agent_os.testing import check_app  # noqa: E402
from quant_strategies import History, StrategyError, walk_forward  # noqa: E402
from quant_toolbox import performance  # noqa: E402
from quant_toolbox.data import Table, TableError, align_to_calendar, check_frequency  # noqa: E402
from quant_toolbox.data.model import validate  # noqa: E402
from quant_toolbox.quality import frame as qf  # noqa: E402
from quant_toolbox.research import prices_from_returns, run_backtest  # noqa: E402
from quant_toolbox.risk import euler_contributions  # noqa: E402

PLATFORM = re.compile(r"^\s*(from|import)\s+(quant_agent_os|quant_platform|quant_toolbox)\b", re.M)


def _seeds() -> list[int]:
    """QAOS_BRACKWATER_SEEDS: a range ``20261225-20261324``, a list ``1,2,3``, or both mixed."""
    text = os.environ.get("QAOS_BRACKWATER_SEEDS", "").strip()
    if not text:
        return [DEFAULT_SEED]
    seeds: list[int] = []
    for part in text.split(","):
        low, _, high = part.strip().partition("-")
        seeds.extend(range(int(low), int(high or low) + 1))
    return seeds


SEEDS = _seeds()
PERIODIC = (
    "fx_carry",
    "eq_rp",
)  # weekly and monthly sleeves; cmdty_trend uses a tracking-error band


# A price below zero cannot give a return: the rebuild refuses it, so parity is not asked of it.
REFUSED = "negative_price"
PARITY = [name for name in SCENARIOS if name != REFUSED]


def _scenarios() -> list[str | None]:
    """QAOS_BRACKWATER_SCENARIOS: names, comma separated, or ``none``; default every parity one."""
    text = os.environ.get("QAOS_BRACKWATER_SCENARIOS", "").strip()
    if text == "none":
        return [None]
    names = [name.strip() for name in text.split(",") if name.strip()] if text else PARITY
    if REFUSED in names or set(names) - set(PARITY):
        raise ValueError(f"QAOS_BRACKWATER_SCENARIOS: choose from {PARITY}")
    return [None, *names]


CASES = [(seed, scenario) for seed in SEEDS for scenario in _scenarios()]


@pytest.fixture(
    scope="module",
    params=CASES,
    ids=[f"seed{seed}" + (f"-{scenario}" if scenario else "") for seed, scenario in CASES],
)
def case(request: pytest.FixtureRequest) -> tuple[int, str | None]:
    seed, scenario = request.param
    return int(seed), scenario


@pytest.fixture(scope="module")
def fixed(case: tuple[int, str | None]) -> bool:
    """Whether the default seed's own figures apply: its seed, and no scenario."""
    return case == (DEFAULT_SEED, None)


@pytest.fixture(scope="module")
def estate(tmp_path_factory: pytest.TempPathFactory, case: tuple[int, str | None]) -> Path:
    path = tmp_path_factory.mktemp("brackwater") / "estate"
    build(path, *case)
    return path


@pytest.fixture(scope="module")
def known(estate: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((estate / "known_answers.json").read_text())
    return loaded


@pytest.fixture(scope="module")
def legacy(estate: Path) -> dict[str, Any]:
    ctx: dict[str, Any] = build_pipeline().run({"root": estate})
    return ctx


@pytest.fixture(scope="module")
def ours(estate: Path) -> rb.Estate:
    return rb.load_estate(estate)


@pytest.fixture(scope="module")
def usd(ours: rb.Estate) -> Any:
    return rb.returns(ours)["usd"]


def test_the_facility_imports_nothing_of_the_platform() -> None:
    for path in (ROOT / "facility").rglob("*.py"):
        assert not PLATFORM.search(path.read_text()), path


def test_the_legacy_model_runs_as_named_tasks_with_a_nested_pipeline(known: dict[str, Any]) -> None:
    assert known["tasks_run"][:3] == ["model.data", "risk.returns", "risk.covariance"]
    assert len(known["tasks_run"]) == 8
    assert known["missing_closes"] == _holiday_closes(known)


def _holiday_closes(known: dict[str, Any]) -> int:
    """The closes no market publishes on its holidays within the run: 40 over the full history."""
    first = dt.date.fromisoformat(known["first_date"])
    last = dt.date.fromisoformat(known["last_date"])
    currencies = [row[3] for row in INSTRUMENTS]
    return sum(first <= day <= last for ccy in currencies for day in HOLIDAYS.get(ccy, ()))


def test_the_rebuild_registers_strategies_and_evaluates_no_expression() -> None:
    text = (ROOT / "site" / "brackwater_rebuild.py").read_text()
    assert "eval(" not in text
    legacy = (ROOT / "facility" / "legacy" / "brackwater_msp" / "strategies.py").read_text()
    assert "eval(spec" in legacy


def test_the_vendor_files_fit_the_standard_tables_but_fx_only_as_prices(ours: rb.Estate) -> None:
    problems = rb.contract_problems(ours)
    assert problems == {"prices": [], "securities": [], "fx_as_prices": []}
    # `funded` is not a column of `securities`, and validate says nothing about it
    assert (
        validate("securities", {"instrument": ["X"], "valid_from": ["2025-01-06"], "funded": ["1"]})
        == []
    )


def test_one_markets_holiday_is_filled_from_its_own_column_with_each(ours: rb.Estate) -> None:
    raw = ours.local.copy()
    col = ours.ids.index("SX5E")
    raw[74, col] = np.nan  # 2025-04-18, a EUR holiday; other markets trade
    table = Table(ours.dates, ours.ids, raw)
    assert np.isnan(align_to_calendar(table, fill="previous").values[74, col])
    assert align_to_calendar(table, fill="each").values[74, col] == ours.local[73, col]


def test_the_forty_missing_closes_fill_by_column_to_the_legacy_prices(
    ours: rb.Estate, legacy: dict[str, Any], known: dict[str, Any]
) -> None:
    by_date: dict[dt.date, dict[str, float]] = {}
    for row in ours.price_rows:
        day = dt.date.fromisoformat(row["date"])
        by_date.setdefault(day, {})[row["instrument"]] = float(row["value"])
    days = sorted(by_date)
    raw = np.array([[by_date[day].get(i, np.nan) for i in ours.ids] for day in days])
    previous = align_to_calendar(Table(days, ours.ids, raw), fill="previous").values
    each = align_to_calendar(Table(days, ours.ids, raw), fill="each").values
    assert int(np.isnan(previous).sum()) == known["missing_closes"] == _holiday_closes(known)
    if known["scenario"] != "short_history":
        assert known["missing_closes"] == 40
    assert np.array_equal(each, legacy["data"]["px"])


def test_returns_weekly_sampling_and_the_blended_shrunk_covariance_match_exactly(
    ours: rb.Estate, legacy: dict[str, Any], usd: Any
) -> None:
    assert np.array_equal(ours.local, legacy["data"]["px"])
    assert np.abs(usd - legacy["returns"]["usd"]).max() == 0.0
    blend = rb.blended_covariance(ours, usd)
    assert np.abs(blend - legacy["covariance"]["blend"]).max() == 0.0
    look = legacy["total"]["look_through"]
    euler = euler_contributions(ours.ids, look, blend)
    assert euler.volatility == pytest.approx(legacy["attribution"]["risk"]["volatility"], abs=1e-15)


def test_a_five_day_overlapping_convention_is_annualised_but_refused_as_a_frequency(
    ours: rb.Estate, legacy: dict[str, Any]
) -> None:
    overlap = legacy["covariance"]["overlap5"][:, 10]
    assert performance.annualized_volatility(overlap, 252 / 5) > 0  # accepted at run time
    with pytest.raises(TableError, match=r"50\.4"):
        check_frequency(ours.dates[5:], 252 / 5)  # type: ignore[arg-type]


@pytest.mark.parametrize("sleeve", PERIODIC)
def test_a_periodic_sleeve_holds_the_same_book_up_to_drift(
    ours: rb.Estate, legacy: dict[str, Any], usd: Any, sleeve: str
) -> None:
    ref = legacy["sleeves"][sleeve]
    result = rb.run_sleeve(ours, sleeve, usd, cost_bps=0.0, financed=False)
    assert np.abs(result.backtest.held[1:] - ref["held"][1:]).max() < 1e-3
    # The legacy price + fx is exactly held . usd, so a bar's gross differs from it by the books'
    # difference dotted with the bar's USD return: no tolerance is needed, only that identity.
    # The books differ by what the legacy book drifts by and the bare run's does not (cash, fees).
    cols = ref["cols"]
    gap = result.backtest.gross - ref["pnl"]["price"] - ref["pnl"]["fx"]
    book_gap = result.backtest.held - ref["held"]
    assert np.abs(gap - (book_gap * usd[:, cols]).sum(axis=1)).max() < 1e-12
    bound = (np.abs(book_gap) * np.abs(usd[:, cols])).sum(axis=1)
    assert (np.abs(gap) <= bound + 1e-15).all()


@pytest.mark.parametrize("sleeve", PERIODIC)
def test_the_turnover_fee_at_twice_the_one_way_rate_matches_the_legacy_fee(
    ours: rb.Estate, legacy: dict[str, Any], usd: Any, sleeve: str
) -> None:
    # The protocol charges one-way turnover; the legacy fee is per traded notional, so it is met
    # at twice the one-way rate, and the conventions say so (finding BW-12).
    spec = ours.config["sleeve"][sleeve]
    cols = [ours.ids.index(i) for i in spec["universe"]]
    classes = [ours.asset_class[j] for j in cols]
    one_way = np.array([ours.config["fees"]["turnover_bps"][c] for c in classes])
    legacy_fee = -legacy["sleeves"][sleeve]["pnl"]["turnover_fee"].sum()
    doubled = rb.run_sleeve(ours, sleeve, usd, cost_bps=2.0 * one_way, financed=False)
    # A bar's cost is rate . |target - book before the trade|, in both models, with the same
    # target. The books before the trade differ by their drift (the legacy book drifts by its net
    # return, which carries cash and fees; the bare run's by its own), so by |a| - |b| <= |a - b|
    # the bar's cost differs from the legacy fee by at most rate . |book gap before the trade|.
    ref = legacy["sleeves"][sleeve]
    pnl = ref["pnl"]
    total = sum(pnl[name] for name in pnl)
    bars = usd[:, cols]
    book = doubled.backtest
    before_ours = book.held[:-1] * (1 + bars[:-1]) / (1 + book.net[:-1, None])
    before_legacy = ref["held"][:-1] * (1 + bars[:-1]) / (1 + total[:-1, None])
    bound = np.zeros(book.costs.shape[0])
    bound[1:] = ((one_way / 1e4) * np.abs(before_ours - before_legacy)).sum(axis=1)
    assert (np.abs(book.costs + pnl["turnover_fee"]) <= bound * (1 + 1e-9) + 1e-15).all()
    assert abs(book.costs.sum() / legacy_fee - 1.0) <= bound.sum() / legacy_fee * (1 + 1e-9)
    assert "twice this rate" in doubled.conventions["trade"]
    assert "one-way turnover" in doubled.conventions["trade"]


def test_walk_forward_takes_a_rate_per_asset_and_charges_what_run_backtest_charges(
    ours: rb.Estate, usd: Any
) -> None:
    strategy = rb.strategies(ours.config)["eq_rp"]
    cols = [ours.ids.index(i) for i in ours.config["sleeve"]["eq_rp"]["universe"]]
    rates = np.array([2.0, 3.0, 5.0, 7.0])
    result = walk_forward(strategy, usd[1:, cols], cost_bps=rates)
    # The same trades through run_backtest, on the timing walk_forward documents: the decision at
    # bar t is held from row t + 2 (lag 1), and its weights sit in row t + 1.
    weights = np.zeros((result.backtest.held.shape[0], len(cols)))
    trade_on = np.zeros(weights.shape[0], dtype=bool)
    for t, decided in result.decisions.items():
        weights[t + 1] = decided
        if t + 2 < weights.shape[0]:
            trade_on[t + 2] = True
    replay = run_backtest(
        prices_from_returns(usd[1:, cols]), weights, cost_bps=rates, lag=1, rebalance_on=trade_on
    )
    assert np.array_equal(result.cost_bps, rates)
    assert np.abs(result.backtest.costs - replay.costs).max() < 1e-12
    assert result.backtest.costs.sum() > 0.0


def test_cash_on_an_unfunded_sleeve_is_earned_by_walk_forward(
    ours: rb.Estate, legacy: dict[str, Any], usd: Any, fixed: bool
) -> None:
    ref = legacy["sleeves"]["fx_carry"]
    book = rb.run_sleeve(ours, "fx_carry", usd).backtest
    if fixed:  # a fixture of the default seed, not a property of the model
        assert ref["pnl"]["cash"].sum() == pytest.approx(0.0984, abs=1e-4)
    assert book.cash.sum() == pytest.approx(ref["pnl"]["cash"].sum(), abs=1e-9)
    # the bare run leaves cash out: the keywords are off unless asked for
    bare = rb.nav(rb.run_sleeve(ours, "fx_carry", usd, financed=False).backtest)[-1]
    # Financing is what the bare run leaves out. Its net sum (cash less fees) is earned on a book
    # that has itself grown to the bare NAV, so the legacy NAV exceeds the bare one by about that
    # sum times the bare NAV. Measured, not derived: 1.04 to 1.07 of it on 100 seeds (1.0 to 1.12
    # is asserted); the default seed's literal below is a fixture of that seed.
    pnl = ref["pnl"]
    net_financing = pnl["cash"].sum() + pnl["positioning_fee"].sum() + pnl["turnover_fee"].sum()
    assert net_financing > 0.0
    assert 1.0 < (ref["nav"][-1] - bare) / (net_financing * bare) < 1.12
    if fixed:
        assert ref["nav"][-1] - bare > 0.10


@pytest.mark.parametrize("sleeve", PERIODIC)
def test_cash_financing_and_fees_meet_the_legacy_nav_for_a_periodic_sleeve(
    ours: rb.Estate, legacy: dict[str, Any], usd: Any, sleeve: str
) -> None:
    book = rb.run_sleeve(ours, sleeve, usd).backtest
    assert abs(rb.nav(book)[-1] / legacy["sleeves"][sleeve]["nav"][-1] - 1.0) < 1e-4


def test_the_positioning_fee_on_the_trend_sleeves_legacy_book_matches_to_1e9(
    ours: rb.Estate, legacy: dict[str, Any], usd: Any, fixed: bool
) -> None:
    ref = legacy["sleeves"]["cmdty_trend"]
    spec = ours.config["sleeve"]["cmdty_trend"]
    cols = [ours.ids.index(i) for i in spec["universe"]]
    book = np.asarray(ref["held"])  # the legacy book over each bar, after its tracking-error band
    targets = np.vstack([book[1:], book[-1:]])  # decided at one close, held over the next
    holding = [ours.config["fees"]["positioning_bps_per_year"][ours.asset_class[j]] for j in cols]
    result = run_backtest(
        np.cumprod(1.0 + usd[:, cols], axis=0),
        targets,
        cost_bps=0.0,
        lag=0,
        rebalance_on=np.ones(book.shape[0], dtype=bool),
        holding_bps=np.array(holding, dtype=np.float64),
        periods_per_year=252,
    )
    fee = -ref["pnl"]["positioning_fee"].sum()
    assert result.holding_costs.sum() == pytest.approx(fee, abs=1e-9)
    if fixed:
        assert result.holding_costs.sum() == pytest.approx(0.0028, abs=5e-5)


def test_a_tracking_error_band_holds_the_drifted_book_and_meets_the_legacy_nav(
    ours: rb.Estate, legacy: dict[str, Any], usd: Any, fixed: bool
) -> None:
    ref = legacy["sleeves"]["cmdty_trend"]
    result = rb.run_sleeve(ours, "cmdty_trend", usd)
    if fixed:
        assert ref["rebalances"] == 285
    assert len(result.decisions) == ref["rebalances"]  # a rule that returns None is not recorded
    assert abs(rb.nav(result.backtest)[-1] / ref["nav"][-1] - 1.0) < 1e-4


def test_returning_the_held_weights_still_trades_back_to_them(ours: rb.Estate, usd: Any) -> None:
    strategy = rb.strategies(ours.config)["eq_rp"]
    inner = strategy.rule

    def keep_after_first(history: History) -> Any:
        held = np.asarray(history.held)
        return held if held.any() else inner(history)

    keeping = dataclasses.replace(strategy, rule=keep_after_first)
    cols = [ours.ids.index(i) for i in ours.config["sleeve"]["eq_rp"]["universe"]]
    result = walk_forward(keeping, usd[1:, cols], cost_bps=0.0)
    traded = result.backtest.turnover > 0
    # every bar trades the drifted book back to the first target: over a fifth of them, after warmup
    assert int(traded.sum()) > len(traded) // 5


def test_a_price_level_signal_one_bar_early_is_refused_naming_the_strategy_and_bar(
    ours: rb.Estate, usd: Any
) -> None:
    trend = rb.strategies(ours.config)["cmdty_trend"]
    early = dataclasses.replace(trend, warmup=trend.warmup - 1)
    cols = [ours.ids.index(i) for i in ours.config["sleeve"]["cmdty_trend"]["universe"]]
    with pytest.raises(StrategyError, match=rf"'cmdty_trend' bar {trend.warmup - 1}"):
        walk_forward(early, usd[1:, cols], lag=0, extra={"local_price": ours.local[:-1, cols]})


def test_the_nested_total_is_a_backtest_over_the_sleeves_navs(
    ours: rb.Estate, legacy: dict[str, Any]
) -> None:
    navs = {k: v["nav"] for k, v in legacy["sleeves"].items()}
    total = rb.nav(rb.nest_sleeves(navs, ours))
    assert np.abs(total - legacy["total"]["nav"]).max() < 1e-12


def test_the_toolbox_links_the_five_legacy_sources_to_the_legacy_carino_totals(
    known: dict[str, Any], legacy: dict[str, Any]
) -> None:
    names = ("price", "fx", "cash", "positioning_fee", "turnover_fee")
    pnl = legacy["sleeves"]["eq_rp"]["pnl"]
    effects = np.column_stack([pnl[name] for name in names])
    linked = performance.link_carino(effects, effects.sum(axis=1))
    expected = np.array([known["sleeves"]["eq_rp"]["linked"][name] for name in names])
    np.testing.assert_allclose(linked, expected, rtol=0.0, atol=1e-9)
    assert linked.sum() == pytest.approx(known["sleeves"]["eq_rp"]["final_nav"] - 1, abs=1e-9)


def test_compare_finds_the_gradual_cash_gap_but_names_no_cause(
    estate: Path, ours: rb.Estate, usd: Any
) -> None:
    ref = pd.read_csv(estate / "reference" / "nav.csv", index_col=0, parse_dates=True)[
        list(PERIODIC)
    ]
    mine = pd.DataFrame(
        {k: rb.nav(rb.run_sleeve(ours, k, usd, financed=False).backtest) for k in PERIODIC},
        index=ref.index,
    )
    comparison = qf.compare(ref, mine, rtol=1e-6)
    assert "breaks" in comparison.headline()
    assert comparison.causes == [] or not any(c.applied for c in comparison.causes)


def test_the_risk_facade_passes_check_app_and_matches_the_model(
    ours: rb.Estate, legacy: dict[str, Any], usd: Any
) -> None:
    frame = pd.DataFrame(usd[1:], index=pd.to_datetime(ours.dates[1:]), columns=ours.ids)
    look = dict(zip(ours.ids, legacy["total"]["look_through"], strict=True))
    records = check_app(
        brackwater_app.build_app(),
        {"brackwater_blended_risk": {"returns": {"dataset": "usd_returns"}, "weights": look}},
        datasets=brackwater_app.example_store(frame),
    )
    output = records[0].output
    assert output is not None
    assert output["volatility"] == pytest.approx(
        legacy["attribution"]["risk"]["volatility"], rel=0.02
    )


def test_a_price_below_zero_is_booked_by_the_legacy_model_and_refused_by_the_rebuild(
    tmp_path: Path,
) -> None:
    """Crude settles at -37.63 for a day: no simple return exists across it (negative_price)."""
    with pytest.warns(RuntimeWarning, match="invalid value encountered in log"):
        build(tmp_path, DEFAULT_SEED, REFUSED)  # the legacy model runs here for its answers
        legacy = build_pipeline().run({"root": tmp_path})
    # The legacy model's only sign is numpy's warning; its trend sleeve books a NAV through it.
    assert np.isfinite(legacy["sleeves"]["cmdty_trend"]["nav"]).all()
    ours = rb.load_estate(tmp_path)
    usd = rb.returns(ours)["usd"]
    with pytest.raises(
        ValueError, match=r"asset 'CL' at bar \d+, date [\d-]+ is -1\.\d+, below -100%"
    ):
        rb.run_sleeve(ours, "cmdty_trend", usd)
