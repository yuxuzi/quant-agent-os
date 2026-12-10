"""The conversion loop: check, see what changed, take the next step, check again (decision 0042).

Each `check` runs the drafted contract test once, records the round, keeps a checkpoint when the
draft got better, and reports what changed with one next action. `status` reports the same from
the saved state without running anything. Questions are approved only by the developer; the CLI
refuses an approval that does not come from a terminal.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from quant_app_factory.domain.legacy import LegacyError
from quant_app_factory.domain.legacy_loop import (
    Approval,
    Audit,
    Checkpoint,
    Delta,
    LoopState,
    Round,
    Todo,
    audit,
    delta,
    find_todos,
    next_action,
)
from quant_app_factory.infrastructure.legacy_state import (
    draft_files,
    home,
    load_state,
    now,
    restore_checkpoint,
    run_contract_test,
    save_state,
    take_checkpoint,
)

DEFAULT_TIMEOUT = 600.0  # seconds for one run of the contract test


@dataclass(frozen=True)
class Report:
    """The loop as it stands: the last round, what changed, the decisions, and the next step."""

    draft: Path
    state: LoopState
    todos: list[Todo]
    audit: Audit
    change: Delta | None
    checkpoint: Checkpoint | None
    next: str

    @property
    def done(self) -> bool:
        """Every test passes and nothing is left to decide."""
        last = self.state.last
        return bool(last and last.clean and not self.todos and not self.audit.unapproved)


def _report(
    draft: Path, state: LoopState, change: Delta | None, point: Checkpoint | None
) -> Report:
    todos = find_todos(draft_files(draft))
    found = audit(todos, state)
    return Report(
        draft, state, todos, found, change, point, next_action(state, todos, found, str(draft))
    )


def check(draft: Path, *, python: str | None = None, timeout: float = DEFAULT_TIMEOUT) -> Report:
    """Run the contract test once, record the round, and report what changed.

    A checkpoint is kept after the first round and whenever the draft is better than ever before
    (fewer tools failing, then fewer TODOs open), so `restore` can undo a change that made it worse.
    """
    state = load_state(draft)
    before = state.last
    todos = find_todos(draft_files(draft))
    state.remember(todos)
    number = (before.number if before else 0) + 1
    failed, passed, exit_code, timed_out, log = run_contract_test(
        draft, number, python=python, timeout=timeout
    )
    if exit_code not in (0, None) and not failed and not passed:
        failed = {"collection": "the test did not run; read the log"}
    current = Round(
        number=number,
        at=now(),
        passed=passed,
        failed=failed,
        todos=len(todos),
        questions=sum(todo.question for todo in todos),
        exit_code=exit_code,
        timed_out=timed_out,
        log=log,
    )
    # Better is fewer broken tools, then fewer open TODOs.
    best = min(((len(item.broken), item.todos) for item in state.rounds), default=None)
    score = (len(current.broken), current.todos)
    state.rounds.append(current)
    point = None
    if best is None or score < best:
        label = (
            "first round"
            if best is None
            else f"{score[0]} failing and {score[1]} TODOs, from {best[0]} and {best[1]}"
        )
        point = take_checkpoint(draft, state, label)
    save_state(draft, state)
    return _report(draft, state, delta(before, current), point)


def status(draft: Path) -> Report:
    """The loop's state, from the saved rounds and the code as it is now; runs nothing."""
    home(draft)
    return _report(draft, load_state(draft), None, None)


def questions(draft: Path) -> list[Todo]:
    """The developer's open decisions, numbered by a short id."""
    return status(draft).audit.open


def approve(draft: Path, key: str, answer: str, *, by: str) -> Approval:
    """Record the developer's answer to question ``key``; raises `LegacyError` for an unknown id.

    The caller must make sure a person gave the answer: the CLI asks at a terminal and refuses
    otherwise. Approving changes no code; the answer is applied in the code, then checked.
    """
    if not answer.strip():
        raise LegacyError("An approval needs the answer itself, such as 'annualize with 252'.")
    state = load_state(draft)
    todos = find_todos(draft_files(draft))
    state.remember(todos)
    match = [todo for todo in todos if todo.key == key and todo.question]
    if not match:
        raise LegacyError(f"No open question {key}; list them with qaos legacy questions {draft}.")
    todo = match[0]
    item = Approval(
        key, todo.kind, f"{todo.file}:{todo.line} {todo.context}", answer.strip(), by, now()
    )
    state.approvals[key] = item
    save_state(draft, state)
    return item


def checkpoint(draft: Path, label: str) -> Checkpoint:
    """Keep a copy of the draft as it is now."""
    state = load_state(draft)
    point = take_checkpoint(draft, state, label or "by hand")
    save_state(draft, state)
    return point


def restore(draft: Path, number: int) -> tuple[Checkpoint, Checkpoint, list[str]]:
    """Put checkpoint ``number``'s files back, after keeping the current draft as a checkpoint.

    Returns the checkpoint restored, the one kept first (so the restore can itself be undone),
    and files added since the checkpoint, which are left in place.
    """
    state = load_state(draft)
    chosen = next((item for item in state.checkpoints if item.number == number), None)
    if chosen is None:
        known = ", ".join(str(item.number) for item in state.checkpoints) or "none yet"
        raise LegacyError(f"No checkpoint {number}; the checkpoints are {known}.")
    kept = take_checkpoint(draft, state, f"before restoring {number}")
    added = restore_checkpoint(draft, chosen)
    save_state(draft, state)
    return chosen, kept, added
