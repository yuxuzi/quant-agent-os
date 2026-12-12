"""1.0.7 patch (census round 1.1d): analytics warnings and refusals name the id change, the one
outlying cell, and serial dates, rather than the old wording."""

from datetime import date, timedelta

import numpy as np
import pytest
from pydantic import ValidationError

from quant_agent_os.data import Dataset
from quant_analytics.computed import PerformanceInput
from quant_analytics.signals import Panel, _identifier_changes
from quant_analytics.tools import _id_change_hint

SMALL = [0.01, -0.02, 0.015, 0.004, -0.008, 0.012]


def test_one_value_far_outside_small_returns_is_named_as_a_typo() -> None:
    with pytest.raises(ValidationError) as caught:
        PerformanceInput(series_id="f", returns=[*SMALL, -1.5], periods_per_year=252)
    message = str(caught.value)
    assert "return 7 is -1.5" in message
    assert "that one value is far outside the rest of the series: a typo" in message
    assert "looks like percentages" not in message
    assert "give them as fractions" not in message


def test_a_series_of_typical_percent_size_still_reads_as_percentages() -> None:
    with pytest.raises(ValidationError) as caught:
        PerformanceInput(series_id="f", returns=[0.5, -1.7, 0.2, 0.3], periods_per_year=12)
    assert "looks like percentages, or the value is mistyped" in str(caught.value)


def test_a_late_start_right_after_another_id_ends_is_hinted() -> None:
    columns = {
        "ZEL039": [0.01, 0.02, 0.03, 0.04, float("nan"), float("nan")],
        "ZEL039N": [float("nan"), float("nan"), float("nan"), float("nan"), 0.01, 0.02],
    }
    table = Dataset(id="returns", columns=columns, fingerprint="x")
    assert _id_change_hint(table, "ZEL039N") == (
        "(ZEL039N starts where ZEL039 ends: an identifier change? risk leaves its weight out)"
    )
    assert _id_change_hint(table, "ZEL039") is None


def test_a_late_start_far_from_any_end_gets_no_hint() -> None:
    columns = {
        "AAA": [0.01, 0.02, 0.03, 0.04, 0.05, 0.06],
        "BBB": [float("nan"), float("nan"), float("nan"), 0.01, 0.02, 0.03],
    }
    table = Dataset(id="returns", columns=columns, fingerprint="x")
    assert _id_change_hint(table, "BBB") is None


def _panel(returns: list[list[float]], names: list[str]) -> Panel:
    matrix = np.array(returns, dtype=np.float64).T
    start = date(2024, 1, 1)
    dates = [start + timedelta(days=at) for at in range(matrix.shape[0])]
    signal = np.zeros_like(matrix)
    return Panel(dates=dates, instruments=names, signal=signal, returns=matrix, sources=[])


def test_a_delisted_id_that_ends_where_another_starts_is_named_as_an_identifier_change() -> None:
    nan = float("nan")
    panel = _panel(
        [
            [0.01, 0.02, 0.03, nan, nan, nan],  # ALD039 ends at period 3
            [nan, nan, nan, 0.01, 0.02, 0.03],  # ALD039N starts at period 4, one period on
            [0.01, 0.02, 0.03, 0.04, 0.05, 0.06],  # ALD001 runs throughout
            [0.01, 0.02, 0.03, 0.04, 0.05, 0.06],  # OTHER runs throughout
        ],
        ["ALD039", "ALD039N", "ALD001", "OTHER"],
    )
    warnings = _identifier_changes(panel, ["ALD039"], -0.3)
    assert warnings == [
        "ALD039 ends where ALD039N starts: an identifier change, not a delisting? its -30% "
        "delisting loss may be wrong."
    ]
