"""Known answers for the portfolio's mechanics (decision 0045): the worked example of section 5,
the identity with no closed bars, a parent's cash and financing, and the refusals.
"""

import numpy as np
import pytest

from quant_toolbox.research import (
    NodeAccount,
    account_leaf,
    account_parent,
    prices_from_returns,
    run_backtest,
)

# Section 5: sessions 0..4, X's market closed at close 2, a leaf L under a parent P.
R_X = np.array([0.0, 0.01, 0.0, 0.02, -0.01])
CLOSED = np.array([False, False, True, False, False])
CASH = 1e-4
DECISIONS = {0: np.array([0.8]), 3: np.array([0.5])}
LAG = 1
FEE_RATE = 20.0  # bps per unit of one-way turnover (half the sum of |trades|): 10 bp of notional


def _leaf(closed: np.ndarray | None = CLOSED) -> NodeAccount:
    prices = prices_from_returns(R_X[1:, None])
    weights = np.array([[0.8], [0.8], [0.8], [0.5], [0.5]])
    trades = np.zeros(5, dtype=bool)
    trades[[1, 4]] = True  # the closes the decisions of 0 and 3 trade at, after a lag of 1
    result = run_backtest(
        prices,
        weights,
        cost_bps=FEE_RATE,
        lag=LAG,
        rebalance_on=trades,
        cash_return=CASH,
        holding_bps=0.5 * 252,
        periods_per_year=252,
        closed=closed,
    )
    return account_leaf(
        "L",
        result,
        R_X[:, None],
        assets=["X"],
        decisions=DECISIONS,
        lag=LAG,
        cost_bps=FEE_RATE,
        closed=closed,
        cash_return=CASH,
        holding_bps=0.5 * 252,
        periods_per_year=252,
    )


def _parent(leaf: NodeAccount) -> NodeAccount:
    return account_parent(
        "P",
        [leaf],
        {"L": 0.75},
        rebalance_on=np.array([True, False, True, False, True]),
        cash_return=CASH,
    )


def test_the_leaf_events_match_section_5() -> None:
    first, last = _leaf().events
    assert (first.kind, first.close, first.in_session) == ("trade", 1, 2)
    assert first.before[0] == 0.0 and first.after[0] == 0.8
    assert first.fee == pytest.approx(0.0008, abs=1e-12)
    assert (last.kind, last.close, last.in_session) == ("trade", 4, None)
    assert last.before[0] == pytest.approx(0.8022411319, abs=1e-10)
    assert last.after[0] == 0.5
    assert last.fee == pytest.approx(0.0003022411, abs=1e-10)


def test_the_leaf_sources_match_section_5_by_session() -> None:
    sources = _leaf().valuation.sources
    expected = {  # session: price, cash, holding, trading, R
        1: (0.0, 0.0001, 0.0, 0.0, 0.0001),
        2: (0.0, 0.00002, -0.00004, -0.0008, -0.00082),
        3: (0.0160131308, 0.0000199343, -0.0000400328, 0.0, 0.0159930323),
        4: (-0.0080381424, 0.0000196186, -0.0000401907, 0.0, -0.0080587146),
    }
    account = _leaf()
    for session, (price, cash, holding, trading, net) in expected.items():
        assert sources["price"][session] == pytest.approx(price, abs=1e-10)
        assert sources["cash"][session] == pytest.approx(cash, abs=1e-10)
        assert sources["financing"][session] == 0.0
        assert sources["holding"][session] == pytest.approx(holding, abs=1e-10)
        assert sources["trading"][session] == pytest.approx(trading, abs=1e-10)
        assert account.valuation.returns[session] == pytest.approx(net, abs=1e-10)
    assert all(values[0] == 0.0 for values in sources.values())
    assert account.books.closed.tolist() == CLOSED.tolist()


def test_the_parent_events_match_section_5() -> None:
    events = [(e.kind, e.close, e.in_session) for e in _parent(_leaf()).events]
    assert events == [
        ("rebalance", 0, 1),
        ("wait", 2, None),
        ("rebalance", 3, 4),
        ("rebalance", 4, None),
    ]
    rebalances = [e for e in _parent(_leaf()).events if e.kind == "rebalance"]
    assert rebalances[0].before[0] == 0.0 and rebalances[0].after[0] == 0.75
    assert rebalances[1].before[0] == pytest.approx(0.7527733117, abs=1e-10)
    assert rebalances[2].before[0] == pytest.approx(0.7484609776, abs=1e-10)
    assert all(e.after[0] == 0.75 and e.fee == 0.0 for e in rebalances)


def test_the_parent_in_currency_matches_section_5_to_the_cent() -> None:
    parent = _parent(_leaf())
    nav = 1_000_000.0 * parent.valuation.nav
    held = parent.books.weights[:, 0]
    drifted = held * (1.0 + _leaf().valuation.returns) / (1.0 + parent.valuation.returns)
    # Close 0: after the rebalance; closes 1, 2: no trade; 3 and 4: before and after.
    assert nav[0] == pytest.approx(1_000_000.00, abs=0.005)
    assert 0.75 * nav[0] == pytest.approx(750_000.00, abs=0.005)
    table = {
        1: (750_075.00, 250_025.00, 1_000_100.00),
        2: (749_459.94, 250_050.00, 999_509.94),
        3: (761_446.08, 250_075.01, 1_011_521.08),
        4: (752_527.14, 252_905.56, 1_005_432.70),
    }
    for close, (in_leaf, cash, total) in table.items():
        assert nav[close] == pytest.approx(total, abs=0.005)
        if close in (1, 2):
            assert held[close + 1] == pytest.approx(drifted[close], abs=1e-15)
        assert drifted[close] * nav[close] == pytest.approx(in_leaf, abs=0.005)
        assert (1.0 - drifted[close]) * nav[close] == pytest.approx(cash, abs=0.005)
    assert 0.75 * nav[3] == pytest.approx(758_640.81, abs=0.005)
    assert 0.25 * nav[3] == pytest.approx(252_880.27, abs=0.005)
    assert 0.75 * nav[4] == pytest.approx(754_074.53, abs=0.005)
    assert 0.25 * nav[4] == pytest.approx(251_358.18, abs=0.005)
    assert parent.valuation.returns[2] == pytest.approx(-0.00059, abs=1e-8)


def test_the_parents_sources_add_up_and_its_look_through_is_the_leafs_weighted() -> None:
    leaf = _leaf()
    parent = _parent(leaf)
    total = sum(parent.valuation.sources.values())
    assert np.max(np.abs(total - parent.valuation.returns)) < 1e-12
    assert parent.assets == ("X",)
    assert parent.books.look[:, 0] == pytest.approx(
        parent.books.weights[:, 0] * leaf.books.look[:, 0], abs=1e-15
    )
    assert parent.books.closed.tolist() == CLOSED.tolist()


def test_with_no_closed_bars_the_leaf_returns_equal_the_backtests() -> None:
    rng = np.random.default_rng(7)
    returns = np.vstack([np.zeros((1, 3)), rng.normal(0.0004, 0.01, size=(80, 3))])
    prices = prices_from_returns(returns[1:])
    weights = np.zeros((81, 3))
    weights[::10] = [0.5, -0.2, 0.3]
    for row in range(1, 81):
        if row % 10:
            weights[row] = weights[row - 1]
    flags = np.zeros(81, dtype=bool)
    flags[1::10] = True
    result = run_backtest(
        prices,
        weights,
        cost_bps=5.0,
        lag=1,
        rebalance_on=flags,
        cash_return=1e-4,
        financing_spread=2e-4,
    )
    decisions = {row: weights[row] for row in range(0, 81, 10)}
    account = account_leaf(
        "A",
        result,
        returns,
        assets=["a", "b", "c"],
        decisions=decisions,
        lag=1,
        cost_bps=5.0,
        cash_return=1e-4,
        financing_spread=2e-4,
    )
    assert np.max(np.abs(account.valuation.returns - result.net)) < 1e-12
    assert np.all(account.books.weights == result.held)
    assert np.max(np.abs(sum(account.valuation.sources.values()) - result.net)) < 1e-12


def test_a_parent_summing_to_one_with_no_cost_equals_run_backtest_over_the_children() -> None:
    rng = np.random.default_rng(11)
    kids = []
    for label in "ABC":
        returns = np.vstack([np.zeros((1, 2)), rng.normal(0.0003, 0.01, size=(60, 2))])
        prices = prices_from_returns(returns[1:])
        weights = np.tile([0.6, 0.4], (61, 1))
        flags = np.zeros(61, dtype=bool)
        flags[1] = True
        result = run_backtest(prices, weights, cost_bps=5.0, lag=1, rebalance_on=flags)
        kids.append(
            account_leaf(
                label,
                result,
                returns,
                assets=[f"{label}1", f"{label}2"],
                decisions={0: weights[0]},
                lag=1,
                cost_bps=5.0,
            )
        )
    schedule = np.zeros(61, dtype=bool)
    schedule[::20] = True
    policy = {"A": 0.5, "B": 0.3, "C": 0.2}
    parent = account_parent("P", kids, policy, rebalance_on=schedule)
    navs = np.column_stack([kid.valuation.nav for kid in kids])
    legacy = run_backtest(
        navs, np.tile([0.5, 0.3, 0.2], (61, 1)), cost_bps=0.0, lag=0, rebalance_on=schedule
    )
    assert np.max(np.abs(parent.valuation.returns - legacy.net)) < 1e-12
    assert np.max(np.abs(parent.books.weights - legacy.held)) < 1e-12
    assert parent.assets == ("A1", "A2", "B1", "B2", "C1", "C2")


def _flat_leaf(name: str, sessions: int = 4, closed: np.ndarray | None = None) -> NodeAccount:
    returns = np.zeros((sessions, 1))
    prices = prices_from_returns(returns[1:])
    result = run_backtest(
        prices, np.zeros((sessions, 1)), cost_bps=0.0, rebalance_on=np.zeros(sessions, bool)
    )
    return account_leaf(
        name, result, returns, assets=["X"], decisions={}, lag=1, cost_bps=0.0, closed=closed
    )


def test_parent_cash_earns_below_one_and_financing_costs_above_one() -> None:
    leaf = _flat_leaf("L", sessions=3)
    below = account_parent(
        "P", [leaf], {"L": 0.6}, rebalance_on=np.zeros(3, bool), cash_return=1e-3
    )
    assert below.valuation.sources["cash"][1] == pytest.approx(0.4 * 1e-3, abs=1e-15)
    assert below.valuation.returns[1] == pytest.approx(0.4 * 1e-3, abs=1e-15)
    above = account_parent(
        "P",
        [leaf],
        {"L": 1.2},
        rebalance_on=np.zeros(3, bool),
        cash_return=1e-3,
        financing_spread=5e-4,
    )
    assert above.valuation.sources["cash"][1] == 0.0
    assert above.valuation.sources["financing"][1] == pytest.approx(-0.2 * 1.5e-3, abs=1e-15)
    assert above.valuation.returns[1] == pytest.approx(-0.2 * (1e-3 + 5e-4), abs=1e-15)


def test_a_leveraged_leafs_base_rate_is_financing_not_cash() -> None:
    """Decision 0045: b = 1 - 1.5 = -0.5, c = 1e-3, s = 4e-4. Cash is max(b, 0) c = 0 and
    financing is min(b, 0) (c + s) = -0.5 * 1.4e-3 = -7e-4 (by hand), then 0.2 of cash at b = 0.8."""
    returns = np.vstack([np.zeros((1, 1)), np.full((3, 1), 0.01)])
    prices = prices_from_returns(returns[1:])
    flags = np.array([False, True, False, False])
    for weight, cash, financing in ((1.5, 0.0, -7e-4), (0.8, 0.2e-3, 0.0)):
        weights = np.full((4, 1), weight)
        result = run_backtest(
            prices,
            weights,
            cost_bps=0.0,
            lag=1,
            rebalance_on=flags,
            cash_return=1e-3,
            financing_spread=4e-4,
        )
        account = account_leaf(
            "L",
            result,
            returns,
            assets=["X"],
            decisions={0: weights[0]},
            lag=1,
            cost_bps=0.0,
            cash_return=1e-3,
            financing_spread=4e-4,
        )
        sources = account.valuation.sources
        assert sources["cash"][2] == pytest.approx(cash, abs=1e-15)
        assert sources["financing"][2] == pytest.approx(financing, abs=1e-15)
        assert np.max(np.abs(sum(sources.values()) - result.net)) < 1e-12


def test_a_parents_rebalance_cost_is_charged_in_the_next_session() -> None:
    leaf = _flat_leaf("L", sessions=4)
    parent = account_parent(
        "P", [leaf], {"L": 0.5}, rebalance_on=np.array([False, False, False, True]), cost_bps=10.0
    )
    first, last = parent.events
    assert first.fee == pytest.approx(0.5 / 2 * 10 / 1e4, abs=1e-15) and first.in_session == 1
    assert parent.valuation.sources["trading"][1] == pytest.approx(-first.fee, abs=1e-15)
    assert last.close == 3 or last.kind == "rebalance"


def test_refusals_name_the_problem() -> None:
    leaf = _flat_leaf("L")
    flags = np.zeros(4, bool)
    with pytest.raises(ValueError, match=r"names \['M'\].*not its children"):
        account_parent("P", [leaf], {"M": 1.0}, rebalance_on=flags)
    with pytest.raises(ValueError, match="not negative"):
        account_parent("P", [leaf], {"L": -0.1}, rebalance_on=flags)
    with pytest.raises(ValueError, match="different numbers of sessions"):
        account_parent("P", [leaf, _flat_leaf("M", sessions=5)], {"L": 0.5}, rebalance_on=flags)
    broken = _flat_leaf("N")
    broken.valuation.returns[2] = np.nan
    with pytest.raises(ValueError, match="NaN"):
        account_parent("P", [broken], {"N": 1.0}, rebalance_on=flags)
    with pytest.raises(ValueError, match="missing return"):
        account_leaf(
            "Q",
            run_backtest(
                prices_from_returns(np.zeros((3, 1))),
                np.zeros((4, 1)),
                cost_bps=0.0,
                rebalance_on=np.zeros(4, bool),
            ),
            np.array([[0.0], [np.nan], [0.0], [0.0]]),
            assets=["X"],
            decisions={},
            lag=1,
            cost_bps=0.0,
        )
