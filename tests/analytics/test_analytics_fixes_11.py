"""Released tools' bugs fixed for 1.1: a late report, a sparse asset, the weight left out of risk.

Findings C-8 (a blank final row was charged as a -30% delisting), E-17 (an asset blank on most
rows drew no warning in a backtest), and L2 (`gross_exposure` silently dropped the weight of the
assets risk left out).
"""

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from quant_agent_os.data import DirectoryDatasetStore
from quant_agent_os.runtime import ToolCall, ToolExecutor
from quant_agent_os.tools import PermissionPolicy
from quant_analytics.tools import analytics_tools

NAMES = [f"A{i:02d}" for i in range(30)]


def _write(path: Path, rows: list[list[str]], start: date = date(2023, 1, 2)) -> Path:
    lines = ["date," + ",".join(NAMES)]
    day, written = start, 0
    while written < len(rows):
        if day.weekday() < 5:
            lines.append(day.isoformat() + "," + ",".join(rows[written]))
            written += 1
        day += timedelta(days=1)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _executor(tmp_path: Path, rows: list[list[str]]) -> ToolExecutor:
    store = DirectoryDatasetStore(tmp_path / "store", units="decimal")
    store.put("rets", _write(tmp_path / "rets.csv", rows))
    signal = [[f"{(i * 7 + j) % 11 / 10:.2f}" for j in range(30)] for i in range(len(rows))]
    store.put("sig", _write(tmp_path / "sig.csv", signal))
    return ToolExecutor(analytics_tools(store), PermissionPolicy())


def _returns(bars: int) -> list[list[str]]:
    return [[f"{0.001 * ((i + j) % 5 - 2):.4f}" for j in range(30)] for i in range(bars)]


def _backtest(executor: ToolExecutor, **arguments: Any) -> dict[str, Any]:
    record = executor.execute(
        ToolCall(
            tool="run_backtest",
            arguments={
                "signal": {"dataset": "sig"},
                "returns": {"dataset": "rets"},
                "cost_bps": 10,
                **arguments,
            },
        )
    )
    assert record.status == "ok", record.error
    assert record.output is not None
    return record.output


def test_a_blank_final_row_is_a_late_report_not_a_delisting(tmp_path: Path) -> None:
    rows = _returns(120)
    rows[-1][3] = ""  # A03 has not reported the last date yet
    rows[-1][4] = rows[-2][4] = ""  # A04 stopped two dates before the end: a delisting

    output = _backtest(_executor(tmp_path, rows))

    (late,) = [w for w in output["warnings"] if "a late report" in w]
    assert "for 1 instruments (A03)" in late
    (stopped,) = [w for w in output["warnings"] if "treated as delisted" in w]
    assert "for 1 instruments (A04)" in stopped


def test_an_asset_blank_on_most_dates_is_named_with_its_share(tmp_path: Path) -> None:
    rows = _returns(120)
    for row in rows[:80]:
        row[5] = ""  # A05 has returns on 40 of 120 dates

    output = _backtest(_executor(tmp_path, rows))

    (sparse,) = [w for w in output["warnings"] if "fewer than 50% of the 120 dates" in w]
    assert "A05 (33%)" in sparse


def test_risk_reports_the_weight_it_left_out(tmp_path: Path) -> None:
    rows = _returns(60)
    for row in rows[:40]:
        row[2] = ""  # A02 has 20 of 60 dates: left out of the risk figures
    store = DirectoryDatasetStore(tmp_path / "store", units="decimal")
    store.put("rets", _write(tmp_path / "rets.csv", rows))
    executor = ToolExecutor(analytics_tools(store), PermissionPolicy())
    weights = {"A00": 0.5, "A01": 0.3, "A02": -0.2}

    record = executor.execute(
        ToolCall(
            tool="analyze_risk",
            arguments={
                "portfolio_id": "p",
                "weights": weights,
                "asset_returns": {"dataset": "rets"},
            },
        )
    )

    assert record.status == "ok", record.error
    assert record.output is not None
    assert record.output["gross_exposure"] == pytest.approx(0.8)
    assert record.output["excluded_weight"] == pytest.approx(0.2)
