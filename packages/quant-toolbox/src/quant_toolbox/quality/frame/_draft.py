"""A first draft of the rules for a frame, from what `check` found (1.1 plan, loop 1).

Which fix answers which finding is decided here, in code, and so is its class. Only structural
fixes are on in a draft: they follow from the table's definition alone (sort the dates, drop a row
that repeats another exactly). A semantic fix changes what a number means and a lossy one discards
or invents values, so each is a `Proposal` with the finding as its evidence, off until a person
turns it on by adding it to the rules and allowing its class. A finding no fix answers is left as a
finding.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from quant_toolbox.quality.frame._check import FrameReport
from quant_toolbox.quality.frame._fix import FIXES
from quant_toolbox.quality.frame._rules import Rules

ANSWERS: dict[str, str] = {
    "unordered_dates": "sort_dates",
    "duplicate_dates": "drop_repeated_rows",
    "percent_units": "percent_to_decimal",
    "split_like": "adjust_split",
    "zeros_for_missing": "zeros_to_missing",
    "stale_values": "stale_to_missing",
    "missing_values": "ffill",
}
"""The fix that answers each check's finding; a check not named here has none."""


@dataclass(frozen=True)
class Proposal:
    """A fix the draft leaves off: its class, the finding it answers, and the evidence."""

    fix: str
    fix_class: str
    check: str
    column: str
    evidence: str


@dataclass(frozen=True)
class Draft:
    """Rules with the structural fixes on, and the semantic and lossy fixes proposed, off."""

    rules: Rules
    proposals: tuple[Proposal, ...]
    unanswered: tuple[str, ...]  # checks whose findings no fix answers


def draft(report: FrameReport, kind: str = "returns") -> Draft:
    """Draft rules for the frame ``report`` checked: structural fixes on, the rest proposed.

    ``kind`` is the frame's kind, as `check` was given it, and goes into the rules.
    """
    rules = Rules(kind=kind)  # type: ignore[arg-type]  # Rules refuses an unknown kind
    proposals: list[Proposal] = []
    unanswered: list[str] = []
    on: list[str] = []
    for row in _rows(report):
        check, column, message = str(row["check"]), str(row["column"] or ""), str(row["message"])
        answer = ANSWERS.get(check)
        if check == "percent_units" and "levels" in message:
            answer = None  # levels, not percentages: check the frame as prices, no fix changes it
        if answer is None:
            if check not in unanswered:
                unanswered.append(check)
            continue
        if FIXES[answer] == "structural":
            if answer not in on:
                on.append(answer)
            continue
        proposals.append(Proposal(answer, FIXES[answer], check, column, message))
    for name in sorted(on, key=_ORDER.index):
        rules = rules.fix(name)
    return Draft(rules=rules, proposals=tuple(proposals), unanswered=tuple(unanswered))


# Dates are sorted before repeated rows are compared, so two repeats apart are found together.
_ORDER = ["sort_dates", "drop_repeated_rows"]


def _rows(report: FrameReport) -> list[dict[str, Any]]:
    findings = report.findings
    records: list[dict[str, Any]] = findings.to_dict("records")
    return records
