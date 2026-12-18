"""The hub's check of each built-in pack, run before the tag: every profile's lifecycle.

pytemplate-hub lists a pack only when `pytemplate pack check --lifecycle` passes on its mirror: each
profile rendered with its default answers and once with each optional component, then its uv sync,
ruff, mypy, and pytest run. Run the same check on the release candidate, before the tag, so a pack's
bug is found before its mirror is published. Before the tag exists, a pack's default source names a
tag that is not there yet, so each pack is checked as a copy whose default source is `--source`, the
pushed release-candidate branch:

    uv run python scripts/pack_lifecycle.py --source git+https://github.com/yuxuzi/quant-agent-os@release/X.Y.Z-prep

It needs the network (uv sync installs from `--source`) and runs the packs' code, so it is opt-in,
never part of CI. It exits 1 when any pack has an error.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

from pytemplate import api

from quant_app_factory.domain.planner import BUILT_IN_PACKS

SOURCE_DEFAULT = re.compile(
    r"^(\s*default: )git\+https://github\.com/yuxuzi/quant-agent-os@\S+$", re.M
)


def pinned_copy(pack: Path, source: str, into: Path) -> Path:
    """Copy PACK into INTO with its `quant_agent_os_source` default replaced by SOURCE."""
    copy = into / pack.name
    shutil.copytree(pack, copy)
    questions = copy / "questions.yml"
    text, count = SOURCE_DEFAULT.subn(
        lambda match: match.group(1) + source, questions.read_text("utf-8")
    )
    if count != 1:
        raise SystemExit(f"{pack.name}: expected one quant-agent-os source default, found {count}")
    questions.write_text(text, "utf-8")
    return copy


def main(argv: list[str] | None = None) -> int:
    """Check each named built-in pack's lifecycle against SOURCE; print and count the errors."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", required=True, help="git+https://...@BRANCH, or a tag")
    parser.add_argument("packs", nargs="*", default=sorted(BUILT_IN_PACKS), help="built-in packs")
    args = parser.parse_args(argv)

    failed = 0
    with tempfile.TemporaryDirectory(prefix="qaos-pack-lifecycle-") as scratch:
        for name in args.packs:
            report = api.check_pack(
                pinned_copy(BUILT_IN_PACKS[name], args.source, Path(scratch)), lifecycle=True
            )
            print(f"{'ok  ' if report.ok else 'FAIL'} {name} {report.pack_version}")
            for problem in report.problems:
                print(f"     {problem}")
            failed += not report.ok
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
