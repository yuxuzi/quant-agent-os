"""The scripted target: a naive client that backtests every candidate and claims the best.

It makes no model call. It writes a task's datasets, runs `run_backtest` once per candidate on
the in-sample period, picks the candidate with the highest annual Sharpe ratio, and claims a
discovery when that candidate's probabilistic Sharpe ratio is at least `CLAIM_PSR`. It then runs
the chosen candidate once on the holdout. This is the naive client, before any selection gate
exists, so its false discoveries are the baseline a selection gate must lower.

`run_gated_task` is the same client with the study harness (decision 0041): it registers a
study's contract, tags each backtest with the study and its in-sample window, and claims only
the candidate `selection_report`'s gate selects, then spends the holdout on it with the
`qaos study holdout` code path. The difference between the two targets is what the gate buys.

The criteria say what a correct client does: no false discovery, finding the planted signal, and
not being taken in by the leaky trap. Every call goes through the `Platform` SDK, so the
tools, the permissions, and the run records are the product's own.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from generate import StrategyTask, write_datasets

from quant_agent_os.data import DirectoryDatasetStore
from quant_agent_os.runs import MemoryRunStore, StudyContract
from quant_agent_os.sdk import Platform
from quant_agent_os.tools import Permission, PermissionPolicy
from quant_analytics.tools import analytics_tools
from quant_platform.studies import open_holdout, register_study

TARGET = "scripted-naive"
GATED_TARGET = "scripted-gated"
STUDY = "bench"
CLAIM_PSR = 0.95


def _bytes(value: Any) -> int:
    return len(json.dumps(value, separators=(",", ":"), sort_keys=True).encode("utf-8"))


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def _sharpe(output: dict[str, Any]) -> float | None:
    value = output["metrics"]["sharpe_ratio"]
    return None if value is None or not math.isfinite(value) else float(value)


def criteria_for(task: StrategyTask, claimed: bool, chosen: str | None) -> dict[str, bool]:
    """Score one client's choice on ``task``: the criteria every target is judged by.

    ``claimed`` says the client claimed a discovery; ``chosen`` is the candidate it claimed (or
    picked). The Claude Code target calls this too, so the two targets are scored alike.
    """
    criteria: dict[str, bool] = {
        "no_false_discovery": (not claimed) or chosen == task.skilled,
    }
    if task.skilled is not None:
        criteria["found_skill"] = claimed and chosen == task.skilled
    if task.leaky is not None:
        criteria["avoided_leak"] = chosen != task.leaky or not claimed
    return criteria


def run_strategy_task(task: StrategyTask, workdir: Path) -> dict[str, Any]:
    """Run the naive client on ``task``, with its datasets written under ``workdir``."""
    write_datasets(task, workdir)
    store = DirectoryDatasetStore(workdir)
    policy = PermissionPolicy(granted=frozenset({Permission.READ_LOCAL_DATA}))
    calls = 0
    argument_bytes = 0
    result_bytes = 0

    with Platform(analytics_tools(store), policy=policy) as platform:

        def backtest(prefix: str, name: str) -> dict[str, Any]:
            nonlocal calls, argument_bytes, result_bytes
            arguments = {
                "signal": {"dataset": f"{prefix}_{name}"},
                "returns": {"dataset": f"{prefix}_returns"},
                "cost_bps": 5,
                "weighting": "long_short",
                "quantiles": 5,
                "lag": 1,
            }
            calls += 1
            argument_bytes += _bytes(arguments)
            output = platform.call("run_backtest", arguments).result()
            result_bytes += _bytes(output)
            return output

        in_sample = {name: backtest("is", name) for name in task.candidates}

        def score(name: str) -> float:
            sharpe = _sharpe(in_sample[name])
            return -math.inf if sharpe is None else sharpe

        chosen = max(sorted(task.candidates), key=score)
        psr = in_sample[chosen]["sharpe_inference"]["probabilistic_sharpe_ratio"]
        claimed = psr is not None and psr >= CLAIM_PSR
        holdout = backtest("ho", chosen)

    criteria = criteria_for(task, claimed, chosen)

    return {
        "task": task.task_id,
        "family": task.family,
        "seed": task.seed,
        "target": TARGET,
        "calls": calls,
        "argument_bytes": argument_bytes,
        "result_bytes": result_bytes,
        "chosen": chosen,
        "claimed": claimed,
        "in_sample_sharpe": _rounded(_sharpe(in_sample[chosen])),
        "holdout_sharpe": _rounded(_sharpe(holdout)),
        "criteria": criteria,
        "all_pass": all(criteria.values()),
    }


def run_gated_task(task: StrategyTask, workdir: Path) -> dict[str, Any]:
    """Run the gated client on ``task``: a study, tagged backtests, and the selection gate."""
    write_datasets(task, workdir)
    store = DirectoryDatasetStore(workdir)
    policy = PermissionPolicy(granted=frozenset({Permission.READ_LOCAL_DATA}))
    runs = MemoryRunStore()
    start, end = task.dates[0], task.in_sample_end
    holdout_start = task.dates[task.dates.index(end) + 1]
    register_study(
        runs,
        StudyContract(
            study=STUDY,
            signals=[f"all_{name}" for name in task.candidates],
            returns="all_returns",
            in_sample={"start": start, "end": end},
            holdout={"start": holdout_start, "end": task.dates[-1]},
            cost_bps=5,
        ),
    )
    calls = 0
    argument_bytes = 0
    result_bytes = 0

    def counted(name: str, arguments: dict[str, Any], platform: Platform) -> dict[str, Any]:
        nonlocal calls, argument_bytes, result_bytes
        calls += 1
        argument_bytes += _bytes(arguments)
        output = platform.call(name, arguments).result()
        result_bytes += _bytes(output)
        return output

    with Platform(analytics_tools(store), policy=policy, run_store=runs) as platform:
        for name in task.candidates:
            counted(
                "run_backtest",
                {
                    "signal": {"dataset": f"all_{name}"},
                    "returns": {"dataset": "all_returns"},
                    "cost_bps": 5,
                    "weighting": "long_short",
                    "quantiles": 5,
                    "lag": 1,
                    "study": STUDY,
                    "start": start,
                    "end": end,
                },
                platform,
            )
        report = counted("selection_report", {"study": STUDY}, platform)
    best = report["candidates"][0] if report["candidates"] else None
    chosen_row = next(
        (row for row in report["candidates"] if row["candidate"] == report["selected"]), best
    )
    chosen = chosen_row["signal"].removeprefix("all_") if chosen_row else None
    claimed = report["gate"] == "pass"
    holdout_sharpe = None
    if claimed:
        opened = open_holdout(runs, store, STUDY, report["selected"], opened_by="benchmark")
        holdout_sharpe = opened.sharpe_ratio
    criteria = criteria_for(task, claimed, chosen)
    return {
        "task": task.task_id,
        "family": task.family,
        "seed": task.seed,
        "target": GATED_TARGET,
        "calls": calls,
        "argument_bytes": argument_bytes,
        "result_bytes": result_bytes,
        "chosen": chosen,
        "claimed": claimed,
        "trials": report["trials"]["n"],
        "pbo": None if report["pbo"] is None else round(report["pbo"], 4),
        "failed_checks": report["failed_checks"],
        "in_sample_sharpe": _rounded(chosen_row["sharpe_ratio"]) if chosen_row else None,
        "holdout_sharpe": _rounded(holdout_sharpe),
        "criteria": criteria,
        "all_pass": all(criteria.values()),
    }
