"""`source_mismatch` on the compare core: its findings are unchanged on every scenario, and it names
the cause `compare` would name when one explains the mismatch.

``source_mismatch_baseline.json`` holds the `source_mismatch` findings of every `quality.scenarios`
case as they were on main before the compare core was shared (C4 of the compare plan). The test
asserts they are still exactly those, message included. Rewrite it only for an intended change to
the check's wording, and say so in the changelog.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from quant_toolbox.data import Table, business_days
from quant_toolbox.quality import QualityConfig, Subject, run_checks
from quant_toolbox.quality._compare import DIFFER, EQUAL, MISSING_LEFT, cell_kinds
from quant_toolbox.quality.scenarios import SCENARIOS

BASELINE = Path(__file__).with_name("source_mismatch_baseline.json")


def test_findings_are_unchanged_on_every_scenario() -> None:
    recorded = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert sorted(recorded) == sorted(SCENARIOS)
    for name, scenario in sorted(SCENARIOS.items()):
        report = scenario.run(QualityConfig())
        found = [
            finding.to_dict() for finding in report.findings if finding.check == "source_mismatch"
        ]
        assert found == recorded[name], f"source_mismatch changed on scenario {name}"


def _pair(scale: float = 1.0) -> Subject:
    """A subject and a reference over 60 business days: the reference is the subject, scaled."""
    days = business_days(60)
    rng = np.random.default_rng(7)
    returns = rng.normal(0.0, 0.01, size=(60, 2))
    reference = Table(list(days), ["A", "B"], returns * scale)
    return Subject("pair", days, ["A", "B"], returns, reference=reference)


def _sentences(subject: Subject) -> dict[str, str]:
    report = run_checks(subject, config=QualityConfig(), checks=["source_mismatch"])
    return {finding.column: finding.message for finding in report.findings}


def test_a_scaled_source_names_the_scale_as_its_cause() -> None:
    sentences = _sentences(_pair(scale=100.0))
    assert set(sentences) == {"A", "B"}
    assert all("Named cause:" in message for message in sentences.values())
    assert all("differs from the reference source" in message for message in sentences.values())


def test_a_source_that_differs_by_noise_names_no_cause() -> None:
    days = business_days(60)
    rng = np.random.default_rng(3)
    returns = rng.normal(0.0, 0.01, size=(60, 2))
    other = returns.copy()
    other[10:13, 0] += 0.01  # three dates: too few for any cause to explain half of A
    subject = Subject(
        "pair", days, ["A", "B"], returns, reference=Table(list(days), ["A", "B"], other)
    )
    sentences = _sentences(subject)
    assert set(sentences) == {"A"}
    assert "Named cause" not in sentences["A"]


def test_cell_kinds_follow_the_compare_rule() -> None:
    nan = float("nan")
    left = np.array([1.0, nan, nan, 2.0, 3.0])
    right = np.array([1.0 + 1e-9, nan, 4.0, nan, 3.5])
    kinds = list(cell_kinds(left, right, atol=1e-6, rtol=0.0))
    assert kinds == [EQUAL, EQUAL, MISSING_LEFT, "missing_right", DIFFER]


def test_non_finite_values_are_classified_the_same_on_both_paths() -> None:
    """One equality rule for `compare` and `source_mismatch`: an infinity equals nothing (not even
    the same infinity), and a blank equals a blank. Known answers on both paths."""
    pytest.importorskip("pandas")
    import pandas as pd

    from quant_toolbox.quality import frame as qf

    inf = float("inf")
    nan = float("nan")
    mine = [inf, inf, inf, nan, 1.0]
    theirs = [inf, -inf, 1.0, nan, inf]
    expected = [DIFFER, DIFFER, DIFFER, EQUAL, DIFFER]

    # The core rule itself.
    assert list(cell_kinds(np.array(mine), np.array(theirs), atol=1e-6, rtol=0.0)) == expected

    # The source_mismatch path: a break on every date but the blank pair, which is equal.
    days = business_days(5)
    subject = Subject(
        "infinities",
        days,
        ["A"],
        np.array(mine).reshape(-1, 1),
        reference=Table(list(days), ["A"], np.array(theirs).reshape(-1, 1)),
    )
    report = run_checks(subject, config=QualityConfig(), checks=["source_mismatch"])
    (finding,) = report.findings
    assert finding.count == 4
    assert finding.dates == tuple(days[index] for index in (0, 1, 2, 4))

    # The qf.compare path: the same cells, classified by the same rule.
    index = pd.DatetimeIndex(days)
    left = pd.DataFrame({"A": mine}, index=index)
    right = pd.DataFrame({"A": theirs}, index=index)
    kinds = list(qf.compare(left, right).kinds["A"])
    assert kinds == expected
