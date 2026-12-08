"""Run the 25 Quant Toolbox scenarios and print one row each.

    uv run python examples/mock-funds/toolbox-scenarios/run_all.py [OUT_DIR] [sNN ...]

A scenario that raises is reported as an error with its message, never hidden.
"""

from __future__ import annotations

import importlib
import sys
import tempfile
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from _harness import Outcome  # noqa: E402


def scenario_names() -> list[str]:
    """The scenario modules in order, ``s01_...`` to ``s25_...``."""
    return sorted(p.stem for p in HERE.glob("s[0-9][0-9]_*.py"))


def run_one(name: str, out: Path) -> tuple[Outcome | None, float, str]:
    """Run one scenario in its own folder; return its outcome, seconds, and any error."""
    folder = out / name
    folder.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    try:
        outcome = importlib.import_module(name).run(folder)
    except Exception:
        return None, time.perf_counter() - start, traceback.format_exc(limit=3)
    return outcome, time.perf_counter() - start, ""


def main(argv: list[str]) -> int:
    """Run the named scenarios (all by default) and print the table; exit 1 if any check fails."""
    out = Path(argv[0]) if argv and not argv[0].startswith("s") else Path(tempfile.mkdtemp())
    wanted = [a for a in argv if a.startswith("s")]
    names = [n for n in scenario_names() if not wanted or n.split("_")[0] in wanted]
    failed = 0
    print(f"{'scenario':32} {'checks':>7} {'failed':>6} {'findings':>8} {'seconds':>7}")
    for name in names:
        outcome, seconds, error = run_one(name, out)
        if outcome is None:
            failed += 1
            print(f"{name:32} {'ERROR':>7}\n{error}")
            continue
        bad = [c for c in outcome.checks if not c.ok]
        failed += bool(bad)
        print(
            f"{name:32} {len(outcome.checks):7} {len(bad):6} {len(outcome.findings):8} "
            f"{seconds:7.2f}"
        )
        for c in bad:
            print(f"    FAIL {c.name}: got {c.got} want {c.want}")
        for f in outcome.findings:
            print(f"    finding: {f}")
    print(f"output in {out}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
