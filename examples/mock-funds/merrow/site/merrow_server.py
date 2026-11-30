"""Merrow Partners' own server: the platform's toolsets plus the fund's pod and firm tools, over
its estate under per-pod access (decisions 0020, 0021, and 0032).

Registration is explicit: this file names every tool the fund serves. Settings come from the usual
QUANT_AGENT_OS_* variables; the fund's own is ``MERROW_ESTATE``, the estate database (a SQLite file
standing in for the PostgreSQL the fund runs on AWS).

Usage:
  MERROW_ESTATE=<estate.sqlite> python merrow_server.py                   # serve
  MERROW_ESTATE=<estate.sqlite> python merrow_server.py acceptance merrow_acceptance.toml
"""

from __future__ import annotations

import os
import sys
from contextlib import ExitStack
from pathlib import Path

SITE = Path(__file__).resolve().parent
if str(SITE) not in sys.path:
    sys.path.insert(0, str(SITE))

import merrow_tools as tools  # noqa: E402
from merrow_store import build_store  # noqa: E402

from quant_agent_os.api.server import DEFAULT_HOST  # noqa: E402
from quant_agent_os.config import get_settings  # noqa: E402
from quant_agent_os.registration import FirmApp, Frame, Series  # noqa: E402
from quant_agent_os.tools import FileAccessPolicy, PermissionPolicy  # noqa: E402
from quant_platform import Catalog, compose, serve_apps  # noqa: E402
from quant_platform.acceptance import GoldFileError, load_gold, run_acceptance  # noqa: E402
from quant_research import open_research  # noqa: E402
from quant_research.application.retrieval import ResearchService  # noqa: E402
from quant_research.infrastructure.postgres_store import is_postgres_url  # noqa: E402

INSTRUCTIONS = (
    "Merrow's tools answer pod and firm risk questions for its eight equity long-short pods. "
    "Pass a pod's weights as w_pod_NN, its returns as r_pod_NN (column ret), and the market as "
    "factors (column MKT). Central risk passes w_firm and r_pods. Report every figure as computed. "
    "Each pod sees its own datasets only; a dataset you cannot read is reported as missing."
)


def build_app() -> FirmApp:
    """Return Merrow's app: every fund-specific tool, with its convention stated."""
    app = FirmApp("merrow", instructions=INSTRUCTIONS, prefix=True)
    app.expose(
        tools.limit_check,
        portfolio=Frame,
        names_beta=Series,
        returns=Series,
        market=Series,
        convention=(
            "Gross = sum |w|, net = sum w, ex-ante beta = sum w*beta, realised beta = OLS slope "
            "over 60 days, drawdown from running peak; breach beyond limits, drawdown at -5%"
        ),
    )
    app.expose(
        tools.firm_exposure,
        weights=Frame,
        names_beta=Series,
        convention="Firm gross nets each instrument across pods; pod gross is summed beside it",
    )
    app.expose(
        tools.allocate,
        returns=Frame,
        convention="Share proportional to max(0, Sharpe), Sharpe = mean/sd(n-1)*sqrt(250), 60 days",
    )
    app.expose(
        tools.drawdown_stop,
        returns=Series,
        convention="Wealth from the first return; breach at or below -5%, warning at -4%",
    )
    return app


def build_catalog(
    estate: Path,
    policy: PermissionPolicy,
    access: FileAccessPolicy | None = None,
    research: ResearchService | None = None,
) -> Catalog:
    """Return what Merrow serves, as `serve_apps` composes it."""
    return compose(
        policy=policy,
        research=research,
        datasets=build_store(estate),
        access=access,
        apps=[build_app()],
    )


def _research(stack: ExitStack) -> ResearchService | None:
    store = get_settings().store
    if is_postgres_url(store) or Path(store).is_file():
        return stack.enter_context(open_research(store, read_only=True)).research
    print("warning: no corpus yet; run `qaos ingest` first, or research tools are left out.")
    return None


def serve() -> None:
    """Serve until interrupted, on ``MERROW_HOST``:``MERROW_PORT`` (loopback, 8000 by default)."""
    settings = get_settings()
    access = FileAccessPolicy(settings.access_file) if settings.access_file else None
    estate = Path(os.environ["MERROW_ESTATE"])
    with ExitStack() as stack:
        serve_apps(
            [build_app()],
            datasets=build_store(estate),
            research=_research(stack),
            access=access,
            host=os.environ.get("MERROW_HOST", DEFAULT_HOST),
            port=int(os.environ.get("MERROW_PORT", "8000")),
        )


def acceptance(cases: Path) -> int:
    """Run the agreed cases as the operator; return 0 if all pass, 1 if any fails, 2 if unread."""
    try:
        gold, digest = load_gold(cases)
    except GoldFileError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    with ExitStack() as stack:
        catalog = build_catalog(
            Path(os.environ["MERROW_ESTATE"]),
            get_settings().policy(),
            None,
            _research(stack),
        )
        report = run_acceptance(catalog, gold, digest)
    sys.stdout.write(report.markdown())
    return 0 if report.passed else 1


def main(argv: list[str]) -> int:
    """Serve, or run the acceptance cases with ``acceptance CASES``."""
    if argv[:1] == ["acceptance"] and len(argv) == 2:
        return acceptance(Path(argv[1]))
    if argv:
        print(__doc__, file=sys.stderr)
        return 2
    serve()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
