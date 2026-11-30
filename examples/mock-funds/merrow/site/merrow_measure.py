"""Measure Merrow's calls through the platform's executor: cold and repeated times, output bytes.

Usage: MERROW_ESTATE=<estate.sqlite> python merrow_measure.py [repeats]

Each call goes through the same executor the server uses (`ToolExecutor`, with the access file
applied), so it includes access checks, dataset reads, the tool, and output limits. The first call
in a fresh catalog is cold (the store reads and parses its datasets); the repeats use the same
catalog, so the store's stamp cache answers the reads and only the tool computes.
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
if str(SITE) not in sys.path:
    sys.path.insert(0, str(SITE))

import merrow_server  # noqa: E402

from quant_agent_os.runtime import ToolCall, ToolExecutor  # noqa: E402
from quant_agent_os.tools import Caller, FileAccessPolicy, PermissionPolicy, ToolRegistry  # noqa: E402
from quant_agent_os.tools.access import acting_as  # noqa: E402

AS_OF = "2026-10-08"
RISK = Caller(principal="raj", groups=frozenset({"risk"}))
BETA = {"dataset": "ref_security", "column": "beta"}
MARKET = {"dataset": "factors", "column": "MKT"}
MARKET_COLUMN = {"dataset": "factors", "column": "MKT"}
SECTORS = ["SEC_" + s for s in ("TECHNOLOGY", "FINANCIALS", "HEALTH_CARE", "ENERGY", "INDUSTRIALS")]


def _calls() -> dict[str, tuple[Caller, str, dict[str, Any]]]:
    """Return the measured calls: one per dashboard panel kind, with the caller who makes it."""
    pod = {"portfolio": {"dataset": "w_pod_07"}, "names_beta": BETA, "market": MARKET}
    pod_returns = {"dataset": "r_pod_07", "column": "ret"}
    risk_pod = {
        "portfolio_id": "pod_07",
        "weights_ref": {"dataset": "w_pod_07", "as_of": AS_OF},
        "asset_returns": {"dataset": "px_ret"},
        "factor_returns": {"dataset": "factors", "columns": ["MKT", *SECTORS]},
    }
    return {
        "analyze_risk (pod 7, 60 names, 400-name returns)": (RISK, "analyze_risk", risk_pod),
        "merrow_firm_exposure (all pods, netted)": (
            RISK,
            "merrow_firm_exposure",
            {"weights": {"dataset": "w_firm"}, "names_beta": BETA, "as_of": AS_OF},
        ),
        "merrow_limit_check (pod 7)": (
            RISK,
            "merrow_limit_check",
            {**pod, "returns": pod_returns, "as_of": AS_OF},
        ),
        "analyze_performance (pod 7 vs market)": (
            RISK,
            "analyze_performance",
            {"returns": pod_returns, "benchmark": MARKET_COLUMN},
        ),
        "merrow_allocate (8 pods)": (
            RISK,
            "merrow_allocate",
            {"returns": {"dataset": "r_pods"}, "as_of": AS_OF},
        ),
        "merrow_drawdown_stop (pod 7)": (RISK, "merrow_drawdown_stop", {"returns": pod_returns}),
    }


def _executor(estate: Path) -> ToolExecutor:
    access = FileAccessPolicy(ROOT / "facility" / "access.toml")
    catalog = merrow_server.build_catalog(estate, PermissionPolicy(), access)
    return ToolExecutor(ToolRegistry(catalog.tools), catalog.policy, access=catalog.access)


def _time(
    executor: ToolExecutor, caller: Caller, tool: str, arguments: dict[str, Any]
) -> tuple[float, Any]:
    start = time.perf_counter()
    with acting_as(caller):
        record = executor.execute(ToolCall(tool=tool, arguments=arguments))
    elapsed = (time.perf_counter() - start) * 1000
    if record.status != "ok":
        raise SystemExit(f"{tool} failed: {record.error}")
    return elapsed, record.output


def main(argv: list[str]) -> int:
    """Print one JSON object with cold and repeat times and output bytes for each call."""
    repeats = int(argv[0]) if argv else 20
    estate = Path(os.environ["MERROW_ESTATE"])
    report: dict[str, Any] = {}
    for label, (caller, tool, arguments) in _calls().items():
        cold_ms, _ = _time(_executor(estate), caller, tool, arguments)
        executor = _executor(estate)
        _time(executor, caller, tool, arguments)  # warm the store once, then time repeats
        times, output = [], None
        for _ in range(repeats):
            elapsed, output = _time(executor, caller, tool, arguments)
            times.append(elapsed)
        report[label] = {
            "tool": tool,
            "cold_ms": round(cold_ms, 1),
            "repeat_median_ms": round(statistics.median(times), 1),
            "repeat_max_ms": round(max(times), 1),
            "output_bytes": len(json.dumps(output, sort_keys=True).encode()),
        }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
