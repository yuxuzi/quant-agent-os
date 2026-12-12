"""`zeros_for_missing` and `zeros_to_missing`: exact zero returns that are missing values filed as
0, not market closures, rounding, or a stale run; and the lossy fix that blanks only those.

The tests that need pandas skip without it.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from quant_toolbox.quality import QualityError
from quant_toolbox.quality import frame as qf
from quant_toolbox.quality._checks import run_checks
from quant_toolbox.quality._model import Subject


def pandas() -> object:
    """pandas, or a skip when the test environment has none."""
    return pytest.importorskip("pandas")


def frame_of(values: np.ndarray, names: list[str] | None = None) -> object:
    pd = pandas()
    index = pd.bdate_range("2024-01-01", periods=len(values))
    columns = names or [f"AST{number:03d}" for number in range(values.shape[1])]
    data = pd.DataFrame(values, index=index, columns=columns)
    data.attrs["name"] = "fund"
    return data


def scattered(rows: int = 400, share: float = 0.06, seed: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """Three assets; the first has zeros on about ``share`` of the rows. Returns the values and the
    rows that hold a zero."""
    rng = np.random.default_rng(seed)
    values = rng.normal(0.0, 0.01, (rows, 3))
    hit = rng.random(rows) < share
    values[hit, 0] = 0.0
    return values, hit


def finding_for(result: object, column: str) -> list[object]:
    rows = result.findings.to_dict("records")  # type: ignore[attr-defined]
    return [row for row in rows if row["check"] == "zeros_for_missing" and row["column"] == column]


# --- the check -------------------------------------------------------------------------------


def test_scattered_zeros_are_named_on_their_dates() -> None:
    values, hit = scattered()
    frame = frame_of(values)
    [row] = finding_for(qf.check(frame, "zeros_for_missing"), "AST000")
    assert row["count"] == int(hit.sum())
    assert set(row["dates"]) == {frame.index[i].date() for i in np.flatnonzero(hit)}  # type: ignore[attr-defined]
    assert "missing value written as 0" in row["message"]


def test_a_market_closure_is_not_counted() -> None:
    values, hit = scattered()
    closure = np.arange(100, 120, 4)  # every asset is flat on these days
    values[closure, :] = 0.0
    hit[closure] = False
    frame = frame_of(values)
    rows = finding_for(qf.check(frame, "zeros_for_missing"), "AST000")
    assert rows and rows[0]["count"] == int(hit.sum())  # the closure's zeros are not named


def test_zeros_that_rounding_explains_are_silent() -> None:
    rounded = np.round(np.random.default_rng(2).normal(0.0, 0.01, (400, 1)), 2)
    assert int((rounded == 0.0).sum()) > 100  # rounding gives many zeros
    assert finding_for(qf.check(frame_of(rounded), "zeros_for_missing"), "AST000") == []


def test_one_or_two_zeros_below_the_scattered_share_are_silent() -> None:
    values = np.random.default_rng(3).normal(0.0, 0.01, (400, 3))
    values[[10, 200], 0] = 0.0  # two zeros in 400 rows: 0.5%, under the 1% share
    assert finding_for(qf.check(frame_of(values), "zeros_for_missing"), "AST000") == []


def test_a_run_as_long_as_a_stale_run_is_stale_values_not_this_check() -> None:
    values = np.random.default_rng(4).normal(0.0, 0.01, (400, 1))
    values[100:106, 0] = 0.0  # six zeros in a row: stale, not scattered
    result = qf.check(frame_of(values), "zeros_for_missing", "stale_values")
    assert finding_for(result, "AST000") == []
    assert {row["check"] for row in result.findings.to_dict("records")} == {"stale_values"}


def test_prices_do_not_have_zero_returns_to_check() -> None:
    values, _ = scattered()
    result = qf.check(frame_of(values), "zeros_for_missing", kind="prices")
    assert "zeros_for_missing" in result.report.skipped


def test_the_numpy_engine_names_the_same_zeros() -> None:
    values, hit = scattered()
    subject = Subject("fund", list(frame_of(values).index.date), ["A", "B", "C"], values)  # type: ignore[attr-defined]
    report = run_checks(subject, checks=["zeros_for_missing"])
    [finding] = report.findings
    assert finding.column == "A" and finding.count == int(hit.sum())


# --- the fix ---------------------------------------------------------------------------------


def test_zeros_to_missing_blanks_the_flagged_zeros_and_keeps_the_closure() -> None:
    values, hit = scattered()
    values[60, :] = 0.0  # a closure
    frame = frame_of(values)
    report = qf.check(frame, "zeros_for_missing")
    fixed = qf.fix(frame, "zeros_to_missing", on=report, allow=("lossy",))
    assert len(fixed.changes) == int(hit.sum()) - int(hit[60])
    assert set(fixed.changes["column"]) == {"AST000"}
    assert fixed.frame.iloc[60, 0] == 0.0  # the closure stays a return of zero
    assert int(fixed.frame.iloc[:, 0].isna().sum()) == int(hit.sum()) - int(hit[60])
    assert float(fixed.frame.iloc[:, 1:].to_numpy().sum()) == pytest.approx(
        float(frame.iloc[:, 1:].to_numpy().sum())
    )
    assert int(frame.iloc[:, 0].isna().sum()) == 0  # the input frame is unchanged


def test_zeros_to_missing_leaves_a_stale_run_alone() -> None:
    values = np.random.default_rng(5).normal(0.0, 0.01, (400, 1))
    values[100:106, 0] = 0.0
    frame = frame_of(values)
    report = qf.check(frame, "zeros_for_missing", "stale_values")
    with pytest.warns(UserWarning, match="flags no cell that zeros_to_missing"):
        fixed = qf.fix(frame, "zeros_to_missing", on=report, allow=("lossy",))
    assert fixed.changes.empty


def test_zeros_to_missing_is_refused_without_the_report() -> None:
    values, _ = scattered()
    with pytest.raises(QualityError, match=r"zeros_to_missing needs on=, the qf\.check report"):
        qf.fix(frame_of(values), "zeros_to_missing", allow=("lossy",))


def test_zeros_to_missing_is_lossy_and_refused_until_allowed() -> None:
    values, _ = scattered()
    frame = frame_of(values)
    report = qf.check(frame, "zeros_for_missing")
    with pytest.raises(QualityError, match="lossy"):
        qf.fix(frame, "zeros_to_missing", on=report)


def test_zeros_to_missing_with_a_report_that_flags_no_zero_warns() -> None:
    values = np.random.default_rng(6).normal(0.0, 0.01, (400, 2))
    frame = frame_of(values)
    report = qf.check(frame, "zeros_for_missing")
    with pytest.warns(UserWarning, match="flags no cell that zeros_to_missing"):
        fixed = qf.fix(frame, "zeros_to_missing", on=report, allow=("lossy",))
    assert fixed.changes.empty


def test_the_check_and_the_fix_run_through_rules_and_run(tmp_path: Path) -> None:
    values, hit = scattered()
    rules = qf.Rules().check("zeros_for_missing").fix("zeros_to_missing").allow("lossy")
    path = tmp_path / "rules.toml"
    rules.to_toml(path)
    assert qf.Rules.from_toml(path) == rules
    applied = qf.run(frame_of(values), rules)
    assert [row["check"] for row in applied.report.findings.to_dict("records")] == [
        "zeros_for_missing"
    ]
    assert applied.fixed is not None
    assert int(applied.fixed.frame.iloc[:, 0].isna().sum()) == int(hit.sum())
