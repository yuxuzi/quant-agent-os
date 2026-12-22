"""The deprecated copy of the strategy protocol (`quant_toolbox.strategies`, Deprecated in 1.1.0).

Projects generated at 1.0.9 import it, and it must keep working unchanged until 2.0 (decision 0035).
The full known answers and the contract tests now live in `tests/strategies` with the Quant
Strategies product, which owns the protocol. These checks guard the copy itself: it warns that it
is deprecated, its equal-weight rule gives its known answer, and its contract check still runs.
"""

from __future__ import annotations

import subprocess
import sys

import numpy as np

from quant_toolbox import testing
from quant_toolbox.strategies import target_weights, walk_forward
from quant_toolbox.strategies.examples import EQUAL_WEIGHT


def test_importing_the_copy_warns_that_it_is_deprecated() -> None:
    script = (
        "import warnings\n"
        "warnings.simplefilter('error', DeprecationWarning)\n"
        "import quant_toolbox.strategies\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=False
    )

    assert done.returncode != 0
    assert "deprecated in 1.1.0" in done.stderr


def test_the_copys_equal_weight_gives_one_over_n_at_the_last_bar() -> None:
    returns = np.full((70, 3), 0.001)

    weights = target_weights(EQUAL_WEIGHT, returns, assets=["X", "Y", "Z"])

    assert weights == {"X": 1 / 3, "Y": 1 / 3, "Z": 1 / 3}


def test_the_copys_contract_check_still_runs() -> None:
    testing.assert_strategy_contract(EQUAL_WEIGHT)


def test_the_copys_walk_forward_takes_a_rate_per_asset_as_run_backtest_does() -> None:
    # A bug fix only (1.1.0): the conventions text formatted the array and raised a TypeError.
    returns = np.full((30, 3), 0.001)
    rates = np.array([2.0, 5.0, 11.0])

    result = walk_forward(EQUAL_WEIGHT, returns, cost_bps=rates)

    assert "a rate per asset" in result.conventions["trade"]
    assert result.backtest.costs.shape == (31,)
