"""Stale runs: the run that is stale scales with the frequency (5 daily, 4 weekly, 3 monthly and
quarterly, from `stale_run`), and `stale_to_missing` blanks a flagged run's cells on their own
asset only. The tests that need pandas skip without it.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from quant_toolbox.quality import QualityConfig, QualityError
from quant_toolbox.quality import frame as qf
from quant_toolbox.quality._checks import _stale_threshold


def pandas() -> object:
    """pandas, or a skip when the test environment has none."""
    return pytest.importorskip("pandas")


def returns_on(index_kind: str, run: int, seed: int = 8) -> object:
    """Two assets on a frequency; the first has ``run`` exact zeros in a row from period 20."""
    pd = pandas()
    if index_kind == "daily":
        index = pd.bdate_range("2020-01-01", periods=300)
    elif index_kind == "weekly":
        index = pd.date_range("2020-01-03", periods=300, freq="W-FRI")
    elif index_kind == "monthly":
        index = pd.date_range("2000-01-31", periods=300, freq="ME")
    else:
        index = pd.date_range("2000-03-31", periods=300, freq="QE")
    values = np.random.default_rng(seed).normal(0.0, 0.01, (300, 2))
    values[20 : 20 + run, 0] = 0.0
    frame = pd.DataFrame(values, index=index, columns=["AAA000", "BBB000"])
    frame.attrs["name"] = "fund"
    return frame


def stale_on_first(frame: object, **config: int) -> list[object]:
    result = qf.check(frame, "stale_values", **config)  # type: ignore[arg-type]
    rows = result.findings.to_dict("records")  # type: ignore[attr-defined]
    return [row for row in rows if row["column"] == "AAA000"]


# --- the threshold by frequency -------------------------------------------------------------


@pytest.mark.parametrize(
    ("periods", "expected"),
    [(252, 5), (52, 4), (12, 3), (4, 3), (None, 5)],
)
def test_the_stale_run_is_the_daily_value_less_one_weekly_and_two_monthly_or_quarterly(
    periods: int | None, expected: int
) -> None:
    assert _stale_threshold(QualityConfig(), periods) == expected


def test_the_threshold_follows_a_configured_daily_value() -> None:
    config = QualityConfig(stale_run=7)
    assert (_stale_threshold(config, 252), _stale_threshold(config, 52)) == (7, 6)
    assert _stale_threshold(config, 12) == 5


@pytest.mark.parametrize(
    ("kind", "run", "named"),
    [
        ("monthly", 3, True),
        ("monthly", 2, False),
        ("quarterly", 3, True),
        ("weekly", 3, False),
        ("weekly", 4, True),
        ("daily", 4, False),
        ("daily", 5, True),
    ],
)
def test_a_run_is_stale_at_its_frequency_and_not_before(kind: str, run: int, named: bool) -> None:
    rows = stale_on_first(returns_on(kind, run))
    assert bool(rows) is named
    if named:
        assert rows[0]["count"] == run and rows[0]["check"] == "stale_values"


def test_a_monthly_run_of_three_is_named_with_the_stale_text() -> None:
    [row] = stale_on_first(returns_on("monthly", 3))
    assert "AAA000 has 3 zero returns in a row" in row["message"]


# --- stale_to_missing -------------------------------------------------------------------------


def test_stale_to_missing_blanks_the_run_on_its_asset_only() -> None:
    frame = returns_on("daily", 6)
    report = qf.check(frame, "stale_values")
    fixed = qf.fix(frame, "stale_to_missing", on=report, allow=("lossy",))
    assert set(fixed.changes["column"]) == {"AAA000"}
    assert len(fixed.changes) == 6
    assert int(fixed.frame["AAA000"].isna().sum()) == 6
    assert fixed.dropped == 0 and len(fixed.frame) == len(frame)  # no date is dropped
    assert fixed.frame["BBB000"].equals(frame["BBB000"])  # the other asset is untouched
    assert float(frame["AAA000"].iloc[20]) == 0.0  # the input frame is unchanged


def test_stale_to_missing_is_refused_without_the_report() -> None:
    with pytest.raises(QualityError, match=r"stale_to_missing needs on=, the qf\.check report"):
        qf.fix(returns_on("daily", 6), "stale_to_missing", allow=("lossy",))


def test_stale_to_missing_is_lossy_and_refused_until_allowed() -> None:
    frame = returns_on("daily", 6)
    report = qf.check(frame, "stale_values")
    with pytest.raises(QualityError, match="lossy"):
        qf.fix(frame, "stale_to_missing", on=report)


def test_stale_to_missing_with_no_stale_run_warns_and_changes_nothing() -> None:
    frame = returns_on("daily", 2)
    report = qf.check(frame, "stale_values")
    with pytest.warns(UserWarning, match="flags no cell that stale_to_missing"):
        fixed = qf.fix(frame, "stale_to_missing", on=report, allow=("lossy",))
    assert fixed.changes.empty


def test_stale_to_missing_runs_through_rules_and_run(tmp_path: Path) -> None:
    frame = returns_on("monthly", 3)
    rules = qf.Rules().check("stale_values").fix("stale_to_missing").allow("lossy")
    path = tmp_path / "rules.toml"
    rules.to_toml(path)
    assert qf.Rules.from_toml(path) == rules
    applied = qf.run(frame, rules)
    assert applied.fixed is not None
    assert int(applied.fixed.frame["AAA000"].isna().sum()) == 3
