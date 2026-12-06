"""Configuration files: flat TOML keys read into a frozen dataclass, with every mistake named.

Unknown keys and wrong types are refused with a message that names them, so a typo never goes
unnoticed. A field typed ``tuple[str, ...]`` or ``tuple[int, ...]`` (or ``tuple[float, ...]``) reads
a TOML list whose every item has that element type; the element type is read from the annotation,
and a wrong item is refused by its key and position. ``bool`` is never accepted for a number, and a
float field accepts a whole number.
"""

from __future__ import annotations

import dataclasses
import json
import re
import tomllib
from pathlib import Path
from typing import Any, TypeVar

T = TypeVar("T")


class ConfigError(ValueError):
    """Raised when a configuration file is invalid; the message says which key and why."""


def read_toml(path: Path, error: type[ValueError] = ConfigError) -> dict[str, Any]:
    """Return the TOML at ``path``, or raise ``error`` naming the file and the problem."""
    try:
        return tomllib.loads(path.read_text("utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as problem:
        raise error(f"Cannot read {path}: {problem}") from problem


def load_config(path: Path, cls: type[T], error: type[ValueError] = ConfigError) -> T:
    """Read ``path`` (flat keys named like the fields of dataclass ``cls``) over its defaults."""
    fields = {field.name: field for field in dataclasses.fields(cls)}  # type: ignore[arg-type]
    data = read_toml(path, error)
    unknown = sorted(set(data) - set(fields))
    if unknown:
        raise error(f"{path}: unknown keys {', '.join(unknown)}; use {', '.join(fields)}.")
    for key, value in data.items():
        annotation = fields[key].type
        if not _type_ok(annotation, value):
            raise error(
                f"{path}: {key} must be {annotation}, not {value!r}.{_bad_item(annotation, value)}"
            )
        if str(annotation).startswith("tuple"):
            data[key] = tuple(value)
    return cls(**data)


def dump_config(config: object, header: str = "") -> str:
    """``config`` (a dataclass) as TOML that `load_config` reads back unchanged."""
    lines = [f"# {header}"] if header else []
    for name, value in dataclasses.asdict(config).items():  # type: ignore[call-overload]
        if value is not None:
            lines.append(f"{name} = {json.dumps(value)}")
    return "\n".join(lines) + "\n"


# A tuple annotation of one element type, as the dataclass writes it: tuple[int, ...], optionally
# with "| None" after it.
_TUPLE = re.compile(r"tuple\[\s*(\w+)\s*,\s*\.\.\.\s*\](?:\s*\|\s*None)?")


def _element(annotation: object) -> str | None:
    """The element type of a tuple annotation, such as ``int``, or None when it is not one."""
    match = _TUPLE.fullmatch(str(annotation))
    return match.group(1) if match else None


def _bad_item(annotation: object, value: object) -> str:
    """Where a tuple's value goes wrong, as text for the message; empty for anything else."""
    element = _element(annotation)
    if element is None or not isinstance(value, list):
        return ""
    for position, item in enumerate(value):
        if not _type_ok(element, item):
            return f" Item {position} is {item!r}, not {element}."
    return ""


def _type_ok(annotation: object, value: object) -> bool:
    text = str(annotation)
    if text.startswith("tuple"):
        element = _element(text)
        return (
            element is not None
            and isinstance(value, list)
            and all(_type_ok(element, item) for item in value)
        )
    if isinstance(value, bool):
        return text.startswith("bool")
    if text.startswith("str"):
        return isinstance(value, str)
    if text.startswith("int"):
        return isinstance(value, int)
    if text.startswith("bool"):
        return False
    return isinstance(value, int | float)  # float fields accept whole numbers
