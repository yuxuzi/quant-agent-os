"""Known answers for the portfolio's second slice (decision 0045): a leaf on its own calendar, a
parent on the union, P&L by source with FX, and assets that are not instruments.

The second worked example was computed in exact fractions, by hand, then written here: leaf A
(asset X, held 0.6, cash 2 bp a session) has sessions 1, 2, 3, 5 of the parent's five; leaf B
(asset Y, held 0.9, cash 1 bp) has 1, 3, 4, 5. The parent holds A at 0.5 and B at 0.4 (cash 0.1,
3 bp) and rebalances at closes 0, 2, and 5. Close 2 waits: B has no session. It happens at close 3.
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

DATES = ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-01-09"]
A_DATES = [DATES[i] for i in (0, 1, 2, 4)]
B_DATES = [DATES[i] for i in (0, 2, 3, 4)]
RX = [0.01, -0.02, 0.015, 0.005]
RY = [-0.01, 0.02, 0.01, -0.005]


def _leaf(
    name: str,
    asset: str,
    weight: float,
    own: list[float],
    cash: float,
    dates: list[str] | None,
    **extra: np.ndarray,
) -> NodeAccount:
    rows = len(own) + 1
    returns = np.array([[0.0]] + [[value] for value in own])
    result = run_backtest(
        prices_from_returns(returns[1:]),
        np.full((rows, 1), weight),
        cost_bps=0.0,
        lag=0,
        rebalance_on=np.ones(rows, dtype=bool),
        cash_return=cash,
    )
    return account_leaf(
        name,
        result,
        returns,
        assets=[asset],
        decisions={0: np.array([weight])},
        lag=0,
        cost_bps=0.0,
        cash_return=cash,
        dates=dates,
        **extra,
    )


def _example() -> tuple[NodeAccount, NodeAccount, NodeAccount]:
    a = _leaf("A", "X", 0.6, RX, 2e-4, A_DATES)
    b = _leaf("B", "Y", 0.9, RY, 1e-4, B_DATES)
    parent = account_parent(
        "P",
        [a, b],
        {"A": 0.5, "B": 0.4},
        rebalance_on=np.array([True, False, True, False, False, True]),
        cash_return=3e-4,
    )
    return a, b, parent


def test_the_parents_calendar_is_the_union_and_the_carried_sessions_are_recorded() -> None:
    _, _, parent = _example()
    assert [str(d)[:10] for d in parent.dates or ()] == DATES
    assert parent.carried == {"A": (4,), "B": (2,)}
    assert parent.valuation.nav.size == 6


def test_each_childs_return_on_the_union_by_hand() -> None:
    _, _, parent = _example()
    # A carried at session 4 and B at session 2 earn only their cash: 0.4 * 2 bp, 0.1 * 1 bp.
    weights = parent.books.weights
    assert weights[1].tolist() == [0.5, 0.4]
    returns = parent.valuation.returns
    expected = [0.0, -0.000526, -0.005965401561, 0.011758776851, 0.003674, -0.000241163724]
    assert returns == pytest.approx(expected, abs=1e-10)
    total = sum(parent.valuation.sources.values())
    assert np.max(np.abs(total - returns)) < 1e-12
    cash = parent.valuation.sources["cash"]
    assert cash[1] == pytest.approx(0.1 * 3e-4 + 0.5 * 0.4 * 2e-4 + 0.4 * 0.1 * 1e-4, abs=1e-12)


def test_the_rebalance_that_waits_for_a_missing_session_and_the_events() -> None:
    _, _, parent = _example()
    events = [(e.kind, e.close, e.in_session) for e in parent.events]
    assert events == [
        ("rebalance", 0, 1),
        ("wait", 2, None),
        ("rebalance", 3, 4),
        ("rebalance", 5, None),
    ]
    rebalances = [e for e in parent.events if e.kind == "rebalance"]
    assert rebalances[1].before == pytest.approx([0.4989651861, 0.4014619900], abs=1e-10)
    assert rebalances[2].before == pytest.approx([0.4998646127, 0.4004176047], abs=1e-10)
    for event in rebalances:
        assert event.after.tolist() == [0.5, 0.4] and event.fee == 0.0
    assert parent.books.closed.tolist() == [False] * 6  # a session where either child has none


def test_the_parent_in_currency_matches_the_hand_example_to_the_cent() -> None:
    _, _, parent = _example()
    nav = 1_000_000.0 * parent.valuation.nav
    held = parent.books.weights
    returns = parent.valuation.returns
    # (close: NAV, in A, in B, cash) before any rebalance at that close.
    before = {
        1: (999_474.00, 503_040.00, 396_404.00, 100_030.00),
        2: (993_511.74, 497_043.76, 396_407.96, 100_060.01),
        3: (1_005_194.22, 501_556.92, 403_547.27, 100_090.03),
        4: (1_008_887.30, 502_637.32, 405_700.41, 100_549.58),
        5: (1_008_643.9956, 504_185.44, 403_878.81, 100_579.74),
    }
    for close, (total, in_a, in_b, cash) in before.items():
        growth = 1.0 + returns[close]
        drifted_a = held[close, 0] * (1.0 + _child_return("A", close)) / growth
        drifted_b = held[close, 1] * (1.0 + _child_return("B", close)) / growth
        assert nav[close] == pytest.approx(total, abs=0.005)
        assert drifted_a * nav[close] == pytest.approx(in_a, abs=0.005)
        assert drifted_b * nav[close] == pytest.approx(in_b, abs=0.005)
        assert (1.0 - drifted_a - drifted_b) * nav[close] == pytest.approx(cash, abs=0.005)
    for close, (in_a, in_b, cash) in {
        3: (502_597.11, 402_077.69, 100_519.42),
        5: (504_322.00, 403_457.60, 100_864.40),
    }.items():
        assert 0.5 * nav[close] == pytest.approx(in_a, abs=0.005)
        assert 0.4 * nav[close] == pytest.approx(in_b, abs=0.005)
        assert 0.1 * nav[close] == pytest.approx(cash, abs=0.005)


def _child_return(name: str, session: int) -> float:
    a, b, _ = _example()
    own = {"A": (a, [1, 2, 3, 5]), "B": (b, [1, 3, 4, 5])}[name]
    account, sessions = own
    if session in sessions:
        return float(account.valuation.returns[sessions.index(session) + 1])
    return (1.0 - (0.6 if name == "A" else 0.9)) * (2e-4 if name == "A" else 1e-4)


def test_the_look_through_on_a_carried_session_is_the_childs_last_book() -> None:
    _, _, parent = _example()
    names = list(parent.assets)
    x, y = names.index("X"), names.index("Y")
    assert parent.books.look[4, x] == pytest.approx(
        parent.books.weights[4, 0] * 0.6, abs=1e-15
    )  # A carried: its last book
    assert parent.books.look[2, y] == pytest.approx(
        parent.books.weights[2, 1] * 0.9, abs=1e-15
    )  # B carried: its last book


def test_children_on_one_calendar_equal_the_first_slice_bit_for_bit() -> None:
    rng = np.random.default_rng(3)
    own = list(rng.normal(0.0003, 0.01, size=30))
    other = list(rng.normal(0.0002, 0.01, size=30))
    dates = [f"2026-03-{day:02d}" for day in range(1, 31)]
    flags = np.zeros(31, dtype=bool)
    flags[::7] = True
    policy = {"A": 0.55, "B": 0.45}
    plain = account_parent(
        "P",
        [_leaf("A", "X", 0.6, own, 1e-4, None), _leaf("B", "Y", 0.9, other, 1e-4, None)],
        policy,
        rebalance_on=flags,
        cash_return=1e-4,
    )
    dated = account_parent(
        "P",
        [_leaf("A", "X", 0.6, own, 1e-4, dates), _leaf("B", "Y", 0.9, other, 1e-4, dates)],
        policy,
        rebalance_on=flags,
        cash_return=1e-4,
    )
    assert np.array_equal(plain.valuation.returns, dated.valuation.returns)
    assert np.array_equal(plain.books.weights, dated.books.weights)
    assert np.array_equal(plain.books.look, dated.books.look)
    assert dated.carried == {}


def test_dates_are_checked() -> None:
    with pytest.raises(ValueError, match="one value per session"):
        _leaf("A", "X", 0.6, RX, 0.0, DATES)
    with pytest.raises(ValueError, match="sorted and unique"):
        _leaf("A", "X", 0.6, RX, 0.0, [DATES[0], DATES[0], DATES[1], DATES[2]])
    undated = _leaf("U", "Z", 0.5, RX, 0.0, None)
    dated = _leaf("A", "X", 0.6, RX, 0.0, A_DATES)
    with pytest.raises(ValueError, match="some children have dates"):
        account_parent("P", [dated, undated], {"A": 0.5}, rebalance_on=np.zeros(5, dtype=bool))


def test_fx_splits_the_price_source_and_the_sources_still_add_up() -> None:
    local = np.array([[0.0], [0.01], [-0.02], [0.015]])
    fixing = np.array([[0.0], [0.002], [0.004], [-0.003]])
    usd = (1.0 + local) * (1.0 + fixing) - 1.0
    plain = _leaf("A", "X", 0.6, list(usd[1:, 0]), 2e-4, None)
    split = _leaf(
        "A", "X", 0.6, list(usd[1:, 0]), 2e-4, None, local_returns=local, fx_returns=fixing
    )
    sources = split.valuation.sources
    assert sources["fx"] == pytest.approx(
        0.6 * (fixing[:, 0] + local[:, 0] * fixing[:, 0]) * [0, 1, 1, 1], abs=1e-15
    )
    assert sources["price"][1:] == pytest.approx(0.6 * local[1:, 0], abs=1e-15)
    assert np.max(np.abs(sum(sources.values()) - split.valuation.returns)) < 1e-12
    assert np.array_equal(plain.valuation.returns, split.valuation.returns)
    with pytest.raises(ValueError, match="differs from the USD returns"):
        _leaf(
            "A", "X", 0.6, list(usd[1:, 0]), 2e-4, None, local_returns=local, fx_returns=fixing * 2
        )
    with pytest.raises(ValueError, match="together"):
        _leaf("A", "X", 0.6, list(usd[1:, 0]), 2e-4, None, local_returns=local)


def test_a_leaf_of_spreads_and_a_leaf_of_instruments_share_a_look_through_by_name() -> None:
    spreads = _leaf("S", "ZN-ZB", 0.5, RX, 0.0, None)  # no cash: it holds no cash income
    plain = _leaf("I", "SPY", 0.8, RY, 0.0, None)
    parent = account_parent(
        "P", [spreads, plain], {"S": 0.5, "I": 0.5}, rebalance_on=np.zeros(5, dtype=bool)
    )
    assert parent.assets == ("ZN-ZB", "SPY")
    assert parent.books.look[1].tolist() == [0.25, 0.4]
    assert spreads.valuation.sources["cash"].tolist() == [0.0] * 5
