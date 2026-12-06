"""``python -m quant_toolbox.cleaning``: check a table, fix it into a versions folder, list them.

check FILE [--report check.html] [--plan plan.json]
fix FILE --into FOLDER [--plan plan.json] [--note TEXT]
history FOLDER
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from quant_toolbox.cleaning._check import check, load_plan
from quant_toolbox.cleaning._table import CleaningError
from quant_toolbox.cleaning._versions import Versions


def main(argv: list[str] | None = None) -> int:
    """Run one command and return its exit code: 0 clean, 1 issues with errors, 2 refused."""
    parser = argparse.ArgumentParser(
        prog="python -m quant_toolbox.cleaning",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    checking = commands.add_parser("check", help="profile a .csv or .json file and list its issues")
    checking.add_argument("file", type=Path)
    checking.add_argument(
        "--report", type=Path, help="write the analysis report (.html, .md, .pdf, .xlsx, .json)"
    )
    checking.add_argument("--plan", type=Path, help="write the suggested plan as JSON, to edit")
    fixing = commands.add_parser("fix", help="apply a plan; the original and each version are kept")
    fixing.add_argument("file", type=Path)
    fixing.add_argument("--into", type=Path, required=True, help="the versions folder")
    fixing.add_argument(
        "--plan", type=Path, help="a plan from check --plan (default: the suggested one)"
    )
    fixing.add_argument("--note", default="", help="why this version exists")
    listing = commands.add_parser("history", help="list the versions in a folder")
    listing.add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            found = check(args.file)
            print(f"{found.source}: {found.rows} rows, {len(found.columns)} columns")
            for column in found.columns:
                print(f"  {column.name}: {column.kind}, {column.missing} missing of {column.count}")
            for issue in found.issues:
                print(f"  [{issue.severity}] {issue.message}")
            if args.report:
                from quant_toolbox.report import write_report

                print(f"Report: {write_report(found.document(), args.report)}")
            if args.plan:
                print(f"Plan: {found.save_plan(args.plan)}")
            return 1 if found.counts()["error"] else 0
        if args.command == "fix":
            versions = Versions(args.into)
            versions.start(args.file)
            plan = load_plan(args.plan) if args.plan else check(versions.read()).plan
            made = versions.commit(plan, note=args.note)
            print(f"Version {made.number}: {args.into / made.file}, {made.changes} changes")
            return 0
        for version in Versions(args.folder).history():
            parent = "" if version.parent is None else f" from v{version.parent}"
            print(
                f"v{version.number}{parent}: {version.file}, {version.changes} changes, "
                f"{version.created} {version.note}"
            )
        return 0
    except CleaningError as error:
        print(f"Refused: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
