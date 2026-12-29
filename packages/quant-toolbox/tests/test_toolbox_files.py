"""Tables, workbooks, configuration, checks, run folders, and reports: known answers."""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import math
import re
from pathlib import Path

import numpy as np
import pytest

from quant_toolbox import audit, data, report, risk
from quant_toolbox.data import (
    ConfigError,
    Table,
    TableError,
    dump_config,
    load_config,
    load_csv,
    meta_path,
    read_meta,
    save_table,
)
from quant_toolbox.performance import expected_shortfall, value_at_risk
from quant_toolbox.report import Column, Document, TableBlock

DATES = [dt.date(2024, 1, 31), dt.date(2024, 2, 29), dt.date(2024, 3, 31)]


def _table(**columns: list[float]) -> Table:
    return Table(DATES, list(columns), np.column_stack(list(columns.values())))


# Tables


def test_a_saved_table_reads_back_with_its_provenance(tmp_path: Path) -> None:
    table = _table(net=[0.01, np.nan, -0.02])

    path = save_table(tmp_path / "r.csv", table, made_by="test", inputs={"prices": "sha256:x"})

    assert load_csv(path).fingerprint() == table.fingerprint()
    assert read_meta(path)["inputs"] == {"prices": "sha256:x"}
    assert read_meta(path)["fingerprint"] == f"sha256:{table.fingerprint()}"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("date,A\n2024-02-01,0.1\n2024-01-01,0.1\n", "newest first"),
        ("date,A\n2024-01-01,0.1\n2024-03-01,0.1\n2024-02-01,0.1\n", "ascending"),
        ("date,A,A\n2024-02-01,0.1,0.1\n", "unique"),
        ("date,A\n2024/31/01,0.1\n", "not an ISO date"),
        ("date,A\n01/02/2024,0.1\n03/04/2024,0.1\n", "both day first and month first"),
        ("asset,weight\nAAA,0.5\nBBB,0.5\n", "one row per asset"),
        ("date,A\n2024-01-31,abc\n", "line 2: 'abc' is not a number"),
    ],
)
def test_bad_files_say_what_to_fix(tmp_path: Path, text: str, message: str) -> None:
    path = tmp_path / "bad.csv"
    path.write_text(text, "utf-8")

    with pytest.raises(TableError, match=message):
        load_csv(path)


@pytest.mark.parametrize(
    ("labels", "first"),
    [
        (["31/01/2026", "01/02/2026"], dt.date(2026, 1, 31)),  # day first: 31 is no month
        (["01/31/2026", "02/01/2026"], dt.date(2026, 1, 31)),  # month first
        (["31.01.2026", "01.02.2026"], dt.date(2026, 1, 31)),
        (["2026-01-31", "2026-02-01"], dt.date(2026, 1, 31)),
    ],
)
def test_a_column_of_dates_is_read_in_the_one_order_that_reads_them_all(
    tmp_path: Path, labels: list[str], first: dt.date
) -> None:
    assert data.parse_dates(labels)[0] == first
    path = tmp_path / "nav.csv"
    path.write_text("date,A\n" + "".join(f"{label},0.1\n" for label in labels), "utf-8")

    assert load_csv(path).dates[0] == first


@pytest.mark.parametrize("cell", ["", "NA", "N/A", "NaN", "null", "None", "#N/A", "#N/A N/A"])
def test_load_csv_reads_the_platforms_missing_values(tmp_path: Path, cell: str) -> None:
    # The forms the platform's datasets read as missing (census scenario SC-10); "-" stays refused.
    path = tmp_path / "nav.csv"
    path.write_text(f"date,A\n2024-01-02,{cell}\n2024-01-03,0.1\n", "utf-8")

    assert math.isnan(load_csv(path).values[0, 0])


@pytest.mark.parametrize(
    "label",
    ["2026-01-31 00:00:00", "2026-01-31T00:00:00", "2026-01-31T00:00:00Z", "2026-01-31 00:00"],
)
def test_a_midnight_timestamp_as_text_is_its_date(label: str) -> None:
    # pandas and spreadsheets export a date column so; the platform reads it (census SC-01)
    assert data.parse_dates([label]) == [dt.date(2026, 1, 31)]


def test_a_timestamp_with_a_time_of_day_is_refused() -> None:
    with pytest.raises(TableError, match="has a time of day; a table takes one row per date"):
        data.parse_dates(["2026-01-31 16:00:00"])


def test_parse_dates_names_excel_serial_numbers_and_their_conversion() -> None:
    with pytest.raises(TableError) as found:
        data.parse_dates([42704, 42735])

    assert "Excel serial numbers (42704 is 2016-11-30)" in str(found.value)
    assert "write them as ISO dates (YYYY-MM-DD)" in str(found.value)


def test_a_date_format_reads_every_date_and_refuses_one_that_does_not_match(tmp_path: Path) -> None:
    path = tmp_path / "nav.csv"
    path.write_text("date,A\n31/01/2026,0.1\n01/02/2026,0.2\n", "utf-8")

    table = load_csv(path, date_format="%d/%m/%Y")
    assert table.dates == [dt.date(2026, 1, 31), dt.date(2026, 2, 1)]

    path.write_text("date,A\n31/01/2026,0.1\n2026-02-01,0.2\n", "utf-8")
    with pytest.raises(TableError, match=r"line 3: '2026-02-01' does not match.*%d/%m/%Y"):
        load_csv(path, date_format="%d/%m/%Y")
    with pytest.raises(TableError, match="value 2: 'x' does not match"):
        data.parse_dates(["31/01/2026", "x"], date_format="%d/%m/%Y")


def test_a_panel_refuses_non_positive_prices_and_aligns_other_files() -> None:
    with pytest.raises(TableError, match=r"positive: A is 0 on .*a total loss"):
        data.Panel(DATES, ["A"], np.array([[1.0], [0.0], [2.0]]))
    with pytest.raises(TableError, match=r"positive: A is -0\.02 .*a file of returns"):
        data.Panel(DATES, ["A"], np.array([[0.01], [-0.02], [0.03]]))
    panel = data.Panel(DATES, ["A", "B"], np.ones((3, 2)))
    signal = Table(DATES[1:], ["B", "C"], np.array([[5.0, 9.0], [6.0, 9.0]]))

    values = data.aligned(signal, panel, "signal")

    assert np.isnan(values[0]).all() and np.isnan(values[:, 0]).all()
    assert values[1:, 1].tolist() == [5.0, 6.0]


# Checks and configuration


def test_checks_warn_about_short_samples_percentages_gaps_and_outliers() -> None:
    assert data.short_sample("fund", 5) and not data.short_sample("fund", 12)
    assert data.percent_like("fund", [1.2, -0.8, 2.0]) and not data.percent_like("f", [0.01])
    notes = data.return_notes(_table(A=[0.01, np.nan, 0.9], B=[np.nan, 0.01, np.nan]))

    assert any("1 missing returns" in note for note in notes)
    assert any("moves beyond 50%" in note for note in notes)
    assert any("B starts 2024-02-29" in note for note in notes)
    assert any("B ends 2024-02-29" in note for note in notes)


@dataclasses.dataclass(frozen=True)
class _Settings:
    name: str = "x"
    lookback: int = 5
    cost_bps: float = 1.0
    lookbacks: tuple[int, ...] | None = None
    data: str | None = None


def test_a_config_file_reads_into_a_dataclass_and_writes_back(tmp_path: Path) -> None:
    path = tmp_path / "c.toml"
    path.write_text('lookback = 7\ncost_bps = 2\nlookbacks = [3, 4]\nname = "y"\n')

    settings = load_config(path, _Settings)

    assert settings == _Settings(name="y", lookback=7, cost_bps=2, lookbacks=(3, 4))
    path.write_text(dump_config(settings, "written"))
    assert load_config(path, _Settings) == settings


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("lookbak = 5\n", "unknown keys lookbak"),
        ('lookback = "5"\n', "lookback must be"),
        ("lookback = true\n", "lookback must be"),
        ("lookbacks = [1.5]\n", "lookbacks must be"),
        ("name = \n", "Cannot read"),
    ],
)
def test_a_bad_config_names_the_problem(tmp_path: Path, text: str, message: str) -> None:
    path = tmp_path / "c.toml"
    path.write_text(text)

    with pytest.raises(ConfigError, match=message):
        load_config(path, _Settings)


# Workbooks


def test_a_workbook_with_title_rows_and_totals_reads_correctly(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    from quant_toolbox.data.excel import read_workbook

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Returns"
    for row in (["Statement"], [], ["Date", "A", "B"], [dt.datetime(2024, 1, 31), 0.01, None]):
        sheet.append(row)
    sheet.append([dt.date(2024, 2, 29), 0.02, 0.03])
    sheet.append([None, "Total", 0.03])
    path = tmp_path / "admin.xlsx"
    workbook.save(path)

    table = read_workbook(path, sheet="Returns", header_row=3)

    assert table.dates == DATES[:2] and table.columns == ["A", "B"]
    assert np.isnan(table.values[0, 1])
    with pytest.raises(TableError, match="no sheet 'Nope'"):
        read_workbook(path, sheet="Nope")
    with pytest.raises(TableError, match="pass header_row"):
        read_workbook(path)


def test_a_header_row_that_is_not_the_names_says_what_it_read(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    from quant_toolbox.data.excel import read_workbook

    def workbook(name: str, layout: list[list[object]]) -> Path:
        book = openpyxl.Workbook()
        sheet = book.active
        sheet.title = "Returns"
        for row in layout:
            sheet.append(row)
        sheet.append([dt.date(2024, 1, 31), 0.01, 0.02])
        book.save(tmp_path / name)
        return tmp_path / name

    group = [None, "Group A", "Group A"]
    blank = workbook("blank.xlsx", [[], [], group, [], ["Date", "A", "B"]])
    with pytest.raises(TableError) as blank_error:
        read_workbook(blank, sheet="Returns", header_row=3)
    message = str(blank_error.value)
    assert "row 3: read as the column names (empty, 'Group A', 'Group A')" in message
    assert "row 4 is empty, which ends the table" in message
    assert "The first date is in row 6." in message
    assert read_workbook(blank, sheet="Returns", header_row=5).columns == ["A", "B"]

    text = workbook("text.xlsx", [[], [], group, ["Date", "A", "B"]])
    with pytest.raises(TableError, match=r"row 4 starts with 'Date': 'Date' is not an ISO date"):
        read_workbook(text, sheet="Returns", header_row=3)


def test_written_workbooks_hold_numbers_and_never_formulas(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    from quant_toolbox.report.excel import write_workbook

    document = Document(
        "t",
        blocks=[
            TableBlock(
                "Returns: by/book",
                [Column("Book", "text"), Column("YTD")],
                [["=HYPERLINK(1)", 0.05], ["A", None]],
                note="@note",
            )
        ],
    )

    sheet = openpyxl.load_workbook(write_workbook(document, tmp_path / "o.xlsx")).worksheets[1]

    assert sheet["A2"].value == "'=HYPERLINK(1)" and sheet["A2"].data_type == "s"
    assert sheet["B2"].value == pytest.approx(0.05) and sheet["B2"].number_format == "0.00%"
    assert sheet["A5"].value == "'@note"


def test_tables_convert_to_and_from_pandas() -> None:
    pytest.importorskip("pandas")
    from quant_toolbox.data.frames import from_pandas, to_pandas

    table = _table(A=[0.01, np.nan, 0.02])

    assert from_pandas(to_pandas(table)).fingerprint() == table.fingerprint()


# Risk


def test_value_at_risk_shortfall_and_book_measures_have_known_answers() -> None:
    returns = np.array([-0.05, -0.03, -0.01, 0.01, 0.02])
    book = risk.exposures(np.array([0.5, -0.25, 0.25, np.nan]))

    assert value_at_risk(returns, 0.25) == pytest.approx(-0.03)
    assert expected_shortfall(returns, 0.25) == pytest.approx(-0.04)
    assert (book.gross, book.net, book.long, book.short) == (1.0, 0.5, 0.75, -0.25)
    assert book.effective_positions == pytest.approx(1 / (0.25 + 0.0625 + 0.0625))
    assert risk.stress_return(np.array([0.5, -0.5]), np.array([-0.1, -0.2])) == pytest.approx(0.05)


def test_risk_shares_sum_to_one_and_are_zero_for_an_exact_hedge() -> None:
    returns = np.random.default_rng(3).normal(0, 0.01, (200, 3))
    hedged = np.column_stack([returns[:, 0], returns[:, 0]])

    assert risk.risk_shares(np.array([0.5, 0.3, -0.2]), returns).sum() == pytest.approx(1.0)
    assert risk.risk_shares(np.array([1.0, -1.0]), hedged).tolist() == [0.0, 0.0]


def test_risk_shares_treats_missing_returns_as_zero_and_refuses_infinity() -> None:
    weights = np.array([0.6, 0.4])
    returns = np.array([[0.01, np.nan], [-0.01, 0.02], [0.03, 0.01], [0.02, -0.02]])
    filled = np.nan_to_num(returns, nan=0.0)

    np.testing.assert_allclose(
        risk.risk_shares(weights, returns), risk.risk_shares(weights, filled)
    )
    with pytest.raises(ValueError, match="asset_returns must not contain infinite values"):
        risk.risk_shares(weights, np.array([[0.01, 0.02], [0.02, np.inf]]))


def test_empty_exposure_is_explicitly_an_empty_book() -> None:
    empty = risk.exposures(np.array([]))

    assert empty.gross == empty.net == empty.long == empty.short == 0.0
    assert empty.positions == 0
    assert empty.effective_positions == empty.herfindahl == 0.0


# Reports


def test_html_and_markdown_escape_names_and_show_undefined_as_na() -> None:
    document = Document(
        "<script>x</script>",
        blocks=[TableBlock("T", [Column("<b>", "text"), Column("v")], [["a|z", None]])],
    )

    html = report.render_html(document)
    assert "<script>x" not in html and "<b>" not in html
    assert "\\|z" in report.render_markdown(document)
    assert "n/a" in report.render_markdown(document)


def test_static_charts_hold_no_script_and_no_link() -> None:
    pytest.importorskip("pygal")
    days = [dt.date(2024, 1, 1) + dt.timedelta(days=i) for i in range(60)]
    returns = {"A": np.random.default_rng(1).normal(0, 0.01, 60)}
    returns["A"][10] = np.nan
    document = Document(
        "t",
        blocks=[
            report.equity_curve(days, returns),
            report.underwater_chart(days, returns),
            report.bar_chart("w", ["x", "y"], {"w": [0.2, -0.1]}, percent=True),
        ],
    )

    html = report.render_html(document)

    assert html.count("<svg") == 3
    assert "<script" not in html
    assert set(re.findall(r"(?:https?|file)://[^\s\"'<)]+", html)) == {"http://www.w3.org/2000/svg"}


def test_interactive_charts_embed_plotly_once() -> None:
    pytest.importorskip("plotly")
    days = [dt.date(2024, 1, 1), dt.date(2024, 1, 2), dt.date(2024, 1, 3)]
    chart = report.line_chart("x", days, {"a": [1.0, float("nan"), 2.0]})
    document = Document("t", blocks=[chart, chart])

    inline = report.render_html(document, charts="interactive")
    online = report.render_html(document, charts="interactive-cdn")

    assert inline.count("plotly.js v") == 1 or len(inline) > 1_000_000
    assert "cdn.plot.ly" in online and len(online) < 200_000
    with pytest.raises(ValueError, match="charts must be one of"):
        report.render_html(document, charts="animated")


def test_a_chart_needs_one_value_per_point() -> None:
    with pytest.raises(ValueError, match="2 values for 3 points"):
        report.line_chart("x", DATES, {"a": [1.0, 2.0]})


def test_charts_are_data_in_the_json_form() -> None:
    chart = report.bar_chart("w", ["x"], {"w": [float("nan")]})

    block = report.to_dict(Document("t", blocks=[chart]))["blocks"][0]

    assert block == {
        "type": "chart",
        "title": "w",
        "dates": [],
        "series": {"w": [None]},
        "kind": "bar",
        "labels": ["x"],
    }


@pytest.mark.parametrize(
    ("name", "value", "shown"),
    [
        ("annualized_return", 0.1234, "12.34%"),
        ("sharpe_ratio", 1.23456, "1.2346"),
        ("bars", 250.0, "250"),
        ("unknown", float("nan"), "n/a"),
        ("signal", "momentum", "momentum"),
    ],
)
def test_metrics_format_by_kind(name: str, value: object, shown: str) -> None:
    assert report.format_metric(name, value) == shown


def test_a_run_report_and_a_comparison_render_from_results() -> None:
    results = {
        "kind": "backtest",
        "title": "demo",
        "period": ["2024-01-01", "2024-01-03"],
        "metrics": {"sharpe_ratio": 0.5, "annualized_return": 0.1},
        "series": {"dates": ["2024-01-01", "2024-12-31"], "net_returns": [0.0, 0.1]},
    }

    text = report.run_markdown(results, "equity.svg")
    both = report.comparison_markdown([("a", results), ("b", results)])
    chart = report.equity_chart([("a", results)])

    assert "| Sharpe ratio | 0.50 |" in text and "| 2024 | 10.00% |" in text
    assert "![Equity curve](equity.svg)" in text and "Comparison of 2 runs" in both
    assert chart is not None and chart.series["a"] == pytest.approx([1.0, 1.1])


# Audit


def test_run_folders_are_never_reused_and_results_are_json_safe(tmp_path: Path) -> None:
    now = dt.datetime(2024, 5, 1, 12, 0, tzinfo=dt.UTC)
    name = audit.run_name("My Backtest!", now)

    first, second = audit.new_run_folder(tmp_path, name), audit.new_run_folder(tmp_path, name)
    audit.write_json(second / audit.RESULTS_FILE, {"x": float("nan"), "y": (1.0, float("inf"))})

    assert name == "20240501T120000Z-my-backtest" and second.name == f"{name}-2"
    assert first.is_dir()
    assert json.loads((second / "results.json").read_text()) == {"x": None, "y": [1.0, None]}
    assert audit.latest_run(tmp_path) == second
    with pytest.raises(ValueError, match="run study first"):
        audit.latest_run(tmp_path / "none", hint="run study first")


def test_provenance_names_inputs_code_and_time() -> None:
    found = audit.provenance(
        version="1.2.3",
        where=Path(__file__),
        fingerprints={"data_fingerprint": "abc"},
        now=dt.datetime(2024, 5, 1, tzinfo=dt.UTC),
        source="demo",
    )

    assert found["created"] == "2024-05-01T00:00:00+00:00"
    assert found["data_fingerprint"] == "sha256:abc" and found["source"] == "demo"
    assert found["code_version"]["package"] == "1.2.3"


def test_group_exposures_sum_net_and_gross_and_sort_by_gross() -> None:
    assets = ["A", "B", "C", "D"]
    weights = np.array([0.3, -0.2, 0.1, 0.0])

    found = risk.group_exposures(assets, weights, {"A": "Tech", "B": "Tech", "C": "Energy"})

    assert list(found) == ["Tech", "Energy"]
    assert found["Tech"] == pytest.approx((0.1, 0.5))
    assert found["Energy"] == pytest.approx((0.1, 0.1))
    assert risk.group_exposures(["X"], np.array([0.4]), {}) == {risk.UNGROUPED: (0.4, 0.4)}


def test_simulated_history_applies_todays_weights_and_treats_gaps_as_flat() -> None:
    returns = np.array([[0.01, 0.02], [np.nan, -0.01], [0.03, 0.0]])

    history = risk.simulated_returns(np.array([0.5, -0.5]), returns)

    assert history.tolist() == pytest.approx([-0.005, 0.005, 0.015])


def test_concentration_measures_of_a_book() -> None:
    book = risk.exposures(np.array([0.4, 0.3, -0.2, 0.05, 0.03, 0.02]))

    assert book.largest == pytest.approx(0.4)
    assert book.top_five == pytest.approx(0.98)
    assert book.positions == 6
    assert risk.exposures(np.zeros(3)).effective_positions == 0.0


def test_damaged_provenance_warns_instead_of_looking_absent(tmp_path: Path) -> None:
    path = save_table(tmp_path / "r.csv", _table(A=[0.1, 0.2, 0.3]), made_by="test")
    assert read_meta(tmp_path / "none.csv") == {}

    meta_path(path).write_text("{not json", "utf-8")
    with pytest.warns(UserWarning, match="Cannot read the provenance"):
        assert read_meta(path) == {}
    meta_path(path).write_text("[1, 2]", "utf-8")
    with pytest.warns(UserWarning, match="not a JSON object"):
        assert read_meta(path) == {}


def test_the_percent_threshold_is_what_200_percent_volatility_shows_capped_at_monthly() -> None:
    assert (
        data.percent_threshold(None)
        == data.percent_threshold(12)
        == data.percent_threshold(4)
        == 0.2
    )
    assert data.percent_threshold(252) == pytest.approx(0.6745 * 2.0 / 252**0.5)
    assert data.percent_threshold(252) == pytest.approx(0.085, abs=1e-3)
    assert data.percent_threshold(365) == pytest.approx(0.0706, abs=1e-3)
    assert data.percent_threshold(52) == pytest.approx(0.187, abs=1e-3)
    assert data.percent_threshold(252, base=0.05) == 0.05


def test_daily_returns_in_percent_are_flagged_only_when_the_frequency_is_given() -> None:
    values = [0.1, -0.1, 0.09, -0.11, 0.1, -0.1, 0.12, -0.08] * 40  # median |r| is 0.1

    assert data.percent_like("fund", values) == []
    flagged = data.percent_like("fund", values, periods_per_year=252)
    assert len(flagged) == 1 and "look like percentages" in flagged[0]


@pytest.mark.parametrize(("periods", "volatility"), [(365, 0.65), (365, 1.5), (252, 1.5)])
def test_volatile_fractions_are_not_flagged(periods: int, volatility: float) -> None:
    """Crypto and levered names reach about 150% a year; their fractions are not percentages."""
    rng = np.random.default_rng(20261205)
    values = rng.normal(0.0, volatility / periods**0.5, 1000).tolist()

    assert data.percent_like("coin", values, periods_per_year=periods) == []


def test_a_low_volatility_fund_filed_in_percent_is_flagged_daily() -> None:
    """The census's Ulverston: a 2.6%-a-year credit fund filed as 0.12 for 0.12%."""
    rng = np.random.default_rng(5)
    values = (100 * rng.normal(0.0002, 0.026 / 252**0.5, 1300)).tolist()

    assert data.percent_like("fund", values, periods_per_year=252)


def test_monthly_fractions_are_not_flagged_at_twelve() -> None:
    rng = np.random.default_rng(12)
    values = rng.normal(0.0, 0.05, 240).tolist()

    assert data.percent_like("fund", values, periods_per_year=12) == []


def test_a_frequency_below_one_is_refused_with_what_to_pass() -> None:
    with pytest.raises(
        ValueError, match=r"periods_per_year is the number .* \(12 monthly, 252 daily\), not 0"
    ):
        data.percent_like("fund", [0.1], periods_per_year=0)


def test_a_file_with_one_row_per_asset_is_read_as_a_one_row_table(tmp_path: Path) -> None:
    path = tmp_path / "holdings.csv"
    path.write_text("asset,sector,weight\nAAA,Energy,0.6\nBBB,Materials,0.4\n", "utf-8")
    on = dt.date(2026, 11, 30)

    table = data.load_cross_section(path, on)

    assert table.dates == [on] and table.columns == ["AAA", "BBB"]
    assert table.values.tolist() == [[0.6, 0.4]]
    assert data.load_cross_section(path, on, column="weight").values.tolist() == [[0.6, 0.4]]


@pytest.mark.parametrize(
    ("text", "column", "message"),
    [
        ("asset,a,b\nAAA,1,2\n", None, "2 columns of numbers \\(a, b\\); name the one"),
        ("asset,weight\nAAA,0.5\nAAA,0.5\n", None, "line 3: 'AAA' is listed twice"),
        ("asset,weight\nAAA,0.5\n", "w", "no column 'w'"),
        ("asset,sector,weight\nAAA,Energy,x\n", "weight", "line 2: 'x' is not a number"),
    ],
)
def test_a_cross_section_says_what_to_fix(
    tmp_path: Path, text: str, column: str | None, message: str
) -> None:
    path = tmp_path / "bad.csv"
    path.write_text(text, "utf-8")

    with pytest.raises(TableError, match=message):
        data.load_cross_section(path, dt.date(2026, 11, 30), column)
