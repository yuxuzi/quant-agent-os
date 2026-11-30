"""Halyard Systematic Macro's own server: the platform's toolsets plus the fund's four macro tools,
over its SQLite database under the fund's sign-in and entitlements (decisions 0020, 0024, 0028).

Registration is explicit: this file names every tool the fund serves. The database is
``HALYARD_SQL_URL`` (``sqlite:///<path>``); the other settings come from the usual
QUANT_AGENT_OS_* variables.

Usage:
  HALYARD_SQL_URL=sqlite:///<estate>/halyard.sqlite python halyard_server.py                 # serve
  HALYARD_SQL_URL=sqlite:///<estate>/halyard.sqlite python halyard_server.py acceptance CASES
"""

from __future__ import annotations

import os
import sys
from contextlib import ExitStack
from pathlib import Path

SITE = Path(__file__).resolve().parent
if str(SITE) not in sys.path:
    sys.path.insert(0, str(SITE))

import halyard_tools as tools  # noqa: E402
from halyard_store import build_store  # noqa: E402

from quant_agent_os.api.server import DEFAULT_HOST  # noqa: E402
from quant_agent_os.config import get_settings  # noqa: E402
from quant_agent_os.data import DatasetStore  # noqa: E402
from quant_agent_os.registration import FirmApp, Frame, Series  # noqa: E402
from quant_agent_os.tools import AccessPolicy, FileAccessPolicy, PermissionPolicy  # noqa: E402
from quant_platform import Catalog, compose, serve_apps  # noqa: E402
from quant_platform.acceptance import GoldFileError, load_gold, run_acceptance  # noqa: E402
from quant_research import open_research  # noqa: E402
from quant_research.application.retrieval import ResearchService  # noqa: E402
from quant_research.infrastructure.postgres_store import is_postgres_url  # noqa: E402

INSTRUCTIONS = (
    "Halyard Systematic Macro's tools answer trend, volatility-targeting, carry and P&L questions "
    "for a systematic futures book. Pass prices as cont_px (back-adjusted continuous, one column "
    "per root) or px_contract (one column per contract, in local currency), and fx_contract for "
    "USD conversion. Use holdings_qty for the book's positions. Report the numbers as computed; "
    "the book's P&L is before financing, which is not modelled."
)


def build_app() -> FirmApp:
    """Return Halyard's app: every fund-specific tool, with its convention stated."""
    app = FirmApp("halyard", instructions=INSTRUCTIONS, prefix=True)
    app.expose(
        tools.trend_signal,
        prices=Frame,
        convention="Sign of the log return over 21, 63 and 126 rows on the continuous price; "
        "combined is the mean of the three signs",
    )
    app.expose(
        tools.vol_target_weights,
        prices=Frame,
        convention="Combined signal times min(cap, target / sample std of the last 60 daily log "
        "returns x sqrt(252)); each root sized alone, unlevered per root",
    )
    app.expose(
        tools.contract_carry,
        prices=Frame,
        expiry=Series,
        convention="ln(far / near) x 365.25 / calendar days between the two expiries; positive "
        "is contango",
    )
    app.expose(
        tools.book_pnl_usd,
        prices=Frame,
        quantities=Frame,
        multiplier=Series,
        fx=Frame,
        initial_margin_local=Series,
        convention="Sum over contracts of quantity at t-1 x multiplier x price change x USD fx "
        "at t; financing not modelled; peak initial margin in USD",
    )
    return app


def build_catalog(
    store: DatasetStore,
    policy: PermissionPolicy,
    research: ResearchService | None = None,
    access: AccessPolicy | None = None,
) -> Catalog:
    """Return what Halyard serves, as `serve_apps` composes it."""
    return compose(
        policy=policy, research=research, datasets=store, access=access, apps=[build_app()]
    )


def _research(stack: ExitStack) -> ResearchService | None:
    store = get_settings().store
    if is_postgres_url(store) or Path(store).is_file():
        return stack.enter_context(open_research(store, read_only=True)).research
    print("warning: no corpus yet; run `qaos ingest` first, or research tools are left out.")
    return None


def serve() -> None:
    """Serve until interrupted, on ``HALYARD_HOST``:``HALYARD_PORT`` (loopback, 8000 by default)."""
    settings = get_settings()
    access = FileAccessPolicy(settings.access_file) if settings.access_file else None
    with ExitStack() as stack:
        serve_apps(
            [build_app()],
            datasets=build_store(),
            research=_research(stack),
            access=access,
            host=os.environ.get("HALYARD_HOST", DEFAULT_HOST),
            port=int(os.environ.get("HALYARD_PORT", "8000")),
        )


def acceptance(cases: Path) -> int:
    """Run the agreed cases as the operator; return 0 if all pass, 1 if any fails, 2 if unread."""
    try:
        gold, digest = load_gold(cases)
    except GoldFileError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    with ExitStack() as stack:
        catalog = build_catalog(build_store(), get_settings().policy(), _research(stack))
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
