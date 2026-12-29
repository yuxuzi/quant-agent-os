"""The census funds' adoption: serve each fund's files and call what an AI client would call.

Each fund serves its folder through a `DirectoryDatasetStore` with the platform's analytics, then
the runner calls `list_datasets`, `analyze_performance` (fund against benchmark), `analyze_risk`
(the book's weights), and, for ``signal`` funds, `analyze_signal` and `run_backtest`, exactly as
a client passes them: data by reference, no periods per year, defaults otherwise. It also writes
the fund's tear sheet with Quant Toolbox, branded from the fund's ``report.toml``.

Every call is recorded as an `Observation`: its status, its error, the size of its output, its
warnings, and its time. ``compare`` checks the figures against the generator's known answers. The
census test asserts on these observations, and ``python census_run.py OUT_DIR`` prints them as a
table.
"""

from __future__ import annotations

import json
import math
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from census_build import FundSpec, build, load_funds  # noqa: E402

from quant_agent_os.data import DirectoryDatasetStore  # noqa: E402
from quant_agent_os.runtime import ToolCall, ToolExecutor  # noqa: E402
from quant_agent_os.tools import PermissionPolicy, ToolRegistry  # noqa: E402
from quant_platform import compose  # noqa: E402
from quant_toolbox.data import parse_dates  # noqa: E402
from quant_toolbox.report import CalloutBlock, ReportOptions, tear_sheet, write_report  # noqa: E402

ROUNDING = 1e-12  # a known answer below this is zero but for floating-point rounding
# The sections a branded monthly or quarterly letter shows; daily funds show every section.
LETTER_SECTIONS = ("warnings", "headline", "returns", "benchmark", "drawdowns", "notes")


@dataclass
class Observation:
    """One call at one fund, as measured."""

    fund: str
    call: str
    status: str
    error: str | None = None
    output_bytes: int = 0
    warnings: list[str] = field(default_factory=list)
    seconds: float = 0.0
    figures: dict[str, Any] = field(default_factory=dict)


def _call(executor: ToolExecutor, fund: str, tool: str, **arguments: Any) -> Observation:
    started = time.perf_counter()
    record = executor.execute(ToolCall(tool=tool, arguments=arguments))
    seconds = time.perf_counter() - started
    output = record.output if isinstance(record.output, dict) else {}
    return Observation(
        fund=fund,
        call=tool,
        status=record.status,
        error=record.error,
        output_bytes=len(json.dumps(record.output, default=str)) if record.output else 0,
        warnings=[str(warning) for warning in output.get("warnings", [])],
        seconds=round(seconds, 4),
        figures=_figures(tool, output),
    )


def _figures(tool: str, output: dict[str, Any]) -> dict[str, Any]:
    """The few figures the census compares, from one tool's output."""
    if tool == "analyze_performance":
        metrics = output.get("metrics", {})
        return {
            "periods_per_year": output.get("periods_per_year"),
            "periods": output.get("periods"),
            **{
                name: metrics.get(name)
                for name in ("annualized_return", "annualized_volatility", "max_drawdown")
            },
        }
    if tool == "analyze_risk":
        return {
            name: output.get(name)
            for name in ("periods", "periods_per_year", "volatility", "gross_exposure")
        } | {"net_exposure": output.get("net_exposure")}
    if tool == "list_datasets":
        return {item["id"]: item.get("periods_per_year") for item in output.get("datasets", [])}
    if tool in ("analyze_signal", "run_backtest"):
        return {"periods_per_year": output.get("periods_per_year")}
    return {}


def _report(spec: FundSpec, folder: Path, store: DirectoryDatasetStore) -> Observation:
    """Write the fund's tear sheet as an adopter would, with Quant Toolbox."""
    started = time.perf_counter()
    try:
        nav = store.get(f"{spec.slug}_nav").as_returns()  # by its declared units
        dates = parse_dates(nav.index or [])  # ISO, or a column written day first
        options = ReportOptions.load(folder / "report.toml")
        sections = None if spec.frequency in ("D", "D365") else LETTER_SECTIONS
        document = tear_sheet(
            dates,
            nav.column("fund"),
            spec.periods_per_year,
            name=spec.name,
            benchmark=nav.column("benchmark"),
            sections=sections,
        )
        path = write_report(document, folder / "tear-sheet.html", options=options)
    except Exception as error:  # the census records any failure as a finding
        return Observation(spec.slug, "tear_sheet", "error", f"{type(error).__name__}: {error}")
    warnings = [
        line for block in document.blocks if isinstance(block, CalloutBlock) for line in block.lines
    ]
    return Observation(
        fund=spec.slug,
        call="tear_sheet",
        status="ok",
        output_bytes=path.stat().st_size,
        warnings=warnings,
        seconds=round(time.perf_counter() - started, 4),
    )


def declared_units(spec: FundSpec) -> dict[str, str]:
    """The return units the adopter declares (decision 0047): decimal, and percent for the NAV
    file of a fund whose administrator files percent. The adopter knows; the platform never guesses.
    """
    units = {"*": "decimal"}
    if "percent_units" in spec.quirks:
        units[f"{spec.slug}_nav"] = "percent"
    return units


def run_fund(spec: FundSpec, root: Path) -> list[Observation]:
    """Serve one built fund and record every call a client would make."""
    folder = root / spec.slug
    store = DirectoryDatasetStore(folder, units=declared_units(spec))
    catalog = compose(policy=PermissionPolicy(), datasets=store)
    executor = ToolExecutor(ToolRegistry(catalog.tools), catalog.policy)
    nav, returns = f"{spec.slug}_nav", f"{spec.slug}_returns"
    weights = f"{spec.slug}_weights"
    weights_ref = (
        {"dataset": weights, "column": "weight"}
        if "weights_column" in spec.quirks
        else {"dataset": weights}
    )
    observations = [
        _call(executor, spec.slug, "list_datasets"),
        _call(
            executor,
            spec.slug,
            "analyze_performance",
            returns={"dataset": nav, "column": "fund"},
            benchmark={"dataset": nav, "column": "benchmark"},
        ),
        _call(
            executor,
            spec.slug,
            "analyze_risk",
            portfolio_id=spec.slug,
            weights_ref=weights_ref,
            asset_returns={"dataset": returns},
        ),
    ]
    if spec.signal:
        signal = {"dataset": f"{spec.slug}_signal"}
        observations.append(
            _call(
                executor, spec.slug, "analyze_signal", signal=signal, returns={"dataset": returns}
            )
        )
        observations.append(
            _call(
                executor,
                spec.slug,
                "run_backtest",
                signal=signal,
                returns={"dataset": returns},
                cost_bps=10.0,
            )
        )
    observations.append(_report(spec, folder, store))
    return observations


def compare(observation: Observation, known: dict[str, Any]) -> dict[str, float]:
    """Relative errors of an observation's figures against the known answers, by figure."""
    pairs = {
        "analyze_performance": (
            ("annualized_return", "annualized_return"),
            ("annualized_volatility", "annualized_volatility"),
            ("max_drawdown", "max_drawdown"),
        ),
        "analyze_risk": (
            ("volatility", "portfolio_volatility"),
            ("gross_exposure", "gross_exposure"),
        ),
    }.get(observation.call, ())
    errors = {}
    for mine, theirs in pairs:
        got, want = observation.figures.get(mine), known.get(theirs)
        if isinstance(got, (int, float)) and isinstance(want, (int, float)) and want:
            # A known answer that is zero but for rounding (a constant book's volatility, 1e-18)
            # is compared absolutely: a relative error against rounding means nothing.
            errors[mine] = abs(got - want) / (abs(want) if abs(want) > ROUNDING else 1.0)
    return errors


def run(root: Path) -> dict[str, list[Observation]]:
    """Build every fund under ``root`` and run it; return the observations by fund."""
    build(root)
    return {spec.slug: run_fund(spec, root) for spec in load_funds()}


def _table(results: dict[str, list[Observation]], root: Path) -> str:
    lines = ["| Fund | Call | Status | KB | Warnings | Error or worst relative error |"]
    lines.append("| --- | --- | --- | ---: | ---: | --- |")
    for slug, observations in results.items():
        known = json.loads((root / slug / "known_answers.json").read_text(encoding="utf-8"))
        for item in observations:
            errors = compare(item, known)
            worst = max(errors.values(), default=math.nan)
            note = (
                (item.error or "")[:90]
                if item.status != "ok"
                else (f"{worst:.2e}" if errors else "")
            )
            lines.append(
                f"| {slug} | {item.call} | {item.status} | {item.output_bytes / 1000:.1f} | "
                f"{len(item.warnings)} | {note} |"
            )
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python census_run.py OUT_DIR")
    out = Path(sys.argv[1])
    found = run(out)
    (out / "census.json").write_text(
        json.dumps({slug: [asdict(o) for o in obs] for slug, obs in found.items()}, indent=2),
        encoding="utf-8",
    )
    print(_table(found, out))
