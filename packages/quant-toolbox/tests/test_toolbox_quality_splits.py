"""Splits on returns: `split_like` names a bar whose growth is a split's size and an outlier, and
`adjust_split` sets it to its split-adjusted return. Known answers: -0.5115 at a 2-for-1 is
-0.0230, and +9.05 at a 1-for-10 reverse split is +0.005.

The tests that need pandas skip without it.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from quant_toolbox.quality import QualityError
from quant_toolbox.quality import frame as qf
from quant_toolbox.quality._checks import split_factor
from quant_toolbox.quality._model import QualityConfig


def pandas() -> object:
    """pandas, or a skip when the test environment has none."""
    return pytest.importorskip("pandas")


def frame_of(values: np.ndarray, names: tuple[str, ...] = ("AAA000", "BBB000")) -> object:
    pd = pandas()
    index = pd.bdate_range("2023-01-02", periods=len(values))
    data = pd.DataFrame(values, index=index, columns=list(names))
    data.attrs["name"] = "fund"
    return data


def planted(bars: dict[tuple[int, int], float], seed: int = 3) -> np.ndarray:
    """Sixty rows of normal 1% returns, with the given (row, column) bars replaced."""
    values = np.random.default_rng(seed).normal(0.0, 0.01, (60, 2))
    for (row, column), value in bars.items():
        values[row, column] = value
    return values


def split_rows(result: object, column: str) -> list[object]:
    rows = result.findings.to_dict("records")  # type: ignore[attr-defined]
    return [row for row in rows if row["check"] == "split_like" and row["column"] == column]


# --- the test -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("growth", "expected"),
    [(0.4885, (2, False)), (0.5, (2, False)), (0.3333, (3, False)), (10.05, (10, True))],
)
def test_split_factor_names_the_ratio_of_a_growth_near_a_split(
    growth: float, expected: tuple[int, bool]
) -> None:
    assert split_factor(growth, QualityConfig()) == expected


@pytest.mark.parametrize("growth", [1.0, 0.0, 0.6, 1.5, 7.0, 0.55])
def test_split_factor_is_none_for_a_growth_that_is_no_split(growth: float) -> None:
    assert split_factor(growth, QualityConfig()) is None


def test_a_two_for_one_bar_is_named_with_its_ratio_and_its_size() -> None:
    result = qf.check(frame_of(planted({(30, 0): -0.506})), "split_like")
    [row] = split_rows(result, "AAA000")
    assert row["message"].startswith(
        "AAA000 on 2023-02-13: -50.6%, the size of an unadjusted 2-for-1"
    )
    assert row["count"] == 1 and row["severity"] == "warning"


def test_a_one_for_ten_reverse_split_is_named_as_reverse() -> None:
    result = qf.check(frame_of(planted({(40, 1): 9.05})), "split_like")
    [row] = split_rows(result, "BBB000")
    assert "+905%, a 1-for-10 reverse split" in row["message"]


def test_a_split_sized_move_that_is_not_an_outlier_is_silent() -> None:
    values = np.random.default_rng(4).normal(0.0, 0.2, (60, 2))  # volatile: -50% is within reach
    values[30, 0] = -0.5
    assert split_rows(qf.check(frame_of(values), "split_like"), "AAA000") == []


def test_a_split_check_on_returns_is_no_longer_skipped() -> None:
    result = qf.check(frame_of(planted({})), "split_like")
    assert "split_like" in result.report.checked
    assert "split_like" not in result.report.skipped


def test_a_bar_that_is_not_near_a_split_ratio_is_not_named() -> None:
    result = qf.check(frame_of(planted({(30, 0): -0.2})), "split_like")
    assert split_rows(result, "AAA000") == []


# --- the fix --------------------------------------------------------------------------------


def test_adjust_split_gives_the_known_answers() -> None:
    frame = frame_of(planted({(30, 0): -0.5115, (40, 1): 9.05}))
    report = qf.check(frame, "split_like")
    fixed = qf.fix(frame, "adjust_split", on=report, allow=("semantic",))
    assert fixed.frame.iloc[30, 0] == pytest.approx(-0.0230, abs=1e-9)
    assert fixed.frame.iloc[40, 1] == pytest.approx(0.005, abs=1e-9)
    assert sorted(fixed.changes["column"]) == ["AAA000", "BBB000"]
    assert float(frame.iloc[30, 0]) == -0.5115  # the input is unchanged


def test_adjust_split_leaves_an_outlier_that_is_not_a_split_alone() -> None:
    frame = frame_of(planted({(30, 0): 0.9}))  # a fat finger, not a split: growth 1.9
    report = qf.check(frame, "outliers")
    with pytest.warns(UserWarning, match="flags no cell that adjust_split"):
        fixed = qf.fix(frame, "adjust_split", on=report, allow=("semantic",))
    assert fixed.changes.empty


def test_adjust_split_only_touches_the_cells_split_like_names() -> None:
    frame = frame_of(planted({(30, 0): -0.506, (50, 1): -0.52}))
    report = qf.check(frame, "split_like")
    fixed = qf.fix(frame, "adjust_split", on=report, allow=("semantic",))
    changed = set(map(tuple, np.argwhere(fixed.frame.to_numpy() != frame.to_numpy())))
    assert changed == {(30, 0), (50, 1)}  # outside the named cells, every value is as it was


def test_adjust_split_is_refused_without_the_report_and_without_allow() -> None:
    frame = frame_of(planted({(30, 0): -0.5115}))
    with pytest.raises(QualityError, match=r"adjust_split needs on=, the qf\.check report"):
        qf.fix(frame, "adjust_split", allow=("semantic",))
    with pytest.raises(QualityError, match="semantic"):
        qf.fix(frame, "adjust_split", on=qf.check(frame, "split_like"))


def test_scale_still_multiplies_a_flagged_bar_as_before() -> None:
    frame = frame_of(planted({(30, 0): -0.5115}))
    report = qf.check(frame, "split_like")
    scaled = qf.fix(frame, "scale", factor=2.0, on=report, allow=("semantic",))
    assert scaled.frame.iloc[30, 0] == pytest.approx(-1.023)


def test_the_check_and_the_fix_run_through_rules_and_run(tmp_path: Path) -> None:
    rules = qf.Rules().check("split_like").fix("adjust_split").allow("semantic")
    path = tmp_path / "rules.toml"
    rules.to_toml(path)
    assert qf.Rules.from_toml(path) == rules
    applied = qf.run(frame_of(planted({(30, 0): -0.5115})), rules)
    assert [row["check"] for row in applied.report.findings.to_dict("records")] == ["split_like"]
    assert applied.fixed is not None
    assert applied.fixed.frame.iloc[30, 0] == pytest.approx(-0.0230, abs=1e-9)
