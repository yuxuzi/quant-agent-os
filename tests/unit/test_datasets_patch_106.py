"""1.0.6 patch (census round 1.1c): a summary row among the dates, and percent text, named."""

import pytest

from quant_agent_os.data import DatasetError, parse_dataset

DATES = "".join(f"2024-01-{day:02d},0.01\n" for day in range(2, 22))


def test_a_total_row_among_dates_is_refused_by_name_not_read_as_a_period() -> None:
    with pytest.raises(
        DatasetError, match="line 22 has 'Total' among its dates; if it is a summary"
    ):
        parse_dataset("nav", f"date,fund\n{DATES}Total,0.2\n".encode())


def test_labels_that_are_not_mostly_dates_are_served_as_before() -> None:
    dataset = parse_dataset("weights", b"asset,weight\nA,0.5\nB,0.5\n")
    assert dataset.dates is None


def test_percent_text_is_named_as_percent() -> None:
    with pytest.raises(
        DatasetError, match=r"'1\.5%' is not a number or a missing value; it is percent"
    ):
        parse_dataset("nav", b"date,fund\n2024-01-02,1.5%\n2024-01-03,0.2%\n")
