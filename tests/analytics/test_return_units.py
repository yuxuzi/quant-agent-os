"""Return units are declared, never inferred (decision 0047; census scenario SC-06).

A dataset read as returns must declare decimal or percent where it is configured: a folder's
units.toml, a mapping's ``units``, or a store's ``units=``. Undeclared is refused with the fix;
percent is read as decimals; a declaration is never second-guessed from the values.
"""

from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from quant_agent_os.data import (
    DirectoryDatasetStore,
    MemoryDatasetStore,
    ReturnUnitsError,
    read_units_file,
    write_units,
)
from quant_agent_os.runtime import ToolCall, ToolExecutor
from quant_agent_os.tools import PermissionPolicy, ToolRegistry
from quant_analytics.tools import analytics_tools
from quant_strategies import Limits, Store, Strategy
from quant_strategies.strategy_store import strategy_store

FUND = [0.012, -0.004, 0.021, -0.015, 0.008, 0.017, -0.006, 0.011, 0.002, -0.009, 0.014, 0.005]
MARKET = [0.010, -0.002, 0.015, -0.012, 0.006, 0.012, -0.004, 0.009, 0.001, -0.007, 0.010, 0.004]
# A money-market fund: its returns in percent are the size of an ordinary fund's in decimals.
TBILL = [
    0.0035,
    0.0041,
    0.0038,
    0.0036,
    0.0040,
    0.0039,
    0.0037,
    0.0042,
    0.0036,
    0.0038,
    0.0040,
    0.0039,
]


def _write(folder: Path, name: str, columns: dict[str, list[float]], scale: float = 1.0) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    rows = ["date," + ",".join(columns)]
    rows += [
        f"2024-{month:02d}-28," + ",".join(repr(values[row] * scale) for values in columns.values())
        for row, month in enumerate(range(1, 13))
    ]
    (folder / f"{name}.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")


def _performance(store: Any, dataset: str = "nav") -> Any:
    executor = ToolExecutor(analytics_tools(store), PermissionPolicy())
    return executor.execute(
        ToolCall(
            tool="analyze_performance",
            arguments={
                "returns": {"dataset": dataset, "column": "fund"},
                "benchmark": {"dataset": dataset, "column": "market"},
            },
        )
    )


def test_returns_with_no_declared_units_are_refused_with_the_fix(tmp_path: Path) -> None:
    _write(tmp_path, "nav", {"fund": FUND, "market": MARKET})
    record = _performance(DirectoryDatasetStore(tmp_path))

    assert record.status == "error"
    assert "units are not declared" in (record.error or "")
    assert 'units.toml beside them with default = "decimal"' in (record.error or "")
    assert "does not infer units" in (record.error or "")


def test_percent_declared_is_read_as_the_same_decimals(tmp_path: Path) -> None:
    _write(tmp_path / "decimal", "nav", {"fund": FUND, "market": MARKET})
    _write(tmp_path / "percent", "nav", {"fund": FUND, "market": MARKET}, scale=100.0)
    write_units(tmp_path / "decimal", "decimal")
    write_units(tmp_path / "percent", "percent")

    decimal = _performance(DirectoryDatasetStore(tmp_path / "decimal"))
    percent = _performance(DirectoryDatasetStore(tmp_path / "percent"))

    assert decimal.status == percent.status == "ok", (decimal.error, percent.error)
    for name, value in decimal.output["metrics"].items():
        if isinstance(value, float):
            assert percent.output["metrics"][name] == pytest.approx(value, rel=1e-12, abs=1e-15)


def test_a_money_market_fund_in_percent_is_right_only_because_it_is_declared(
    tmp_path: Path,
) -> None:
    """SC-06: no check can tell these percent returns from decimals; the declaration does."""
    _write(tmp_path, "nav", {"fund": TBILL, "market": TBILL}, scale=100.0)
    store = DirectoryDatasetStore(tmp_path)

    write_units(tmp_path, "decimal")  # declared wrong: the platform does not second-guess it
    wrong = _performance(store).output["metrics"]["annualized_return"]
    write_units(tmp_path, "percent")
    right = _performance(store).output["metrics"]["annualized_return"]

    truth = 1.0
    for value in TBILL:
        truth *= 1.0 + value
    assert right == pytest.approx(truth - 1.0, rel=1e-9)  # twelve months: one year
    assert wrong > 100.0 * right  # the declaration, not the values, decides


def test_one_dataset_declared_apart_from_the_default(tmp_path: Path) -> None:
    write_units(tmp_path, "decimal")
    write_units(tmp_path, "percent", "admin_nav")

    assert read_units_file(tmp_path / "units.toml") == {"*": "decimal", "admin_nav": "percent"}
    _write(tmp_path, "admin_nav", {"fund": FUND, "market": MARKET}, scale=100.0)
    _write(tmp_path, "nav", {"fund": FUND, "market": MARKET})
    store = DirectoryDatasetStore(tmp_path)
    assert store.get("admin_nav").info().units == "percent"
    assert store.get("nav").info().units == "decimal"
    admin = _performance(store, "admin_nav").output["metrics"]["annualized_return"]
    plain = _performance(store, "nav").output["metrics"]["annualized_return"]
    assert admin == pytest.approx(plain, rel=1e-12)


@pytest.mark.parametrize(
    "text",
    [
        'default = "percentage"\n',
        "[datasets]\nnav = 1\n",
        'units = "decimal"\n',
        "default = \n",
    ],
)
def test_a_broken_units_file_is_refused_not_ignored(tmp_path: Path, text: str) -> None:
    _write(tmp_path, "nav", {"fund": FUND, "market": MARKET})
    (tmp_path / "units.toml").write_text(text, encoding="utf-8")

    with pytest.raises(ReturnUnitsError):
        DirectoryDatasetStore(tmp_path).get("nav")


def test_a_window_keeps_the_declared_units(tmp_path: Path) -> None:
    _write(tmp_path, "nav", {"fund": FUND, "market": MARKET}, scale=100.0)
    write_units(tmp_path, "percent")
    executor = ToolExecutor(analytics_tools(DirectoryDatasetStore(tmp_path)), PermissionPolicy())
    record = executor.execute(
        ToolCall(
            tool="analyze_risk",
            arguments={
                "portfolio_id": "p",
                "weights": {"fund": 0.5, "market": 0.5},
                "asset_returns": {"dataset": "nav"},
            },
        )
    )
    assert record.status == "ok", record.error
    assert record.output["volatility"] < 0.2  # read as decimals; in percent it would be 100 times


def test_a_served_strategy_backtest_reads_returns_by_their_declared_units() -> None:
    frame = pd.DataFrame(
        {"a": FUND, "b": MARKET}, index=pd.date_range("2024-01-31", periods=12, freq="ME")
    )
    strategy = Strategy(
        name="half",
        version="1.0.0",
        rule=lambda history: [0.5, 0.5],
        params={},
        limits=Limits(long_only=True, gross=1.0),
        convention="Half in each.",
        warmup=0,
    )
    app = strategy_store(Store([strategy]))

    def backtest(datasets: MemoryDatasetStore) -> Any:
        executor = ToolExecutor(ToolRegistry(app.tools(datasets=datasets)), PermissionPolicy())
        return executor.execute(
            ToolCall(
                tool="strategy_backtest",
                arguments={"strategy": "half", "returns": {"dataset": "r"}},
            )
        )

    undeclared = MemoryDatasetStore()
    undeclared.put("r", frame)
    assert "units are not declared" in (backtest(undeclared).error or "")
    decimal, percent = MemoryDatasetStore(), MemoryDatasetStore()
    decimal.put("r", frame, units="decimal")
    percent.put("r", frame * 100.0, units="percent")
    first, second = backtest(decimal), backtest(percent)
    assert first.status == second.status == "ok", (first.error, second.error)
    assert second.output["total_return_net"] == pytest.approx(
        first.output["total_return_net"], rel=1e-12
    )
