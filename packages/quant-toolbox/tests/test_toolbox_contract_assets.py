"""The strategy contract checks the asset names a store serves (finding F-109-S02).

A sector cap keyed by names passes the contract only if the contract's random walks carry those
names. Without this, the contract named assets asset0..N, so a cap keyed by the file's names passed
the contract and failed the served call. Named assets are passed as ``assets=``, or, by default, the
keys of the rule's ``groups``.
"""

from __future__ import annotations

import numpy as np
import pytest

from quant_toolbox.strategies import History, Limits, Strategy
from quant_toolbox.strategies.examples import equal_weight
from quant_toolbox.testing import assert_strategy_contract

REAL_NAMES = ("ACME_A", "ACME_B", "ACME_C", "ACME_D")
SECTORS = {"ACME_A": "energy", "ACME_B": "energy", "ACME_C": "tech", "ACME_D": "tech"}


def quarter_each(history: History) -> np.ndarray:
    """0.25 to each asset with a finite last return, not renormalised: a sector holds 0.5 of gross
    while both its names are there, and 0.25 when one is delisted, so the cap is not the test."""
    return np.where(np.isfinite(history.returns[-1]), 0.25, 0.0)


def _capped(groups: dict[str, str], cap: float) -> Strategy:
    """0.25 to each name, with each sector capped at ``cap`` of gross."""
    return Strategy(
        name="capped_quarter",
        version="1.0.0",
        rule=quarter_each,
        params={},
        limits=Limits(
            long_only=True,
            gross=1.0,
            groups=groups,
            group_max={"energy": cap, "tech": cap},
        ),
        convention="Equal weight, sector-capped.",
        warmup=0,
    )


def test_a_cap_keyed_by_real_names_passes_with_no_extra_step() -> None:
    """Each name gets 0.25, so each sector holds 0.5 of gross: within a 0.5 cap. With no
    ``assets``, the contract names its columns by the keys of ``groups``."""
    assert_strategy_contract(_capped(SECTORS, cap=0.5))


def test_a_cap_keyed_by_real_names_passes_when_assets_names_them() -> None:
    assert_strategy_contract(_capped(SECTORS, cap=0.5), assets=REAL_NAMES)


def test_a_cap_the_names_break_is_refused_on_those_names() -> None:
    """With a 0.3 cap, the 0.5 per sector breaks it: refused, and named by the rule."""
    with pytest.raises(AssertionError, match="breaks the protocol"):
        assert_strategy_contract(_capped(SECTORS, cap=0.3), assets=REAL_NAMES)


def test_a_cap_keyed_by_names_absent_from_the_served_data_is_refused_when_assets_names_them() -> (
    None
):
    """The names the store serves are the file's. A cap keyed by other names gives an asset no
    group, which walk_forward refuses, so the contract refuses the strategy."""
    other = {f"ASH{index:03d}": "energy" for index in range(4)}
    with pytest.raises(AssertionError, match="breaks the protocol"):
        assert_strategy_contract(_capped(other, cap=0.5), assets=REAL_NAMES)


def test_assets_must_match_the_columns_of_given_prices() -> None:
    prices = np.cumprod(1.0 + np.full((50, 3), 0.001), axis=0)
    prices = np.vstack([np.ones((1, 3)), prices])
    with pytest.raises(ValueError, match="names 4 assets, but the prices have 3 columns"):
        assert_strategy_contract(_capped(SECTORS, cap=0.5), prices, assets=REAL_NAMES)


def test_names_must_be_unique() -> None:
    with pytest.raises(ValueError, match="must be unique"):
        assert_strategy_contract(_capped(SECTORS, cap=0.5), assets=("ACME_A", "ACME_A"))


def test_the_history_names_its_assets_as_given() -> None:
    """The rule sees the names it is run on, so a cap keyed by them is looked up by them."""
    seen: list[tuple[str, ...]] = []

    def rule(history: History) -> np.ndarray:
        seen.append(history.assets)
        return equal_weight(history)

    strategy = Strategy(
        name="names_seen",
        version="1.0.0",
        rule=rule,
        params={},
        limits=Limits(long_only=True, gross=1.0),
        convention="Equal weight; records its names.",
        warmup=0,
    )
    assert_strategy_contract(strategy, assets=REAL_NAMES)
    assert seen and set(seen) == {REAL_NAMES}
