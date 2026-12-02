"""Round 5: Merrow's long-short pod book at its gross target, against the tool's long_short.

The pod book is built in ``site/merrow_backtest.py`` from the generated estate. The ``run_backtest``
tool is called through the fund's catalog as the other Merrow tests call it, with the risk caller.
Known answers are hand calculations on small cases or sums the book's construction fixes. Tests
marked xfail(strict) demonstrate platform defects named in FINDINGS.md.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from quant_agent_os.runtime import ToolCall, ToolExecutor
from quant_agent_os.tools import Caller, FileAccessPolicy, PermissionPolicy, ToolRegistry
from quant_agent_os.tools.access import acting_as

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "merrow"
for sub in ("facility/warehouse", "site"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

import build_merrow  # noqa: E402
import merrow_backtest as mb  # noqa: E402
import merrow_server  # noqa: E402
import merrow_store  # noqa: E402

from quant_toolbox.research import (  # noqa: E402
    BacktestResult,
    cost_drag,
    long_short_weights,
    run_backtest,
    scale_gross,
)

ACCESS = ROOT / "facility" / "access.toml"
RISK = Caller(principal="raj", groups=frozenset({"risk"}))
POD = "pod_07"


@pytest.fixture(scope="module")
def estate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("merrow-round5") / "estate"
    build_merrow.build(path)
    return path


@pytest.fixture(scope="module")
def store(estate: Path) -> Any:
    return merrow_store.build_store(estate / "estate.sqlite")


@pytest.fixture(scope="module")
def granted_access(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The fund's access file with ``run_backtest`` granted to central risk.

    The fund's file grants risk ``analyze_*`` and no ``run_backtest``, so the tool is refused as
    unknown to every caller (R5-M5, a fund decision). This copy adds the grant only for the tests
    that call the tool; `test_the_fund_grants_run_backtest_to_nobody` checks the real file.
    """
    text = ACCESS.read_text()
    risk = '"analyze_*", "find_related_signals"'
    assert text.count(risk) == 1
    path = tmp_path_factory.mktemp("merrow-access") / "access.toml"
    path.write_text(text.replace(risk, '"analyze_*", "run_backtest", "find_related_signals"'))
    return path


@pytest.fixture(scope="module")
def catalog(estate: Path, granted_access: Path) -> Any:
    return merrow_server.build_catalog(
        estate / "estate.sqlite", PermissionPolicy(), FileAccessPolicy(granted_access)
    )


def test_the_fund_grants_run_backtest_to_nobody(estate: Path) -> None:
    # R5-M5: the fund's own access file has no grant for run_backtest, so risk gets unknown_tool.
    real = merrow_server.build_catalog(
        estate / "estate.sqlite", PermissionPolicy(), FileAccessPolicy(ACCESS)
    )
    executor = ToolExecutor(ToolRegistry(real.tools), real.policy, access=real.access)
    with acting_as(RISK):
        out = executor.execute(
            ToolCall(tool="run_backtest", arguments={"signal": {"dataset": "px_ret"}})
        )
    assert out.status == "unknown_tool"


@pytest.fixture(scope="module")
def returns(store: Any) -> pd.DataFrame:
    return mb.frame(store, "px_ret")


def _run(catalog: Any, tool: str, **arguments: Any) -> Any:
    executor = ToolExecutor(ToolRegistry(catalog.tools), catalog.policy, access=catalog.access)
    with acting_as(RISK):
        return executor.execute(ToolCall(tool=tool, arguments=arguments))


# ---- the weights ---------------------------------------------------------------------------


def test_long_short_then_scale_gross_hand_case() -> None:
    # Six names with signals 1..6 and quantiles 3: count = 2 per leg. Longs are the two highest
    # (+0.5 / 2 = 0.25 each), shorts the two lowest (-0.25 each); the middle two hold nothing.
    # Scaling to gross 2 multiplies every weight by 2 / (4 * 0.25) = 2.
    signal = np.arange(1.0, 7.0).reshape(1, -1)
    weights = scale_gross(long_short_weights(signal, quantiles=3), 2.0)
    assert weights[0].tolist() == pytest.approx([-0.5, -0.5, 0.0, 0.0, 0.5, 0.5])
    assert np.abs(weights).sum() == pytest.approx(2.0)
    assert weights.sum() == pytest.approx(0.0)


@pytest.mark.xfail(
    strict=True,
    reason="R5-M2: scale_gross's docstring says the net exposure is kept; it is scaled",
)
def test_scale_gross_keeps_the_net_exposure_of_a_book() -> None:
    # A long-only book of net 1 scaled to gross 2 is net 2: the docstring says the net is kept.
    weights = scale_gross(np.array([[0.5, 0.5, 0.0, 0.0]]), 2.0)
    assert weights.sum() == pytest.approx(1.0)


def test_the_pod_book_is_at_gross_two_and_dollar_neutral_on_every_held_bar(
    returns: pd.DataFrame, store: Any
) -> None:
    signal = mb.reversal_signal(returns)
    universe = mb.pod_universe(store, POD, returns.columns)
    result, weights, _ = mb.pod_book(returns, signal, universe)
    held = np.abs(weights).sum(axis=1) > 0.0
    assert held.any()
    assert np.allclose(np.abs(weights[held]).sum(axis=1), mb.POD_GROSS_TARGET)
    assert np.allclose(weights[held].sum(axis=1), 0.0, atol=1e-12)  # net zero
    per_row = (weights[held] != 0.0).sum(axis=1)
    assert set(per_row.tolist()) == {24}  # 60 names, a fifth per leg: 12 long and 12 short
    longs = weights[held][weights[held] > 0.0]
    assert np.allclose(longs, 0.5 * mb.POD_GROSS_TARGET / 12)  # 1 / 12 each
    assert result.forced_exits.sum() == 0


def test_the_pod_universe_is_the_names_the_pod_holds(store: Any, returns: pd.DataFrame) -> None:
    universe = mb.pod_universe(store, POD, returns.columns)
    assert int(universe.sum()) == 60
    weights = mb.frame(store, f"w_{POD}")
    assert set(weights.columns[(weights != 0.0).any()]) == set(universe[universe].index)


# ---- the tool's long_short -----------------------------------------------------------------


def test_the_tool_long_short_is_gross_one_and_matches_a_replica(
    catalog: Any, returns: pd.DataFrame
) -> None:
    # The same full-universe book, built by hand with the toolbox, on the signal the tool is given
    # (the px_ret dataset itself, since a tool signal must be a served dataset).
    prices = mb.prices_from_returns(returns).to_numpy(dtype=float)
    signal = np.vstack([np.full((1, returns.shape[1]), np.nan), returns.to_numpy(dtype=float)])
    weights = long_short_weights(signal, quantiles=5)
    res = run_backtest(prices, weights, cost_bps=10.0, lag=1)
    start = int(np.flatnonzero(np.abs(res.held[1:]).sum(axis=1) > 0.0)[0])
    window = BacktestResult(
        gross=res.gross[1:][start:], net=res.net[1:][start:], turnover=res.turnover[1:][start:],
        held=res.held[1:][start:], forced_exits=res.forced_exits[1:][start:],
        costs=res.costs[1:][start:],
    )  # fmt: skip
    out = _run(
        catalog, "run_backtest", signal={"dataset": "px_ret"}, returns={"dataset": "px_ret"},
        weighting="long_short", quantiles=5, lag=1, cost_bps=10, periods_per_year=250,
    )  # fmt: skip
    assert out.status == "ok"
    assert out.output["book"]["mean_gross_exposure"] == pytest.approx(1.0)
    assert out.output["costs"]["cost_drag"] == pytest.approx(
        cost_drag(window, 250).cost_drag, abs=1e-12
    )
    assert out.output["book"]["mean_positions"] == pytest.approx(
        float((window.held != 0.0).sum(axis=1).mean()), abs=1e-12
    )


def test_the_tool_infers_252_periods_for_merrows_250_day_year(catalog: Any) -> None:
    # R5-M6: Merrow's conventions use 250 days a year (its Sharpe and allocation); the tool infers
    # the periodicity from the dates (weekdays), and uses 252: 0.8% more cost drag per year.
    out = _run(
        catalog, "run_backtest", signal={"dataset": "px_ret"}, returns={"dataset": "px_ret"},
        weighting="long_short", quantiles=5, lag=1, cost_bps=10,
    )  # fmt: skip
    assert out.output["periods_per_year"] == 252


@pytest.mark.xfail(
    strict=True,
    reason="R5-M1: the tool's long_short has no gross target, so a pod at gross 2 is out of reach",
)
def test_the_tool_can_run_a_long_short_book_at_gross_two(catalog: Any) -> None:
    out = _run(
        catalog, "run_backtest", signal={"dataset": "px_ret"}, returns={"dataset": "px_ret"},
        weighting="long_short", quantiles=5, lag=1, cost_bps=10, gross=2.0,
    )  # fmt: skip
    assert out.status == "ok"
    assert out.output["book"]["mean_gross_exposure"] == pytest.approx(2.0)


@pytest.mark.xfail(
    strict=True,
    reason="R5-M3: the tool takes no universe, and an unknown argument is dropped (R5-C1)",
)
def test_the_tool_refuses_a_pod_universe_it_cannot_apply(catalog: Any) -> None:
    out = _run(
        catalog, "run_backtest", signal={"dataset": "px_ret"}, returns={"dataset": "px_ret"},
        weighting="long_short", quantiles=5, lag=1, cost_bps=10,
        universe={"dataset": f"w_{POD}"},
    )  # fmt: skip
    assert out.status != "ok"


def test_the_tool_signal_must_be_a_served_dataset(catalog: Any) -> None:
    # R5-M4: the reversal signal this book uses is not a dataset, so the tool cannot run it.
    out = _run(
        catalog, "run_backtest", signal={"dataset": "reversal_5"}, returns={"dataset": "px_ret"},
        weighting="long_short", quantiles=5, lag=1, cost_bps=10,
    )  # fmt: skip
    assert out.status != "ok"
    assert "reversal_5" in str(out.error) or "No dataset" in str(out.error)


def test_the_tool_output_for_the_long_short_book_is_small(catalog: Any) -> None:
    out = _run(
        catalog, "run_backtest", signal={"dataset": "px_ret"}, returns={"dataset": "px_ret"},
        weighting="long_short", quantiles=5, lag=1, cost_bps=10,
    )  # fmt: skip
    assert len(json.dumps(out.output, default=str).encode()) < 8_000
