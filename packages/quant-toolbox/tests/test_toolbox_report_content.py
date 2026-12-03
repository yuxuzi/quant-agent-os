"""Known answers for the report content: the frequency grids, period names, acronym labels, the
empty series, the data warning, distinct titles, facts kinds, run documents, and two-decimal ratios.
"""

from __future__ import annotations

import datetime as dt
import json

import numpy as np
import pytest
from report_scenarios import SCENARIOS

from quant_toolbox.report import (
    CalloutBlock,
    Document,
    TableBlock,
    annual_table,
    comparison_document,
    comparison_markdown,
    facts_table,
    format_metric,
    label,
    quarterly_table,
    render_markdown,
    returns_table,
    run_document,
    run_markdown,
    tail_risk_table,
    tear_sheet,
    to_dict,
)


def test_the_quarterly_grid_compounds_each_quarter_and_the_year() -> None:
    dates = [
        dt.date(2024, 2, 15),
        dt.date(2024, 3, 15),  # Q1: 1.10 * 1.10 - 1 = 0.21
        dt.date(2024, 6, 28),  # Q2: 0.05
        dt.date(2024, 12, 20),  # Q4: 0.03; Q3 has no return
        dt.date(2025, 5, 30),  # 2025 Q2: -0.02 (Q1 has none, before the year's first return)
        dt.date(2025, 8, 29),  # 2025 Q3: 0.04
        dt.date(2025, 11, 28),  # 2025 Q4: 0.01
    ]
    table = quarterly_table(dates, [0.10, 0.10, 0.05, 0.03, -0.02, 0.04, 0.01])

    assert [column.name for column in table.columns] == [
        "Year",
        "Q1",
        "Q2",
        "Q3",
        "Q4",
        "Year total",
    ]
    year_2024, year_2025 = table.rows
    assert year_2024[1] == pytest.approx(0.21)
    assert year_2024[2] == pytest.approx(0.05)
    assert year_2024[3] is None
    assert year_2024[5] is None  # Q3 is missing between Q1 and Q4: no year total
    assert year_2025[1] is None and year_2025[2] == pytest.approx(-0.02)
    # Hand-computed: 0.98 * 1.04 * 1.01 - 1 = 0.029392; the present quarters compound.
    assert year_2025[5] == pytest.approx(0.98 * 1.04 * 1.01 - 1.0)


def test_the_annual_list_has_one_row_per_year_and_n_a_for_a_missing_year() -> None:
    dates = [dt.date(2021, 12, 31), dt.date(2022, 12, 30), dt.date(2024, 12, 31)]
    table = annual_table(dates, [0.10, -0.05, 0.02])

    assert [row[0] for row in table.rows] == ["2021", "2022", "2023", "2024"]
    assert table.rows[0][1] == pytest.approx(0.10)
    assert table.rows[2][1] is None
    assert table.rows[3][1] == pytest.approx(0.02)


def test_a_quarterly_tear_sheet_shows_a_quarterly_grid_and_no_monthly_one() -> None:
    dates = [dt.date(2015, 3, 31)]
    for index in range(1, 16):
        year, quarter = 2015 + index // 4, index % 4
        dates.append(dt.date(year, 3 * (quarter + 1), 28))
    returns = np.random.default_rng(4).normal(0.02, 0.06, len(dates))
    document = tear_sheet(dates, returns, 4, name="Quarterly Fund")

    titles = [block.title for block in document.blocks]
    assert "Quarterly returns" in titles and "Monthly returns" not in titles
    assert document.subtitle.startswith(f"{len(dates)} returns, quarterly (4 per year)")
    assert document.as_of == dates[-1]
    assert "backend" in document.footer and "backend" not in document.subtitle


def test_the_period_names_follow_the_frequency() -> None:
    dates = [dt.date(2024, 1, 31) + dt.timedelta(days=30 * index) for index in range(14)]
    returns = [0.01] * 14
    names = ((252, "Last day"), (12, "Last month"), (4, "Last quarter"), (1, "Last year"))
    for per_year, name in names:
        table = returns_table(dates, {"Fund": returns}, per_year, periods=("1D", "MTD"))
        assert [column.name for column in table.columns][1] == name
        assert table.note.startswith(f"{name} is the return dated")
    assert tail_risk_table(returns, periods_per_year=12).note.startswith("Per month, as returns")
    assert tail_risk_table(returns).note.startswith("Per bar, as returns")


def test_labels_keep_the_acronyms_and_write_other_words_plainly() -> None:
    assert label("sharpe_ratio") == "Sharpe ratio"
    assert label("value_at_risk") == "Value at risk"
    assert label("parametric_var") == "Parametric VaR"
    assert label("cvar") == "CVaR"
    assert label("psr") == "PSR"
    assert label("dsr") == "DSR"
    assert label("ic") == "IC"
    assert label("ir") == "IR"
    assert label("mtd") == "MTD" and label("qtd") == "QTD"
    assert label("ytd") == "YTD" and label("itd") == "ITD"
    assert label("cagr") == "CAGR"
    assert label("beta") == "Beta"
    assert label("up_capture") == "Up capture"


def test_reports_show_ratios_with_two_decimals_and_the_default_stays_four() -> None:
    assert format_metric("sharpe_ratio", 1.23456, ratio_digits=2) == "1.23"
    assert format_metric("sharpe_ratio", 1.23456) == "1.2346"  # the locked 1.x default
    assert format_metric("annualized_return", 0.1234) == "12.34%"


def test_an_empty_series_is_a_document_with_one_error_callout() -> None:
    dates = [dt.date(2024, 1, 1) + dt.timedelta(days=index) for index in range(40)]
    document = tear_sheet(dates, np.full(40, np.nan), 252, name="Empty Fund")

    assert isinstance(document, Document)
    assert len(document.blocks) == 1
    (callout,) = document.blocks
    assert isinstance(callout, CalloutBlock) and callout.level == "error"
    assert "no valid returns" in callout.lines[0].lower()
    assert not any(isinstance(block, TableBlock) for block in document.blocks)
    json.dumps(to_dict(document), allow_nan=False)


def test_a_gap_and_a_large_move_open_the_tear_sheet_with_a_warning() -> None:
    dates = [dt.date(2024, 1, 1) + dt.timedelta(days=index) for index in range(120)]
    returns = np.random.default_rng(7).normal(0.0005, 0.01, len(dates))
    returns[5:8] = np.nan
    returns[20] = 1.5
    document = tear_sheet(dates, returns, 252, name="Gappy Fund")

    first = document.blocks[0]
    assert isinstance(first, CalloutBlock) and first.level == "warning"
    text = " ".join(first.lines)
    assert "3 missing value(s)" in text and dates[5].isoformat() in text
    assert "+150%" in text and dates[20].isoformat() in text


def test_clean_returns_open_with_the_headline_table_and_no_warning() -> None:
    dates = [dt.date(2024, 1, 1) + dt.timedelta(days=index) for index in range(120)]
    returns = np.random.default_rng(8).normal(0.0005, 0.01, len(dates))
    document = tear_sheet(dates, returns, 252, name="Clean Fund")

    assert isinstance(document.blocks[0], TableBlock)
    assert document.blocks[0].title == "Headline metrics"


def test_the_headline_holds_numbers_under_column_kinds() -> None:
    dates = [dt.date(2024, 1, 1) + dt.timedelta(days=index) for index in range(120)]
    returns = np.random.default_rng(9).normal(0.0005, 0.01, len(dates))
    headline = tear_sheet(dates, returns, 252, name="Fund").blocks[0]
    assert isinstance(headline, TableBlock)
    kinds = {
        row[0]: kind for row, kind in zip(headline.rows, headline.row_kinds or [], strict=True)
    }

    assert kinds["Annualized return"] == "percent" and kinds["Sharpe ratio"] == "ratio"
    assert [column.kind for column in headline.columns[1:]] == ["ratio"]
    assert all(isinstance(row[1], float) for row in headline.rows)


def test_facts_show_a_percent_and_a_number_when_their_kinds_are_given() -> None:
    table = facts_table(
        {"Fee": 0.0125, "AUM": 1234.0, "Currency": "USD"},
        kinds={"Fee": "percent", "AUM": "number"},
    )
    assert table.rows == [["Fee", "1.25%"], ["AUM", "1,234"], ["Currency", "USD"]]


def test_every_section_title_in_a_factsheet_is_distinct() -> None:
    document = SCENARIOS["factsheet_full"]()
    assert isinstance(document, Document)
    titles = [block.title for block in document.blocks]
    assert len(titles) == len(set(titles)), titles
    assert "Breakdown by group" in titles and "Breakdown by group chart" in titles


def test_a_single_fund_document_does_not_prefix_its_sections_with_the_fund() -> None:
    dates = [dt.date(2024, 1, 1) + dt.timedelta(days=index) for index in range(120)]
    returns = np.random.default_rng(10).normal(0.0005, 0.01, len(dates))
    document = tear_sheet(dates, returns, 252, name="Macro")

    assert not any(block.title.startswith("Macro:") for block in document.blocks)
    assert document.title == "Macro: tear sheet"


def test_a_run_document_renders_as_its_markdown() -> None:
    results = {
        "kind": "backtest",
        "title": "demo",
        "period": ["2024-01-01", "2024-01-03"],
        "metrics": {"sharpe_ratio": 0.5, "annualized_return": 0.1},
        "series": {"dates": ["2024-01-01", "2024-12-31"], "net_returns": [0.0, 0.1]},
        "conventions": {"cost model": "flat"},
        "limitations": ["Costs are a flat estimate."],
    }
    text = run_markdown(results)
    assert text == render_markdown(run_document(results))
    assert "| Sharpe ratio | 0.50 |" in text and "## Interpretation" in text
    with_chart = run_markdown(results, "equity.svg")
    assert "![Equity curve](equity.svg)" in with_chart
    assert with_chart.index("![Equity curve]") < with_chart.index("## Conventions")


def test_a_comparison_document_renders_as_its_markdown() -> None:
    results = {"kind": "backtest", "title": "v", "period": ["2024-01-01", "2024-01-03"]}
    runs = [("a", results), ("b", results)]
    assert comparison_markdown(runs) == render_markdown(comparison_document(runs))
    assert comparison_document(runs).title == "Comparison of 2 runs"


def test_a_comparison_keeps_the_table_text_of_1_0_1() -> None:
    """quant-lab projects' own tests read these lines; a patch release must not change them."""
    results = {"kind": "backtest", "title": "v", "parameters": {"rebalance_every": 1}}

    text = comparison_markdown([("daily", results), ("monthly", results)])

    assert "| | daily | monthly |" in text
    assert "| rebalance every | 1 | 1 |" in text
