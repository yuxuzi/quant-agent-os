"""Tutorial 8's commands for the strategy store: render, contract, card, and serve, offline.

The store is the `quant-strategies` project (its `strategy-store` profile), rendered from this
checkout. Each command runs with this checkout's Python, so nothing is installed or downloaded.
With `S` the path to this script, `$REPO/$S render|contract|card "$STORE"` and
`serve "$STORE" "$DATA/universe_returns.csv" signal_trend` (after `uv run --project "$REPO" python`)
run the four steps. `serve` runs the store's FirmApp through the platform's `check_app`, the same
check a served app passes, and prints what a client asks for: the list, the weights today, and a
backtest.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PROJECT_NAME = "desk-strategies"
PACKAGE = "desk_strategies"
MODULE = Path(__file__).resolve().parent / "strategies" / "signal_trend_strategy.py"

SERVE_SCRIPT = """
import json, sys
from pathlib import Path
from quant_agent_os.data.datasets import MemoryDatasetStore
from quant_agent_os.testing import check_app
from desk_strategies.server import app
from quant_strategies import read_returns

name, returns = sys.argv[1], Path(sys.argv[2])
datasets = MemoryDatasetStore()
datasets.put("returns", read_returns(returns), units="decimal")  # decimal returns, declared
examples = {
    "list_strategies": {},
    "strategy_weights": {"strategy": name, "returns": {"dataset": "returns"}},
    "strategy_backtest": {
        "strategy": name,
        "returns": {"dataset": "returns"},
        "rebalance": "D",
    },
}
records = check_app(app, examples, datasets=datasets)
print(json.dumps(
    [{"tool": r.tool, "status": r.status, "output": r.output} for r in records],
    default=str,
))
"""


def _env(project: Path) -> dict[str, str]:
    """The environment for a command in a project: the project first on the path, one thread."""
    return {
        **os.environ,
        "PYTHONPATH": str(project),
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
    }


def render(out: Path) -> Path:
    """Render the store project into ``out``, offline, from this checkout (no checks run)."""
    from quant_app_factory import AppFactory, AppSpec, PytemplateUvScaffolder

    out.mkdir(parents=True, exist_ok=True)
    spec = AppSpec.model_validate(
        {
            "name": PROJECT_NAME,
            "template": "quant-strategies",
            "profile": "strategy-store",
            "description": "The desk's strategy store",
            "output_dir": str(out),
            "quant_agent_os_source": str(REPO),
        }
    )
    report = AppFactory(PytemplateUvScaffolder()).create(spec, run_checks=False)
    print(f"Rendered {PROJECT_NAME} into {report.project_path}")
    return Path(report.project_path)


def contract(project: Path) -> int:
    """The project's contract test, on every strategy in its store."""
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_contract.py"],
        cwd=project,
        env=_env(project),
        check=False,
    )
    return done.returncode


def card(project: Path) -> int:
    """Write STRATEGIES.md in the project from the store."""
    script = (
        "import sys\n"
        f"from {PACKAGE}.cli import app\n"
        f"sys.argv = ['{PROJECT_NAME}', 'strategies', 'card']\n"
        "app()\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", script], cwd=project, env=_env(project), check=False
    )
    return done.returncode


def serve(project: Path, returns: Path, name: str) -> int:
    """Serve the store's tools on ``returns`` for one strategy, and print what a client gets."""
    done = subprocess.run(
        [sys.executable, "-c", SERVE_SCRIPT, name, str(returns)],
        cwd=project,
        env=_env(project),
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        print(done.stdout + done.stderr, file=sys.stderr)
        return done.returncode
    records = json.loads(done.stdout.strip().splitlines()[-1])
    outputs = {record["tool"]: record for record in records}
    listed = outputs["list_strategies"]["output"]["result"]
    print("strategies: " + ", ".join(entry["name"] for entry in listed))
    weights = outputs["strategy_weights"]["output"]
    held = {asset: value for asset, value in weights["weights"].items() if value}
    total = len(weights["weights"])
    spec = weights["spec_hash"][:12]
    print(f"weights today ({name}, spec {spec}): {len(held)} of {total} assets held")
    shown = ", ".join(f"{asset} {value:.1%}" for asset, value in list(held.items())[:5])
    print(f"  {shown}, ...")
    backtest = outputs["strategy_backtest"]["output"]
    print(
        f"backtest ({name}, {backtest['bars']} bars, {backtest['decisions']} decisions, "
        f"rebalance D): total return {backtest['total_return_net']:+.2%} net of costs"
    )
    for warning in backtest["warnings"]:
        print(f"warning: {warning}")
    return 0


def main(argv: list[str]) -> int:
    """Dispatch a command: render, contract, card, or serve."""
    if not argv or argv[0] not in {"render", "contract", "card", "serve"}:
        print(__doc__, file=sys.stderr)
        return 2
    command, rest = argv[0], argv[1:]
    if command == "render":
        render(Path(rest[0]))
        return 0
    project = Path(rest[0]).resolve()
    if command == "contract":
        return contract(project)
    if command == "card":
        return card(project)
    return serve(project, Path(rest[1]).resolve(), rest[2])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
