"""The conversion loop's state: rounds of the contract test, open decisions, and what to do next.

`qaos legacy check` runs the drafted contract test once and records a `Round`; `status` reads the
state without running anything. Both print what changed and one next action, so a coding agent
reads a few lines per round instead of the whole test output (decision 0042).

Decisions that belong to the developer (`QUESTION_KINDS`) become numbered questions. Only the
developer approves one, at a terminal; the loop then checks that each approved answer was applied
(its TODO is gone) and that no such TODO disappeared without an approval.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

# TODO kinds that are the developer's to decide: never the agent's (the quant-legacy skill).
QUESTION_KINDS = ("convention", "unit", "config", "review")
STALL_ROUNDS = 3  # the same failures this many rounds in a row is a stall
# The generated test that fails while any TODO is open: decisions, not a bug to fix.
DECISIONS_TEST = "test_no_decision_is_left_open"
MARKER = re.compile(r"TODO\((?P<kind>[a-z]+)\):?\s*(?P<text>.*)")


@dataclass(frozen=True)
class Todo:
    """One open ``TODO(kind)`` in a drafted file: its text, and the whole line it sits on."""

    file: str
    line: int
    kind: str
    text: str
    context: str  # the stripped line, which names the parameter or function the TODO is about
    occurrence: int = 0  # how many identical lines come before it in the file

    @property
    def key(self) -> str:
        """A short id that survives edits elsewhere in the file: the file, the line's text, and
        which of several identical lines it is."""
        source = f"{self.file}\0{self.context}\0{self.occurrence}"
        return hashlib.sha256(source.encode()).hexdigest()[:6]

    @property
    def question(self) -> bool:
        """Whether this is the developer's decision, asked and approved, not the agent's."""
        return self.kind in QUESTION_KINDS


def find_todos(files: dict[str, str]) -> list[Todo]:
    """Every ``TODO(kind)`` in ``files`` (name to text), in file and line order."""
    found = []
    for name in sorted(files):
        seen: dict[str, int] = {}
        for number, line in enumerate(files[name].splitlines(), 1):
            match = MARKER.search(line)
            if match:
                context = line.strip()
                text = match["text"].strip().rstrip('"').rstrip("'").strip()
                found.append(Todo(name, number, match["kind"], text, context, seen.get(context, 0)))
                seen[context] = seen.get(context, 0) + 1
    return found


@dataclass(frozen=True)
class Round:
    """One run of the contract test: which tools pass, the first line of each failure."""

    number: int
    at: str
    passed: tuple[str, ...]
    failed: dict[str, str]
    todos: int
    questions: int
    exit_code: int | None
    timed_out: bool = False
    log: str = ""

    @property
    def clean(self) -> bool:
        """Every test passed, and nothing failed to run."""
        return not self.failed and not self.timed_out and self.exit_code == 0

    @property
    def broken(self) -> dict[str, str]:
        """The failures that are bugs to fix: every one but the open-decisions test."""
        return {name: why for name, why in self.failed.items() if name != DECISIONS_TEST}


@dataclass
class Approval:
    """A developer's answer to one question, given at a terminal."""

    key: str
    kind: str
    text: str
    answer: str
    by: str
    at: str


@dataclass
class Checkpoint:
    """A copy of the draft's files, taken after a round or by hand."""

    number: int
    at: str
    round: int | None
    label: str
    files: list[str]


@dataclass
class LoopState:
    """Everything the loop remembers, kept in ``<draft>/.qaos-legacy/state.json``."""

    rounds: list[Round] = field(default_factory=list)
    approvals: dict[str, Approval] = field(default_factory=dict)
    checkpoints: list[Checkpoint] = field(default_factory=list)
    asked: dict[str, str] = field(default_factory=dict)  # every question seen, key to its text

    def remember(self, todos: list[Todo]) -> None:
        """Note every question in ``todos``, so one removed without approval is caught later."""
        for todo in todos:
            if todo.question:
                self.asked.setdefault(todo.key, f"{todo.file}:{todo.line} {todo.context}")

    @property
    def last(self) -> Round | None:
        """The latest round, or None before the first check."""
        return self.rounds[-1] if self.rounds else None


@dataclass(frozen=True)
class Delta:
    """What changed between two rounds."""

    fixed: list[str]
    broke: list[str]
    still: list[str]
    todos: int  # change in open TODOs, negative when some were decided


def delta(before: Round | None, after: Round) -> Delta:
    """The tools fixed, broken, and still failing since ``before``; nothing before the first."""
    if before is None:
        return Delta([], [], sorted(after.broken), 0)
    old, new = set(before.broken), set(after.broken)
    return Delta(
        fixed=sorted(old - new),
        broke=sorted(new - old),
        still=sorted(new & old),
        todos=after.todos - before.todos,
    )


def stalled(rounds: list[Round]) -> bool:
    """Whether the last `STALL_ROUNDS` rounds failed in exactly the same way."""
    tail = rounds[-STALL_ROUNDS:]
    return (
        len(tail) == STALL_ROUNDS
        and bool(tail[-1].broken)
        and all(item.broken == tail[-1].broken for item in tail)
    )


@dataclass(frozen=True)
class Audit:
    """Questions open, approved but not yet applied, and decided without the developer."""

    open: list[Todo]
    unapplied: list[Approval]
    unapproved: list[str]  # TODO texts of question kinds gone with no approval


def audit(todos: list[Todo], state: LoopState) -> Audit:
    """Check the developer's decisions against the code: open, approved but not applied, and
    any question the loop has seen that is gone from the code with no approval."""
    keys = {todo.key for todo in todos}
    return Audit(
        open=[todo for todo in todos if todo.question and todo.key not in state.approvals],
        unapplied=[item for key, item in state.approvals.items() if key in keys],
        unapproved=[
            text
            for key, text in state.asked.items()
            if key not in keys and key not in state.approvals
        ],
    )


def next_action(state: LoopState, todos: list[Todo], found: Audit, draft: str) -> str:
    """The one thing to do next, in the order that converges: run, fix, ask, apply, decide."""
    last = state.last
    if last is None:
        return f"Run the contract test: qaos legacy check {draft}"
    if last.timed_out:
        return "The test timed out: a tool or the service hangs. Read the round's log, then fix it."
    if last.broken:
        name, reason = next(iter(sorted(last.broken.items())))
        if stalled(state.rounds):
            back = state.checkpoints[-1].number if state.checkpoints else None
            undo = f", or go back with qaos legacy restore {draft} {back}" if back else ""
            return (
                f"The same {len(last.broken)} failure(s) for {STALL_ROUNDS} rounds: stop and ask "
                f"the developer about {name}{undo}."
            )
        return f"Fix {name}: {reason}"
    if found.unapproved:
        return (
            f"{len(found.unapproved)} developer decision(s) were removed without approval: put "
            "each TODO back and ask, or have the developer approve it."
        )
    if found.open:
        return (
            f"Ask the developer {len(found.open)} question(s): qaos legacy questions {draft}; "
            f"they answer each with qaos legacy approve {draft} ID."
        )
    if found.unapplied:
        item = found.unapplied[0]
        return f"Apply the approved answer to {item.key} ({item.answer!r}), delete its TODO, check."
    rest = [todo for todo in todos if not todo.question]
    if rest:
        todo = rest[0]
        return f"Decide {len(rest)} TODO(s), the first {todo.file}:{todo.line} TODO({todo.kind})."
    if not last.clean:
        return f"Run the contract test again: qaos legacy check {draft}"
    return "Done: every tool passes and every decision is made. Commit the draft."
