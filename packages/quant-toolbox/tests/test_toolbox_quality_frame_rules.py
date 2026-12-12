"""`qf.Rules` and `qf.run`: the TOML round trip, each refusal, parity with check and fix, and firm
functions and pandera schemas named by the rules.

Parity: `run` gives the findings of the equivalent `check` call, and the fixes of
`fix(..., on=report, allow=...)`. The tests that need pandas skip without it; the pandera
test also needs pandera.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
import pytest

from quant_toolbox.notify import Severity
from quant_toolbox.quality import QualityError
from quant_toolbox.quality import frame as qf


def pandas() -> object:
    """pandas, or a skip when the test environment has none."""
    return pytest.importorskip("pandas")


def returns() -> object:
    """Three assets of daily returns, one planted outlier, one hole, and one repeated column."""
    pd = pandas()
    index = pd.bdate_range("2024-01-01", periods=40)
    rng = np.random.default_rng(3)
    data = pd.DataFrame(
        rng.normal(0.0, 0.01, size=(40, 3)), index=index, columns=["ABC000", "DEF000", "GHI000"]
    )
    data.iloc[10, 0] = 0.9  # a planted outlier
    data.iloc[20, 1] = np.nan  # a hole
    data.attrs["name"] = "fund"
    return data


# --- the TOML round trip ----------------------------------------------------------------------


def test_rules_round_trip_through_toml(tmp_path: Path) -> None:
    rules = (
        qf.Rules(kind="returns")
        .check("outliers", outlier_mads=8.5)  # a float
        .check("stale_values", stale_run=5)  # an int
        .check("early_end")
        .check("late_start")
        .check("my_rule", enabled=True)  # a bool, for a firm's function
        .check("constant_column")
        .severity(outliers="error", my_rule="critical")
        .fix("ffill", limit=2)
        .allow("lossy", "semantic")
    )
    path = tmp_path / "quality.toml"
    rules.to_toml(path)
    assert qf.Rules.from_toml(path) == rules
    text = path.read_text(encoding="utf-8")
    assert 'kind = "returns"' in text
    assert "outlier_mads = 8.5" in text
    assert "enabled = true" in text
    assert 'allow = ["lossy", "semantic"]' in text


def test_a_list_option_round_trips(tmp_path: Path) -> None:
    rules = qf.Rules().check("split_like", split_ratios=[2.0, 3.0, 0.5])
    path = tmp_path / "quality.toml"
    rules.to_toml(path)
    again = qf.Rules.from_toml(path)
    assert again == rules
    assert dict(again.check_steps[0].options)["split_ratios"] == (2.0, 3.0, 0.5)


def test_empty_rules_round_trip(tmp_path: Path) -> None:
    rules = qf.Rules()
    path = tmp_path / "quality.toml"
    rules.to_toml(path)
    assert qf.Rules.from_toml(path) == rules


def test_a_hand_written_file_reads(tmp_path: Path) -> None:
    path = tmp_path / "quality.toml"
    path.write_text(
        '# written by hand\nkind = "prices"\n\n[checks.nonpositive_prices]\n\n'
        '[severity]\nnonpositive_prices = "warning"\n\n[[fixes]]\nid = "ffill"\nlimit = 3\n',
        encoding="utf-8",
    )
    rules = qf.Rules.from_toml(path)
    assert rules == qf.Rules(kind="prices").check("nonpositive_prices").severity(
        nonpositive_prices="warning"
    ).fix("ffill", limit=3)


def test_from_toml_refuses_a_missing_file_with_its_path(tmp_path: Path) -> None:
    missing = tmp_path / "absent.toml"
    with pytest.raises(QualityError, match=re.escape(str(missing))):
        qf.Rules.from_toml(missing)


def test_from_toml_refuses_invalid_toml(tmp_path: Path) -> None:
    path = tmp_path / "bad.toml"
    path.write_text("kind = \n", encoding="utf-8")
    with pytest.raises(QualityError, match="is not valid TOML"):
        qf.Rules.from_toml(path)


def test_from_toml_refuses_an_unknown_top_level_key(tmp_path: Path) -> None:
    path = tmp_path / "quality.toml"
    path.write_text('kind = "returns"\nimports = ["mypkg"]\n', encoding="utf-8")
    with pytest.raises(QualityError, match="has keys imports; the keys are kind"):
        qf.Rules.from_toml(path)


# --- refusals ---------------------------------------------------------------------------------


def test_an_unknown_option_for_a_builtin_check_is_refused_by_name() -> None:
    with pytest.raises(QualityError, match="has no option not_a_knob"):
        qf.Rules().check("outliers", not_a_knob=1)


@pytest.mark.parametrize("value", [{"a": 1}, [[1.0]], None])
def test_a_value_that_is_not_a_scalar_or_list_is_refused_at_check(value: object) -> None:
    with pytest.raises(QualityError, match="must be a str, int, float, bool, or a list"):
        qf.Rules().check("outliers", outlier_mads=value)


def test_nan_is_refused_as_a_threshold() -> None:
    with pytest.raises(QualityError, match="not a number a rule can hold"):
        qf.Rules().check("outliers", outlier_mads=math.nan)


def test_a_bad_severity_lists_the_valid_levels() -> None:
    with pytest.raises(QualityError, match="the levels are info, warning, error, critical"):
        qf.Rules().severity(outliers="fatal")


def test_an_unknown_fix_lists_the_fix_ids() -> None:
    with pytest.raises(QualityError, match="the fix ids are sort_dates"):
        qf.Rules().fix("interpolate")


def test_a_fix_option_no_fix_uses_is_refused() -> None:
    with pytest.raises(QualityError, match="has no option factor"):
        qf.Rules().fix("ffill", factor=2.0)


def test_an_allow_that_names_a_fix_id_is_refused() -> None:
    with pytest.raises(QualityError, match="not a fix class"):
        qf.Rules().allow("ffill")


def test_two_checks_cannot_give_one_option_two_values() -> None:
    rules = qf.Rules().check("outliers", outlier_mads=8)
    with pytest.raises(QualityError, match="another rule gives it 8"):
        rules.check("stale_values", outlier_mads=9)


def test_a_check_named_twice_is_refused() -> None:
    with pytest.raises(QualityError, match="already in the rules"):
        qf.Rules().check("outliers").check("outliers")


def test_a_check_id_must_be_a_plain_name() -> None:
    with pytest.raises(QualityError, match="plain name"):
        qf.Rules().check("my-rule")


def test_the_builder_returns_a_new_rules_and_never_changes_the_old() -> None:
    base = qf.Rules()
    extended = base.check("outliers")
    assert base == qf.Rules()
    assert extended != base


def test_a_kind_must_be_a_known_kind() -> None:
    with pytest.raises(QualityError, match="kind must be one of"):
        qf.Rules(kind="bonds")


def test_run_takes_rules_not_a_text_file() -> None:
    pd = pandas()
    with pytest.raises(TypeError, match="run takes Rules"):
        qf.run(pd.DataFrame(), "quality.toml")  # type: ignore[arg-type]


def test_run_refuses_a_named_check_with_no_function() -> None:
    with pytest.raises(QualityError, match="my_rule"):
        qf.run(returns(), qf.Rules().check("my_rule"))


def test_run_refuses_a_supplied_function_the_rules_do_not_name() -> None:
    def unused(frame: object) -> object:
        return frame

    with pytest.raises(QualityError, match="functions names unused, which the rules do not check"):
        qf.run(returns(), qf.Rules().check("outliers"), functions={"unused": unused})


def test_run_refuses_a_function_named_like_a_builtin() -> None:
    def outliers(frame: object) -> object:
        return frame

    with pytest.raises(QualityError, match="built-in check; rename it"):
        qf.run(returns(), qf.Rules().check("outliers"), functions={"outliers": outliers})


def test_run_refuses_options_on_a_firm_function() -> None:
    def my_rule(frame: object) -> object:
        return frame

    rules = qf.Rules().check("my_rule", enabled=True)
    with pytest.raises(QualityError, match="takes no options"):
        qf.run(returns(), rules, functions={"my_rule": my_rule})


# --- parity with check and fix ----------------------------------------------------------------


def test_run_gives_the_findings_of_the_equivalent_check_call() -> None:
    frame = returns()
    rules = (
        qf.Rules()
        .check("outliers", outlier_mads=8)
        .check("early_end")
        .check("missing_values")
        .severity(outliers="error")
    )
    ran = qf.run(frame, rules)
    direct = qf.check(
        frame,
        "outliers",
        "early_end",
        "missing_values",
        outlier_mads=8,
        severity={"outliers": Severity.ERROR},
    )
    assert ran.report.report.findings == direct.report.findings
    pd = pandas()
    pd.testing.assert_frame_equal(ran.report.findings, direct.findings)
    pd.testing.assert_frame_equal(ran.report.mask, direct.mask)
    assert ran.fixed is None
    assert ran.frame is frame


def test_run_with_no_checks_runs_every_builtin_as_check_does() -> None:
    frame = returns()
    ran = qf.run(frame, qf.Rules())
    assert ran.report.report.checked == qf.check(frame).report.checked


def test_run_gives_the_fixes_of_fix_on_the_report() -> None:
    frame = returns()
    pd = pandas()
    rules = qf.Rules().check("missing_values").fix("ffill", limit=2).allow("lossy")
    ran = qf.run(frame, rules)
    report = qf.check(frame, "missing_values")
    direct = qf.fix(frame, "ffill", on=report, allow=("lossy",), limit=2)
    assert ran.fixed is not None
    pd.testing.assert_frame_equal(ran.fixed.frame, direct.frame)
    pd.testing.assert_frame_equal(ran.fixed.changes, direct.changes)
    pd.testing.assert_frame_equal(ran.frame, direct.frame)
    assert ran.fixed.applied == ("ffill",)


def test_a_lossy_fix_in_the_rules_is_refused_until_allowed() -> None:
    rules = qf.Rules().check("missing_values").fix("ffill")
    with pytest.raises(QualityError, match="off until allowed"):
        qf.run(returns(), rules)


def test_run_with_fixes_leaves_the_input_frame_unchanged() -> None:
    frame = returns()
    before = frame.copy(deep=True)
    qf.run(frame, qf.Rules().check("missing_values").fix("ffill").allow("lossy"))
    pandas().testing.assert_frame_equal(frame, before)


# --- firm functions and pandera schemas named by the rules ------------------------------------


def test_a_firm_function_runs_under_the_name_the_rules_give_it() -> None:
    def large_moves(frame: object) -> object:
        return frame.abs() > 0.5  # type: ignore[attr-defined]

    frame = returns()
    rules = qf.Rules().check("big_move").severity(big_move="error")
    ran = qf.run(frame, rules, functions={"big_move": large_moves})
    findings = ran.report.findings
    assert findings["check"].tolist() == ["big_move"]
    assert findings["severity"].tolist() == ["error"]
    assert findings["column"].tolist() == ["ABC000"]


def test_a_firm_function_is_refused_as_a_bool_frame_of_the_wrong_shape() -> None:
    def wrong(frame: object) -> object:
        return frame.iloc[:3]  # type: ignore[attr-defined]

    with pytest.raises(QualityError, match="must return a boolean DataFrame"):
        qf.run(returns(), qf.Rules().check("wrong"), functions={"wrong": wrong})


def test_a_pandera_schema_runs_by_name() -> None:
    pytest.importorskip("pandas")
    pa = pytest.importorskip("pandera.pandas")
    schema = pa.DataFrameSchema({"ABC000": pa.Column(float, pa.Check.le(0.5))}, strict=False)
    frame = returns()
    ran = qf.run(frame, qf.Rules().check("limits"), functions={"limits": schema})
    findings = ran.report.findings
    assert findings["check"].tolist() == ["limits"]
    assert findings["column"].tolist() == ["ABC000"]


def test_a_run_prints_the_report_with_its_data_then_the_fixes() -> None:
    pd = pytest.importorskip("pandas")
    index = pd.bdate_range("2024-01-01", periods=20)
    data = pd.DataFrame(
        {"A": np.linspace(0.001, 0.02, 20), "B": np.linspace(0.002, 0.03, 20)}, index=index
    )
    data.iloc[3, 0] = np.nan
    result = qf.run(data, qf.Rules().check("missing_values").fix("ffill", limit=1).allow("lossy"))
    text = str(result)

    assert "20 rows x 2 columns" in text
    assert text.rstrip().endswith("by ffill")
    assert "by ffill" in result._repr_html_()
