"""config.toml, read into frozen values. A mistake is refused by name, with the line to change."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

Kind = Literal["returns", "prices", "weights"]
KINDS: tuple[Kind, ...] = ("returns", "prices", "weights")
SHAPES = ("wide", "long", "auto")  # auto reads each delivery with qf.shape
PROMOTES = ("never", "clean")  # run promotes a version with no error finding only when "clean"
PROJECT_KEYS = ("data", "keep", "reports", "promote")
SOURCE_KEYS = ("name", "inbox", "shape", "kind", "rules", "date", "id", "value")
NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")


class ConfigError(ValueError):
    """config.toml is refused; the message names the line to change."""


@dataclass(frozen=True)
class Source:
    """One source: where its deliveries land, what its values are, and the rules that check it."""

    name: str
    inbox: str
    shape: str
    kind: Kind
    rules: str
    date: str | None = None  # the date column (long and auto)
    id: str | None = None  # the id column (long; auto may pick it)
    value: str | None = None  # the value column (long)


@dataclass(frozen=True)
class Config:
    """The project's configuration; paths are relative to the folder that holds config.toml."""

    root: Path
    data: Path
    reports: Path
    keep: int
    promote: str  # "never" (a version is made current by promote only) or "clean" (by run too)
    sources: tuple[Source, ...]

    def source(self, name: str) -> Source:
        """Return the source called ``name``; refuse a name config.toml does not declare."""
        for source in self.sources:
            if source.name == name:
                return source
        declared = ", ".join(source.name for source in self.sources)
        raise ConfigError(f"No source {name!r} in config.toml; it declares {declared}.")


def _table(value: Any, where: str, path: Path) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"{path}: {where} must be a table of keys, not {value!r}.")
    return cast(dict[str, Any], value)


def _known(table: dict[str, Any], allowed: tuple[str, ...], where: str, path: Path) -> None:
    for key in table:
        if key not in allowed:
            raise ConfigError(
                f"{path}: {where} has the unknown key {key!r}; it takes {', '.join(allowed)}."
            )


def _text(table: dict[str, Any], key: str, where: str, path: Path) -> str:
    if key not in table:
        raise ConfigError(f"{path}: {where} needs the key {key!r}.")
    value = table[key]
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{path}: {where} {key!r} must be non-empty text, not {value!r}.")
    return value


def _choice(
    table: dict[str, Any], key: str, choices: tuple[str, ...], where: str, path: Path
) -> str:
    value = _text(table, key, where, path)
    if value not in choices:
        raise ConfigError(
            f"{path}: {where} {key!r} is {value!r}; it must be one of {', '.join(choices)}."
        )
    return value


def load_config(path: Path | str = "config.toml") -> Config:
    """Read ``path`` (config.toml) and return the project's configuration, or refuse it."""
    path = Path(path)
    if not path.is_file():
        raise ConfigError(
            f"No {path} here; run the command in the project folder, or pass --config."
        )
    try:
        document = tomllib.loads(path.read_text("utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path} is not valid TOML: {error}") from None
    _known(document, ("project", "source"), "the file", path)
    project = _table(document.get("project", {}), "[project]", path)
    _known(project, PROJECT_KEYS, "[project]", path)
    keep = project.get("keep", 10)
    if isinstance(keep, bool) or not isinstance(keep, int) or keep < 1:
        raise ConfigError(
            f"{path}: [project] keep must be a whole number of at least 1, not {keep!r}."
        )
    promote = "never"
    if "promote" in project:
        promote = _choice(project, "promote", PROMOTES, "[project]", path)
    root = path.resolve().parent
    listed = document.get("source")
    if not isinstance(listed, list) or not listed:
        raise ConfigError(
            f"{path} declares no [[source]]; add one with a name, inbox, shape, kind, and rules."
        )
    sources: list[Source] = []
    for number, item in enumerate(listed, start=1):
        table = _table(item, f"[[source]] number {number}", path)
        name = _text(table, "name", f"[[source]] number {number}", path)
        where = f"[[source]] {name}"
        _known(table, SOURCE_KEYS, where, path)
        if not NAME.match(name):
            raise ConfigError(
                f"{path}: {where} has a name that is not letters, digits, dashes, or underscores."
            )
        if any(source.name == name for source in sources):
            raise ConfigError(f"{path}: the source name {name!r} is declared twice; rename one.")
        shape = _choice(table, "shape", SHAPES, where, path) if "shape" in table else "wide"
        kind = _choice(table, "kind", KINDS, where, path) if "kind" in table else "prices"
        date = _text(table, "date", where, path) if "date" in table else None
        column_id = _text(table, "id", where, path) if "id" in table else None
        value = _text(table, "value", where, path) if "value" in table else None
        if shape == "long" and not (date and column_id and value):
            raise ConfigError(
                f'{path}: {where} has shape = "long", which needs date, id, and value: name the '
                "columns that hold the dates, the ids, and the numbers."
            )
        sources.append(
            Source(
                name=name,
                inbox=_text(table, "inbox", where, path),
                shape=shape,
                kind=cast(Kind, kind),
                rules=_text(table, "rules", where, path)
                if "rules" in table
                else f"rules/{name}.toml",
                date=date,
                id=column_id,
                value=value,
            )
        )
    return Config(
        root=root,
        data=root / _folder(project, "data", "data", path),
        reports=root / _folder(project, "reports", "reports", path),
        keep=keep,
        promote=promote,
        sources=tuple(sources),
    )


def _folder(project: dict[str, Any], key: str, default: str, path: Path) -> str:
    if key not in project:
        return default
    return _text(project, key, "[project]", path)
