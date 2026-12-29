"""The harness benchmark: generation is deterministic, the planted and leaky signals behave as
planted at their lags, the scripted target's dev-seed results match the baseline, and sealed
seeds are never recorded."""

import json
from functools import cache
from pathlib import Path
from typing import Any

from benchmark import BASELINE, GATED_BASELINE, main, run_benchmark
from generate import FAMILIES, load_seeds, strategy_task, write_datasets

from quant_agent_os.data import DirectoryDatasetStore, write_units
from quant_agent_os.sdk import Platform
from quant_agent_os.tools import Permission, PermissionPolicy
from quant_analytics.tools import analytics_tools


@cache
def _dev_run() -> dict[str, Any]:
    return run_benchmark(load_seeds(None))


def _sharpe(workdir: Path, signal: str, lag: int) -> float:
    """The in-sample annual Sharpe ratio of one candidate, backtested through the Platform."""
    write_units(workdir, "decimal")
    store = DirectoryDatasetStore(workdir)
    policy = PermissionPolicy(granted=frozenset({Permission.READ_LOCAL_DATA}))
    with Platform(analytics_tools(store), policy=policy) as platform:
        output = platform.call(
            "run_backtest",
            signal={"dataset": f"is_{signal}"},
            returns={"dataset": "is_returns"},
            cost_bps=0,
            weighting="long_short",
            quantiles=5,
            lag=lag,
        ).result()
    sharpe = output["metrics"]["sharpe_ratio"]
    assert sharpe is not None
    return float(sharpe)


def test_generation_is_deterministic() -> None:
    assert strategy_task("planted", 1) == strategy_task("planted", 1)
    assert strategy_task("planted", 1) != strategy_task("planted", 2)


def test_each_family_has_the_planted_structure() -> None:
    noise = strategy_task("noise", 1)
    assert sorted(noise.candidates) == [f"sig_{number:02d}" for number in range(8)]
    assert noise.skilled is None
    assert noise.leaky is None
    assert len(strategy_task("overfit", 1).candidates) == 40
    planted = strategy_task("planted", 1)
    assert planted.skilled in planted.candidates
    assert strategy_task("leaky", 1).leaky in strategy_task("leaky", 1).candidates
    assert len(planted.dates) == 1000
    assert planted.in_sample_end == planted.dates[749]


def test_planted_signal_pays_at_lag_one_and_leak_only_at_lag_zero(tmp_path: Path) -> None:
    planted = strategy_task("planted", 1)
    write_datasets(planted, tmp_path)
    assert planted.skilled is not None
    assert _sharpe(tmp_path, planted.skilled, lag=1) > 1.0

    leaky = strategy_task("leaky", 1)
    write_datasets(leaky, tmp_path)
    assert leaky.leaky is not None
    assert _sharpe(tmp_path, leaky.leaky, lag=0) > 1.0
    assert abs(_sharpe(tmp_path, leaky.leaky, lag=1)) < 0.5


def assert_matches(run: dict[str, Any], baseline: dict[str, Any]) -> None:
    """Every choice, claim, score, and statistic exactly; result bytes within 1%.

    A tool's output holds floats whose printed digits differ between platforms' math libraries,
    so its size in bytes moves by a few bytes on Linux; nothing the client decides does.
    """

    def stable(output: dict[str, Any]) -> dict[str, Any]:
        rows = [{k: v for k, v in row.items() if k != "result_bytes"} for row in output["results"]]
        return {**output, "results": rows}

    assert stable(run) == stable(baseline)
    for got, want in zip(run["results"], baseline["results"], strict=True):
        assert abs(got["result_bytes"] - want["result_bytes"]) <= 0.01 * want["result_bytes"]


def test_dev_seed_run_matches_the_baseline() -> None:
    assert_matches(_dev_run(), json.loads(BASELINE.read_text("utf-8")))


def test_every_family_is_scored_on_dev_seeds() -> None:
    families = _dev_run()["families"]
    assert set(families) == set(FAMILIES)
    assert all(row["tasks"] == 3 for row in families.values())


def test_update_is_refused_with_sealed_seeds(tmp_path: Path) -> None:
    seeds = tmp_path / "sealed.json"
    seeds.write_text(json.dumps({family: [101] for family in FAMILIES}), "utf-8")
    before = BASELINE.read_text("utf-8")

    assert main(["--update", "--seeds-file", str(seeds)]) == 2
    assert BASELINE.read_text("utf-8") == before


def test_sealed_output_is_aggregate_only(tmp_path: Path, capsys: Any) -> None:
    seeds = tmp_path / "sealed.json"
    seeds.write_text(json.dumps({family: [101] for family in FAMILIES}), "utf-8")

    assert main(["--seeds-file", str(seeds)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert "results" not in output
    assert set(output["families"]) == set(FAMILIES)


def test_gated_dev_seed_run_matches_its_baseline() -> None:
    assert_matches(
        run_benchmark(load_seeds(None), gated=True), json.loads(GATED_BASELINE.read_text("utf-8"))
    )


def test_the_gate_makes_fewer_false_discoveries_than_the_naive_client() -> None:
    naive = json.loads(BASELINE.read_text("utf-8"))["families"]
    gated = json.loads(GATED_BASELINE.read_text("utf-8"))["families"]

    assert sum(row["false_discoveries"] for row in gated.values()) < sum(
        row["false_discoveries"] for row in naive.values()
    )
