"""The deprecation window: a Store takes a Quant Toolbox `Strategy` (deprecated in 1.1.0) with a
DeprecationWarning, converts it, and gives the same numbers as the Quant Strategies one; anything
else is still refused (decision 0035)."""

from __future__ import annotations

import warnings
from typing import Any

import numpy as np
import pytest

from quant_strategies import Store
from quant_strategies.examples import EQUAL_WEIGHT, MOMENTUM


def _toolbox_examples() -> tuple[Any, Any]:
    """The toolbox copy's equal weight and momentum; importing it warns, as the copy does."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        from quant_toolbox.strategies.examples import EQUAL_WEIGHT as TOOLBOX_EQUAL
        from quant_toolbox.strategies.examples import MOMENTUM as TOOLBOX_MOMENTUM
    return TOOLBOX_EQUAL, TOOLBOX_MOMENTUM


def _returns(bars: int = 200, assets: int = 3) -> Any:
    pd = pytest.importorskip("pandas")
    rng = np.random.default_rng(9)
    index = pd.bdate_range("2021-01-01", periods=bars, name="date")
    return pd.DataFrame(
        rng.normal(0.0004, 0.01, (bars, assets)), index=index, columns=["A", "B", "C"]
    )


@pytest.mark.parametrize("which", ["equal_weight", "momentum"])
def test_a_toolbox_strategy_warns_and_gives_the_same_numbers_as_the_converted_one(
    which: str,
) -> None:
    toolbox_equal, toolbox_momentum = _toolbox_examples()
    toolbox = {"equal_weight": toolbox_equal, "momentum": toolbox_momentum}[which]
    native = {"equal_weight": EQUAL_WEIGHT, "momentum": MOMENTUM}[which]
    returns = _returns()

    with pytest.warns(DeprecationWarning, match=rf"strategy '{which}'.*import Strategy from"):
        old_store = Store([toolbox])
    new_store = Store([native])

    assert old_store.names == new_store.names == [which]
    old_weights = old_store.weights(which, returns).weights
    new_weights = new_store.weights(which, returns).weights
    assert old_weights.keys() == new_weights.keys()
    for asset, weight in new_weights.items():
        assert old_weights[asset] == pytest.approx(weight, abs=1e-12)

    old = old_store.run(which, returns, rebalance="M")
    new = new_store.run(which, returns, rebalance="M")
    np.testing.assert_allclose(
        old.backtest.net, new.backtest.net, rtol=0, atol=1e-12, equal_nan=True
    )
    np.testing.assert_allclose(
        old.backtest.turnover, new.backtest.turnover, rtol=0, atol=1e-12, equal_nan=True
    )
    assert old.spec_hash == new.spec_hash
    assert sorted(old.decisions) == sorted(new.decisions)


def test_the_converted_strategy_keeps_its_limits_and_identity() -> None:
    toolbox_equal, _ = _toolbox_examples()
    with pytest.warns(DeprecationWarning):
        store = Store([toolbox_equal])

    converted = store.find("equal_weight")
    assert converted.limits == EQUAL_WEIGHT.limits
    assert converted.spec_hash == EQUAL_WEIGHT.spec_hash
    assert type(converted).__module__ == "quant_strategies._protocol"


def test_anything_else_is_still_refused() -> None:
    class Strategy:  # a look-alike in this module, not Quant Toolbox's
        name = "impostor"

    with pytest.raises(TypeError, match="a Store holds Strategy objects; got Strategy"):
        Store([Strategy()])
    with pytest.raises(TypeError, match="got str"):
        Store(["equal_weight"])
