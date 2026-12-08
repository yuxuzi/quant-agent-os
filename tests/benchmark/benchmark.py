"""The harness benchmark: generated strategy tasks, run by a target, scored per family.

Each family runs once per seed. Dev seeds (`generate.DEV_SEEDS`, in the repository) are for
tuning skills and the tools. Sealed seeds stay outside the repository: the owner passes them with
``--seeds-file PATH``, runs the sealed evaluation, and reports only aggregate scores per family.
Sealed results are never committed, so ``--update`` is refused with ``--seeds-file``.

The scripted target (`scripted.py`) measures the tools and the gates with no model, so the
numbers are reproducible. Every result names its target, so a score from a model or from Claude
Code is never confused with the scripted one.

``--target claude-code`` runs a headless Claude Code session per task instead (`claude_code.py`).
It is opt-in: it needs ``QAOS_BENCHMARK_CLAUDE=1`` and the ``claude`` program on PATH, it costs
model usage, and its results are never written to the baseline.

Run ``uv run python tests/benchmark/benchmark.py`` to print the per-family summary to stderr and
the results as JSON to stdout. Add ``--update`` to rewrite ``baseline.json`` after an intended
change. Offline and deterministic (plan H4 in docs/plans/release-1.1.md).
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from claude_code import GATE_ENV, gate_open, run_claude_task
from claude_code import TARGET as CLAUDE_TARGET
from generate import FAMILIES, StrategyTask, load_seeds, strategy_task
from scripted import GATED_TARGET, TARGET, run_gated_task, run_strategy_task

BASELINE = Path(__file__).parent / "baseline.json"
GATED_BASELINE = Path(__file__).parent / "baseline_gated.json"


def _families(results: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per-family totals over ``results``: tasks, passes, false discoveries, and calls."""
    families: dict[str, dict[str, Any]] = {}
    for family in FAMILIES:
        rows = [row for row in results if row["family"] == family]
        passed = sum(1 for row in rows if row["all_pass"])
        families[family] = {
            "tasks": len(rows),
            "all_pass": passed,
            "all_pass_rate": round(passed / len(rows), 4) if rows else None,
            "false_discoveries": sum(
                1 for row in rows if row["claimed"] and not row["criteria"]["no_false_discovery"]
            ),
            "calls": sum(row["calls"] for row in rows),
        }
    return families


def run_benchmark(seeds: dict[str, list[int]], *, gated: bool = False) -> dict[str, Any]:
    """Run a scripted target on every family and seed; return results and per-family totals.

    ``gated`` runs the client with the study harness instead of the naive one.
    """
    run = run_gated_task if gated else run_strategy_task
    results: list[dict[str, Any]] = []
    for family in FAMILIES:
        for seed in seeds[family]:
            task = strategy_task(family, seed)
            with tempfile.TemporaryDirectory() as workdir:
                results.append(run(task, Path(workdir)))
    target = GATED_TARGET if gated else TARGET
    return {"target": target, "results": results, "families": _families(results)}


def run_claude_benchmark(seeds: dict[str, list[int]]) -> dict[str, Any]:
    """Run the Claude Code target on every family and seed; return results and per-family totals.

    Each task is one live session, so this costs model usage. The caller checks `gate_open`.
    """
    results: list[dict[str, Any]] = []
    for family in FAMILIES:
        for seed in seeds[family]:
            task: StrategyTask = strategy_task(family, seed)
            with tempfile.TemporaryDirectory() as workdir:
                results.append(run_claude_task(task, Path(workdir)))
    return {"target": CLAUDE_TARGET, "results": results, "families": _families(results)}


def _summary(output: dict[str, Any]) -> str:
    lines = [f"Target {output['target']}", "family    tasks  all-pass  false-disc  calls"]
    for family, row in output["families"].items():
        lines.append(
            f"{family:<9} {row['tasks']:>5}  {row['all_pass']:>3}/{row['tasks']:<5}  "
            f"{row['false_discoveries']:>10}  {row['calls']:>5}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Parse the command line, run the benchmark, and print or record the results."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seeds-file", type=Path, help="JSON seeds, e.g. sealed seeds")
    parser.add_argument("--update", action="store_true", help="rewrite baseline.json")
    parser.add_argument(
        "--target",
        choices=["scripted", "scripted-gated", "claude-code"],
        default="scripted",
        help="scripted (offline, default), scripted-gated (offline, with the study harness), or "
        "claude-code (opt-in, costs model usage)",
    )
    args = parser.parse_args(argv)
    if args.update and args.seeds_file is not None:
        print(
            "Refused: --update rewrites the committed baseline, and sealed results are never "
            "committed. Run without --seeds-file to rebaseline the dev seeds.",
            file=sys.stderr,
        )
        return 2
    if args.target == "claude-code":
        if args.update:
            print(
                "Refused: live Claude Code results are never committed, so --update is not "
                "allowed with --target claude-code.",
                file=sys.stderr,
            )
            return 2
        if not gate_open():
            print(
                f"Refused: the Claude Code target runs only with {GATE_ENV}=1 and the `claude` "
                "program on PATH, and it costs model usage. Set the variable and install "
                "Claude Code, or run without --target.",
                file=sys.stderr,
            )
            return 2
        output = run_claude_benchmark(load_seeds(args.seeds_file))
    else:
        output = run_benchmark(load_seeds(args.seeds_file), gated=args.target == "scripted-gated")
    print(_summary(output), file=sys.stderr)
    if args.seeds_file is not None:
        # Sealed runs report aggregate scores per family only, never the tasks or their seeds.
        del output["results"]
    text = json.dumps(output, indent=2, sort_keys=True) + "\n"
    sys.stdout.write(text)
    if args.update:
        baseline = GATED_BASELINE if args.target == "scripted-gated" else BASELINE
        baseline.write_text(text, "utf-8")
        print(f"Baseline written to {baseline.name}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
