"""The data folder: every delivery and version of every source, kept and never overwritten.

Each delivery is a folder, data/<source>/<delivery>/, holding the original as it arrived (read-only)
and each version beside it. Quant Toolbox's `Versions` writes those. A fixed version carries its
``made_by`` in ``vN.made.json``: the rules file, its sha256, the Quant Toolbox version, and the
command. The original carries the same record in ``records.json``, since it was not made by a fix.
This module adds the current pointer (data/<source>/current.json, moved only by `promote`), the
inbox, the records, and pruning.
"""

from __future__ import annotations

import datetime as dt
import glob
import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from quant_toolbox import __version__ as toolbox_version
from quant_toolbox.cleaning import RawTable, Version, Versions

from .config import NAME, Config, Source

CURRENT = "current.json"
RECORDS = "records.json"  # per delivery: the original's record (how it was kept)
VERSION_FILES = (".csv", ".plan.json", ".changes.csv", ".made.json")


class StoreError(ValueError):
    """A data-folder command is refused; the message says what to do instead."""


@dataclass(frozen=True)
class Pointer:
    """The version downstream code reads: its delivery, its number, and who set it, when."""

    delivery: str
    version: int
    set_at: str
    set_by: str


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def source_folder(config: Config, source: Source) -> Path:
    """The folder that holds one source's deliveries and its current pointer."""
    return config.data / source.name


def delivery_folder(config: Config, source: Source, delivery: str) -> Path:
    """The folder of one delivery of ``source``."""
    return source_folder(config, source) / delivery


def _delivery_name(name: str) -> str:
    if not NAME.match(name):
        raise StoreError(
            f"{name!r} is not a delivery name; use letters, digits, dashes, underscores."
        )
    return name


def deliveries(config: Config, source: Source) -> list[str]:
    """Every delivery of ``source`` that has versions, by name."""
    folder = source_folder(config, source)
    if not folder.is_dir():
        return []
    return sorted(
        path.name
        for path in folder.iterdir()
        if path.is_dir() and (path / "versions.json").is_file()
    )


def current(config: Config, source: Source) -> Pointer | None:
    """The current pointer of ``source``, or None when nothing has been promoted yet."""
    path = source_folder(config, source) / CURRENT
    if not path.is_file():
        return None
    return Pointer(**json.loads(path.read_text("utf-8")))


def _write_json(path: Path, value: Any) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", "utf-8")
    temporary.replace(path)


def rules_sha256(config: Config, source: Source) -> str | None:
    """The sha256 of the source's rules file as it is now, or None when it has none."""
    path = config.root / source.rules
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def made_by(config: Config, source: Source, delivery: str, number: int) -> dict[str, Any]:
    """How version ``number`` was made: its record, or {} when none is kept."""
    folder = delivery_folder(config, source, delivery)
    originals = folder / RECORDS
    if number == 0 and originals.is_file():
        return dict(json.loads(originals.read_text("utf-8")).get("0", {}))
    sidecar = folder / f"v{number}.made.json"
    if sidecar.is_file():
        return dict(json.loads(sidecar.read_text("utf-8"))["made_by"])
    return {}


def ingest(
    config: Config,
    source: Source,
    file: Path,
    *,
    delivery: str | None = None,
    author: str = "",
    command: str = "ingest",
) -> tuple[str, Version, bool]:
    """Keep ``file`` as the original of a delivery. Return the delivery, version 0, and whether new.

    The same bytes again are a no-op. A different file under a delivery that already exists is
    refused by `Versions`, which keeps one original per folder.
    """
    name = _delivery_name(delivery or file.stem)
    folder = delivery_folder(config, source, name)
    existed = (folder / "versions.json").is_file()
    original = Versions(folder).start(file, note="original", author=author)
    _write_json(
        folder / RECORDS,
        {
            "0": {
                "command": command,
                "quant_toolbox": toolbox_version,
                "rules_sha256": rules_sha256(config, source),
                "rules": source.rules,
            }
        },
    )
    return name, original, not existed


def inbox_files(config: Config, source: Source) -> list[Path]:
    """The files in ``source``'s inbox, by name. Refuses an inbox that matches none."""
    matches = sorted(Path(item) for item in glob.glob(str(config.root / source.inbox)))
    matches = [path for path in matches if path.is_file()]
    if not matches:
        raise StoreError(
            f"The inbox of {source.name} ({source.inbox}) matches no file; check the glob in "
            "config.toml or put a delivery there."
        )
    return matches


def promote(
    config: Config,
    source: Source,
    number: int,
    *,
    delivery: str | None = None,
    author: str = "",
) -> Pointer:
    """Make version ``number`` of ``delivery`` (the latest delivery by default) the current one."""
    name = delivery or _latest(config, source)
    Versions(delivery_folder(config, source, name)).read(number)  # refuses a version it lacks
    pointer = Pointer(name, number, _now(), author)
    _write_json(source_folder(config, source) / CURRENT, asdict(pointer))
    return pointer


def _latest(config: Config, source: Source) -> str:
    names = deliveries(config, source)
    if not names:
        raise StoreError(f"{source.name} has no deliveries yet; run ingest {source.name} first.")
    return names[-1]


def locate(
    config: Config, source: Source, *, delivery: str | None, number: int | None
) -> tuple[str, int]:
    """The delivery and version a command means: the current one unless it names them."""
    pointer = current(config, source)
    if delivery is None:
        if pointer is None:
            raise StoreError(
                f"{source.name} has no current version yet; promote one with "
                f"promote {source.name} N, or name a --delivery and a --version."
            )
        delivery = pointer.delivery
    if number is None:
        if pointer is None or pointer.delivery != delivery:
            raise StoreError(f"Name the version of {delivery} with --version N.")
        number = pointer.version
    return delivery, number


def read_version(config: Config, source: Source, *, delivery: str, number: int) -> RawTable:
    """Version ``number`` of ``delivery`` as a raw table."""
    return Versions(delivery_folder(config, source, delivery)).read(number)


def prune(config: Config, source: Source, *, yes: bool = False) -> list[Path]:
    """Remove the versions beyond ``keep`` in each delivery, and list them.

    Kept: each original, the current version, and the last ``keep`` versions of its delivery.
    Nothing is removed unless ``yes``; the list is what would go.
    """
    pointer = current(config, source)
    listed: list[Path] = []
    for name in deliveries(config, source):
        folder = delivery_folder(config, source, name)
        versions = Versions(folder).history()
        numbers = [version.number for version in versions if version.number != 0]
        kept = set(numbers[-config.keep :])
        if pointer is not None and pointer.delivery == name:
            kept.add(pointer.version)
        doomed = [version for version in versions if version.number and version.number not in kept]
        for version in doomed:
            files = [folder / f"v{version.number}{suffix}" for suffix in VERSION_FILES]
            listed += files
            if yes:
                for path in files:
                    path.unlink(missing_ok=True)
        if yes and doomed:
            remaining = [asdict(version) for version in versions if version not in doomed]
            _write_json(folder / "versions.json", remaining)
    return listed


def history(config: Config, source: Source) -> list[tuple[str, list[Version]]]:
    """Every delivery of ``source`` with its versions, the original first."""
    return [
        (name, Versions(delivery_folder(config, source, name)).history())
        for name in deliveries(config, source)
    ]
