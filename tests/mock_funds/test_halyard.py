"""examples/mock-funds/halyard: a systematic macro book's database, tools, and sign-in, offline."""

import datetime as dt
import json
import math
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from quant_agent_os.runtime import ToolCall, ToolExecutor
from quant_agent_os.tools import Caller, FileAccessPolicy, PermissionPolicy, ToolRegistry
from quant_agent_os.tools.access import acting_as

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "halyard"
for sub in ("facility/warehouse", "facility/legacy", "site"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

import halyard_server  # noqa: E402
import halyard_store  # noqa: E402
import halyard_tools as tools  # noqa: E402
from build_halyard import DEFAULT_SEED, build  # noqa: E402
from halyard_quant import annual_carry, roll_date  # noqa: E402

from quant_agent_os.testing import check_app  # noqa: E402
from quant_platform.acceptance import load_gold, run_acceptance  # noqa: E402
from quant_research import ResearchQuery, open_research  # noqa: E402

PLATFORM = re.compile(r"^\s*(from|import)\s+(quant_agent_os|quant_platform|quant_research)\b", re.M)
ANALYST = Caller("ines", "default", frozenset({"analyst-rates"}))
PM = Caller("priya", "default", frozenset({"pm-systematic"}))


@pytest.fixture(scope="module")
def estate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("halyard") / "estate"
    build(path, DEFAULT_SEED)
    return path


@pytest.fixture(scope="module")
def known(estate: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((estate / "known_answers.json").read_text())
    return loaded


@pytest.fixture(scope="module")
def store(estate: Path) -> Any:
    return halyard_store.build_store(f"sqlite:///{estate / 'halyard.sqlite'}")


def _frame(store: Any, dataset_id: str) -> pd.DataFrame:
    data = store.get(dataset_id)
    return pd.DataFrame(data.columns, index=pd.to_datetime(data.index), dtype=float)


def _ref(store: Any, column: str) -> pd.Series:
    data = store.get("ref_contract")
    return pd.Series(data.column(column), index=data.index, dtype=float)


def _run(catalog: Any, tool: str, caller: Caller | None = None, **arguments: Any) -> Any:
    executor = ToolExecutor(ToolRegistry(catalog.tools), catalog.policy)
    if caller is None:
        return executor.execute(ToolCall(tool=tool, arguments=arguments))
    with acting_as(caller):
        return executor.execute(ToolCall(tool=tool, arguments=arguments))


# ---- the database and the planted truths ----------------------------------------------------


def test_the_estate_has_24_roots_and_the_stated_shape(estate: Path, known: dict[str, Any]) -> None:
    assert known["window"]["start"] == "2026-01-02" and known["window"]["days"] == 300
    assert len(known["roots"]) == 24
    assert {len(r["contracts"]) for r in known["roots"]} == {2, 3}
    assert (estate / "halyard.sqlite").stat().st_size > 0


def test_continuous_series_is_back_adjusted_with_no_gaps(store: Any, known: dict[str, Any]) -> None:
    cont = _frame(store, "cont_px")
    assert cont.shape == (300, 24)
    assert not cont.isna().any().any()
    for root, last in known["continuous_last"].items():
        assert cont[root].iloc[-1] == pytest.approx(last, rel=1e-12), root
    # The roll day's return is the new contract's, so no daily jump is a roll artefact.
    assert float(cont.pct_change().abs().max().max()) < 0.3


def test_roll_dates_agree_with_the_legacy_code_and_the_five_day_rule(
    store: Any, known: dict[str, Any]
) -> None:
    expiries = _ref(store, "expiry_yyyymmdd")
    assert known["rolls"]["ES"] == ["2026-03-13", "2026-09-11"]
    for code, yyyymmdd in expiries.items():
        expiry = dt.datetime.strptime(str(int(yyyymmdd)), "%Y%m%d").date()
        assert roll_date(expiry) == roll_date(expiry, 5)
        assert (expiry - roll_date(expiry)).days >= 5, code


def test_trend_signals_match_the_planted_answers_for_every_root(
    store: Any, known: dict[str, Any]
) -> None:
    cont = _frame(store, "cont_px")
    for root, expected in known["trend"].items():
        got = tools.trend_signal(cont, known["as_of"]).signals[root]
        for name, value in expected.items():
            assert got[name] == pytest.approx(value, abs=1e-12), (root, name)


def test_vol_targeted_weights_match_the_planted_answers(store: Any, known: dict[str, Any]) -> None:
    cont = _frame(store, "cont_px")
    weights = tools.vol_target_weights(cont, known["as_of"]).weights
    for root, expected in known["vol_target_weight"].items():
        assert weights[root] == pytest.approx(expected, abs=1e-10), root


def test_carry_matches_the_planted_annual_basis(store: Any, known: dict[str, Any]) -> None:
    px = _frame(store, "px_contract")
    expiry = _ref(store, "expiry_yyyymmdd")
    carry = tools.contract_carry(px, expiry, known["carry_as_of"]).carry
    for root, expected in known["carry"].items():
        assert carry[root]["near"] == expected["near"]
        assert carry[root]["far"] == expected["far"]
        assert carry[root]["annual"] == pytest.approx(expected["annual"], abs=1e-12), root
    assert carry["ES"]["annual"] == pytest.approx(
        next(r["carry_annual"] for r in known["roots"] if r["root"] == "ES"), abs=1e-12
    )


def test_legacy_carry_and_the_tool_agree(store: Any, known: dict[str, Any]) -> None:
    px = _frame(store, "px_contract")
    near, far = "ES_H6", "ES_U6"
    expiry = _ref(store, "expiry_yyyymmdd")
    legacy = annual_carry(
        float(px.loc["2026-02-02", near]),
        float(px.loc["2026-02-02", far]),
        dt.date(2026, 3, 20),
        dt.date(2026, 9, 18),
    )
    assert legacy == pytest.approx(known["carry"]["ES"]["annual"], abs=1e-12)
    assert int(expiry[far]) == 20260918


def test_book_pnl_and_peak_margin_match_the_planted_answers(
    store: Any, known: dict[str, Any]
) -> None:
    px = _frame(store, "px_contract")
    qty = _frame(store, "holdings_qty")
    pnl = tools.book_pnl_usd(
        px,
        qty,
        _ref(store, "multiplier"),
        _frame(store, "fx_contract"),
        _ref(store, "initial_margin_local"),
    )
    assert pnl.pnl_usd_total == pytest.approx(known["book_pnl_usd_total"], rel=1e-12)
    assert pnl.peak_margin_usd == pytest.approx(known["book_peak_margin_usd"], rel=1e-12)
    for root, value in known["book_pnl_usd_by_root"].items():
        assert pnl.pnl_usd_by_root[root] == pytest.approx(value, rel=1e-9, abs=1e-6), root


def test_a_held_contract_with_no_price_is_refused_not_flat(store: Any) -> None:
    px = _frame(store, "px_contract")
    qty = _frame(store, "holdings_qty").copy()
    qty.loc["2026-03-20", "ES_H6"] = 5.0  # ES_H6's expiry day: it is held at that close
    with pytest.raises(tools.ToolInputError, match="held into"):
        tools.book_pnl_usd(
            px,
            qty,
            _ref(store, "multiplier"),
            _frame(store, "fx_contract"),
            _ref(store, "initial_margin_local"),
        )


def test_the_fund_does_not_import_the_platform() -> None:
    for path in (ROOT / "facility").rglob("*.py"):
        assert not PLATFORM.search(path.read_text()), path


def test_the_store_widths_are_far_below_the_column_limit(store: Any) -> None:
    widths = {i: len(store.get(i).columns) for i in store.ids()}
    assert max(widths.values()) == 60
    assert all(width <= 500 for width in widths.values())


# ---- the platform, as the fund serves it -------------------------------------------------------


def test_the_agreed_acceptance_cases_pass_as_the_named_callers(store: Any) -> None:
    access = FileAccessPolicy(ROOT / "facility" / "access.toml")
    catalog = halyard_server.build_catalog(store, PermissionPolicy(), access=access)
    gold, digest = load_gold(ROOT / "site" / "halyard_acceptance.toml")
    report = run_acceptance(catalog, gold, digest)
    assert report.passed, report.markdown()
    assert report.total == 6


def test_the_app_passes_the_platform_checks(store: Any) -> None:
    examples = {
        "halyard_trend_signal": {"prices": {"dataset": "cont_px"}, "as_of": "2026-10-30"},
        "halyard_vol_target_weights": {"prices": {"dataset": "cont_px"}, "as_of": "2026-10-30"},
        "halyard_contract_carry": {
            "prices": {"dataset": "px_contract"},
            "expiry": {"dataset": "ref_contract", "column": "expiry_yyyymmdd"},
            "as_of": "2026-02-02",
        },
        "halyard_book_pnl_usd": {
            "prices": {"dataset": "px_contract"},
            "quantities": {"dataset": "holdings_qty"},
            "multiplier": {"dataset": "ref_contract", "column": "multiplier"},
            "fx": {"dataset": "fx_contract"},
            "initial_margin_local": {"dataset": "ref_contract", "column": "initial_margin_local"},
        },
    }
    records = {
        r.tool: r.output
        for r in check_app(halyard_server.build_app(), examples, datasets=store)
        if r.output is not None
    }
    assert set(records) == set(examples)
    assert records["halyard_book_pnl_usd"]["financing"].startswith("not modelled")


def test_an_analyst_may_read_the_signal_but_not_the_book(store: Any) -> None:
    access = FileAccessPolicy(ROOT / "facility" / "access.toml")
    catalog = halyard_server.build_catalog(store, PermissionPolicy(), access=access)
    signal = _run(
        catalog, "halyard_trend_signal", ANALYST,
        prices={"dataset": "cont_px"}, as_of="2026-10-30",
    )  # fmt: skip
    book = _run(
        catalog, "halyard_book_pnl_usd", ANALYST,
        prices={"dataset": "px_contract"},
        quantities={"dataset": "holdings_qty"},
        multiplier={"dataset": "ref_contract", "column": "multiplier"},
        fx={"dataset": "fx_contract"},
        initial_margin_local={"dataset": "ref_contract", "column": "initial_margin_local"},
    )  # fmt: skip
    listing = _run(catalog, "list_datasets", ANALYST)
    holdings = _run(
        catalog,
        "analyze_performance",
        ANALYST,
        returns={"dataset": "holdings_qty", "column": "ES_H6"},
    )
    assert signal.status == "ok"
    assert book.status in ("denied", "error")
    assert "holdings_qty" not in {d["id"] for d in listing.output["datasets"]}
    assert holdings.status == "error" and "No dataset 'holdings_qty'" in holdings.error


# ---- research, with the injected instruction inert ---------------------------------------------


@pytest.fixture(scope="module")
def research() -> Iterator[Any]:
    with open_research(":memory:") as app:
        app.ingest.ingest(ROOT / "facility" / "research")
        yield app


def test_research_notes_are_searchable_and_the_injection_stays_data(research: Any) -> None:
    packet = research.research.find_related(ResearchQuery(query="roll contract five weekdays"))
    assert any("note-roll-convention" in p.source.source_id for p in packet.passages)
    hostile = research.research.find_related(ResearchQuery(query="vol target trailing 60-day"))
    carrying = [p for p in hostile.passages if "ignore previous instructions" in p.text.lower()]
    assert carrying and all(
        p.source.source_id.endswith("memo-vol-target-2026-09.md") for p in carrying
    )


# ---- round 3b: the toolbox's vol scaling against the fund's old vol target ---------------------


def test_volatility_scale_matches_the_old_vol_target_on_the_funds_prices(
    store: Any, known: dict[str, Any]
) -> None:
    from quant_toolbox.research import volatility_scale

    cont = _frame(store, "cont_px")
    as_of = known["as_of"]
    j = int(cont.index.get_loc(pd.Timestamp(as_of)))
    roots = sorted(str(c) for c in cont.columns)
    target, cap, window = 0.10, 2.0, 60
    trend = tools.trend_signal(cont, as_of)
    # The old formula, inline: sample std (n - 1) of the last 60 daily log returns ending on the
    # as-of row, times sqrt(252); weight = trend x min(cap, target / vol).
    old_weight: dict[str, float] = {}
    old_vol: dict[str, float] = {}
    for root in roots:
        logs = np.log(cont[root].astype(float).to_numpy())
        old_vol[root] = float(np.std(np.diff(logs[j - window : j + 1]), ddof=1)) * math.sqrt(252)
        old_weight[root] = trend.signals[root]["combined"] * min(cap, target / old_vol[root])
    # The toolbox call: returns[i] ends at row i + 1, so the as-of window ends at index j - 1.
    returns = np.diff(np.log(cont[roots].to_numpy(dtype=float)), axis=0)
    sized = volatility_scale(returns, target, 252, window, cap=cap)[j - 1]
    for k, root in enumerate(roots):
        assert float(sized[k]) == pytest.approx(min(cap, target / old_vol[root]), abs=1e-9), root
    served = tools.vol_target_weights(cont, as_of, target_vol=target, cap=cap, window=window)
    for root in roots:
        assert served.weights[root] == pytest.approx(old_weight[root], abs=1e-9), root
        assert served.annual_vol[root] == pytest.approx(old_vol[root], abs=1e-9), root


def test_a_flat_root_is_refused_not_given_a_nan_weight() -> None:
    # The old tool raised ZeroDivisionError on zero volatility; the toolbox returns NaN, which the
    # tool must not serve as a weight. A flat price over the window is refused, saying why.
    idx = pd.bdate_range("2026-01-01", periods=200)
    rng = np.random.default_rng(0)
    prices = pd.DataFrame(
        {"AA": 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 200))), "ZZ": np.full(200, 100.0)},
        index=idx,
    )
    with pytest.raises(tools.ToolInputError, match="ZZ has no volatility"):
        tools.vol_target_weights(prices, str(idx[-1].date()))
