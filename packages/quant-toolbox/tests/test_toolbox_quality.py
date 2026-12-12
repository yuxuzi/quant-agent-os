"""Data quality: every planted scenario, each check at its thresholds, skips, notices.

Known answers: each threshold is tested just under and just over its limit, with values small
enough to work out by hand. The fund's calendar is never set here, so calendar checks see none.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from typing import Any

import numpy as np
import pytest

from quant_toolbox.data import (
    Table,
    TableError,
    as_calendar,
    business_days,
    configured_calendar,
)
from quant_toolbox.notify import Severity
from quant_toolbox.quality import (
    CHECKS,
    Finding,
    Kind,
    QualityConfig,
    QualityError,
    Subject,
    check_model,
    check_restatements,
    run_checks,
)
from quant_toolbox.quality.scenarios import SCENARIOS

DAYS = business_days(80)


@pytest.fixture(autouse=True)
def no_fund_calendar() -> None:
    """The calendar checks read the fund's calendar only when one is set; none is set here."""
    assert configured_calendar() is None, "a test left a fund calendar set"


def _subject(
    values: Any,
    *,
    kind: Kind = "returns",
    columns: Sequence[str] | None = None,
    **options: Any,
) -> Subject:
    grid = np.asarray(values, dtype=np.float64)
    if grid.ndim == 1:
        grid = grid.reshape(-1, 1)
    names = tuple(columns) if columns is not None else tuple(f"C{i}" for i in range(grid.shape[1]))
    return Subject("feed", DAYS[: grid.shape[0]], names, grid, kind, **options)


def _only(check: str, subject: Subject, config: QualityConfig | None = None) -> list[Finding]:
    return list(run_checks(subject, checks=[check], config=config).findings)


def _rows(findings: Sequence[Finding]) -> list[tuple[str, tuple[Any, ...], int]]:
    return [(finding.column, finding.dates, finding.count) for finding in findings]


# Scenarios: each dataset produces exactly the findings it was planted with.


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_each_scenario_reports_exactly_its_planted_problems(name: str) -> None:
    scenario = SCENARIOS[name]
    report = scenario.run(QualityConfig())

    assert scenario.name == name
    assert {(finding.check, finding.column) for finding in report.findings} == scenario.expected


def test_there_are_at_least_twenty_scenarios() -> None:
    assert len(SCENARIOS) >= 20


def test_every_check_and_the_schema_and_restatement_checks_are_planted_somewhere() -> None:
    planted = {check for scenario in SCENARIOS.values() for check, _ in scenario.expected}

    assert set(CHECKS) | {"schema", "restatement"} <= planted


def test_the_clean_scenarios_have_no_findings_and_run_every_applicable_check() -> None:
    for name in ("clean_returns", "clean_prices", "clean_weights"):
        report = SCENARIOS[name].run(QualityConfig())

        assert report.findings == ()
        assert set(report.checked) | set(report.skipped) == set(CHECKS)


# Each check: a boundary just under and just over its threshold, and what it skips.


def test_missing_values_are_gaps_between_a_columns_first_and_last_value() -> None:
    gap = _only("missing_values", _subject([1.0, np.nan, 2.0, 3.0]))

    assert _rows(gap) == [("C0", (DAYS[1],), 1)]
    assert _only("missing_values", _subject([np.nan, 1.0, 2.0, np.nan])) == []


def test_stale_values_needs_stale_run_zero_returns_in_a_row() -> None:
    config = QualityConfig(stale_run=5)

    assert _only("stale_values", _subject([0.01, 0.0, 0.0, 0.0, 0.0, 0.02]), config) == []
    five = _only("stale_values", _subject([0.01, 0.0, 0.0, 0.0, 0.0, 0.0, 0.02]), config)
    assert _rows(five) == [("C0", tuple(DAYS[1:6]), 5)]


def test_stale_values_breaks_a_run_at_a_missing_value() -> None:
    config = QualityConfig(stale_run=5)
    broken = _subject([0.0, 0.0, np.nan, 0.0, 0.0, 0.0, 0.0])

    assert _only("stale_values", broken, config) == []


def test_stale_prices_are_equal_consecutive_prices() -> None:
    config = QualityConfig(stale_run=5)

    four = _subject([1.0, 2.0, 2.0, 2.0, 2.0, 3.0], kind="prices")
    assert _only("stale_values", four, config) == []
    five = _subject([1.0, 2.0, 2.0, 2.0, 2.0, 2.0, 3.0], kind="prices")
    assert _rows(_only("stale_values", five, config)) == [("C0", tuple(DAYS[1:6]), 5)]


def test_outliers_flag_values_more_than_outlier_mads_from_the_median() -> None:
    # Median 0 and median absolute deviation 1, so a value's score is its size.
    base = [-1.0, 1.0] * 10 + [0.0] * 3
    assert _only("outliers", _subject([*base, 10.0])) == []
    over = _only("outliers", _subject([*base, 10.5]))
    assert _rows(over) == [("C0", (DAYS[23],), 1)]
    assert over[0].severity == Severity.WARNING


def test_outliers_use_the_configured_threshold() -> None:
    base = [-1.0, 1.0] * 10 + [0.0] * 3

    assert _rows(_only("outliers", _subject([*base, 10.0]), QualityConfig(outlier_mads=9.5))) == [
        ("C0", (DAYS[23],), 1)
    ]


def test_outliers_are_not_used_with_too_few_values_or_a_zero_mad() -> None:
    nine = [-1.0, 1.0, -1.0, 1.0, -1.0, 1.0, -1.0, 1.0, 50.0]
    flat = [1.0] * 10 + [60.0]

    assert _only("outliers", _subject(nine)) == []
    assert _only("outliers", _subject(flat)) == []


def test_outliers_do_not_run_on_prices() -> None:
    base = [-1.0, 1.0] * 10 + [0.0] * 3

    report = run_checks(_subject([*base, 10.5], kind="prices"), checks=["outliers"])

    assert report.findings == () and report.skipped == ("outliers",)


def test_constant_column_needs_two_equal_finite_values() -> None:
    flat = _only("constant_column", _subject([0.01, 0.01, 0.01]))

    assert _rows(flat) == [("C0", tuple(DAYS[:3]), 3)]
    assert _only("constant_column", _subject([0.01, np.nan, 0.02])) == []
    assert _only("constant_column", _subject([0.01, np.nan, np.nan])) == []


def test_constant_column_includes_all_zero_returns() -> None:
    zeros = _only("constant_column", _subject([0.0, 0.0, 0.0]))

    assert _rows(zeros) == [("C0", tuple(DAYS[:3]), 3)]


def test_coverage_drop_flags_dates_below_the_share_of_the_median_count() -> None:
    # Median count per date is 3; 1.5 is the limit at the default 0.5.
    values = np.array([[1, 1, 1]] * 5 + [[1, 1, np.nan], [1, np.nan, np.nan]], dtype=float)
    subject = _subject(values)

    assert _rows(_only("coverage_drop", subject)) == [("", (DAYS[6],), 1)]
    just_under = _only("coverage_drop", subject, QualityConfig(coverage_drop=0.66))
    assert _rows(just_under) == [("", (DAYS[6],), 1)]
    just_over = _only("coverage_drop", subject, QualityConfig(coverage_drop=0.67))
    assert _rows(just_over) == [("", (DAYS[5], DAYS[6]), 2)]


def test_coverage_drop_needs_at_least_two_columns() -> None:
    assert _only("coverage_drop", _subject([1.0, np.nan, np.nan, 1.0])) == []


def test_nonpositive_prices_are_zero_or_below() -> None:
    at_zero = _only("nonpositive_prices", _subject([1.0, 0.0, 2.0], kind="prices"))

    assert _rows(at_zero) == [("C0", (DAYS[1],), 1)]
    assert at_zero[0].severity == Severity.ERROR
    assert _only("nonpositive_prices", _subject([1.0, 1e-9, 2.0], kind="prices")) == []
    below = _only("nonpositive_prices", _subject([1.0, -2.0, 2.0], kind="prices"))
    assert _rows(below) == [("C0", (DAYS[1],), 1)]


def test_split_like_flags_a_ratio_within_tolerance_of_a_split_ratio() -> None:
    # The tolerance is 5% of the split ratio, so 2.102 is outside it and 2.098 is inside it.
    inside = _subject([100.0, 100.0 * 2 * 1.049], kind="prices")
    outside = _subject([100.0, 100.0 * 2 * 1.051], kind="prices")

    assert _rows(_only("split_like", inside)) == [("C0", (DAYS[1],), 1)]
    assert _only("split_like", outside) == []


def test_split_like_flags_a_two_for_one_halving_and_not_a_small_move() -> None:
    assert _rows(_only("split_like", _subject([100.0, 50.0], kind="prices"))) == [
        ("C0", (DAYS[1],), 1)
    ]
    assert _only("split_like", _subject([100.0, 101.0], kind="prices")) == []


def test_split_like_does_not_compare_across_a_missing_price() -> None:
    assert _only("split_like", _subject([100.0, np.nan, 200.0], kind="prices")) == []


def test_split_like_uses_the_configured_ratios() -> None:
    config = QualityConfig(split_ratios=(1.5,))

    assert _rows(_only("split_like", _subject([100.0, 150.0], kind="prices"), config)) == [
        ("C0", (DAYS[1],), 1)
    ]


def test_leverage_limits_gross_and_net_exposure_on_each_date() -> None:
    at_limits = _subject([[1.0, -1.0], [0.6, 0.4]], kind="weights")
    assert _only("leverage", at_limits) == []

    gross = _only("leverage", _subject([[1.0, -1.01]], kind="weights"))
    assert _rows(gross) == [("", (DAYS[0],), 1)]
    assert "gross" in gross[0].message

    net = _only("leverage", _subject([[0.61, 0.4]], kind="weights"))
    assert _rows(net) == [("", (DAYS[0],), 1)]
    assert "net" in net[0].message

    both = _only("leverage", _subject([[1.5, 1.0]], kind="weights"))
    assert both[0].message.count("gross") == 1
    assert "net" in both[1].message and "gross" not in both[1].message


def test_leverage_is_not_checked_on_returns() -> None:
    report = run_checks(_subject([[1.0, 1.0]]), checks=["leverage"])

    assert report.skipped == ("leverage",)


def _reference(values: Any, columns: Sequence[str] = ("C0",)) -> Table:
    grid = np.asarray(values, dtype=np.float64)
    return Table(list(DAYS[: grid.shape[0]]), list(columns), grid)


def test_source_mismatch_compares_shared_columns_on_shared_dates() -> None:
    subject = _subject(
        [[0.01], [0.02], [0.03]],
        reference=_reference([[0.01], [0.02 + 2e-6], [0.03 + 5e-7]]),
    )

    assert _rows(_only("source_mismatch", subject)) == [("C0", (DAYS[1],), 1)]


def test_source_mismatch_counts_a_value_missing_in_one_source_as_a_difference() -> None:
    subject = _subject([[0.01], [0.02]], reference=_reference([[np.nan], [0.02]]))

    assert _rows(_only("source_mismatch", subject)) == [("C0", (DAYS[0],), 1)]


def test_source_mismatch_names_a_column_that_only_one_source_has() -> None:
    subject = _subject(
        [[0.01, 0.02], [0.02, 0.03]],
        columns=["C0", "C1"],
        reference=_reference([[0.01, 0.5], [0.02, 0.6]], columns=("C0", "C2")),
    )

    findings = _only("source_mismatch", subject)

    assert {finding.column: finding.message for finding in findings} == {
        "C1": "C1 is missing from the reference source.",
        "C2": "C2 is missing from feed.",
    }


def test_source_mismatch_is_skipped_without_a_reference() -> None:
    report = run_checks(_subject([[0.01], [0.02]]))

    assert "source_mismatch" in report.skipped
    assert "source_mismatch" not in report.checked


def test_price_return_mismatch_compares_each_return_with_the_change_in_its_prices() -> None:
    prices = Table(list(DAYS[:2]), ["C0"], np.array([[100.0], [101.0]]))

    def subject(reported: float) -> Subject:
        return Subject("feed", [DAYS[1]], ["C0"], np.array([[reported]]), prices=prices)

    assert _rows(_only("price_return_mismatch", subject(0.01 + 2e-6))) == [("C0", (DAYS[1],), 1)]
    assert _only("price_return_mismatch", subject(0.01 + 5e-7)) == []


def test_price_return_mismatch_skips_dates_missing_from_the_prices() -> None:
    prices = Table(list(DAYS[:2]), ["C0"], np.array([[100.0], [101.0]]))
    subject = Subject("feed", [DAYS[5]], ["C0"], np.array([[0.5]]), prices=prices)

    assert _only("price_return_mismatch", subject) == []


def test_price_return_mismatch_is_skipped_without_prices() -> None:
    report = run_checks(_subject([[0.01], [0.02]]))

    assert "price_return_mismatch" in report.skipped


def test_restatements_report_a_changed_value_once_per_change() -> None:
    def vintage(as_of: int, value: float, entity: str = "F") -> dict[str, Any]:
        return {"entity": entity, "date": DAYS[0], "as_of": DAYS[as_of], "value": value}

    rows = [vintage(3, 0.0100 + 1e-8), vintage(1, 0.0100), vintage(2, 0.0100 + 1e-8)]
    report = check_restatements(rows)

    assert [(f.column, f.dates, f.check) for f in report.findings] == [
        ("F", (DAYS[0],), "restatement")
    ]
    assert report.findings[0].severity == Severity.WARNING
    assert f"vintage {DAYS[1]}" in report.findings[0].message
    assert report.checked == ("restatement",)


def test_restatements_tolerate_a_change_below_the_tolerance() -> None:
    rows = [
        {"entity": "F", "date": DAYS[0], "as_of": DAYS[1], "value": 0.01},
        {"entity": "F", "date": DAYS[0], "as_of": DAYS[2], "value": 0.01 + 1e-10},
    ]

    assert check_restatements(rows).findings == ()


def test_restatements_skip_an_empty_value_instead_of_failing() -> None:
    rows = [
        {"entity": "F", "date": DAYS[0], "as_of": DAYS[1], "value": None},
        {"entity": "F", "date": DAYS[0], "as_of": DAYS[2], "value": ""},
        {"entity": "F", "date": DAYS[0], "as_of": DAYS[3], "value": 0.02},
    ]

    assert check_restatements(rows).findings == ()


def test_restatements_compare_consecutive_vintages_of_each_key() -> None:
    rows = [
        {"entity": "F", "date": DAYS[0], "as_of": DAYS[1], "value": 0.01},
        {"entity": "F", "date": DAYS[0], "as_of": DAYS[2], "value": 0.01},
        {"entity": "G", "date": DAYS[0], "as_of": DAYS[1], "value": 0.02},
        {"entity": "G", "date": DAYS[0], "as_of": DAYS[2], "value": 0.03},
    ]

    assert [finding.column for finding in check_restatements(rows).findings] == ["G"]


def test_restatements_skip_a_value_missing_in_either_vintage() -> None:
    rows = [
        {"entity": "F", "date": DAYS[0], "as_of": DAYS[1], "value": np.nan},
        {"entity": "F", "date": DAYS[0], "as_of": DAYS[2], "value": 0.01},
    ]

    assert check_restatements(rows).findings == ()


def test_restatements_refuse_rows_without_a_vintage_or_a_date_in_the_key() -> None:
    with pytest.raises(QualityError, match="as_of"):
        check_restatements([{"entity": "F", "date": DAYS[0], "value": 0.01}])
    with pytest.raises(QualityError, match="date"):
        check_restatements([], key=("entity",))


def test_check_model_names_each_schema_problem_as_an_error() -> None:
    complete = {"book": ["B"], "instrument": ["X"], "date": [DAYS[0]], "quantity": [10.0]}
    assert check_model("holdings", complete).findings == ()

    missing = {"book": ["B"], "instrument": ["X"], "date": [DAYS[0]]}
    report = check_model("holdings", missing, name="positions")
    assert [(f.check, f.severity) for f in report.findings] == [("schema", Severity.ERROR)]
    assert "quantity" in report.findings[0].message
    assert report.name == "positions"
    assert report.checked == ("schema",)


def test_check_model_names_a_repeated_key() -> None:
    repeated = {
        "book": ["B", "B"],
        "instrument": ["X", "X"],
        "date": [DAYS[0], DAYS[0]],
        "quantity": [1.0, 2.0],
    }

    report = check_model("holdings", repeated)

    assert len(report.findings) == 1 and "repeats the key" in report.findings[0].message


def test_check_model_refuses_an_unknown_table() -> None:
    with pytest.raises(TableError, match="No standard table"):
        check_model("not_a_table", {})


# Skips, refusals, severity, kinds, and immutability.


def test_checks_that_need_a_missing_input_are_skipped_not_failed() -> None:
    subject = _subject(np.random.default_rng(0).normal(0.0, 0.01, size=(60, 2)))

    report = run_checks(subject)

    assert {"late", "source_mismatch", "price_return_mismatch"} <= set(report.skipped)
    assert not {"late", "source_mismatch", "price_return_mismatch"} & set(report.checked)


def test_checks_run_when_their_inputs_are_given() -> None:
    values = np.random.default_rng(0).normal(0.0, 0.01, size=(60, 2))
    prices = Table(list(DAYS[:60]), ["C0", "C1"], 100.0 * np.cumprod(1.0 + values, axis=0))
    subject = _subject(
        values,
        as_of=DAYS[59],
        reference=Table(list(DAYS[:60]), ["C0", "C1"], values.copy()),
        prices=prices,
    )

    report = run_checks(subject, checks=["late", "source_mismatch", "price_return_mismatch"])

    assert report.skipped == ()
    assert report.findings == ()


def test_a_severity_override_changes_the_level_of_its_findings() -> None:
    stale = _subject([1.0, 2.0, 2.0, 2.0, 2.0, 2.0, 3.0], kind="prices")

    report = run_checks(stale, checks=["stale_values"], severity={"stale_values": Severity.ERROR})

    assert report.findings and all(f.severity == Severity.ERROR for f in report.findings)
    default = run_checks(stale, checks=["stale_values"])
    assert all(f.severity == Severity.WARNING for f in default.findings)


def test_an_unknown_check_id_is_refused() -> None:
    with pytest.raises(QualityError, match="No check 'nope'"):
        run_checks(_subject([[0.01]]), checks=["nope"])


def test_a_severity_for_a_check_that_is_not_run_is_refused() -> None:
    with pytest.raises(QualityError, match="not run"):
        run_checks(
            _subject([[0.01]]),
            checks=["stale_values"],
            severity={"outliers": Severity.ERROR},
        )


def test_a_check_skips_the_kinds_it_does_not_read() -> None:
    prices = _subject([[100.0], [101.0], [102.0]], kind="prices")

    report = run_checks(prices, checks=["outliers", "percent_units", "price_return_mismatch"])

    assert report.checked == ()
    assert set(report.skipped) == {"outliers", "percent_units", "price_return_mismatch"}


def test_stale_values_runs_on_returns_and_prices_but_not_weights() -> None:
    weights = _subject([[0.5, 0.5]] * 6, kind="weights")

    assert "stale_values" in run_checks(weights).skipped
    assert "stale_values" in run_checks(_subject([[0.5]] * 6, kind="prices")).checked


def test_a_run_never_changes_the_data() -> None:
    values = np.array(
        [
            [0.01, np.nan, 0.02],
            [0.0, 0.0, 0.02],
            [0.0, 0.0, 0.02],
            [0.0, 0.0, 0.02],
            [0.0, 0.0, 0.02],
            [0.0, 0.0, 0.02],
            [0.5, 0.01, 0.02],
            [0.01, 0.01, 0.02],
        ]
    )
    dates = [*DAYS[:7], DAYS[6]]
    subject = Subject(
        "feed",
        dates,
        ["C0", "C1", "C2"],
        values,
        as_of=DAYS[7],
        reference=Table(list(DAYS[:7]), ["C0"], np.zeros((7, 1))),
        prices=Table(list(DAYS[:7]), ["C0"], np.ones((7, 1))),
    )
    before_values = values.copy()
    before_dates = list(dates)

    run_checks(subject)

    assert np.array_equal(subject.values, before_values, equal_nan=True)
    assert list(subject.dates) == before_dates


def test_a_subject_needs_one_row_per_date() -> None:
    with pytest.raises(QualityError, match="one row per date"):
        Subject("feed", DAYS[:3], ["C0"], np.zeros((2, 1)))


# Notices.


def _outlier_feed(value: float, *, extra: bool = False) -> Subject:
    values = np.random.default_rng(0).normal(0.0, 0.01, size=(60, 2))
    values[30, 0] = value
    if extra:
        values[10, 1] = np.nan
        values[11, 1] = np.nan
        values[12:20, 1] = np.nan
    return _subject(values, columns=["A", "B"])


def test_a_clean_report_is_an_info_notice() -> None:
    report = run_checks(_outlier_feed(0.01))

    notice = report.to_notice(source="job")

    assert report.findings == ()
    assert notice.severity == Severity.INFO
    assert notice.key == "quality:feed:passed"


def test_the_notice_is_as_severe_as_the_worst_finding() -> None:
    prices = _subject(
        [[1.0, 1.0], [0.0, np.nan], [2.0, 2.0], [3.0, 3.0]],
        kind="prices",
        columns=["A", "B"],
    )

    report = run_checks(prices)
    notice = report.to_notice()

    assert report.worst == Severity.ERROR
    assert notice.severity == Severity.ERROR


def test_the_notice_key_is_stable_for_the_same_problems_and_changes_with_them() -> None:
    first = run_checks(_outlier_feed(0.5)).to_notice()
    again = run_checks(_outlier_feed(0.6)).to_notice()
    more = run_checks(_outlier_feed(0.5, extra=True)).to_notice()

    assert first.key == again.key
    assert first.key != more.key
    assert first.key.startswith("quality:feed:")


def test_the_notice_facts_are_the_findings_most_severe_first() -> None:
    prices = _subject(
        [[1.0, 1.0], [0.0, np.nan], [2.0, 2.0], [3.0, 3.0]],
        kind="prices",
        columns=["A", "B"],
    )

    notice = run_checks(prices).to_notice(limit=1)

    assert len(notice.facts) == 1
    assert notice.facts[0][0] == "error nonpositive_prices"


def test_the_calendar_checks_are_skipped_without_a_calendar() -> None:
    report = run_checks(_subject(np.full(20, 0.01)))

    assert {"off_calendar", "missing_sessions"} <= set(report.skipped)
    assert not {"off_calendar", "missing_sessions"} & set(report.checked)


def test_values_outside_a_lifetime_are_ignored() -> None:
    values = np.full((30, 2), 0.001) + np.linspace(0, 0.01, 30)[:, None]
    values[25:, 0] = 50.0  # garbage after the column's stated end
    subject = _subject(values, lifetimes={"C0": (None, DAYS[24])})

    assert run_checks(subject, checks=["outliers", "percent_units"]).findings == ()


def test_a_column_that_ended_is_late_only_against_its_end() -> None:
    values = np.full((30, 1), 0.001)
    values[15:, 0] = np.nan
    ended = _subject(values, as_of=DAYS[29], lifetimes={"C0": (None, DAYS[14])})
    stopped_early = _subject(values, as_of=DAYS[29], lifetimes={"C0": (None, DAYS[20])})

    assert run_checks(ended, checks=["late"]).findings == ()
    [finding] = run_checks(stopped_early, checks=["late"]).findings
    assert f"before its end {DAYS[20]}" in finding.message


@pytest.mark.parametrize(
    ("options", "problem"),
    [
        ({"lifetimes": {"NOPE": (None, None)}}, "NOPE"),
        ({"late_periods": {"NOPE": 3.0}}, "NOPE"),
        ({"lifetimes": {"C0": (DAYS[5], DAYS[1])}}, "ends"),
    ],
)
def test_lifetimes_and_allowances_are_checked(options: dict[str, Any], problem: str) -> None:
    with pytest.raises(QualityError, match=problem):
        _subject(np.zeros(10), **options)


def test_an_unknown_return_basis_is_refused() -> None:
    with pytest.raises(QualityError, match="return_basis"):
        QualityConfig(return_basis="continuous")


def test_a_catch_up_after_a_stale_run_is_not_a_jump_but_a_typo_is() -> None:
    moves = np.random.default_rng(5).normal(0.0, 0.01, 60)
    prices = 100.0 * np.cumprod(1.0 + moves)
    caught_up = prices.copy()
    caught_up[20:28] = caught_up[19]  # held for eight rows, then the feed catches up
    typo = prices.copy()
    typo[40] *= 1.5

    assert run_checks(_subject(caught_up, kind="prices"), checks=["price_jumps"]).findings == ()
    [finding] = run_checks(_subject(typo, kind="prices"), checks=["price_jumps"]).findings
    assert finding.dates[0] == DAYS[40]


def test_a_gap_on_a_columns_own_market_holiday_is_not_missing() -> None:
    values = np.full((20, 2), 0.001)
    values[10, :] = np.nan
    tokyo = as_calendar(None, DAYS[0], DAYS[19], holidays=[DAYS[10]])
    subject = _subject(values, calendars={"C0": tokyo})

    assert [f.column for f in _only("missing_values", subject)] == ["C1"]


def test_position_limit_runs_only_when_a_limit_is_set() -> None:
    weights = _subject([[0.3, 0.7], [0.45, 0.55]], kind="weights")

    assert _only("position_limit", weights) == []
    capped = _rows(_only("position_limit", weights, QualityConfig(max_position=0.6)))
    assert capped == [("C1", (DAYS[0],), 1)]


def test_weights_must_add_up_to_the_target_when_one_is_given() -> None:
    weights = [[0.5, 0.5], [0.49, 0.49], [0.6, 0.4]]

    assert "weights_sum" in run_checks(_subject(weights, kind="weights")).skipped
    found = _only("weights_sum", _subject(weights, kind="weights", target_sum=1.0))
    assert [f.dates for f in found] == [(DAYS[1],)]


def test_turnover_is_the_sum_of_absolute_weight_changes_and_off_by_default() -> None:
    weights = _subject([[0.5, 0.5], [0.3, 0.7], [0.3, 0.7]], kind="weights")

    assert _only("turnover", weights) == []
    assert _only("turnover", weights, QualityConfig(max_turnover=0.4)) == []  # exactly 40%
    [finding] = _only("turnover", weights, QualityConfig(max_turnover=0.39))
    assert finding.dates == (DAYS[1],)
    assert "40%" in finding.message and "C0 20%" in finding.message


@pytest.mark.parametrize("limit", [-0.1, float("nan")])
def test_a_turnover_limit_is_zero_or_more(limit: float) -> None:
    with pytest.raises(QualityError, match="max_turnover"):
        QualityConfig(max_turnover=limit)


def test_max_turnover_comes_after_the_fields_released_before_it() -> None:
    # Each field added later goes after max_turnover, so every earlier positional argument keeps
    # its meaning: id_change_gap (1.1) is the last field, and max_turnover the one before it.
    names = [field.name for field in dataclasses.fields(QualityConfig)]

    assert names[-2:] == ["max_turnover", "id_change_gap"]


def test_a_missing_weight_counts_as_zero_turnover() -> None:
    weights = _subject([[0.5, 0.5], [0.5, np.nan]], kind="weights")

    [finding] = _only("turnover", weights, QualityConfig(max_turnover=0.4))
    assert finding.dates == (DAYS[1],)


def test_percent_units_scale_with_periods_per_year() -> None:
    values = np.array([[0.1 if i % 2 == 0 else -0.1] for i in range(80)])  # median |r| 0.1
    subject = Subject(name="fund", dates=DAYS, columns=["A"], values=values, periods_per_year=252)

    findings = run_checks(subject, checks=["percent_units"]).findings
    unscaled = run_checks(
        dataclasses.replace(subject, periods_per_year=None), checks=["percent_units"]
    ).findings

    assert len(findings) == 1 and "look like percentages" in findings[0].message
    assert unscaled == ()


def test_a_subject_with_a_frequency_below_one_is_refused() -> None:
    values = np.zeros((len(DAYS), 1))

    with pytest.raises(QualityError, match="periods_per_year"):
        Subject(name="fund", dates=DAYS, columns=["A"], values=values, periods_per_year=0)
