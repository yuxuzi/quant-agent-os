"""Round 5: Corvane's monthly, top-N, capped long-only backtest, with the 1.0.2 backtest basics.

The fund's book is built in ``site/corvane_backtest.py`` from the generated estate; the
``run_backtest`` tool is called through the fund's catalog as the other Corvane tests call it. Each
known answer is a hand calculation on a small case, or a count the estate's dates fix. Tests marked
xfail(strict) demonstrate a platform defect named in FINDINGS.md; they fail today on purpose.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from quant_agent_os.runtime import ToolCall, ToolExecutor
from quant_agent_os.tools import PermissionPolicy, ToolRegistry

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "corvane"
for sub in ("facility/warehouse", "facility/gateway", "site"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

import corvane_backtest as cb  # noqa: E402
import corvane_server  # noqa: E402
from build_corvane import build  # noqa: E402
from corvane_store import CorvaneDatasetStore, connect  # noqa: E402

from quant_toolbox.performance import wealth  # noqa: E402
from quant_toolbox.research import (  # noqa: E402
    BacktestResult,
    cap_weights,
    cost_drag,
    has_history,
    long_only_weights,
    prices_from_returns,
    rebalance_dates,
    run_backtest,
)

RET = {"dataset": "px_ret_usd"}
MONTH_ENDS = ["2026-01-30", "2026-02-27", "2026-03-31", "2026-04-30", "2026-05-29"]
LATE_NAME = "US0301"  # first return on 2026-03-13; its bar before, 2026-03-12, is row 49
CASH_MERGER = "US0026"  # last price 2026-04-22: the cash acquisition


@pytest.fixture(scope="module")
def estate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("corvane-round5") / "estate"
    build(path)
    return path


@pytest.fixture(scope="module")
def frames(estate: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    store = CorvaneDatasetStore(connect({"CORVANE_SQL_URL": f"estate://{estate}"}))
    return cb.load_frames(store)


@pytest.fixture(scope="module")
def catalog(estate: Path) -> Any:
    store = CorvaneDatasetStore(connect({"CORVANE_SQL_URL": f"estate://{estate}"}))
    return corvane_server.build_catalog(store, PermissionPolicy())


@pytest.fixture(scope="module")
def book(frames: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]) -> cb.Book:
    returns, signal, adv = frames
    return cb.monthly_capped_book(returns, signal, adv, quantiles=5, max_weight=0.07)


def _run(catalog: Any, tool: str, **arguments: Any) -> Any:
    executor = ToolExecutor(ToolRegistry(catalog.tools), catalog.policy, access=catalog.access)
    return executor.execute(ToolCall(tool=tool, arguments=arguments))


def _json_bytes(payload: Any) -> int:
    return len(json.dumps(payload, default=str).encode())


# ---- the book's inputs --------------------------------------------------------------------


def test_the_month_end_flags_are_the_five_last_sessions(book: cb.Book) -> None:
    flagged = [book.dates[i].isoformat() for i in np.flatnonzero(rebalance_dates(book.dates, "M"))]
    assert flagged == MONTH_ENDS


def test_prices_from_returns_masks_a_listing_and_keeps_a_gap() -> None:
    # Hand case: A listed on the first return; B listed on the second (no price before it); C has
    # a missing return on the third bar (a gap, so no price that bar, and the wealth carries on).
    index = pd.to_datetime(["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"])
    returns = pd.DataFrame(
        {
            "A": [0.10, 0.10, 0.10, 0.10],
            "B": [np.nan, 0.20, 0.10, 0.10],
            "C": [0.5, 0.5, np.nan, 0.5],
        },
        index=index,
    )  # fmt: skip
    prices = cb.prices_from_returns(returns)
    assert prices.index[0] == pd.Timestamp("2026-01-02")  # the base row, one bar before
    assert prices["A"].tolist() == pytest.approx([1.0, 1.1, 1.21, 1.331, 1.4641])
    assert np.isnan(prices["B"].iloc[0])  # no price before the bar it is priced from ...
    assert prices["B"].iloc[1] == pytest.approx(1.0)  # ... that bar is 1.0 ...
    assert prices["B"].iloc[2] == pytest.approx(1.2)  # ... and the first return compounds on it
    assert prices["C"].iloc[1:3].tolist() == pytest.approx([1.5, 2.25])
    assert np.isnan(prices["C"].iloc[3])  # the gap bar has no price ...
    assert prices["C"].iloc[4] == pytest.approx(2.25 * 1.5)  # ... and the wealth carries across


def test_a_late_listing_is_out_until_21_priced_bars_on_the_masked_prices(
    frames: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame],
) -> None:
    returns = frames[0]
    prices = cb.prices_from_returns(returns[[LATE_NAME]]).to_numpy(dtype=float)
    listing_row = int(np.flatnonzero(np.isfinite(prices[:, 0]))[0])
    assert listing_row == 49  # 2026-03-12: the bar before its first return (2026-03-13)
    found = has_history(prices, 21)[:, 0]
    assert int(np.argmax(found)) == listing_row + 20  # 21 priced bars: rows 49..69


def test_the_toolbox_prices_no_name_before_its_listing(
    frames: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame],
) -> None:
    # R5-C5, answered in 1.0.2: `wealth` carries wealth through missing returns, so it priced a late
    # name at 1.0 before its listing; `research.prices_from_returns` is the price helper.
    returns = frames[0][[LATE_NAME]].to_numpy(dtype=float)
    assert not np.isnan(np.concatenate([[1.0], wealth(returns[:, 0])])[:49]).all()
    prices = prices_from_returns(returns)
    assert np.isnan(prices[:49]).all()  # nothing is priced before the listing (row 49)
    assert prices[49, 0] == 1.0
    assert not has_history(prices, 21)[:69].any()


def test_the_book_takes_the_stated_positions_and_no_nan_weight(book: cb.Book) -> None:
    held_rows = np.flatnonzero((book.weights != 0.0).any(axis=1))
    assert held_rows[0] == 20  # 21 priced bars for the first name in the top 100 by ADV
    counts = (book.weights != 0.0).sum(axis=1)[held_rows]
    assert set(counts.tolist()) == {20}  # top 100 by ADV, one fifth of them: 20 names
    assert np.allclose(book.weights[held_rows].sum(axis=1), 1.0)
    assert np.isfinite(book.weights).all()
    assert np.abs(book.weights).max() == pytest.approx(0.05)  # the 7% cap never binds


def test_the_first_trade_costs_half_the_book_in_one_way_turnover(book: cb.Book) -> None:
    res = book.result
    first = int(np.flatnonzero(np.abs(res.held).sum(axis=1) > 0.0)[0])
    # From an empty book to 20 names at 5% each: one-way turnover is half of the sum of trades,
    # 0.5 * 1.0 = 0.5, and the charge is 10 bps of that.
    assert res.turnover[first] == pytest.approx(0.5)
    assert res.costs[first] == pytest.approx(0.5 * 10 / 10_000)


def test_trades_land_on_the_bar_after_the_flagged_close(book: cb.Book) -> None:
    # A flag marks a close: the trade it causes is held over the next bar (`held[t]` is the book
    # over bar t). The flagged rows themselves carry no turnover.
    res = book.result
    flagged = np.flatnonzero(rebalance_dates(book.dates, "M"))
    assert all(res.turnover[i] == 0.0 for i in flagged)
    following = [
        i + 1 for i in flagged[1:] if i + 1 < len(res.turnover)
    ]  # a last flag trades no bar
    assert following and all(res.turnover[i] > 0.0 for i in following)


# ---- the run_backtest tool through the fund's catalog --------------------------------------


def test_the_tool_books_the_monthly_capped_long_only_and_says_so(catalog: Any) -> None:
    out = _run(
        catalog, "run_backtest", signal={"dataset": "scores_quality"}, returns=RET,
        cost_bps=10, weighting="long_only", quantiles=5, lag=1, rebalance="M", max_weight=0.07,
    )  # fmt: skip
    assert out.status == "ok"
    assert out.output["book"]["rebalance"] == "M"
    assert out.output["book"]["max_weight"] == 0.07
    assert out.output["book"]["rebalance_every"] == 1
    assert out.output["summary"]["bars"] == 107
    assert out.output["periods_per_year"] == 252


def test_the_tool_and_a_hand_replica_agree_to_1e_12(
    catalog: Any, frames: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]
) -> None:
    # The same full-universe book, built by hand from the toolbox calls, against the tool's output.
    returns, signal, _ = frames
    names = [c for c in returns.columns if c != "CASH_USD"]
    prices = cb.prices_from_returns(returns[names])
    sig = signal.reindex(index=prices.index, columns=prices.columns).to_numpy(dtype=float)
    weights = cap_weights(long_only_weights(sig, 5), 0.07)
    dates = [pd.Timestamp(d).date() for d in prices.index]
    res = run_backtest(
        prices.to_numpy(dtype=float), weights, cost_bps=10.0, lag=1,
        rebalance_on=rebalance_dates(dates, "M"),
    )  # fmt: skip
    start = int(np.flatnonzero(np.abs(res.held[1:]).sum(axis=1) > 0.0)[0])
    window = BacktestResult(
        gross=res.gross[1:][start:], net=res.net[1:][start:], turnover=res.turnover[1:][start:],
        held=res.held[1:][start:], forced_exits=res.forced_exits[1:][start:],
        costs=res.costs[1:][start:],
    )  # fmt: skip
    drag = cost_drag(window, 252)
    out = _run(
        catalog, "run_backtest", signal={"dataset": "scores_quality"}, returns=RET,
        cost_bps=10, weighting="long_only", quantiles=5, lag=1, rebalance="M", max_weight=0.07,
    )  # fmt: skip
    assert out.output["costs"]["cost_drag"] == pytest.approx(drag.cost_drag, abs=1e-12)
    assert out.output["costs"]["annual_turnover"] == pytest.approx(drag.annual_turnover, abs=1e-9)
    assert out.output["book"]["mean_positions"] == pytest.approx(
        float((window.held != 0.0).sum(axis=1).mean()), abs=1e-12
    )


def test_the_fund_book_is_smaller_than_the_tool_book_because_the_tool_has_no_universe(
    catalog: Any, book: cb.Book
) -> None:
    # The fund holds 20 names from the top 100 by ADV; the tool, with no universe input, holds a
    # fifth of all 400 names. Both are monthly and long-only; they are different books.
    out = _run(
        catalog, "run_backtest", signal={"dataset": "scores_quality"}, returns=RET,
        cost_bps=10, weighting="long_only", quantiles=5, lag=1, rebalance="M", max_weight=0.07,
    )  # fmt: skip
    assert out.output["book"]["mean_positions"] == pytest.approx(79.77, abs=0.01)
    fund_positions = float((book.result.held != 0.0).sum(axis=1)[book.result.held.any(1)].mean())
    assert fund_positions == pytest.approx(20.0)


def test_an_argument_the_tool_does_not_take_is_refused_not_dropped(catalog: Any) -> None:
    out = _run(
        catalog, "run_backtest", signal={"dataset": "scores_quality"}, returns=RET,
        cost_bps=10, weighting="long_only", quantiles=5, lag=1, rebalance="M",
        universe={"dataset": "adv_usd"},
    )  # fmt: skip
    assert out.status == "invalid_input"
    assert "does not take 'universe'" in (out.error or "")


@pytest.mark.xfail(
    strict=True,
    reason="R5-C2: the tool refuses rebalance='Y' although rebalance_dates takes Y; adding Y to "
    "the output's enum is a major change (decision 0035), so it waits for a major release",
)
def test_the_tool_offers_an_annual_rebalance(catalog: Any) -> None:
    out = _run(
        catalog, "run_backtest", signal={"dataset": "scores_quality"}, returns=RET,
        cost_bps=10, weighting="long_only", quantiles=5, lag=1, rebalance="Y",
    )  # fmt: skip
    assert out.status != "invalid_input", out.error


def test_the_seven_percent_cap_never_binds_on_the_equal_weight_tool_book(catalog: Any) -> None:
    base = dict(
        signal={"dataset": "scores_quality"}, returns=RET, cost_bps=10,
        weighting="long_only", quantiles=20, lag=1, rebalance="M",
    )  # fmt: skip
    capped = _run(catalog, "run_backtest", max_weight=0.07, **base)
    plain = _run(catalog, "run_backtest", **base)
    assert capped.output["summary"] == plain.output["summary"]
    assert not any("max_weight cap" in w for w in capped.output["warnings"])  # R5-C3


def test_a_cap_below_one_over_n_drops_gross_and_the_tool_says_so(catalog: Any) -> None:
    out = _run(
        catalog, "run_backtest", signal={"dataset": "scores_quality"}, returns=RET,
        cost_bps=10, weighting="long_only", quantiles=20, lag=1, rebalance="M", max_weight=0.04,
    )  # fmt: skip
    assert out.output["book"]["mean_gross_exposure"] == pytest.approx(0.8, abs=5e-3)
    assert any("lowered mean gross exposure from 1.00 to 0.80" in w for w in out.output["warnings"])


def test_the_tool_warns_about_the_cash_column_it_leaves_out(catalog: Any) -> None:
    out = _run(
        catalog, "run_backtest", signal={"dataset": "scores_quality"}, returns=RET,
        cost_bps=10, weighting="long_only", quantiles=5, lag=1, rebalance="M",
    )  # fmt: skip
    left_out = [w for w in out.output["warnings"] if "Left out" in w]
    assert left_out and "CASH_USD" in left_out[0]  # R5-C7: cash is not an instrument


def test_the_tool_payload_is_small_for_a_full_book(catalog: Any) -> None:
    out = _run(
        catalog, "run_backtest", signal={"dataset": "scores_quality"}, returns=RET,
        cost_bps=10, weighting="long_only", quantiles=5, lag=1, rebalance="M",
    )  # fmt: skip
    assert _json_bytes(out.output) < 8_000  # measured 5,953 bytes; the output is the summary


# ---- the cap without redistribution -------------------------------------------------------


def test_the_fully_invested_cap_spreads_the_excess_to_names_under_it() -> None:
    # Hand case: 0.5, 0.3, 0.2 at a 0.4 cap. The 0.1 above the cap goes to the two names under
    # it in proportion to their headroom (0.1 and 0.2): 0.1 * 0.1 / 0.3 and 0.1 * 0.2 / 0.3.
    capped = cb.fully_invested_cap(np.array([[0.5, 0.3, 0.2]]), 0.4)
    assert capped[0].tolist() == pytest.approx([0.4, 0.3 + 1 / 30, 0.2 + 2 / 30])
    assert capped[0].sum() == pytest.approx(1.0)


def test_the_fully_invested_cap_reports_infeasible_books_as_the_cap_total() -> None:
    # 20 equal names at a 0.04 cap can hold at most 0.8: the helper cannot invest the rest.
    capped = cb.fully_invested_cap(np.full((1, 20), 0.05), 0.04)
    assert capped[0].sum() == pytest.approx(0.8)
    assert capped.max() == pytest.approx(0.04)


# ---- delisting and expiry -----------------------------------------------------------------


def test_a_cash_merger_held_through_its_last_price_earns_minus_thirty_percent(
    frames: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame],
) -> None:
    # Hand case on the real estate: one name, all of the book, through its last price on
    # 2026-04-22. The bar after that has no price, so the name is delisted and earns -30% once.
    returns = frames[0][[CASH_MERGER]]
    prices = cb.prices_from_returns(returns).to_numpy(dtype=float)
    weights = np.ones_like(prices)
    res = run_backtest(prices, weights, cost_bps=0.0, lag=0)
    exit_bar = int(np.flatnonzero(res.forced_exits)[0])
    assert exit_bar == int(np.flatnonzero(np.isfinite(prices[:, 0]))[-1]) + 1
    assert res.gross[exit_bar] == pytest.approx(-0.30)


def test_a_delisting_return_can_be_given_per_name() -> None:
    # R5-C6, fixed in 1.0.2: a cash merger pays its premium while another name takes -30%.
    # The first name stops two bars before the end: a blank last bar alone is a late report (C-8).
    prices = np.array([[1.0, 1.0], [1.1, 1.2], [np.nan, 1.3], [np.nan, 1.3]])
    weights = np.full((4, 2), 0.5)
    res = run_backtest(prices, weights, cost_bps=0.0, lag=0, delisting_return=np.array([0.1, -0.3]))
    # Only the first name exits; the second is still priced and earns 1.3 / 1.2 - 1.
    assert res.gross[2] == pytest.approx(0.5 * 0.1 + 0.5 * (1.3 / 1.2 - 1.0))


def test_the_monthly_book_holds_no_cash_merger_name_at_its_exit(book: cb.Book) -> None:
    # Latent: the book's forced exits are zero, because the top-100 book does not hold the name
    # on its last price; a book that did would take the -30% (R5-C6).
    assert int(book.result.forced_exits.sum()) == 0
