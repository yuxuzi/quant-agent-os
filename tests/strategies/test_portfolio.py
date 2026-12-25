"""The portfolio binding (decision 0045): a tree as data, run through a store.

A small non-Brackwater fixture: two simple strategies on a seeded 3-asset random walk, a parent
at 0.5 and 0.4 (cash 0.1), and one closed session on one leaf.
"""

from __future__ import annotations

import dataclasses
from typing import Any

import numpy as np
import pytest

from quant_strategies import (
    PortfolioTree,
    Store,
    UnknownStrategyError,
    run_portfolio,
    walk_forward,
)
from quant_strategies.examples import EQUAL_WEIGHT, INVERSE_VOLATILITY
from quant_toolbox.research import account_leaf, account_parent

BARS = 60
CLOSED_BAR = 24  # a returns bar; its close is row 25


def _fixture() -> tuple[Store, dict[str, Any], np.ndarray]:
    rng = np.random.default_rng(130)
    returns = rng.normal(0.0004, 0.01, size=(BARS, 3))
    shut = np.zeros(BARS, dtype=bool)
    shut[CLOSED_BAR] = True
    declared = returns.copy()
    declared[CLOSED_BAR] = np.nan  # a holiday: the vendor's blank, read as the declared zero
    quick = dataclasses.replace(INVERSE_VOLATILITY, params={"lookback": 10}, warmup=10)
    store = Store([EQUAL_WEIGHT, quick])
    every_ten = np.zeros(BARS, dtype=bool)
    every_ten[::10] = True
    every_fifteen = np.zeros(BARS, dtype=bool)
    every_fifteen[::15] = True
    tree = {
        "leaves": {
            "eq": {
                "strategy": "equal_weight",
                "returns": declared,
                "assets": ["a", "b", "c"],
                "rebalance": every_ten,
                "cost_bps": 5.0,
                "cash_return": 1e-4,
                "closed": shut,
            },
            "iv": {
                "strategy": "inverse_volatility",
                "returns": returns,
                "assets": ["b", "c", "d"],
                "rebalance": every_ten,
                "cost_bps": 5.0,
                "cash_return": 1e-4,
                "holding_bps": 20.0,
                "periods_per_year": 252,
            },
        },
        "parents": {
            "book": {
                "children": {"eq": 0.5, "iv": 0.4},
                "rebalance_on": every_fifteen,
                "cash_return": 1e-4,
                "cost_bps": 2.0,
            }
        },
    }
    return store, tree, returns


def test_the_identity_holds_at_every_node_and_the_events_are_recorded() -> None:
    store, mapping, _ = _fixture()
    run = run_portfolio(PortfolioTree.from_mapping(mapping, store), store)
    assert run.root == "book"
    for account in run.accounts.values():
        total = sum(account.valuation.sources.values())
        assert np.max(np.abs(total - account.valuation.returns)) < 1e-12
        assert account.valuation.nav[0] == 1.0
    book = run.account
    kinds = [event.kind for event in book.events]
    assert kinds[0] == "rebalance" and book.events[0].close == 0
    assert any(event.kind == "trade" for event in run.accounts["eq"].events)
    assert book.assets == ("a", "b", "c", "d")
    assert run.accounts["eq"].books.closed[CLOSED_BAR + 1]
    # Parent cash: 0.1 of the book sits in cash and earns.
    assert book.valuation.sources["cash"][2] > 0.0


def test_a_strategy_the_store_does_not_hold_is_refused() -> None:
    store, mapping, _ = _fixture()
    mapping["leaves"]["iv"] = {**mapping["leaves"]["iv"], "strategy": "momentum"}
    with pytest.raises(UnknownStrategyError, match="momentum"):
        PortfolioTree.from_mapping(mapping, store)
    with pytest.raises(UnknownStrategyError, match="momentum"):
        run_portfolio(PortfolioTree.from_mapping(mapping), store)


def test_run_portfolio_equals_calling_the_mechanics_by_hand() -> None:
    store, mapping, returns = _fixture()
    run = run_portfolio(PortfolioTree.from_mapping(mapping, store), store)
    kids = []
    for name, leaf in mapping["leaves"].items():
        values = np.nan_to_num(np.array(leaf["returns"]))
        result = walk_forward(
            store.find(leaf["strategy"]),
            values,
            assets=leaf["assets"],
            rebalance=leaf["rebalance"],
            cost_bps=leaf["cost_bps"],
            cash_return=leaf["cash_return"],
            holding_bps=leaf.get("holding_bps"),
            periods_per_year=leaf.get("periods_per_year"),
            closed=leaf.get("closed"),
            store=store,
        )
        shut = np.r_[False, leaf.get("closed", np.zeros(BARS, dtype=bool))]
        kids.append(
            account_leaf(
                name,
                result.backtest,
                np.vstack([np.zeros((1, 3)), values]),
                assets=leaf["assets"],
                decisions={bar + 1: w for bar, w in result.decisions.items()},
                lag=result.lag,
                cost_bps=5.0,
                closed=shut,
                cash_return=1e-4,
                holding_bps=leaf.get("holding_bps"),
                periods_per_year=leaf.get("periods_per_year"),
            )
        )
    parent = mapping["parents"]["book"]
    by_hand = account_parent(
        "book",
        kids,
        parent["children"],
        rebalance_on=np.r_[False, parent["rebalance_on"]],
        cash_return=1e-4,
        cost_bps=2.0,
    )
    assert np.array_equal(run.account.valuation.returns, by_hand.valuation.returns)
    assert np.array_equal(run.account.books.look, by_hand.books.look)
    assert [(e.kind, e.close) for e in run.account.events] == [
        (e.kind, e.close) for e in by_hand.events
    ]
    for name in ("eq", "iv"):
        assert np.array_equal(
            run.accounts[name].valuation.returns,
            next(k for k in kids if k.name == name).valuation.returns,
        )


def test_the_run_records_each_leafs_identity_and_a_fingerprint_of_its_inputs() -> None:
    store, mapping, returns = _fixture()
    run = run_portfolio(PortfolioTree.from_mapping(mapping, store), store)
    record = run.leaves["iv"]
    assert (record.strategy, record.version) == ("inverse_volatility", "1.0.0")
    assert record.spec_hash == store.find("inverse_volatility").spec_hash
    again = run_portfolio(PortfolioTree.from_mapping(mapping, store), store)
    assert again.leaves["iv"].fingerprint == record.fingerprint
    mapping["leaves"]["iv"]["returns"] = returns + 1e-9
    changed = run_portfolio(PortfolioTree.from_mapping(mapping, store), store)
    assert changed.leaves["iv"].fingerprint != record.fingerprint
    assert changed.leaves["eq"].fingerprint == run.leaves["eq"].fingerprint


def test_a_malformed_tree_is_refused() -> None:
    store, mapping, _ = _fixture()
    with pytest.raises(ValueError, match="not define|does not define"):
        PortfolioTree.from_mapping(
            {
                **mapping,
                "root": "book",
                "parents": {"book": {**mapping["parents"]["book"], "children": {"zz": 1}}},
            }
        )
    two = {**mapping, "parents": {}}
    with pytest.raises(ValueError, match="name the root"):
        PortfolioTree.from_mapping(two)
    cyc = {
        "leaves": {},
        "parents": {
            "a": {"children": {"b": 1.0}, "rebalance_on": [True]},
            "b": {"children": {"a": 1.0}, "rebalance_on": [True]},
        },
    }
    with pytest.raises(ValueError, match="name the root|one root|cycle"):
        PortfolioTree.from_mapping(cyc)
    with pytest.raises(ValueError, match="unknown keys"):
        PortfolioTree.from_mapping({"leaves": {"x": {"strategy": "s", "returns": [[0.0]], "q": 1}}})
