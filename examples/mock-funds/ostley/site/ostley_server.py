"""Ostley Pension Investments' own server: the platform's toolsets plus the fund's LDI tools,
over its SQL database, under its access file (decisions 0020, 0021, and 0032).

Registration is explicit: this file names every tool the fund serves. Settings come from the usual
QUANT_AGENT_OS_* variables; the fund's own is ``OSTLEY_SQL_URL``.

Usage:
  OSTLEY_SQL_URL=sqlite:///<file> python ostley_server.py                 # serve (offline stand-in)
  OSTLEY_SQL_URL=sqlite:///<file> python ostley_server.py acceptance ostley_acceptance.toml
"""

from __future__ import annotations

import os
import sys
from contextlib import ExitStack
from pathlib import Path

SITE = Path(__file__).resolve().parent
if str(SITE) not in sys.path:
    sys.path.insert(0, str(SITE))

import ostley_tools as tools  # noqa: E402
from ostley_store import build_store, connect_source  # noqa: E402

from quant_agent_os.api.server import DEFAULT_HOST  # noqa: E402
from quant_agent_os.config import get_settings  # noqa: E402
from quant_agent_os.data import DatasetStore  # noqa: E402
from quant_agent_os.registration import FirmApp, Frame  # noqa: E402
from quant_agent_os.tools import AccessPolicy, FileAccessPolicy, PermissionPolicy  # noqa: E402
from quant_platform import Catalog, compose, serve_apps  # noqa: E402
from quant_platform.acceptance import GoldFileError, load_gold, run_acceptance  # noqa: E402

INSTRUCTIONS = (
    "Ostley's tools answer liability-driven investment questions for the pension scheme: "
    "liability PV and sensitivities, hedge ratios, funded status, collateral headroom, and "
    "cash-flow matching. Pass curves, cash flows, and positions as dataset references from "
    "list_datasets (curve_nominal, curve_real, liability_cf, gilt_cf, gilt_positions, "
    "swap_positions, collateral, valuations_latest). Dates are month-ends for curves. Report "
    "numbers as computed, in GBP millions."
)


def build_app() -> FirmApp:
    """Return Ostley's app: every fund-specific tool, with its convention stated."""
    app = FirmApp("ostley", instructions=INSTRUCTIONS, prefix=True)
    app.expose(
        tools.liability_risk,
        cashflows=Frame,
        nominal=Frame,
        real=Frame,
        convention="PV from nominal (fixed) and real (linked) zero curves; PV01 both +1bp; "
        "IE01 real -1bp; flows on or before the date are excluded",
    )
    app.expose(
        tools.hedge_ratios,
        cashflows=Frame,
        gilt_cf=Frame,
        gilt_positions=Frame,
        swap_positions=Frame,
        nominal=Frame,
        real=Frame,
        convention="(gilt PV01 + swap PV01) / liability PV01; ILG IE01 / liability IE01",
    )
    app.expose(
        tools.funded_status,
        valuations=Frame,
        convention="assets / liabilities at each valuation date, on the vintage passed",
    )
    app.expose(
        tools.collateral_headroom,
        swap_positions=Frame,
        nominal=Frame,
        collateral=Frame,
        convention="cash held + net change in receiver swap MTM under a parallel rise; no margin",
    )
    app.expose(
        tools.cashflow_match,
        cashflows=Frame,
        gilt_cf=Frame,
        gilt_positions=Frame,
        nominal=Frame,
        real=Frame,
        convention="nominal assets less nominal liabilities by calendar year; linked amounts "
        "indexed by breakeven",
    )
    return app


def build_catalog(
    store: DatasetStore,
    policy: PermissionPolicy,
    access: AccessPolicy | None = None,
) -> Catalog:
    """Return what Ostley serves, as `compose` assembles it."""
    return compose(policy=policy, datasets=store, access=access, apps=[build_app()])


def serve() -> None:
    """Serve until interrupted, on ``OSTLEY_HOST``:``OSTLEY_PORT`` (loopback, 8000 by default)."""
    settings = get_settings()
    access = FileAccessPolicy(settings.access_file) if settings.access_file else None
    with ExitStack():
        serve_apps(
            [build_app()],
            datasets=build_store(connect_source()),
            access=access,
            host=os.environ.get("OSTLEY_HOST", DEFAULT_HOST),
            port=int(os.environ.get("OSTLEY_PORT", "8000")),
        )


def acceptance(cases: Path) -> int:
    """Run the agreed cases as the operator; return 0 if all pass, 1 if any fails, 2 if unread."""
    try:
        gold, digest = load_gold(cases)
    except GoldFileError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    access = FileAccessPolicy(SITE.parent / "facility" / "access.toml")
    catalog = build_catalog(build_store(connect_source()), get_settings().policy(), access)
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
