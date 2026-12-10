"""Files of the conversion loop: its state, its checkpoints, and one run of the contract test.

Everything lives in ``<draft>/.qaos-legacy/``: ``state.json``, a log per round, and a copy of the
draft per checkpoint. The test runs through `run_command`, so it gets a scrubbed environment and a
timeout that kills its process tree.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import xml.etree.ElementTree as ElementTree
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from quant_agent_os.runtime.runner import run_command
from quant_app_factory.domain.legacy import LegacyError
from quant_app_factory.domain.legacy_loop import Approval, Checkpoint, LoopState, Round

HOME = ".qaos-legacy"
STATE_VERSION = 1
LOG_CHARS = 200_000  # each round's log keeps this much of the test's output
SKIPPED_DIRS = frozenset({HOME, "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"})


def now() -> str:
    """The time, to the second, in UTC."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def home(draft: Path) -> Path:
    """The loop's folder in ``draft``; raises `LegacyError` when ``draft`` is not a draft."""
    if not (draft / "test_tools.py").is_file():
        raise LegacyError(
            f"{draft} has no test_tools.py; give the folder `qaos legacy wrap --out` wrote."
        )
    return draft / HOME


def load_state(draft: Path) -> LoopState:
    """The loop's state, or a new one before the first check."""
    path = home(draft) / "state.json"
    if not path.is_file():
        return LoopState()
    raw: dict[str, Any] = json.loads(path.read_text("utf-8"))
    if raw.get("version") != STATE_VERSION:
        raise LegacyError(f"{path} is version {raw.get('version')}; this qaos reads version 1.")
    return LoopState(
        rounds=[
            Round(**{**item, "passed": tuple(item["passed"])}) for item in raw.get("rounds", [])
        ],
        approvals={key: Approval(**item) for key, item in raw.get("approvals", {}).items()},
        checkpoints=[Checkpoint(**item) for item in raw.get("checkpoints", [])],
        asked=dict(raw.get("asked", {})),
    )


def save_state(draft: Path, state: LoopState) -> None:
    """Write the state, replacing the file in one step."""
    folder = home(draft)
    folder.mkdir(exist_ok=True)
    (folder / ".gitignore").write_text("rounds/\ncheckpoints/\n", "utf-8")
    payload = {
        "version": STATE_VERSION,
        "rounds": [asdict(item) for item in state.rounds],
        "approvals": {key: asdict(item) for key, item in state.approvals.items()},
        "checkpoints": [asdict(item) for item in state.checkpoints],
        "asked": state.asked,
    }
    temporary = folder / "state.json.tmp"
    temporary.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n", "utf-8")
    temporary.replace(folder / "state.json")


def draft_files(draft: Path) -> dict[str, str]:
    """The draft's Python files by relative path, without the loop's own folder or caches."""
    files = {}
    for path in sorted(draft.rglob("*.py")):
        relative = path.relative_to(draft)
        if not SKIPPED_DIRS & set(relative.parts):
            files[relative.as_posix()] = path.read_text("utf-8")
    return files


def run_contract_test(
    draft: Path, number: int, *, python: str | None, timeout: float
) -> tuple[dict[str, str], tuple[str, ...], int | None, bool, str]:
    """Run test_tools.py once; return failures, passes, exit code, timeout, and the log path.

    Each test's outcome comes from a JUnit report, so a tool that fails is named with the first
    line of its failure, and the whole output goes to the round's log, not to the caller.
    """
    rounds = home(draft) / "rounds"
    rounds.mkdir(parents=True, exist_ok=True)
    report = rounds / f"{number}.xml"
    report.unlink(missing_ok=True)
    command = [
        python or sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        f"--junitxml={report}",
        "test_tools.py",
    ]
    result = run_command(command, cwd=draft, timeout=timeout, tail_chars=LOG_CHARS)
    log = rounds / f"{number}.log"
    stopped = ", timed out" if result.timed_out else ""
    log.write_text(
        f"$ {' '.join(command)}\nexit {result.exit_code}, {result.duration_ms:.0f} ms{stopped}"
        f"\n\n{result.stdout_tail}\n{result.stderr_tail}",
        "utf-8",
    )
    failed, passed = _outcomes(report)
    return failed, passed, result.exit_code, result.timed_out, log.relative_to(draft).as_posix()


def _outcomes(report: Path) -> tuple[dict[str, str], tuple[str, ...]]:
    """Failures (test to the first line of its message) and passes, from a JUnit report."""
    if not report.is_file():
        return {}, ()
    failed: dict[str, str] = {}
    passed: list[str] = []
    for case in ElementTree.parse(report).getroot().iter("testcase"):
        name = _short(case.get("name", "?"))
        problem = case.find("failure")
        if problem is None:
            problem = case.find("error")
        if problem is None:
            if case.find("skipped") is None:
                passed.append(name)
            continue
        failed[name] = reason(problem.get("message") or "", problem.text or "")
    return failed, tuple(sorted(passed))


def _short(name: str) -> str:
    """``test_tool_meets_the_contract[momentum]`` is ``momentum``; other tests keep their name."""
    if name.startswith("test_tool_meets_the_contract[") and name.endswith("]"):
        return name[len("test_tool_meets_the_contract[") : -1]
    return name


BRACKETED = re.compile(r"\[(\w+(?:Error|Exception|Exit)\b[^\]]*)\]")
RAISED = re.compile(r"^E\s+(\w+(?:Error|Exception|Exit)\b.*)$")
PREFIX = "quant_agent_os.tools.contracts.ToolContractError: "


def reason(message: str, text: str, limit: int = 300) -> str:
    """The one line that says why a test failed, cut to ``limit`` characters.

    An internal error's exception, which the contract check puts in brackets, comes first; then
    the last exception pytest reports (an ``E`` line, as in a collection error); then the message.
    """
    every = f"{message}\n{text}"
    bracketed = BRACKETED.findall(every)
    raised = [match[1] for line in text.splitlines() if (match := RAISED.match(line.strip()))]
    lines = [line.strip() for line in message.splitlines() if line.strip()]
    first = next((line for line in lines if not line.startswith("assert ")), "")
    found = bracketed[-1] if bracketed else raised[-1] if raised else first or "failed"
    found = found.removeprefix(PREFIX)
    return found if len(found) <= limit else found[: limit - 1] + "…"


def take_checkpoint(draft: Path, state: LoopState, label: str) -> Checkpoint:
    """Copy the draft's files into a new checkpoint and record it in ``state``."""
    number = (state.checkpoints[-1].number if state.checkpoints else 0) + 1
    target = home(draft) / "checkpoints" / str(number)
    files = sorted(_copyable(draft))
    for relative in files:
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(draft / relative, destination)
    last = state.last
    point = Checkpoint(number, now(), last.number if last else None, label, files)
    state.checkpoints.append(point)
    return point


def restore_checkpoint(draft: Path, point: Checkpoint) -> list[str]:
    """Copy a checkpoint's files back over the draft; return files added since, left in place."""
    source = home(draft) / "checkpoints" / str(point.number)
    if not source.is_dir():
        raise LegacyError(f"Checkpoint {point.number}'s files are gone from {source}.")
    for relative in point.files:
        destination = draft / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / relative, destination)
    return sorted(set(_copyable(draft)) - set(point.files))


def _copyable(draft: Path) -> list[str]:
    """Every file of the draft, without the loop's folder or caches."""
    return [
        path.relative_to(draft).as_posix()
        for path in draft.rglob("*")
        if path.is_file() and not SKIPPED_DIRS & set(path.relative_to(draft).parts)
    ]
