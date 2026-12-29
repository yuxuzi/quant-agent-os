"""The input contract (docs/input-contract.md): the platform's datasets and Quant Toolbox agree.

Decision 0047: a time of day is refused, never dropped; newest-first rows are refused, never
reversed. Core cannot import Quant Toolbox (AGENTS.md), so each keeps its own reading; these tests
keep the two identical.
"""

import datetime as dt
from pathlib import Path

import pytest

from quant_agent_os.data import DatasetError, parse_dataset
from quant_toolbox.data import TableError, load_csv, parse_dates

DAY = dt.date(2024, 1, 9)
# (label, the date it is, or None when both refuse it)
LABELS = [
    ("2024-01-09", DAY),
    ("2024-01-09 00:00:00", DAY),
    ("2024-01-09T00:00:00", DAY),
    ("2024-01-09T00:00:00Z", DAY),
    ("2024-01-09T00:00:00+00:00", DAY),
    ("2024-01-09 00:00", DAY),
    ("2024-01-09 16:00:00", None),  # a close stamped at 16:00
    ("2024-01-09T09:30:00Z", None),
    ("2024-01-09 00:00:01", None),
    ("2024-01-09T00:00:00+05:00", None),  # midnight somewhere else is not this date in UTC
]


def _platform(labels: list[str]) -> list[dt.date] | None:
    body = "date,a\n" + "".join(f"{label},0.01\n" for label in labels)
    return parse_dataset("contract", body.encode()).dates


@pytest.mark.parametrize(("label", "expected"), LABELS)
def test_a_date_label_reads_the_same_in_the_platform_and_quant_toolbox(
    label: str, expected: dt.date | None
) -> None:
    second = label.replace("2024-01-09", "2024-01-10")
    if expected is None:
        with pytest.raises(DatasetError):
            _platform([label, second])
        with pytest.raises(TableError):
            parse_dates([label, second])
    else:
        assert _platform([label, second]) == [expected, expected + dt.timedelta(days=1)]
        assert parse_dates([label, second]) == [expected, expected + dt.timedelta(days=1)]


@pytest.mark.parametrize("label", ["2024-01-09 16:00:00", "2024-01-09T09:30:00Z"])
def test_a_time_of_day_is_refused_by_both_naming_it_never_dropped(
    label: str, tmp_path: Path
) -> None:
    second = label.replace("2024-01-09", "2024-01-10")
    with pytest.raises(DatasetError, match="has a time of day") as platform:
        _platform([label, second])
    assert "write the date alone (2024-01-09)" in str(platform.value)
    path = tmp_path / "nav.csv"
    path.write_text(f"date,a\n{label},0.01\n{second},0.02\n", encoding="utf-8")
    with pytest.raises(TableError, match="has a time of day") as toolbox:
        load_csv(path)
    assert "write the date alone (2024-01-09)" in str(toolbox.value)


def test_newest_first_rows_are_refused_by_both_never_reversed(tmp_path: Path) -> None:
    body = "date,a\n2024-01-11,0.03\n2024-01-10,0.02\n2024-01-09,0.01\n"
    with pytest.raises(DatasetError, match="is newest first; reverse its rows"):
        parse_dataset("contract", body.encode())
    path = tmp_path / "nav.csv"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(TableError, match=r"newest first .*reverse the rows"):
        load_csv(path)


def test_dates_out_of_order_otherwise_are_refused_by_both(tmp_path: Path) -> None:
    body = "date,a\n2024-01-09,0.01\n2024-01-11,0.03\n2024-01-10,0.02\n"
    with pytest.raises(DatasetError, match="not in date order"):
        parse_dataset("contract", body.encode())
    path = tmp_path / "nav.csv"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(TableError, match="ascending"):
        load_csv(path)
