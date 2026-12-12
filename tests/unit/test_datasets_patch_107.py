"""1.0.7 patch (census round 1.1d): the data messages name a parenthesised negative, a title or
footer line, a repeated date's lines, a text column, and Excel serial dates."""

from pathlib import Path

import pytest

from quant_agent_os.data import DatasetError, DirectoryDatasetStore, parse_dataset
from quant_agent_os.data.datasets import excel_serial_example
from quant_agent_os.data.tools import dataset_tools
from quant_agent_os.testing import check_tool


def test_accounting_parentheses_are_named_as_a_negative_with_the_fraction() -> None:
    with pytest.raises(
        DatasetError, match=r"'\(0\.53%\)' is not a number or a missing value; "
    ) as caught:
        parse_dataset("nav", b"date,fund\n2024-01-02,(0.53%)\n")
    assert "accounting parentheses are for a negative: write it as -0.0053." in str(caught.value)


def test_parentheses_without_a_percent_are_written_as_the_negative_number() -> None:
    with pytest.raises(DatasetError, match=r"write it as -0\.6432\.") as caught:
        parse_dataset("nav", b"date,fund\n2024-01-02,0.1\n2024-01-03,(0.6432)\n")
    assert "line 3, column 'fund'" in str(caught.value)


def test_a_title_above_the_header_is_named_as_one() -> None:
    data = (
        b"Grinton fund\nPerformance report, USD\ndate,fund,bench\n"
        b"2024-01-02,0.1,0.2\n2024-01-03,0.2,0.3\n"
    )
    with pytest.raises(DatasetError) as caught:
        parse_dataset("nav", data)
    assert str(caught.value) == (
        "Dataset 'nav' line 2, 'Performance report, USD', looks like a title above the header; "
        "remove the lines above the header."
    )


def test_a_text_footer_below_the_rows_is_named_as_one() -> None:
    data = b"date,fund\n2024-01-02,0.1\n2024-01-03,0.2\nSource: fund administrator\n"
    with pytest.raises(DatasetError) as caught:
        parse_dataset("nav", data)
    assert str(caught.value) == (
        "Dataset 'nav' line 4, 'Source: fund administrator', looks like a footer below the data; "
        "remove the lines below the data."
    )


def test_a_short_numeric_last_line_is_still_a_cell_count_error() -> None:
    with pytest.raises(DatasetError, match=r"^Dataset 'nav' line 4 has 1 cells, not 2\.$"):
        parse_dataset("nav", b"date,fund\n2024-01-02,0.1\n2024-01-03,0.2\n7\n")


def test_a_repeated_date_names_the_date_and_both_lines() -> None:
    data = b"date,fund\n2024-01-02,0.1\n2024-01-03,0.2\n2024-01-02,0.3\n"
    with pytest.raises(DatasetError) as caught:
        parse_dataset("nav", data)
    assert str(caught.value) == (
        "Dataset 'nav' repeats index values: 2024-01-02 is on lines 2 and 4; a restatement? "
        "keep the row that is right and remove the other."
    )


def test_a_text_column_is_named_as_text_not_as_a_bad_number() -> None:
    data = b"asset,sector,weight\nAAA,Energy,0.5\nBBB,Utilities,0.5\nCCC,Energy,0.2\n"
    with pytest.raises(DatasetError) as caught:
        parse_dataset("holdings", data, index_column="asset")
    assert str(caught.value) == (
        "Dataset 'holdings' line 2, column 'sector' holds text ('Energy'); the file needs numbers "
        "only, so move text columns to their own file."
    )


def test_one_text_cell_in_a_numeric_column_is_still_not_a_number() -> None:
    with pytest.raises(DatasetError, match=r"line 3, column 'fund': 'oops' is not a number"):
        parse_dataset("nav", b"date,fund\n2024-01-02,0.1\n2024-01-03,oops\n2024-01-04,0.2\n")


def test_dates_that_are_excel_serial_numbers_show_an_example() -> None:
    dataset = parse_dataset("nav", b"date,fund\n42704,0.1\n42705,0.2\n")
    assert excel_serial_example(dataset.index) == "42704 = 2016-11-30"
    assert excel_serial_example(["2024-01-02"]) is None
    assert excel_serial_example(["1234"]) is None


def test_list_datasets_warns_about_serial_dates_and_still_lists_the_dataset(tmp_path: Path) -> None:
    (tmp_path / "eyam_nav.csv").write_text("date,fund\n42704,0.1\n42705,0.2\n")
    (spec,) = dataset_tools(DirectoryDatasetStore(tmp_path))
    listed = check_tool(spec, {}).output
    assert listed is not None
    assert [info["id"] for info in listed["datasets"]] == ["eyam_nav"]
    assert listed["warnings"] == [
        "Dataset 'eyam_nav' has dates that look like Excel serial numbers (42704 = 2016-11-30); "
        "write them as ISO dates (YYYY-MM-DD)."
    ]
