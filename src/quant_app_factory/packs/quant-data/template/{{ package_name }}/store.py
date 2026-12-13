"""The data folder: every delivery and version of every source, kept and never overwritten.

Each delivery is a folder, data/<source>/<delivery>/, holding the original as it arrived (read-only)
and each fixed version beside it. Quant Toolbox's `Versions` writes those. What this module adds:
which delivery and version is current (data/<source>/current.json, moved only by `promote`), the
inbox, pruning, and the listing.
"""

from __future__ import annotations

import datetime as dt
import glob
import hashlib
import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from quant_toolbox import __version__ as toolbox_version
from quant_toolbox import cleaning
from quant_toolbox.cleaning import Change, Fix, RawTable, Version, Versions

from .config import NAME, Config, Source

CURRENT = "current.json"
RECORDS = "records.json"  # per delivery: how each version was made
VERSION_FILES = (".csv", ".plan.json", ".changes.csv")


class StoreError(ValueError):
    """A data-folder command is refused; the message says what to do instead."""


@dataclass(frozen=True)
class Pointer:
    """The version downstream code reads: its delivery, its number, and who set it, when."""

    delivery: str
    version: int
    set_at: str
    set_by: str


@dataclass(frozen=True)
class Fixed:
    """What `fix` did: the version it made (None for a dry run), and the changes and plan."""

    delivery: str
    parent: int
    version: Version | None
    changes: list[Change]
    plan: list[Fix]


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


def _write_pointer(path: Path, pointer: Pointer) -> None:
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(asdict(pointer), indent=2) + "\n", "utf-8")
    temporary.replace(path)


def rules_sha256(config: Config, source: Source) -> str | None:
    """The sha256 of the source's rules file as it is now, or None when it has none."""
    path = config.root / source.rules
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def records(config: Config, source: Source, delivery: str) -> dict[int, dict[str, Any]]:
    """Each version's record: the rules' sha256, the Quant Toolbox version, and the command."""
    path = delivery_folder(config, source, delivery) / RECORDS
    if not path.is_file():
        return {}
    return {int(number): item for number, item in json.loads(path.read_text("utf-8")).items()}


def _record(config: Config, source: Source, delivery: str, number: int, command: str) -> None:
    """Note how version ``number`` was made, beside Versions' own files."""
    folder = delivery_folder(config, source, delivery)
    kept = {str(key): value for key, value in records(config, source, delivery).items()}
    kept[str(number)] = {
        "rules_sha256": rules_sha256(config, source),
        "quant_toolbox": toolbox_version,
        "command": command,
    }
    temporary = folder / f"{RECORDS}.tmp"
    temporary.write_text(json.dumps(kept, indent=2, sort_keys=True) + "\n", "utf-8")
    temporary.replace(folder / RECORDS)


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
    if original.number not in records(config, source, name):
        _record(config, source, name, original.number, command)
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
    _write_pointer(source_folder(config, source) / CURRENT, pointer)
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


def fix(
    config: Config,
    source: Source,
    *,
    delivery: str | None = None,
    number: int | None = None,
    allow_lossy: bool = False,
    dry_run: bool = False,
    note: str = "",
    author: str = "",
    command: str = "fix",
) -> Fixed:
    """Fix a version into the next one of its delivery, with its plan and every change.

    The plan is the cleaning check's suggested plan. Lossless steps are on; a step that loses
    information is on only with ``allow_lossy``; a step that waits for a choice is never on by
    itself. A fix never makes its version current; `promote` does that.
    """
    name, base = locate(config, source, delivery=delivery, number=number)
    folder = delivery_folder(config, source, name)
    raw = Versions(folder).read(base)
    plan = cleaning.check(raw).plan
    if allow_lossy:
        plan = [
            step if step.enabled or step.decision else replace(step, enabled=True) for step in plan
        ]
    _, changes = cleaning.fix(raw, plan)  # refuses a plan that is not ready, before writing
    if dry_run:
        return Fixed(name, base, None, changes, plan)
    made = Versions(folder).commit(plan, note=note or "fix", author=author, base=base)
    _record(config, source, name, made.number, command)
    return Fixed(name, base, made, changes, plan)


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
            temporary = folder / "versions.json.tmp"
            temporary.write_text(json.dumps(remaining, indent=2) + "\n", "utf-8")
            temporary.replace(folder / "versions.json")
            if (folder / RECORDS).is_file():
                gone = {version.number for version in doomed}
                left = {
                    str(number): item
                    for number, item in records(config, source, name).items()
                    if number not in gone
                }
                (folder / RECORDS).write_text(
                    json.dumps(left, indent=2, sort_keys=True) + "\n", "utf-8"
                )
    return listed


def history(config: Config, source: Source) -> list[tuple[str, list[Version]]]:
    """Every delivery of ``source`` with its versions, the original first."""
    return [
        (name, Versions(delivery_folder(config, source, name)).history())
        for name in deliveries(config, source)
    ]
