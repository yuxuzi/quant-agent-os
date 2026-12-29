"""Known answers for 1.0.4's result context (C3, C4): frequency, dates, currency, staleness.

Each figure is worked out by hand from the files below, not by the code under test.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest

from quant_agent_os.data import DirectoryDatasetStore, write_units
from quant_agent_os.runtime import ToolCall, ToolExecutor
from quant_agent_os.tools import Permission, PermissionPolicy
from quant_analytics.tools import analytics_tools

POLICY = PermissionPolicy(granted=PermissionPolicy().granted | {Permission.READ_LOCAL_DATA})
MONTH_ENDS = ["2024-01-31", "2024-02-29", "2024-03-29", "2024-04-30", "2024-05-31", "2024-06-28"]
QUARTER_ENDS = ["2023-03-31", "2023-06-30", "2023-09-29", "2023-12-29", "2024-03-28", "2024-06-28"]
WEEK = ["2024-06-24", "2024-06-25", "2024-06-26", "2024-06-27", "2024-06-28"]  # Monday to Friday
ODD = ["2024-01-02", "2024-02-20", "2024-02-21", "2024-05-30"]  # gaps of 49, 1, and 99 days


def _csv(path: Path, dates: list[str], columns: dict[str, list[str]]) -> None:
    lines = ["date," + ",".join(columns)]
    lines += [
        ",".join([day, *(values[i] for values in columns.values())]) for i, day in enumerate(dates)
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.fixture
def store(tmp_path: Path) -> DirectoryDatasetStore:
    files = tmp_path / "files"
    files.mkdir()
    monthly = [f"{0.01 * (i % 3 - 1):.3f}" for i in range(6)]
    _csv(files / "fund_m.csv", MONTH_ENDS, {"fund": monthly, "late": [*monthly[:4], "", ""]})
    quarterly = ["0.02", "-0.01", "0.03", "0.0", "0.01", "-0.02"]
    _csv(files / "fund_q.csv", QUARTER_ENDS, {"fund": quarterly})
    _csv(files / "fund_d.csv", WEEK, {"fund": ["0.001", "-0.002", "0.003", "0.0", "0.001"]})
    _csv(files / "fund_x.csv", ODD, {"fund": ["0.01", "0.02", "-0.01", "0.0"]})
    write_units(tmp_path / "datasets", "decimal")
    store = DirectoryDatasetStore(tmp_path / "datasets")
    for path in files.iterdir():
        store.put(path.stem, path)
    return store


def _performance(store: DirectoryDatasetStore, dataset: str, **arguments: Any) -> dict[str, Any]:
    record = ToolExecutor(analytics_tools(store), POLICY).execute(
        ToolCall(
            tool="analyze_performance",
            arguments={"returns": {"dataset": dataset, "column": "fund"}, **arguments},
        )
    )
    assert record.status == "ok", record.error
    assert record.output is not None
    return record.output


def test_list_datasets_names_the_frequency_and_the_last_value(store: DirectoryDatasetStore) -> None:
    monthly, quarterly, daily, odd = (
        store.get(name).info() for name in ("fund_m", "fund_q", "fund_d", "fund_x")
    )
    assert (monthly.frequency, monthly.source_date) == ("monthly", "2024-06-28")
    assert (quarterly.frequency, quarterly.source_date) == ("quarterly", "2024-06-28")
    assert (daily.frequency, daily.source_date) == ("daily", "2024-06-28")
    assert odd.frequency is None  # a median gap of 25 days is no frequency
    assert (monthly.currency, monthly.vintage) == (None, None)  # a plain file does not say


def test_without_as_of_the_context_is_reported_and_nothing_is_judged(
    store: DirectoryDatasetStore,
) -> None:
    output = _performance(store, "fund_m")
    assert output["data_context"] == [
        {
            "dataset": "fund_m",
            "frequency": "monthly",
            "source_date": "2024-06-28",
            "currency": None,
            "vintage": None,
            "as_of": None,
            "periods_behind": None,
            "stale": None,
        }
    ]
    assert not any("stale" in warning for warning in output["warnings"])


@pytest.mark.parametrize(
    ("as_of", "behind", "stale"),
    [
        (date(2024, 6, 30), 0.07, False),  # 2 days after the last value: fresh
        (date(2024, 8, 27), 1.97, False),  # 60 days: just under two average months
        (date(2024, 8, 28), 2.0, True),  # 61 days is 2.004 months: past two, stale
        (date(2024, 8, 31), 2.1, True),  # 64 days
    ],
)
def test_monthly_staleness_at_its_boundary(
    store: DirectoryDatasetStore, as_of: date, behind: float, stale: bool
) -> None:
    # A month averages 365.25 / 12 = 30.4375 days: 2 days 0.07, 60 1.97, 61 2.004, 64 2.1
    output = _performance(store, "fund_m", as_of=as_of.isoformat())
    context = output["data_context"][0]
    assert (context["periods_behind"], context["stale"]) == (behind, stale)
    stale_warnings = [warning for warning in output["warnings"] if "is stale" in warning]
    if stale:
        assert stale_warnings == [
            f"Dataset 'fund_m' is stale: its last value is on 2024-06-28, {behind:g} months before "
            f"as_of {as_of.isoformat()}."
        ]
    else:
        assert stale_warnings == []


def test_a_late_column_does_not_move_the_datasets_last_value(store: DirectoryDatasetStore) -> None:
    # "late" stops two months early, but "fund" runs to the end: the dataset's last value is June's.
    assert store.get("fund_m").info().source_date == "2024-06-28"


@pytest.mark.parametrize(
    ("as_of", "behind", "stale"),
    [
        (date(2024, 7, 1), 1.0, False),  # Friday's value on Monday: one weekday
        (date(2024, 7, 2), 2.0, False),  # two weekdays: not yet beyond two periods
        (date(2024, 7, 3), 3.0, True),
    ],
)
def test_daily_data_counts_weekdays(
    store: DirectoryDatasetStore, as_of: date, behind: float, stale: bool
) -> None:
    context = _performance(store, "fund_d", as_of=as_of.isoformat())["data_context"][0]
    assert (context["periods_behind"], context["stale"]) == (behind, stale)


def test_quarterly_data_two_quarters_and_more_behind_is_stale(store: DirectoryDatasetStore) -> None:
    # 2024-06-28 to 2025-01-15 is 201 days; an average quarter is 91.3125 days: 2.2 quarters.
    output = _performance(store, "fund_q", as_of="2025-01-15")
    assert output["data_context"][0]["periods_behind"] == 2.2
    assert (
        "Dataset 'fund_q' is stale: its last value is on 2024-06-28, 2.2 quarters before as_of "
        "2025-01-15." in output["warnings"]
    )


def test_values_after_as_of_are_named(store: DirectoryDatasetStore) -> None:
    output = _performance(store, "fund_m", as_of="2024-04-30")
    assert output["data_context"][0]["stale"] is False
    assert (
        "Dataset 'fund_m' has values after as_of 2024-04-30 (to 2024-06-28); they are included."
        in output["warnings"]
    )


def test_an_unknown_frequency_is_not_judged_but_said(store: DirectoryDatasetStore) -> None:
    output = _performance(store, "fund_x", periods_per_year=12, as_of="2024-09-30")
    assert output["data_context"][0]["stale"] is None
    assert (
        "Dataset 'fund_x' ends on 2024-05-30, 123 days before as_of 2024-09-30; its frequency is "
        "unknown, so whether that is stale is not judged." in output["warnings"]
    )


def test_a_mapped_dataset_states_its_currency_and_the_vintage_served(tmp_path: Path) -> None:
    from quant_platform.mapping import MappedDatasetStore, load_mapping

    # March 2024 was restated on 2024-05-15 (0.010 -> 0.012); one book reports in EUR, one in USD.
    (tmp_path / "perf.csv").write_text(
        "book,day,known,ret,ccy\n"
        "EU1,2024-01-31,2024-02-10,0.010,EUR\n"
        "EU1,2024-02-29,2024-03-10,-0.005,EUR\n"
        "EU1,2024-03-29,2024-04-10,0.010,EUR\n"
        "EU1,2024-03-29,2024-05-15,0.012,EUR\n"
        "US1,2024-01-31,2024-02-10,0.020,USD\n",
        encoding="utf-8",
    )
    path = tmp_path / "mapping.toml"
    path.write_text(
        """
units = "decimal"

[[tables.returns]]
adapter = "csv"
path = "perf.csv"
columns = { entity = "book", date = "day", as_of = "known", value = "ret", currency = "ccy" }

[datasets.perf_eur]
table = "returns"
where = { entity = "EU1" }
wide_by = "entity"

[datasets.perf_eur_first]
table = "returns"
where = { entity = "EU1" }
wide_by = "entity"
known_on = "2024-04-30"

[datasets.perf_all]
table = "returns"
wide_by = "entity"
""",
        encoding="utf-8",
    )
    store = MappedDatasetStore(load_mapping(path))

    latest, first, mixed = (store.get(name) for name in ("perf_eur", "perf_eur_first", "perf_all"))
    assert latest.columns["EU1"][-1] == 0.012 and first.columns["EU1"][-1] == 0.010
    assert (latest.info().currency, latest.info().vintage) == ("EUR", "2024-05-15")
    assert (first.info().currency, first.info().vintage) == ("EUR", "2024-04-30")
    assert mixed.info().currency == "EUR, USD"  # never read as one currency

    record = ToolExecutor(analytics_tools(store), POLICY).execute(
        ToolCall(
            tool="analyze_performance",
            arguments={"returns": {"dataset": "perf_eur", "column": "EU1"}, "periods_per_year": 12},
        )
    )
    assert record.status == "ok", record.error
    assert record.output is not None
    context = record.output["data_context"][0]
    assert (context["currency"], context["vintage"]) == ("EUR", "2024-05-15")


def test_an_invalid_as_of_is_refused(store: DirectoryDatasetStore) -> None:
    record = ToolExecutor(analytics_tools(store), POLICY).execute(
        ToolCall(
            tool="analyze_performance",
            arguments={"returns": {"dataset": "fund_m", "column": "fund"}, "as_of": "June"},
        )
    )
    assert record.status == "invalid_input" and "as_of" in (record.error or "")


def test_the_run_report_states_each_datasets_context(store: DirectoryDatasetStore) -> None:
    from datetime import UTC, datetime

    from quant_agent_os.reporting.generator import build_report, render_markdown

    record = ToolExecutor(analytics_tools(store), POLICY).execute(
        ToolCall(
            tool="analyze_performance",
            arguments={"returns": {"dataset": "fund_m", "column": "fund"}, "as_of": "2024-08-31"},
        )
    )
    now = datetime(2024, 9, 1, tzinfo=UTC)
    report = build_report(
        "Fund M", [record], run_id="r1", registry_digest="0" * 64, started_at=now, finished_at=now
    )
    text = render_markdown(report)
    assert "Context: fund_m: monthly, last value 2024-06-28, stale on 2024-08-31." in text
    assert any("is stale" in warning for warning in report.warnings)


def test_staleness_is_judged_on_the_column_a_call_reads(store: DirectoryDatasetStore) -> None:
    # "late" ends 2024-04-30; on 2024-07-31 that is 92 days, 92 / 30.4375 = 3.02 months behind,
    # though "fund" in the same dataset runs to June.
    record = ToolExecutor(analytics_tools(store), POLICY).execute(
        ToolCall(
            tool="analyze_performance",
            arguments={"returns": {"dataset": "fund_m", "column": "late"}, "as_of": "2024-07-31"},
        )
    )
    assert record.output is not None
    context = record.output["data_context"][0]
    assert (context["source_date"], context["periods_behind"], context["stale"]) == (
        "2024-04-30",
        3.02,
        True,
    )


def test_a_dataset_indexed_by_no_date_has_no_source_date(tmp_path: Path) -> None:
    source = tmp_path / "obs.csv"
    source.write_text("obs,fund\n1,0.01\n2,0.02\n3,-0.01\n", encoding="utf-8")
    write_units(tmp_path / "datasets", "decimal")
    store = DirectoryDatasetStore(tmp_path / "datasets")
    store.put("obs", source, index_column="obs")

    assert store.get("obs").info().source_date is None


@pytest.mark.parametrize(
    ("frequency", "unit"),
    [("daily, calendar days", "days"), ("semiannual", "half-years"), ("annual", "years")],
)
def test_a_stale_warning_names_the_period_of_every_frequency(frequency: str, unit: str) -> None:
    from quant_analytics.computed import DataContext
    from quant_analytics.staleness import stale_warnings

    context = DataContext(
        dataset="d",
        frequency=frequency,
        source_date="2020-01-01",
        as_of="2024-01-01",
        periods_behind=3.0,
        stale=True,
    )
    assert f"3 {unit} before" in stale_warnings(context)[0]


def test_the_run_report_keeps_a_later_calls_stale_context(store: DirectoryDatasetStore) -> None:
    from datetime import UTC, datetime

    from quant_agent_os.reporting.generator import build_report, render_markdown

    executor = ToolExecutor(analytics_tools(store), POLICY)
    records = [
        executor.execute(
            ToolCall(
                tool="analyze_performance",
                arguments={"returns": {"dataset": "fund_m", "column": "fund"}, **extra},
            )
        )
        for extra in ({}, {"as_of": "2024-08-31"})
    ]
    now = datetime(2024, 9, 1, tzinfo=UTC)
    report = build_report(
        "Fund M", records, run_id="r1", registry_digest="0" * 64, started_at=now, finished_at=now
    )
    assert (
        "Context: fund_m: monthly, last value 2024-06-28; monthly, last value 2024-06-28, stale "
        "on 2024-08-31." in render_markdown(report)
    )
