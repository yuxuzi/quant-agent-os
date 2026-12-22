"""The ledger knows a StrategyResult by its module and name: Quant Strategies' and the deprecated
Quant Toolbox copy's (decision 0035, 0044), without importing either."""

from __future__ import annotations

import numpy as np
import pytest

from quant_agent_os.strategy_results import is_strategy_result
from quant_strategies import Limits, Strategy
from quant_strategies import walk_forward as strategies_walk_forward


def _rule(history: object) -> np.ndarray:
    return np.array([0.5, 0.5])


def _strategy() -> Strategy:
    return Strategy(
        name="half",
        version="1.0.0",
        rule=_rule,
        params={},
        limits=Limits(long_only=True, gross=1.0),
        convention="Half and half, for a test.",
    )


def test_a_quant_strategies_result_is_recognised() -> None:
    result = strategies_walk_forward(_strategy(), np.full((20, 2), 0.001))

    assert is_strategy_result(type(result))


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
def test_a_deprecated_quant_toolbox_result_is_recognised() -> None:
    from quant_toolbox.strategies import Limits as ToolboxLimits
    from quant_toolbox.strategies import Strategy as ToolboxStrategy
    from quant_toolbox.strategies import walk_forward as toolbox_walk_forward

    strategy = ToolboxStrategy(
        name="half",
        version="1.0.0",
        rule=_rule,
        params={},
        limits=ToolboxLimits(long_only=True, gross=1.0),
        convention="Half and half, for a test.",
    )
    result = toolbox_walk_forward(strategy, np.full((20, 2), 0.001))

    assert is_strategy_result(type(result))


def test_a_look_alike_named_strategy_result_in_another_module_is_not() -> None:
    other = type("StrategyResult", (), {"__module__": "elsewhere.results"})

    assert not is_strategy_result(other)


def test_a_module_that_only_starts_with_a_package_name_is_not() -> None:
    other = type("StrategyResult", (), {"__module__": "quant_strategies_extra.results"})

    assert not is_strategy_result(other)
