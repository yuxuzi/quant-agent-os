"""A pandera schema as a quality check: failures become findings with their columns and dates."""

from __future__ import annotations

import datetime as dt
from typing import Any

import numpy as np
import pytest

pytest.importorskip("pandera")

from quant_toolbox import quality
from quant_toolbox.notify import Severity
from quant_toolbox.quality.pandera import schema_check

DATES = [dt.date(2024, 1, day) for day in (1, 2, 3, 4)]


def subject(values: list[list[float]]) -> quality.Subject:
    return quality.Subject("fund", DATES, ["AAA", "BBB"], np.array(values, dtype=float))


def bounded_model() -> Any:
    """A DataFrameModel: AAA within 0.5 of zero, and a bound check on BBB."""
    import pandera.pandas as pa

    class Returns(pa.DataFrameModel):
        AAA: float = pa.Field(ge=-0.5, le=0.5)
        BBB: float = pa.Field()

        @pa.check("BBB", error="BBB must stay under 0.3")
        def small(cls, series: Any) -> Any:  # noqa: N805
            return series.abs() < 0.3

    return Returns


def test_a_model_failure_names_its_column_and_date() -> None:
    data = subject([[0.1, 0.0], [0.9, 0.1], [0.2, 0.5], [0.1, 0.2]])

    report = quality.run_checks(data, checks=[schema_check(bounded_model(), id="returns")])

    assert report.checked == ("returns",)
    pairs = {(finding.column, finding.dates) for finding in report.findings}
    assert ("AAA", (dt.date(2024, 1, 2),)) in pairs
    assert ("BBB", (dt.date(2024, 1, 3),)) in pairs
    assert {finding.check for finding in report.findings} == {"returns"}
    assert {finding.severity for finding in report.findings} == {Severity.ERROR}


def test_findings_in_one_column_and_check_are_grouped_with_a_count() -> None:
    import pandera.pandas as pa

    schema = pa.DataFrameSchema({"AAA": pa.Column(float, pa.Check.le(0.5))})
    data = subject([[0.9, 0.0], [0.7, 0.0], [0.2, 0.0], [0.1, 0.0]])

    report = quality.run_checks(data, checks=[schema_check(schema)])

    assert len(report.findings) == 1
    finding = report.findings[0]
    assert finding.column == "AAA"
    assert finding.count == 2
    assert finding.dates == (dt.date(2024, 1, 1), dt.date(2024, 1, 2))
    assert "AAA" in finding.message and "2024-01-01" in finding.message


def test_a_passing_schema_gives_no_findings() -> None:
    data = subject([[0.1, 0.0], [0.2, 0.1], [-0.3, 0.2], [0.0, 0.1]])

    report = quality.run_checks(data, checks=[schema_check(bounded_model(), id="returns")])

    assert report.findings == ()
    assert report.passed()
    assert report.checked == ("returns",)


def test_the_default_severity_is_error_and_the_runner_can_lower_it() -> None:
    import pandera.pandas as pa

    schema = pa.DataFrameSchema({"BBB": pa.Column(float, pa.Check.le(0.1))})
    data = subject([[0.0, 0.5], [0.0, 0.0], [0.0, 0.0], [0.0, 0.0]])

    strict = quality.run_checks(data, checks=[schema_check(schema, id="bbb")])
    lenient = quality.run_checks(
        data, checks=[schema_check(schema, id="bbb")], severity={"bbb": Severity.WARNING}
    )

    assert strict.findings[0].severity == Severity.ERROR
    assert not strict.passed()
    assert lenient.findings[0].severity == Severity.WARNING
    assert lenient.passed()
