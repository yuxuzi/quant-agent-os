"""BA-58: a strategy run with settings its store does not serve is refused, naming what differs."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from quant_strategies import (
    History,
    Limits,
    Store,
    Strategy,
    UnregisteredStrategyError,
    walk_forward,
)
from quant_toolbox._types import FloatArray


def _equal(history: History, *, scale: float = 1.0) -> FloatArray:
    columns = history.returns.shape[1]
    return np.full(columns, scale / columns)


TREND = Strategy(
    name="desk.equal",
    version="1.0.0",
    rule=_equal,
    params={"scale": 1.0},
    limits=Limits(gross=1.5),
    convention="weights sum to scale",
)
STORE = Store([TREND])
RETURNS = np.random.default_rng(3).normal(0.0, 0.01, size=(40, 3))


def test_the_registered_strategy_passes() -> None:
    STORE.check(TREND)
    result = walk_forward(TREND, RETURNS, store=STORE)
    assert result.spec_hash == TREND.spec_hash


def test_a_replaced_parameter_is_named() -> None:
    changed = dataclasses.replace(TREND, params={"scale": 0.5})
    with pytest.raises(UnregisteredStrategyError, match=r"scale=0.5 \(registered 1.0\)"):
        walk_forward(changed, RETURNS, store=STORE)


def test_an_added_parameter_is_named() -> None:
    changed = dataclasses.replace(TREND, params={"scale": 1.0, "extra": 2})
    with pytest.raises(UnregisteredStrategyError, match=r"extra=2 \(registered 'absent'\)"):
        STORE.check(changed)


def test_a_different_version_is_named() -> None:
    changed = dataclasses.replace(TREND, version="1.1.0")
    with pytest.raises(UnregisteredStrategyError, match=r"version '1.1.0' \(registered '1.0.0'\)"):
        STORE.check(changed)


def test_a_name_the_store_does_not_hold_passes() -> None:
    other = dataclasses.replace(TREND, name="desk.other", params={"scale": 0.5})
    STORE.check(other)
    walk_forward(other, RETURNS, store=STORE)


def test_walk_forward_without_a_store_is_unchanged() -> None:
    changed = dataclasses.replace(TREND, params={"scale": 0.5})
    assert walk_forward(changed, RETURNS).spec_hash == changed.spec_hash
