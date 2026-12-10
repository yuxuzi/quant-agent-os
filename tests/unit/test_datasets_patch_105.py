"""1.0.5 patch: day-first and month-first text dates, a repeated column named, and a consistent
read while a dataset file is being changed."""

from datetime import date
from pathlib import Path

import pytest

from quant_agent_os.data import DatasetError, DirectoryDatasetStore, parse_dataset


def test_day_first_text_dates_are_read_when_the_whole_column_is_day_first() -> None:
    dataset = parse_dataset(
        "nav", b"date,fund\n30/11/2018,0.01\n29/12/2018,0.02\n31/01/2019,0.03\n"
    )
    assert dataset.dates == [date(2018, 11, 30), date(2018, 12, 29), date(2019, 1, 31)]


def test_month_first_text_dates_with_dashes_are_read_when_the_whole_column_is_month_first() -> None:
    dataset = parse_dataset(
        "nav", b"date,fund\n11-30-2018,0.01\n12-29-2018,0.02\n01-31-2019,0.03\n"
    )
    assert dataset.dates == [date(2018, 11, 30), date(2018, 12, 29), date(2019, 1, 31)]


def test_a_column_both_readings_parse_is_refused_as_ambiguous() -> None:
    with pytest.raises(DatasetError) as caught:
        parse_dataset("nav", b"date,fund\n01/02/2024,0.01\n03/04/2024,0.02\n")
    assert (
        "Dataset 'nav' writes its dates as 01/02/2024, which is ambiguous between day first "
        "and month first; write them as YYYY-MM-DD." in str(caught.value)
    )


def test_labels_that_are_neither_reading_have_no_dates_as_before() -> None:
    dataset = parse_dataset("nav", b"date,fund\nJan 2024,0.01\nFeb 2024,0.02\n")
    assert dataset.dates is None


def test_a_repeated_column_is_named() -> None:
    with pytest.raises(DatasetError) as caught:
        parse_dataset("returns", b"date,LAN000,LAN001,LAN000\n2024-01-01,1,2,3\n")
    assert (
        "Dataset 'returns' needs a unique, non-empty name per column (repeated: 'LAN000')."
        in str(caught.value)
    )


def test_a_blank_column_name_is_named_by_position() -> None:
    with pytest.raises(DatasetError) as caught:
        parse_dataset("returns", b"date,,LAN001\n2024-01-01,1,2\n")
    assert "(no name for column 2)." in str(caught.value)


def _write_nav(path: Path, value: str) -> None:
    path.write_text(f"date,fund\n2024-01-01,{value}\n2024-01-02,{value}\n", encoding="utf-8")


def test_a_read_that_overlaps_a_write_is_read_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = DirectoryDatasetStore(tmp_path)
    _write_nav(tmp_path / "nav.csv", "0.5")
    target = tmp_path / "nav.csv"
    original = Path.read_bytes
    reads: list[int] = []

    def swapping_read(self: Path) -> bytes:
        data = original(self)
        if self == target:
            reads.append(len(data))
            if len(reads) == 1:  # a write lands between the first read and the second check
                _write_nav(target, "0.25000000")
        return data

    monkeypatch.setattr(Path, "read_bytes", swapping_read)
    dataset = store.get("nav")
    assert dataset.columns["fund"] == [0.25, 0.25]
    assert len(reads) == 2


def test_a_dataset_that_keeps_changing_is_refused_after_three_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = DirectoryDatasetStore(tmp_path)
    _write_nav(tmp_path / "nav.csv", "0.5")
    target = tmp_path / "nav.csv"
    original = Path.read_bytes
    writes = iter(range(1, 100))

    def always_changing(self: Path) -> bytes:
        data = original(self)
        if self == target:
            _write_nav(target, "0." + "0" * next(writes) + "1")
        return data

    monkeypatch.setattr(Path, "read_bytes", always_changing)
    with pytest.raises(DatasetError, match="is being changed by another command"):
        store.get("nav")
