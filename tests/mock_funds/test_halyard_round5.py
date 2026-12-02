"""Round 5: Halyard's weekly contract book, with weekly rebalancing, volatility sizing, and expiry.

The book is built in ``site/halyard_backtest.py`` from the generated estate, one instrument per
listed futures contract. A contract has no price before its listing or after its expiry, so the
universe and the expiry question are what this round tests. Known answers are hand calculations
or counts the calendar fixes. xfail(strict) tests demonstrate platform defects named in FINDINGS.md.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "halyard"
for sub in ("facility/warehouse", "facility/legacy", "site"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

import halyard_backtest as hb  # noqa: E402
import halyard_store  # noqa: E402
from build_halyard import DEFAULT_SEED, build  # noqa: E402

from quant_toolbox.research import rebalance_dates, run_backtest  # noqa: E402

TARGET_VOL = 0.10


@pytest.fixture(scope="module")
def estate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("halyard-round5") / "estate"
    build(path, DEFAULT_SEED)
    return path


@pytest.fixture(scope="module")
def prices(estate: Path) -> pd.DataFrame:
    store = halyard_store.build_store(f"sqlite:///{estate / 'halyard.sqlite'}")
    return hb.contract_prices(store)


@pytest.fixture(scope="module")
def expiries(estate: Path) -> pd.Series:
    store = halyard_store.build_store(f"sqlite:///{estate / 'halyard.sqlite'}")
    ref = store.get("ref_contract")
    return pd.Series(ref.column("expiry_yyyymmdd"), index=ref.index, dtype=float)


@pytest.fixture(scope="module")
def unguarded(prices: pd.DataFrame) -> Any:
    return hb.weekly_book(prices)


@pytest.fixture(scope="module")
def guarded(prices: pd.DataFrame, expiries: pd.Series) -> Any:
    return hb.weekly_book(prices, expiries)


# ---- the calendar and the universe --------------------------------------------------------


def test_the_weekly_flags_are_the_sixty_fridays(prices: pd.DataFrame) -> None:
    # The window runs weekdays from 2026-01-02 (a Friday) to 2027-02-25 (a Thursday). Each Friday is
    # the last session of its week, and the final Thursday is not: 60 flags, the first and last
    # Fridays being 2026-01-02 and 2027-02-19.
    dates = [d.date() for d in prices.index]
    flags = rebalance_dates(dates, "W")
    fridays = [i for i, d in enumerate(dates) if d.weekday() == 4]
    assert [i for i in np.flatnonzero(flags)] == fridays
    assert len(fridays) == 60
    assert dates[fridays[-1]].isoformat() == "2027-02-19"


def test_a_listing_is_out_until_it_has_history_and_then_trend(
    prices: pd.DataFrame, unguarded: Any
) -> None:
    _, weights, _ = unguarded
    column = prices.columns.get_loc("6A_H7")
    listed = prices.index.get_loc(prices["6A_H7"].first_valid_index())
    assert listed == 15  # listed 2026-01-23
    assert weights[listed + 59, column] == 0.0  # no 61 priced bars yet
    # The first nonzero target is 63 bars after the listing: the trend needs 63 prices, and the
    # 61-bar history rule is already met by then. The trend, not has_history, is the binding rule.
    assert int(np.flatnonzero(weights[:, column])[0]) == listed + 63


def test_the_expiry_guard_keeps_a_contract_out_in_the_week_before_expiry(
    prices: pd.DataFrame, expiries: pd.Series
) -> None:
    guard = hb.expiry_guard(prices, expiries)
    column = prices.columns.get_loc("6A_H6")  # expires 2026-03-20
    dates = prices.index
    assert not guard[dates.get_loc(pd.Timestamp("2026-03-13")), column]  # 7 days out
    assert guard[dates.get_loc(pd.Timestamp("2026-03-06")), column]  # 14 days out


# ---- the book's numbers --------------------------------------------------------------------


def test_the_contract_volatility_scale_is_the_hand_sample_std_on_log_returns(
    prices: pd.DataFrame,
) -> None:
    scale = hb.scale_on_prices(prices)
    column = prices.columns.get_loc("6E_U6")  # listed all year, so 60 returns exist by mid-July
    row = prices.index.get_loc(pd.Timestamp("2026-07-15"))
    logs = np.log(prices["6E_U6"].to_numpy(dtype=float)[row - 60 : row + 1])
    vol = float(np.std(np.diff(logs), ddof=1)) * np.sqrt(252)
    assert scale[row, column] == pytest.approx(min(2.0, TARGET_VOL / vol), abs=1e-12)


def test_simple_and_log_returns_size_the_same_contract_slightly_differently(
    prices: pd.DataFrame,
) -> None:
    # R5-H5: volatility_scale takes returns and does not say which kind. On 6E_U6 at 2026-07-15 the
    # simple and log returns give scales 1.09555 and 1.09472: a difference of 0.08%, so a book
    # sized one way does not reproduce the served tool's sizing exactly.
    from quant_toolbox.research import volatility_scale

    column = prices.columns.get_loc("6E_U6")
    row = prices.index.get_loc(pd.Timestamp("2026-07-15"))
    simple = prices.pct_change(fill_method=None).to_numpy(dtype=float)[1:]
    log = np.log(prices).diff().to_numpy(dtype=float)[1:]
    a = volatility_scale(simple, TARGET_VOL, 252, 60, cap=2.0)[row - 1, column]
    b = volatility_scale(log, TARGET_VOL, 252, 60, cap=2.0)[row - 1, column]
    assert 0.0 < abs(a - b) < 0.01


def test_the_book_is_sized_per_contract_and_runs_far_above_its_target(unguarded: Any) -> None:
    result, _, _ = unguarded
    held = np.abs(result.held).sum(axis=1)
    gross = held[held > 0]
    realised = float(result.gross[1:].std(ddof=1) * np.sqrt(252))
    # R5-H2: each contract is sized alone to 10% vol; sixty of them add to about 22 times gross
    # and about 66% book vol, which is what the sizing alone does not control.
    assert float(gross.mean()) > 15.0
    assert realised > 5 * TARGET_VOL


def test_a_contract_held_into_its_expiry_is_forced_out_at_minus_thirty_percent(
    unguarded: Any,
) -> None:
    result, _, _ = unguarded
    # 12 forced exits in the unguarded book (2026-09-21 is the first): each held contract is -30%.
    assert int(result.forced_exits.sum()) == 12
    exit_bar = int(np.flatnonzero(result.forced_exits)[0])
    assert result.forced_exits[exit_bar] > 0


def test_the_expiry_guard_takes_every_forced_exit_out(guarded: Any) -> None:
    result, _, _ = guarded
    assert int(result.forced_exits.sum()) == 0
    assert result.net.sum() > -0.6  # the guarded book loses less than the -0.78 unguarded one


def test_run_backtest_can_close_an_expiring_contract_at_its_last_price(
    prices: pd.DataFrame, expiries: pd.Series
) -> None:
    # R5-H1, fixed in 1.0.2: an expiry closes at the last settlement (0) and not at -30%, with
    # delisting_return given per contract.
    values = prices.to_numpy(dtype=float)[:80, :2]
    weights = np.zeros_like(values)
    weights[:, 0] = 1.0
    per_contract = np.array([0.0, -0.3])
    result = run_backtest(values, weights, cost_bps=0.0, lag=0, delisting_return=per_contract)
    default = run_backtest(values, weights, cost_bps=0.0, lag=0)
    exits = np.flatnonzero(result.forced_exits)
    assert exits.size == 1  # the held contract expires inside the window
    assert result.gross[exits[0]] == 0.0  # closed at its last settlement
    assert default.gross[exits[0]] == pytest.approx(-0.3)  # the scalar default would take -30%


def test_a_naive_book_is_refused_with_a_hint_to_give_zero(prices: pd.DataFrame) -> None:
    # R5-H3: the warm-up NaN of the trend (no signal yet, not a position) is refused with "give 0
    # for no position", which tells the caller to hide the NaN rather than name its source.
    trend = np.sign(prices / prices.shift(63) - 1.0).to_numpy(dtype=float)
    naive = trend * hb.scale_on_prices(prices)
    with pytest.raises(ValueError, match="give 0 for no position"):
        run_backtest(prices.to_numpy(dtype=float), naive, cost_bps=2.0, lag=1)


def test_the_default_lag_holds_a_close_two_bars_later_not_one(prices: pd.DataFrame) -> None:
    # volatility_scale's docstring says to apply it from bar t + 1; the default lag of 1 holds a
    # weight from close t over bar t + 2 (R5-H4): no look-ahead, but the docstring is one bar early.
    weights = np.zeros(prices.shape)
    weights[10, 0] = 1.0
    res = run_backtest(prices.to_numpy(dtype=float), weights, cost_bps=0.0)
    assert res.held[11, 0] == 0.0 and res.held[12, 0] == 1.0


def test_the_book_trades_on_the_bar_after_each_friday_close(unguarded: Any) -> None:
    # Trades happen on the bar after a flagged close, plus once on the bar after the first close
    # with a target (the first position always trades, whatever the schedule).
    result, _, flags = unguarded
    first_close = int(np.flatnonzero(np.abs(result.held).sum(axis=1) > 0.0)[0]) - 1
    trade_bars = set(np.flatnonzero(result.turnover > 0.0).tolist())
    expected = {int(i) + 1 for i in np.flatnonzero(flags)} | {first_close + 1}
    assert trade_bars <= expected
    # Every flagged close from the first position on trades: the targets move every week.
    assert {bar for bar in expected if bar > first_close} <= trade_bars
