"""Chapter 1: read a fund's files, refuse what cannot be read, clean by a plan, and check quality.

Run from the repository root (see docs/tutorials/toolbox/README.md):

    uv run python examples/toolbox-tutorial/1_data.py [FOLDER]

FOLDER defaults to ./toolbox-tutorial-out.
"""

from __future__ import annotations

import datetime as dt
import shutil
import sys
from pathlib import Path

import numpy as np

from quant_toolbox import cleaning
from quant_toolbox.data import TableError, infer_frequency, load_csv, return_notes
from quant_toolbox.quality import Subject, run_checks
from quant_toolbox.report import write_report

DATA = Path(__file__).resolve().parents[1] / "analytics-tutorials" / "data"


def main(out: Path) -> None:
    """Load, refuse, clean, and check; write the cleaning report into ``out``."""
    out.mkdir(parents=True, exist_ok=True)

    # 1. A clean file reads into a Table: dates, column names, and a numpy array.
    fund = load_csv(DATA / "flagship.csv")
    print(f"flagship: {len(fund.dates)} rows, columns {fund.columns}, values {fund.values.shape}")
    print(f"  {fund.dates[0]} to {fund.dates[-1]}, {infer_frequency(fund.dates)}")
    print(f"  notes: {return_notes(fund) or 'none'}")

    # 2. A manager's export does not: the reader names the line and does not guess.
    try:
        load_csv(DATA / "calder_returns.csv")
    except TableError as error:
        print(f"\ncalder_returns.csv refused: {error}")

    # 3. cleaning.check finds every problem at once, and proposes a plan you can read.
    found = cleaning.check(DATA / "calder_returns.csv")
    print(f"\ncheck: {found.rows} rows")
    for issue in found.issues:
        print(f"  [{issue.severity}] {issue.message}")
    print("plan:")
    for step in found.plan:
        state = "on " if step.enabled else "off"
        print(f"  {state} {step.op:<10} {step.column}: {step.reason}")
    write_report(found.document(), out / "calder-check.html")

    # 4. A person turns on the lossy step; versions keep the original and log every change.
    plan = cleaning.enable(found.plan, "keep_last", "date")
    folder = out / "calder"
    shutil.rmtree(folder, ignore_errors=True)  # a rerun starts again from the original
    versions = cleaning.Versions(folder)
    versions.start(DATA / "calder_returns.csv", note="as received")
    latest = versions.commit(plan, note="fractions, one row per month", author="tutorial")
    print(f"\nversions: {[(v.number, v.note) for v in versions.history()]}")
    for change in versions.changes(latest.number)[:3]:
        print(f"  line {change.line} {change.column}: {change.before!r} -> {change.after!r}")
    print(f"  ... {len(versions.changes(latest.number))} changes in {latest.file}")
    calder = load_csv(folder / latest.file)
    print(f"cleaned: {len(calder.dates)} months, first {calder.values[0, 0]:.4f}")

    # 5. Quality checks run on a table as it arrived: here a feed with three planted problems.
    values = fund.values.copy()
    values[100, 0] *= 100  # one day keyed in percent
    values[200:206, 0] = 0.0  # a frozen price: six zero returns
    values[300, 1] = np.nan  # a hole in the benchmark
    feed = Subject(
        "flagship feed",
        fund.dates,
        fund.columns,
        values,
        kind="returns",
        as_of=dt.date(2026, 1, 30),
        periods_per_year=252,
    )
    report = run_checks(feed)
    print(f"\nquality: {len(report.checked)} checks run, {len(report.findings)} findings")
    for finding in report.findings:
        print(f"  [{finding.check}] {finding.message}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("toolbox-tutorial-out"))
