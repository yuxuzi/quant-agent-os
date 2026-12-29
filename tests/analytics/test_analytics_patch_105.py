"""1.0.5 patch: refusals and warnings name the cell, the total loss, dropped rows, and blanks."""

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from quant_agent_os.data import DirectoryDatasetStore
from quant_agent_os.registration import FrameRef
from quant_agent_os.runtime import ToolCall, ToolExecutor
from quant_agent_os.tools import PermissionPolicy
from quant_analytics.computed import PerformanceInput, RiskInput
from quant_analytics.tools import _Resolver, analytics_tools

SMALL = [0.01, -0.02, 0.015, 0.004, -0.008, 0.012]


def _write(path: Path, header: str, rows: list[str]) -> Path:
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return path


def _daily_rows(count: int, cells: list[list[str]]) -> list[str]:
    start = date(2024, 1, 1)
    return [",".join([(start + timedelta(days=i)).isoformat(), *cells[i]]) for i in range(count)]


# Item 1: the refusal names the first offending series and its value, and the cause by value.


def test_exactly_minus_one_is_named_a_total_loss_with_the_fix() -> None:
    with pytest.raises(ValidationError) as caught:
        PerformanceInput(series_id="f", returns=[0.01, 0.02, -1.0, 0.01], periods_per_year=252)
    message = str(caught.value)
    assert "returns must be finite and above -1 (a loss of more than 100%)" in message
    assert "return 3 is -1" in message
    assert "a total loss of 100%" in message
    assert "end the series at its last value before the loss" in message
    assert "fractions" not in message  # the percent hint is for percent series only


def test_a_percent_series_gets_the_percent_hint() -> None:
    with pytest.raises(ValidationError) as caught:
        PerformanceInput(series_id="f", returns=[0.5, -1.7, 0.2, 0.3], periods_per_year=12)
    message = str(caught.value)
    assert "return 2 is -1.7" in message
    assert "looks like percentages, or the value is mistyped" in message
    assert "give them as fractions, 0.01 for 1%" in message


def test_a_small_series_below_minus_one_is_checked_not_called_percent() -> None:
    with pytest.raises(ValidationError) as caught:
        PerformanceInput(series_id="f", returns=[*SMALL, -1.2], periods_per_year=252)
    message = str(caught.value)
    assert "return 7 is -1.2" in message
    assert "so check this value" in message
    assert "percentages" not in message and "fractions" not in message


def test_risk_names_the_first_offending_asset_and_its_period() -> None:
    with pytest.raises(ValidationError) as caught:
        RiskInput(
            portfolio_id="p",
            weights={"AAA": 0.5, "BBB": 0.5},
            asset_returns={"AAA": SMALL, "BBB": [0.01, -1.0, *SMALL[2:]]},
            periods_per_year=252,
        )
    message = str(caught.value)
    assert "asset_returns must be finite and above -1" in message
    assert "'BBB' has -1 at period 2" in message
    assert "a total loss of 100%" in message


def test_panel_names_the_asset_and_the_date_of_the_bad_return(tmp_path: Path) -> None:
    store = DirectoryDatasetStore(tmp_path / "store", units="decimal")
    rows = _daily_rows(
        6,
        [
            ["0.1", "0.2"],
            ["0.1", "0.2"],
            ["0.1", "0.2"],
            ["0.1", "0.2"],
            ["0.1", "-3.5"],
            ["0.1", "0.2"],
        ],
    )
    store.put(
        "sig", _write(tmp_path / "s.csv", "date,AAA,BBB", [r.replace("0.1", "1.0") for r in rows])
    )
    store.put("ret", _write(tmp_path / "r.csv", "date,AAA,BBB", rows))
    with pytest.raises(ValueError) as caught:
        _Resolver(store).panel(FrameRef(dataset="sig"), FrameRef(dataset="ret"))
    message = str(caught.value)
    assert "Returns in 'ret' must be above -1 (a loss of more than 100%): " in message
    assert "'BBB' has -3.5 on 2024-01-05; " in message
    # One cell far outside the rest of the series, not the whole series as percentages (1.0.7).
    assert "that one value is far outside the rest of the series: a typo" in message
    assert "looks like percentages" not in message


# Item 2: a left-out asset that ended in a total loss says so, with its date.


def test_a_left_out_asset_that_ended_in_a_total_loss_says_so(tmp_path: Path) -> None:
    store = DirectoryDatasetStore(tmp_path / "store", units="decimal")
    cells = []
    for i in range(20):
        if i < 5:
            die = "0.01"
        elif i == 5:
            die = "-1.0"
        else:
            die = ""  # blank after the loss: a delisting
        cells.append(["0.01", "0.005", die])
    store.put("book", _write(tmp_path / "b.csv", "date,AAA,BBB,DIE", _daily_rows(20, cells)))
    executor = ToolExecutor(analytics_tools(store), PermissionPolicy())
    weights = {"AAA": 0.5, "BBB": 0.3, "DIE": 0.2}
    result = executor.execute(
        ToolCall(
            tool="analyze_risk",
            arguments={
                "portfolio_id": "p",
                "weights": weights,
                "asset_returns": {"dataset": "book"},
            },
        )
    )
    assert result.status == "ok", result.error
    assert result.output is not None
    (warning,) = [w for w in result.output["warnings"] if "DIE" in w and "Left out" in w]
    assert "fewer than 90% of the dates in 'book'" in warning
    assert "DIE: its last return is a total loss (-100%) on 2024-01-06." in warning


# Item 4: when dropped blank rows leave no frequency, the message says how many dates remain.


def test_no_frequency_after_dropping_blank_rows_says_how_many_remain(tmp_path: Path) -> None:
    store = DirectoryDatasetStore(tmp_path / "store", units="decimal")
    start = date(2024, 1, 1)
    rows = []
    for i in range(12):  # 45-day spacing: no frequency the dates show
        day = (start + timedelta(days=45 * i)).isoformat()
        value = "" if i in (3, 7, 9) else "0.01"
        rows.append(f"{day},{value}")
    store.put("nav", _write(tmp_path / "n.csv", "date,fund", rows))
    executor = ToolExecutor(analytics_tools(store), PermissionPolicy())
    result = executor.execute(
        ToolCall(
            tool="analyze_performance",
            arguments={"returns": {"dataset": "nav", "column": "fund"}},
        )
    )
    assert result.status == "error"
    assert (
        "The dates do not show a frequency; after dropping rows with a blank in any series, "
        "9 of 12 dates remain; pass periods_per_year" in (result.error or "")
    )


# Item 6: blank returns are counted once, with the asset that has most.


def test_blank_returns_are_counted_once_with_the_asset_most_blank(tmp_path: Path) -> None:
    store = DirectoryDatasetStore(tmp_path / "store", units="decimal")
    rows = _daily_rows(
        8,
        [
            ["0.01", "", "0.02"],
            ["0.01", "", ""],
            ["0.01", "0.03", ""],
            ["0.01", "", "0.02"],
            ["0.01", "0.02", "0.01"],
            ["0.01", "0.01", "0.01"],
            ["0.01", "0.01", "0.01"],
            ["0.01", "0.01", "0.01"],
        ],
    )
    store.put("sig", _write(tmp_path / "s.csv", "date,AAA,BBB,CCC", rows))
    store.put("ret", _write(tmp_path / "r.csv", "date,AAA,BBB,CCC", rows))
    _panel, notes = _Resolver(store).panel(FrameRef(dataset="sig"), FrameRef(dataset="ret"))
    blank = [n for n in notes if "blank returns" in n]
    assert blank == ["5 blank returns in 'ret', most in BBB (3); they are left out cell by cell."]


def test_unusual_returns_are_warned_for_the_first_three_series_and_the_rest_counted() -> None:
    from quant_analytics.tools import _unusual_warnings

    rng = np.random.default_rng(5)
    series = {}
    for number in range(5):
        values = rng.normal(0.0, 0.01, 300)
        values[100] = 1.0  # a value 100 times too large
        series[f"A{number}"] = values
    series["clean"] = rng.normal(0.0, 0.01, 300)

    warnings = _unusual_warnings(series, None)

    assert [w.split(" ")[0] for w in warnings[:3]] == ["A0", "A1", "A2"]
    assert warnings[3] == "2 more series have unusual returns of the same kinds."
    assert len(warnings) == 4
