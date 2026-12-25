"""`assert_parity`, `parity_report`, and `assert_same_events`: known answers for each diagnosis."""

from __future__ import annotations

import numpy as np
import pytest

from quant_toolbox.testing import (
    Tolerance,
    assert_parity,
    assert_same_events,
    parity_report,
)


def _panel(rows: int = 40, columns: int = 3, seed: int = 7) -> np.ndarray:
    return np.random.default_rng(seed).normal(0.0, 0.01, (rows, columns))


def test_equal_stages_pass_and_report_the_largest_gap() -> None:
    reference = {"signal": _panel(), "pnl": _panel(seed=8)[:, 0]}
    result = {name: value + 1e-15 for name, value in reference.items()}
    report = assert_parity(result, reference)
    assert report.ok
    assert report.first_failure is None
    assert [stage.stage for stage in report.stages] == ["signal", "pnl"]
    assert report.stages[0].max_abs == pytest.approx(1e-15, rel=0.5)


def test_the_first_differing_stage_names_its_first_cell() -> None:
    target = _panel()
    changed = target.copy()
    changed[12, 1] += 0.5
    report = parity_report(
        {"signal": target, "target": changed}, {"signal": target, "target": target}
    )
    failure = report.first_failure
    assert failure is not None and failure.stage == "target"
    assert failure.first == (12, 1)
    assert failure.result_value == pytest.approx(target[12, 1] + 0.5)
    assert failure.differing == 1
    assert failure.max_abs == pytest.approx(0.5)
    assert [row for row, _, _ in failure.window] == [10, 11, 12, 13, 14]


def test_a_failure_message_says_where_and_marks_downstream_stages() -> None:
    reference = {"signal": _panel(), "pnl": _panel(seed=9)}
    result = {"signal": reference["signal"] * 2.0, "pnl": reference["pnl"] + 1.0}
    with pytest.raises(AssertionError) as raised:
        assert_parity(result, reference)
    message = str(raised.value)
    assert message.startswith("Parity fails first at stage 'signal'.")
    assert "first at row 0, column 0" in message
    assert "downstream of the first failing stage" in message


@pytest.mark.parametrize(
    ("change", "words"),
    [
        (lambda x: x * 100.0, "percent"),
        (lambda x: -x, "sign"),
        (lambda x: np.vstack([np.full((1, x.shape[1]), np.nan), x[:-1]]), "lags"),
        (lambda x: x + 0.25, "result is reference + 0.25"),
    ],
    ids=["scale", "sign", "lag", "offset"],
)
def test_the_report_names_a_candidate_pattern_for_a_constant_scale_sign_lag_or_offset(
    change, words
) -> None:  # type: ignore[no-untyped-def]
    reference = np.cumsum(_panel(60, 2), axis=0) + 1.0
    report = parity_report({"weights": change(reference)}, {"weights": reference})
    failure = report.first_failure
    assert failure is not None
    assert any(words in cause for cause in failure.causes), failure.causes
    assert "candidate pattern:" in failure.text() and "looks like" not in failure.text()
    assert "left" not in failure.text() and "right" not in failure.text()


def test_noise_is_given_no_candidate_pattern() -> None:
    reference = _panel()
    report = parity_report({"pnl": reference + _panel(seed=99)}, {"pnl": reference})
    failure = report.first_failure
    assert failure is not None and failure.causes == ()
    assert "no candidate pattern explains it" in failure.text()
    assert "looks like" not in failure.text()


def test_several_candidate_patterns_are_not_called_the_cause() -> None:
    reference = np.cumsum(_panel(60, 2), axis=0) + 1.0
    result = reference.copy()
    result[:, 0] *= -1.0
    result[:, 1] += 0.25
    failure = parity_report({"w": result}, {"w": reference}).first_failure
    assert failure is not None and len(failure.causes) > 1
    assert "several candidate patterns fit; none is established as the cause" in failure.text()


def test_a_relative_tolerance_holds_on_large_values_where_an_absolute_one_cannot() -> None:
    nav = np.linspace(1e8, 2e8, 50)
    rebuilt = nav * (1 + 1e-14)  # a few units in the last place, about 1e-6 dollars
    assert not parity_report({"nav": rebuilt}, {"nav": nav}, rtol=0.0, atol=1e-12).ok
    assert parity_report({"nav": rebuilt}, {"nav": nav}).ok


def test_each_stage_can_have_its_own_tolerance() -> None:
    reference = {"signal": _panel(), "pnl": _panel(seed=3)}
    result = {"signal": reference["signal"], "pnl": reference["pnl"] + 1e-7}
    assert not parity_report(result, reference).ok
    report = parity_report(result, reference, tolerances={"pnl": Tolerance(atol=1e-6)})
    assert report.ok


def test_missing_values_match_or_are_ignored() -> None:
    reference = _panel()
    result = reference.copy()
    result[5, 0] = np.nan
    both_blank = reference.copy()
    both_blank[5, 0] = np.nan
    assert parity_report({"x": both_blank}, {"x": both_blank}).ok
    strict = parity_report({"x": result}, {"x": reference})
    assert not strict.ok and strict.stages[0].first == (5, 0)
    assert parity_report({"x": result}, {"x": reference}, missing="ignore").ok


def test_shapes_and_stages_that_do_not_line_up_fail_with_a_problem() -> None:
    report = parity_report(
        {"signal": np.zeros((3, 2)), "extra": np.zeros(3)},
        {"signal": np.zeros((4, 2)), "pnl": np.zeros(3)},
    )
    problems = {stage.stage: stage.problem for stage in report.stages}
    assert problems == {
        "signal": "shape (3, 2) differs from the reference's (4, 2)",
        "extra": "not in the reference",
        "pnl": "missing from the result",
    }


def test_labels_come_from_index_and_columns() -> None:
    pd = pytest.importorskip("pandas")
    index = pd.date_range("2026-01-01", periods=10, freq="B")
    reference = pd.DataFrame(_panel(10, 2), index=index, columns=["ES", "TY"])
    result = reference.copy()
    result.iloc[4, 1] += 1.0
    failure = parity_report({"weights": result}, {"weights": reference}).first_failure
    assert failure is not None
    assert failure.first == (index[4], "TY")


def test_bad_arguments_are_refused() -> None:
    with pytest.raises(ValueError, match="missing must be one of"):
        Tolerance(missing="skip")
    with pytest.raises(ValueError, match="not compared: nav"):
        parity_report({"pnl": np.zeros(2)}, {"pnl": np.zeros(2)}, tolerances={"nav": Tolerance()})


def test_events_compare_as_multisets() -> None:
    trades = [("2026-01-02", "ES", "buy"), ("2026-01-05", "TY", "sell")]
    assert_same_events(list(reversed(trades)), trades)
    with pytest.raises(AssertionError) as raised:
        assert_same_events(
            [*trades, trades[0]], [*trades, ("2026-01-06", "ES", "sell")], name="trades"
        )
    message = str(raised.value)
    assert message.startswith("trades: 1 missing from the result, 1 extra in it")
    assert "('2026-01-06', 'ES', 'sell')" in message
