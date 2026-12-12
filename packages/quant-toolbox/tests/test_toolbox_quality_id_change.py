"""`id_change`: one asset under two ids, named as a pair. The `join_ids` fix joins them, early_end
and late_start stay silent for the pair, and `qf.Rules` and `qf.run` carry both.

The tests that need pandas skip without it.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pytest

from quant_toolbox.quality import QualityError
from quant_toolbox.quality import frame as qf
from quant_toolbox.quality._checks import id_change_message, id_change_pair


def pandas() -> object:
    """pandas, or a skip when the test environment has none."""
    return pytest.importorskip("pandas")


END_OLD = 29  # XYZ039 has values up to row 29; XYZ039N starts at row 29 + lag


def renamed(lag: int = 1, agree: bool = True) -> object:
    """Three assets. XYZ039 ends on row 29 and XYZ039N starts ``lag`` rows later.

    A lag of 1 is the next row; zero or less overlaps by 1 - lag rows, where the two columns hold
    the same values when ``agree`` and values half a unit apart when not.
    """
    pd = pandas()
    index = pd.bdate_range("2024-01-01", periods=60)
    rng = np.random.default_rng(11)
    old = rng.normal(0.0, 0.01, 60)
    new = rng.normal(0.0, 0.01, 60)
    start = END_OLD + lag
    if start <= END_OLD:
        new[start : END_OLD + 1] = old[start : END_OLD + 1] + (0.0 if agree else 0.5)
    frame = pd.DataFrame(
        {"XYZ039": old, "XYZ039N": new, "OTH001": rng.normal(0.0, 0.01, 60)}, index=index
    )
    frame.loc[index[END_OLD + 1 :], "XYZ039"] = np.nan
    frame.loc[index[:start], "XYZ039N"] = np.nan
    frame.attrs["name"] = "fund"
    return frame


def dates_of(frame: object) -> tuple[str, str]:
    """The last date of the old id and the first of the new, as the check names them."""
    index = frame.index  # type: ignore[attr-defined]
    return index[END_OLD].date().isoformat(), index[END_OLD + 1].date().isoformat()


def only(result: object, column: str, check: str) -> list[object]:
    rows = result.findings.to_dict("records")  # type: ignore[attr-defined]
    return [row for row in rows if row["column"] == column and row["check"] == check]


# --- the check -------------------------------------------------------------------------------


def test_a_column_that_ends_where_another_starts_is_named_as_one_asset() -> None:
    frame = renamed()
    last, first = dates_of(frame)
    rows = qf.check(frame, "id_change").findings.to_dict("records")  # type: ignore[attr-defined]
    assert len(rows) == 1
    row = rows[0]
    assert row["column"] == "XYZ039" and row["check"] == "id_change"
    assert row["severity"] == "warning"
    assert row["message"] == (
        f"XYZ039 ends {last} and XYZ039N starts {first}: one asset whose identifier changed? Join "
        'them with qf.fix(frame, "join_ids", on=report, allow=("semantic",)).'
    )


def test_the_pair_is_named_so_a_fix_can_read_it_back() -> None:
    message = id_change_message("XYZ039", "XYZ039N", dt.date(2024, 8, 14), dt.date(2024, 8, 15))
    assert id_change_pair(message) == ("XYZ039", "XYZ039N")
    assert id_change_pair("XYZ039 ends in 2024") is None


def test_early_end_and_late_start_stay_silent_for_the_pair() -> None:
    result = qf.check(renamed(), "early_end", "late_start", "id_change")
    assert only(result, "XYZ039", "early_end") == []
    assert only(result, "XYZ039N", "late_start") == []
    assert only(result, "XYZ039", "id_change")


def test_a_gap_of_three_periods_is_still_one_asset_and_four_is_not() -> None:
    assert only(qf.check(renamed(lag=3), "id_change"), "XYZ039", "id_change")
    assert qf.check(renamed(lag=4), "id_change").findings.empty


def test_an_overlap_of_three_periods_with_equal_values_is_one_asset() -> None:
    assert only(qf.check(renamed(lag=-2), "id_change"), "XYZ039", "id_change")


def test_an_overlap_of_four_periods_is_not_one_asset() -> None:
    assert qf.check(renamed(lag=-3), "id_change").findings.empty


def test_an_overlap_with_values_that_differ_is_not_one_asset() -> None:
    assert qf.check(renamed(lag=-1, agree=False), "id_change").findings.empty


def test_a_column_with_a_declared_lifetime_is_left_out() -> None:
    result = qf.check(renamed(), "id_change", lifetimes={"XYZ039": (None, None)})
    assert result.findings.empty


def test_the_check_runs_by_id_in_rules_and_the_rules_round_trip(tmp_path: Path) -> None:
    rules = qf.Rules().check("id_change").check("early_end").check("late_start")
    path = tmp_path / "rules.toml"
    rules.to_toml(path)
    assert qf.Rules.from_toml(path) == rules
    found = qf.run(renamed(), rules)
    assert [row["check"] for row in found.report.findings.to_dict("records")] == ["id_change"]


# --- the fix ---------------------------------------------------------------------------------


def expected_joined() -> np.ndarray:
    frame = renamed()
    old = frame["XYZ039"].to_numpy()
    new = frame["XYZ039N"].to_numpy()
    return np.where(np.isnan(old), new, old)  # type: ignore[no-any-return]


def test_join_ids_on_the_report_joins_the_pair_and_removes_the_old_column() -> None:
    frame = renamed()
    report = qf.check(frame, "id_change")
    with pytest.raises(QualityError, match="semantic"):
        qf.fix(frame, "join_ids", on=report)
    fixed = qf.fix(frame, "join_ids", on=report, allow=("semantic",))
    assert list(fixed.frame.columns) == ["XYZ039N", "OTH001"]
    np.testing.assert_allclose(fixed.frame["XYZ039N"].to_numpy(), expected_joined())
    assert list(frame.columns) == ["XYZ039", "XYZ039N", "OTH001"]  # the input is unchanged


def test_join_ids_records_each_moved_cell_under_the_new_id() -> None:
    frame = renamed()
    fixed = qf.fix(frame, "join_ids", on=qf.check(frame, "id_change"), allow=("semantic",))
    moved = fixed.changes[fixed.changes["fix"] == "join_ids"]
    assert set(moved["column"]) == {"XYZ039N"}
    assert len(moved) == END_OLD + 1  # the old id's rows, blank under the new id


def test_join_ids_takes_the_pairs_from_a_dict_of_successors() -> None:
    frame = renamed()
    fixed = qf.fix(frame, "join_ids", successors={"XYZ039": "XYZ039N"}, allow=("semantic",))
    assert list(fixed.frame.columns) == ["XYZ039N", "OTH001"]
    np.testing.assert_allclose(fixed.frame["XYZ039N"].to_numpy(), expected_joined())


def test_join_ids_follows_a_chain_into_its_last_id() -> None:
    frame = renamed()
    frame["XYZ039M"] = np.nan  # a middle id that holds nothing
    fixed = qf.fix(
        frame,
        "join_ids",
        successors={"XYZ039": "XYZ039N", "XYZ039N": "XYZ039M"},
        allow=("semantic",),
    )
    assert list(fixed.frame.columns) == ["OTH001", "XYZ039M"]
    np.testing.assert_allclose(fixed.frame["XYZ039M"].to_numpy(), expected_joined())


def test_join_ids_refuses_a_successor_that_is_not_a_column() -> None:
    with pytest.raises(QualityError, match="'NOPE', which is not a column"):
        qf.fix(renamed(), "join_ids", successors={"NOPE": "XYZ039N"}, allow=("semantic",))


def test_join_ids_needs_successors_or_the_report() -> None:
    with pytest.raises(QualityError, match="needs successors="):
        qf.fix(renamed(), "join_ids", allow=("semantic",))


def test_join_ids_refuses_a_dict_that_is_not_text() -> None:
    with pytest.raises(QualityError, match="dict of old id to new id"):
        qf.fix(renamed(), "join_ids", successors=["XYZ039", "XYZ039N"], allow=("semantic",))


def test_join_ids_with_a_report_that_names_no_pair_warns_and_changes_nothing() -> None:
    frame = renamed()
    report = qf.check(frame, "outliers")
    with pytest.warns(UserWarning, match="names no id_change pair"):
        fixed = qf.fix(frame, "join_ids", on=report, allow=("semantic",))
    assert list(fixed.frame.columns) == list(frame.columns)


def test_join_ids_refuses_a_report_that_is_not_from_check() -> None:
    with pytest.raises(QualityError, match="FrameReport"):
        qf.fix(renamed(), "join_ids", on="not a report", allow=("semantic",))


def test_join_ids_runs_through_rules_and_run_on_the_report(tmp_path: Path) -> None:
    rules = qf.Rules().check("id_change").fix("join_ids").allow("semantic")
    path = tmp_path / "rules.toml"
    rules.to_toml(path)
    loaded = qf.Rules.from_toml(path)
    assert loaded == rules
    applied = qf.run(renamed(), loaded)
    assert applied.fixed is not None
    assert list(applied.fixed.frame.columns) == ["XYZ039N", "OTH001"]
    np.testing.assert_allclose(applied.fixed.frame["XYZ039N"].to_numpy(), expected_joined())
