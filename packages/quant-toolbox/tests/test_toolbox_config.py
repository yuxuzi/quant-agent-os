"""Configuration files: typed tuples read by element type, refused by name, and written back."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from quant_toolbox.data import ConfigError, dump_config, load_config


@dataclasses.dataclass(frozen=True)
class _Typed:
    names: tuple[str, ...] = ()
    counts: tuple[int, ...] | None = None
    weights: tuple[float, ...] = (0.5,)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('names = ["a", "b"]\n', _Typed(names=("a", "b"))),
        ("counts = [3, 4]\n", _Typed(counts=(3, 4))),
        ("weights = [1, 2.5]\n", _Typed(weights=(1.0, 2.5))),  # a float takes a whole number
        ("names = []\n", _Typed(names=())),
    ],
)
def test_each_tuple_element_type_reads_its_items(
    tmp_path: Path, text: str, expected: _Typed
) -> None:
    path = tmp_path / "c.toml"
    path.write_text(text)

    assert load_config(path, _Typed) == expected


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('names = ["a", 1]\n', r"names must be tuple\[str, \.\.\.\].*Item 1 is 1, not str"),
        ('names = "a"\n', "names must be tuple"),
        ('counts = ["3"]\n', r"counts must be tuple\[int, \.\.\.\].*Item 0 is '3', not int"),
        ("counts = [1.5]\n", r"Item 0 is 1\.5, not int"),
        ("counts = [true]\n", r"Item 0 is True, not int"),
        ('weights = ["x"]\n', r"weights must be tuple\[float, \.\.\.\].*Item 0"),
    ],
)
def test_a_wrong_element_type_is_refused_by_name(tmp_path: Path, text: str, message: str) -> None:
    path = tmp_path / "c.toml"
    path.write_text(text)

    with pytest.raises(ConfigError, match=message):
        load_config(path, _Typed)


def test_a_tuple_round_trips_through_dump_and_load(tmp_path: Path) -> None:
    original = _Typed(names=("#0b3d91", "#c8102e"), counts=(1, 2), weights=(0.1, 2.0))
    path = tmp_path / "c.toml"
    path.write_text(dump_config(original, "a header"))

    assert load_config(path, _Typed) == original
    assert "names = " in path.read_text()


def test_a_none_tuple_is_left_out_on_dump(tmp_path: Path) -> None:
    text = dump_config(_Typed(counts=None))

    assert "counts" not in text
    path = tmp_path / "c.toml"
    path.write_text(text)
    assert load_config(path, _Typed) == _Typed()
