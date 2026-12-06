"""Chapter 7: everything together as a nightly job that checks, computes, records, and notifies.

Run from the repository root (see docs/tutorials/toolbox/README.md):

    uv run python examples/toolbox-tutorial/7_nightly_job.py [FOLDER]

FOLDER defaults to ./toolbox-tutorial-out.

Run it twice: the second run gets a new folder, and the repeated quality notice is muted.
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import quant_toolbox
from quant_toolbox.audit import new_run_folder, provenance, run_name, write_json
from quant_toolbox.data import load_csv
from quant_toolbox.notify import FileChannel, LogChannel, Notifier, Severity, overdue
from quant_toolbox.performance import analyze
from quant_toolbox.quality import Subject, run_checks
from quant_toolbox.report import quality_block, tear_sheet, write_report

DATA = Path(__file__).resolve().parents[1] / "analytics-tutorials" / "data"
AS_OF = dt.date(2025, 12, 5)  # the job's business date: a week after the file's last row


def nightly(out: Path, notifier: Notifier) -> Path:
    """Check the flagship's file, analyze it, and keep every output in a new run folder."""
    fund = load_csv(DATA / "flagship.csv")
    run = new_run_folder(out / "runs", run_name("flagship"))

    # 1. Check the data before any metric reads it; tell people what was found.
    checks = run_checks(
        Subject(
            "flagship", fund.dates, fund.columns, fund.values, as_of=AS_OF, periods_per_year=252
        )
    )
    notifier.notify(checks.to_notice(source="nightly flagship", link=str(run)))

    # 2. Compute, and put the data's warnings above the numbers in the report.
    result = analyze(fund.dates, fund.column("flagship"), 252, benchmark=fund.column("benchmark"))
    sheet = tear_sheet(
        fund.dates,
        fund.column("flagship"),
        252,
        name="Flagship",
        benchmark=fund.column("benchmark"),
        sections=("headline", "equity"),
    )
    warning = quality_block(checks)
    if warning is not None:
        sheet.blocks.insert(0, warning)
    write_report(sheet, run / "tear_sheet.html")

    # 3. Record what ran: the results, the input's fingerprint, and the code's version.
    write_json(
        run / "results.json",
        {
            "analysis": result.to_dict(),
            "quality": checks.to_dict(),
            "provenance": provenance(
                version=quant_toolbox.__version__,
                where=Path(__file__).parent,
                fingerprints={"flagship.csv": fund.fingerprint()},
                as_of=AS_OF.isoformat(),
            ),
        },
    )
    return run


def main(out: Path) -> None:
    """Run the job under a guard, then the separate check that it has run recently."""
    outbox = out / "outbox" / "notices.jsonl"
    notifier = Notifier(
        [FileChannel(outbox), LogChannel()],
        minimum=Severity.WARNING,
        mute_repeats_for=dt.timedelta(hours=6),
        state=out / "state" / "notifier.json",
    )
    beat = out / "state" / "nightly.beat"
    with notifier.guard("nightly flagship", heartbeat=beat):
        run = nightly(out, notifier)
    print(f"run folder: {run}")
    print(f"files: {sorted(path.name for path in run.iterdir())}")
    lines = outbox.read_text(encoding="utf-8").splitlines() if outbox.exists() else []
    print(f"notices in the outbox: {len(lines)}")

    # A separate scheduled check: alert when the last good run is more than a day old.
    late = overdue(beat, dt.timedelta(days=1), source="nightly flagship")
    print(f"overdue: {late.subject if late else 'no, the job ran'}")

    # A failing job says so, and still raises.
    try:
        with notifier.guard("nightly flagship", heartbeat=beat):
            load_csv(DATA / "calder_returns.csv")
    except Exception as error:
        print(f"the job failed and raised {type(error).__name__}; a critical notice went out")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("toolbox-tutorial-out"))
