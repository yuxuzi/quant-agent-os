"""The contract accepts a rule that returns None to keep its drifted book (1.1.1, finding BA-31).

1.1.0 let a rule return None for no trade, and `walk_forward` records no decision at such a bar, but
`assert_strategy_contract` still asked for weights at every bar after the warmup, so a rule holding
its book in a band could never pass. A None bar is now a kept book; the rule must still decide at
its first bar after the warmup, and every weight it returns is still checked.
"""

from __future__ import annotations

import numpy as np
import pytest

from quant_strategies import History, Limits, Strategy, walk_forward
from quant_strategies.testing import assert_strategy_contract
from quant_toolbox.data import random_walk_panel


def _equal_weight_of_the_priced(history: History) -> np.ndarray:
    """Equal weights over the assets with a return at the bar; 0 for one whose prices stopped."""
    priced = np.isfinite(history.returns[-1])
    count = int(priced.sum())
    return np.where(priced, 1.0 / count, 0.0) if count else np.zeros(priced.shape)


def band(history: History, *, width: float) -> np.ndarray | None:
    """Equal weight, traded only when the drifted book is more than ``width`` from it; else kept."""
    target = _equal_weight_of_the_priced(history)
    drifted = history.drifted
    if drifted is not None and drifted.any() and np.abs(drifted - target).max() <= width:
        return None
    return target


def _strategy(rule: object, **params: float) -> Strategy:
    return Strategy(
        name="band",
        version="1.0.0",
        rule=rule,  # type: ignore[arg-type]
        params=params,
        limits=Limits(long_only=True, gross=1.0),
        convention="Equal weight, rebalanced only outside a band; for a test.",
        warmup=5,
    )


BAND = _strategy(band, width=0.02)


def test_the_band_rule_keeps_its_book_on_most_bars() -> None:
    """The rule under test does return None: most bars after the warmup record no decision."""
    prices = random_walk_panel(300, 12, seed=11)[0]
    returns = prices[1:] / prices[:-1] - 1.0
    result = walk_forward(BAND, returns)
    decided = [bar for bar in range(BAND.warmup, returns.shape[0]) if bar in result.decisions]
    assert decided[0] == BAND.warmup
    assert 0 < len(decided) < (returns.shape[0] - BAND.warmup) / 2


def test_a_rule_that_keeps_its_book_passes_the_contract() -> None:
    assert_strategy_contract(BAND)


def test_a_rule_that_keeps_its_book_passes_on_named_assets() -> None:
    assert_strategy_contract(BAND, assets=[f"asset{j}" for j in range(12)])


def test_a_rule_must_decide_at_its_first_bar_after_the_warmup() -> None:
    def never_at_first(history: History) -> np.ndarray | None:
        if not history.drifted.any():  # type: ignore[union-attr]
            return None
        return _equal_weight_of_the_priced(history)

    with pytest.raises(AssertionError, match="its first bar after the warmup"):
        assert_strategy_contract(_strategy(never_at_first))


def test_a_rule_that_never_decides_is_refused() -> None:
    message = "gave no weights at bar 5, its first bar after the warmup"
    with pytest.raises(AssertionError, match=message):
        assert_strategy_contract(_strategy(lambda history: None))


def test_weights_a_keeping_rule_returns_are_still_checked() -> None:
    """A None bar is excused; a returned weight that is not finite is not."""

    def bad_later(history: History) -> np.ndarray | None:
        weights = band(history, width=0.02)
        if weights is not None and len(history.returns) > 150:
            weights = weights.copy()
            weights[0] = np.nan
        return weights

    with pytest.raises(AssertionError):
        assert_strategy_contract(_strategy(bad_later))
