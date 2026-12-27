"""The portfolio binding's second slice (decision 0045): leaves on their own calendars, the firm's
fixing as a leaf input, and a leaf whose assets are spreads.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import pytest

from quant_strategies import PortfolioTree, Store, run_portfolio
from quant_strategies.examples import EQUAL_WEIGHT


def _tree(fx: bool = False) -> tuple[Store, dict[str, Any]]:
    rng = np.random.default_rng(131)
    union = pd.bdate_range("2026-01-05", periods=40)
    eq_dates = union.delete([9, 20])  # eq's market is shut on two union sessions
    spread_dates = union.delete([14, 30])
    eq_local = rng.normal(0.0003, 0.01, size=(len(eq_dates), 2))
    eq_fx = rng.normal(0.0, 0.002, size=(len(eq_dates), 2))
    eq_usd = (1.0 + eq_local) * (1.0 + eq_fx) - 1.0
    every_five = np.zeros(len(union), dtype=bool)
    every_five[::5] = True
    eq: dict[str, Any] = {
        "strategy": "equal_weight",
        "returns": eq_usd,
        "assets": ["EUR-asset", "GBP-asset"],
        "dates": tuple(eq_dates),
        "cost_bps": 5.0,
        "cash_return": 1e-4,
    }
    if fx:
        eq["local_returns"], eq["fx_returns"] = eq_local, eq_fx
        eq["fixing"] = "WMR 4pm London"
    tree = {
        "leaves": {
            "eq": eq,
            "spreads": {
                "strategy": "equal_weight",
                "returns": rng.normal(0.0, 0.004, size=(len(spread_dates), 2)),
                "assets": ["ZN-ZB", "CL-HO"],
                "dates": tuple(spread_dates),
                "cost_bps": 5.0,
            },
        },
        "parents": {
            "book": {
                "children": {"eq": 0.5, "spreads": 0.4},
                "rebalance_on": every_five,
                "cash_return": 1e-4,
            }
        },
    }
    return Store([EQUAL_WEIGHT]), tree


def test_a_parent_runs_on_the_union_of_its_leaves_calendars() -> None:
    store, mapping = _tree()
    run = run_portfolio(PortfolioTree.from_mapping(mapping, store), store)
    book = run.account
    assert len(book.dates or ()) == 40 and book.valuation.nav.size == 41
    assert book.carried == {"eq": (10, 21), "spreads": (15, 31)}
    for account in run.accounts.values():
        total = sum(account.valuation.sources.values())
        assert np.max(np.abs(total - account.valuation.returns)) < 1e-12
    # A carried session earns only the child's cash: eq has a cash rate, spreads has none.
    assert run.accounts["spreads"].valuation.sources["cash"].tolist() == [0.0] * 39
    assert not book.books.closed.any()  # the other child has a session
    # Closes 21 and 31 are scheduled and a child has no session there: they wait for the next.
    waits = [event.close for event in book.events if event.kind == "wait"]
    assert waits == [21, 31]
    done = [event.close for event in book.events if event.kind == "rebalance"]
    assert done == [0, 1, 6, 11, 16, 22, 26, 32, 36]


def test_a_leaf_of_spreads_is_held_by_name_beside_a_leaf_of_instruments() -> None:
    store, mapping = _tree()
    run = run_portfolio(PortfolioTree.from_mapping(mapping, store), store)
    assert run.account.assets == ("EUR-asset", "GBP-asset", "ZN-ZB", "CL-HO")
    assert run.accounts["spreads"].assets == ("ZN-ZB", "CL-HO")
    assert run.account.books.look[12, 2] > 0.0


def test_a_leafs_fixing_splits_price_from_fx_and_changes_no_return() -> None:
    store, mapping = _tree()
    plain = run_portfolio(PortfolioTree.from_mapping(mapping, store), store)
    store, mapping = _tree(fx=True)
    split = run_portfolio(PortfolioTree.from_mapping(mapping, store), store)
    eq = split.accounts["eq"]
    assert set(eq.valuation.sources) == {"price", "fx", "cash", "financing", "holding", "trading"}
    assert np.max(np.abs(eq.valuation.sources["fx"])) > 0.0
    assert np.max(np.abs(sum(eq.valuation.sources.values()) - eq.valuation.returns)) < 1e-12
    assert np.array_equal(eq.valuation.returns, plain.accounts["eq"].valuation.returns)
    assert "fx" in split.account.valuation.sources
    assert split.leaves["eq"].fingerprint != plain.leaves["eq"].fingerprint


def test_a_fixing_that_does_not_make_the_returns_is_refused() -> None:
    store, mapping = _tree(fx=True)
    mapping["leaves"]["eq"]["fx_returns"] = mapping["leaves"]["eq"]["fx_returns"] * 2
    with pytest.raises(ValueError, match="differs from the USD returns"):
        run_portfolio(PortfolioTree.from_mapping(mapping, store), store)
    store, mapping = _tree()
    mapping["leaves"]["eq"]["local_returns"] = mapping["leaves"]["eq"]["returns"]
    with pytest.raises(ValueError, match="together"):
        run_portfolio(PortfolioTree.from_mapping(mapping, store), store)


def test_fx_returns_need_a_named_fixing_and_the_record_carries_it() -> None:
    store, mapping = _tree(fx=True)
    run = run_portfolio(PortfolioTree.from_mapping(mapping, store), store)
    assert run.leaves["eq"].fixing == "WMR 4pm London"
    assert run.leaves["spreads"].fixing is None
    mapping["leaves"]["eq"]["fixing"] = "PM"
    other = run_portfolio(PortfolioTree.from_mapping(mapping, store), store)
    assert other.leaves["eq"].fingerprint != run.leaves["eq"].fingerprint
    del mapping["leaves"]["eq"]["fixing"]
    with pytest.raises(ValueError, match="no fixing"):
        run_portfolio(PortfolioTree.from_mapping(mapping, store), store)


def test_a_leafs_walk_forward_warnings_are_in_its_record() -> None:
    store, mapping = _tree()
    run = run_portfolio(PortfolioTree.from_mapping(mapping, store), store)
    assert run.leaves["eq"].warnings == ()
    quiet = np.zeros(len(mapping["leaves"]["eq"]["returns"]), dtype=bool)
    mapping["leaves"]["eq"]["rebalance"] = quiet  # the rule is never called
    run = run_portfolio(PortfolioTree.from_mapping(mapping, store), store)
    assert any("never called" in warning for warning in run.leaves["eq"].warnings)
    assert run.leaves["spreads"].warnings == ()


def test_a_leaf_takes_a_closed_mask_per_asset_and_is_closed_only_when_every_asset_is() -> None:
    store, tree = _tree()
    eq = tree["leaves"]["eq"]
    returns = np.array(eq["returns"])
    closed = np.zeros(returns.shape, dtype=bool)
    closed[6, 0] = True  # one asset's market shut
    closed[12, :] = True  # both shut
    returns[closed] = 0.0
    eq["returns"], eq["closed"] = returns, closed

    run = run_portfolio(PortfolioTree.from_mapping(tree), store)

    shut = run.accounts["eq"].books.closed  # row 0 is the start: bar b is row b + 1
    assert not shut[7] and shut[13]
    assert shut.sum() == 1


def test_a_leaf_per_asset_closed_return_must_be_zero() -> None:
    store, tree = _tree()
    eq = tree["leaves"]["eq"]
    closed = np.zeros(np.shape(eq["returns"]), dtype=bool)
    closed[6, 1] = True  # GBP-asset's return there is not 0

    eq["closed"] = closed
    with pytest.raises(ValueError, match="is closed"):
        run_portfolio(PortfolioTree.from_mapping(tree), store)


def test_a_leafs_listed_mask_reaches_the_rule_so_it_stays_flat_in_what_is_not_listed() -> None:
    from quant_strategies import History, Limits, Strategy

    def listed_only(history: History) -> np.ndarray:
        weights = np.full(history.returns.shape[1], 0.5)
        return weights if history.listed is None else np.where(history.listed[-1], weights, 0.0)

    strategy = Strategy(
        name="listed_only", version="1.0.0", rule=listed_only, params={},
        limits=Limits(), convention="half in each listed asset", warmup=0,
    )  # fmt: skip
    returns = np.random.default_rng(7).normal(0.0, 0.01, (30, 2))
    listed = np.ones((30, 2), dtype=bool)
    listed[20:, 1] = False
    returns[20:, 1] = 0.0  # the account needs finite returns
    tree = PortfolioTree.from_mapping(
        {
            "leaves": {"only": {"strategy": "listed_only", "returns": returns, "listed": listed}},
            "parents": {"book": {"children": {"only": 1.0}, "rebalance_on": np.zeros(30, bool)}},
        }
    )

    run = run_portfolio(tree, Store([strategy]))

    held = run.accounts["only"].books.weights
    assert held[-1, 1] == 0.0 and held[-1, 0] > 0.0


@pytest.mark.parametrize("delisting_return", [0.0, -0.3])
def test_a_leaf_with_masks_and_delistings_runs_as_store_walk_runs_it(
    delisting_return: float,
) -> None:
    from quant_strategies import History, Limits, Strategy

    def listed_thirds(history: History) -> np.ndarray:
        assert history.listed is not None
        return np.where(history.listed[-1], 1.0 / 3.0, 0.0)

    strategy = Strategy(
        name="thirds", version="1.0.0", rule=listed_thirds, params={},
        limits=Limits(), convention="a third in each listed asset", warmup=0, cost_bps=10.0,
    )  # fmt: skip
    returns = np.random.default_rng(1).normal(0.0, 0.01, (60, 3))
    listed = np.ones((60, 3), dtype=bool)
    listed[40:, 1] = False  # delisted mid-run
    listed[59:, 2] = False  # and one on the last bar
    returns[~listed] = np.nan
    closed = np.zeros((60, 3), dtype=bool)
    closed[10, 0] = True  # one market shut
    closed[20, :] = True  # every market shut
    returns[closed] = 0.0
    store = Store([strategy])
    masks = {"listed": listed, "closed": closed, "delisting_return": delisting_return}
    tree = PortfolioTree.from_mapping(
        {
            "leaves": {"a": {"strategy": "thirds", "returns": returns, **masks}},
            "parents": {"book": {"children": {"a": 1.0}, "rebalance_on": np.zeros(60, bool)}},
        }
    )

    run = run_portfolio(tree, store)
    walked = store.walk("thirds", pd.DataFrame(returns), **masks)

    assert walked.backtest.forced_exits.sum() == 2.0
    assert run.accounts["a"].valuation.nav[-1] == np.prod(1.0 + walked.backtest.net)
