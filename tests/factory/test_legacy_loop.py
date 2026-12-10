"""The conversion loop (decision 0042): check, status, questions, approval, checkpoints, restore."""

import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from quant_app_factory.application import legacy_loop
from quant_app_factory.application.legacy import scan, wrap
from quant_app_factory.domain.legacy import LegacyError
from quant_app_factory.domain.legacy_loop import (
    DECISIONS_TEST,
    STALL_ROUNDS,
    LoopState,
    Round,
    audit,
    find_todos,
    next_action,
)
from quant_app_factory.infrastructure.legacy_files import write_inventory
from quant_app_factory.infrastructure.legacy_state import reason
from quant_platform.cli import app as cli

FIXTURE = Path(__file__).parent / "legacy" / "firm_legacy"


@pytest.fixture
def draft(tmp_path: Path) -> Path:
    """The fixture package wrapped as the developer would, without its database module."""
    inventory = tmp_path / "legacy.toml"
    write_inventory(scan(FIXTURE), inventory)
    text = inventory.read_text()
    inventory.write_text(
        text.replace(
            'include = true\nname = "daily_prices"', 'include = false\nname = "daily_prices"'
        )
    )
    out = tmp_path / "legacy_tools"
    wrap(inventory, out)
    return out


def _decide_all(draft: Path) -> None:
    for path in draft.rglob("*.py"):
        path.write_text(path.read_text().replace("TODO", "DONE"))


def test_the_first_check_names_the_tools_keeps_a_checkpoint_and_says_what_is_next(
    draft: Path,
) -> None:
    before = legacy_loop.status(draft)
    assert before.state.last is None and "qaos legacy check" in before.next

    report = legacy_loop.check(draft)

    last = report.state.last
    assert last is not None and last.number == 1
    assert len(last.passed) == 8 and set(last.failed) == {DECISIONS_TEST}
    assert "open decisions" in last.failed[DECISIONS_TEST]
    assert report.checkpoint is not None and report.checkpoint.label == "first round"
    assert (draft / last.log).is_file()
    # Every tool passes, so the next step is the developer's questions, not a fix.
    assert report.audit.open and report.next.startswith(
        f"Ask the developer {len(report.audit.open)}"
    )
    assert not report.done


def test_a_question_is_approved_applied_and_then_closed(draft: Path) -> None:
    legacy_loop.check(draft)
    question = legacy_loop.questions(draft)[0]

    approval = legacy_loop.approve(draft, question.key, "annualize with 252", by="dev")

    report = legacy_loop.status(draft)
    assert approval.key not in {todo.key for todo in report.audit.open}
    assert [item.key for item in report.audit.unapplied] == [question.key]
    path = draft / question.file
    lines = path.read_text().splitlines()
    lines[question.line - 1] = lines[question.line - 1].replace("TODO(", "DONE(")
    path.write_text("\n".join(lines) + "\n")
    assert legacy_loop.status(draft).audit.unapplied == []


def test_a_question_removed_without_approval_is_caught(draft: Path) -> None:
    legacy_loop.check(draft)
    question = legacy_loop.questions(draft)[0]
    path = draft / question.file
    lines = path.read_text().splitlines()
    lines[question.line - 1] = lines[question.line - 1].replace("TODO(", "DONE(")
    path.write_text("\n".join(lines) + "\n")

    report = legacy_loop.status(draft)

    assert len(report.audit.unapproved) == 1 and question.text in report.audit.unapproved[0]
    assert "removed without approval" in report.next


def test_an_unknown_or_empty_approval_is_refused(draft: Path) -> None:
    legacy_loop.check(draft)
    key = legacy_loop.questions(draft)[0].key
    with pytest.raises(LegacyError, match="No open question zzzzzz"):
        legacy_loop.approve(draft, "zzzzzz", "yes", by="dev")
    with pytest.raises(LegacyError, match="needs the answer itself"):
        legacy_loop.approve(draft, key, "  ", by="dev")


def test_a_change_that_breaks_a_tool_is_named_and_restore_brings_the_draft_back(
    draft: Path,
) -> None:
    legacy_loop.check(draft)
    facades = draft / "facades.py"
    good = facades.read_text()
    facades.write_text(good.replace("result = legacy_momentum(", "result = legacy_momentum_gone("))

    report = legacy_loop.check(draft)

    assert report.change is not None and report.change.broke == ["momentum"]
    why = report.state.rounds[-1].failed["momentum"]
    assert why.startswith("NameError") and "legacy_momentum_gone" in why, why
    assert report.checkpoint is None  # worse, so nothing is kept
    assert report.next.startswith(f"Fix {report.change.broke[0]}:")
    chosen, kept, added = legacy_loop.restore(draft, 1)
    assert (chosen.number, kept.number, added) == (1, 2, [])
    assert facades.read_text() == good


def test_decisions_made_without_the_developer_keep_the_loop_open(draft: Path) -> None:
    legacy_loop.check(draft)
    _decide_all(draft)

    report = legacy_loop.check(draft)

    assert report.state.rounds[-1].clean and not report.done
    assert len(report.audit.unapproved) == len(legacy_loop.status(draft).state.asked)
    assert "removed without approval" in report.next


def test_the_loop_ends_when_every_tool_passes_and_every_decision_is_approved(
    draft: Path,
) -> None:
    legacy_loop.check(draft)
    for question in legacy_loop.questions(draft):
        legacy_loop.approve(draft, question.key, "as the code does", by="dev")
    _decide_all(draft)

    report = legacy_loop.check(draft)

    assert report.done and report.next.startswith("Done")
    assert report.checkpoint is not None  # fewer TODOs is better


def test_the_same_failure_three_rounds_running_is_a_stall() -> None:
    def failing(number: int) -> Round:
        return Round(number, "t", (), {"momentum": "ValueError: x"}, 0, 0, 1)

    state = LoopState(rounds=[failing(n) for n in range(1, STALL_ROUNDS + 1)])

    found = audit([], state)
    assert next_action(state, [], found, "d").startswith(
        f"The same 1 failure(s) for {STALL_ROUNDS}"
    )
    state.rounds[-1] = Round(3, "t", (), {"momentum": "ValueError: y"}, 0, 0, 1)
    assert next_action(state, [], found, "d").startswith("Fix momentum: ValueError: y")


def test_todo_ids_survive_edits_elsewhere_in_the_file() -> None:
    before = find_todos({"f.py": "x = 1\n# TODO(unit): returns in percent?\n"})
    after = find_todos({"f.py": "x = 1\ny = 2\nz = 3\n# TODO(unit): returns in percent?\n"})

    assert before[0].key == after[0].key and before[0].line != after[0].line
    assert before[0].question and not find_todos({"f.py": "# TODO(type): int"})[0].question


def test_the_cli_refuses_an_approval_from_a_program(draft: Path) -> None:
    legacy_loop.check(draft)
    key = legacy_loop.questions(draft)[0].key

    result = CliRunner().invoke(cli, ["legacy", "approve", str(draft), key, "--answer", "yes"])

    assert result.exit_code == 1
    assert "given at a terminal, not by a program" in result.output
    assert legacy_loop.status(draft).state.approvals == {}


def test_check_prints_a_few_lines_where_pytest_prints_pages(draft: Path) -> None:
    """The point of the loop for an agent: a round costs a few hundred bytes, not the test log."""
    raw = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "test_tools.py"],
        cwd=draft,
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )

    result = CliRunner().invoke(cli, ["legacy", "check", str(draft)])

    assert result.exit_code == 0, result.output  # nothing broken; decisions are left
    lines = result.output.strip().splitlines()
    assert lines[0].startswith("Round 1: 8 passed, 1 failed; ")
    assert lines[-1].startswith("Next: Ask the developer")
    assert len(result.output) * 5 < len(raw.stdout), (len(result.output), len(raw.stdout))
    status = CliRunner().invoke(cli, ["legacy", "status", str(draft), "--json"])
    assert '"next": "Ask the developer' in status.output and '"done": false' in status.output


@pytest.mark.parametrize(
    ("message", "text", "expected"),
    [
        (
            "quant_agent_os.tools.contracts.ToolContractError: Tool 'm' failed with an internal "
            "error (call 1). [NameError: name 'f' is not defined]",
            "",
            "NameError: name 'f' is not defined",
        ),
        (
            "collection failure",
            "test_tools.py:25: in <module>\nE   RuntimeError: needs the database",
            "RuntimeError: needs the database",
        ),
        ("assert 1 == 2\nValueError: no data", "", "ValueError: no data"),
        ("", "", "failed"),
    ],
)
def test_a_failure_is_reduced_to_the_line_that_says_why(
    message: str, text: str, expected: str
) -> None:
    assert reason(message, text) == expected
