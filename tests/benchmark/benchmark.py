"""The harness benchmark: generated strategy tasks, run by a target, scored per family.

Each family runs once per seed. Dev seeds (`generate.DEV_SEEDS`, in the repository) are for
tuning skills and the tools. Sealed seeds stay outside the repository: the owner passes them with
``--seeds-file PATH``, runs the sealed evaluation, and reports only aggregate scores per family.
Sealed results are never committed, so ``--update`` is refused with ``--seeds-file``.

The scripted target (`scripted.py`) measures the tools and the gates with no model, so the
numbers are reproducible. Every result names its target, so a score from a model or from Claude
Code is never confused with the scripted one.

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

from generate import FAMILIES, load_seeds, strategy_task
from scripted import TARGET, run_strategy_task

BASELINE = Path(__file__).parent / "baseline.json"


def run_benchmark(seeds: dict[str, list[int]]) -> dict[str, Any]:
    """Run the scripted target on every family and seed; return results and per-family totals."""
    results: list[dict[str, Any]] = []
    for family in FAMILIES:
        for seed in seeds[family]:
            task = strategy_task(family, seed)
            with tempfile.TemporaryDirectory() as workdir:
                results.append(run_strategy_task(task, Path(workdir)))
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
    return {"target": TARGET, "results": results, "families": families}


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
    args = parser.parse_args(argv)
    if args.update and args.seeds_file is not None:
        print(
            "Refused: --update rewrites the committed baseline, and sealed results are never "
            "committed. Run without --seeds-file to rebaseline the dev seeds.",
            file=sys.stderr,
        )
        return 2
    output = run_benchmark(load_seeds(args.seeds_file))
    print(_summary(output), file=sys.stderr)
    if args.seeds_file is not None:
        # Sealed runs report aggregate scores per family only, never the tasks or their seeds.
        del output["results"]
    text = json.dumps(output, indent=2, sort_keys=True) + "\n"
    sys.stdout.write(text)
    if args.update:
        BASELINE.write_text(text, "utf-8")
        print(f"Baseline written to {BASELINE.name}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
