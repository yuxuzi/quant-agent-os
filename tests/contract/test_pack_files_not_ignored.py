"""No file under the built-in packs is ignored by git.

A `.env.*` rule once dropped a template file in 1.2.0.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "src" / "quant_app_factory" / "packs"


def test_no_pack_file_is_ignored_by_git() -> None:
    git = shutil.which("git")
    if git is None or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    files = sorted(
        path.relative_to(ROOT).as_posix()
        for path in PACKS.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    )
    assert files

    # NUL-separated bytes: text mode on Windows would end each path with a carriage return.
    done = subprocess.run(
        [git, "check-ignore", "--no-index", "--stdin", "-z"],
        cwd=ROOT,
        input="\0".join(files).encode(),
        capture_output=True,
        check=False,
    )

    assert done.returncode in (0, 1), done.stderr.decode(errors="replace")
    ignored = [path for path in done.stdout.decode().split("\0") if path]
    assert not ignored, f"git ignores pack files, so they would not ship: {ignored}"
