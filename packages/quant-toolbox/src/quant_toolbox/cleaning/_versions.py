"""`Versions`: the original kept as it arrived, and each fixed version beside it."""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import os
import shutil
import stat
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from quant_toolbox.cleaning._check import Fix, plan_json
from quant_toolbox.cleaning._fix import Change, fix
from quant_toolbox.cleaning._table import CleaningError, RawTable, load

INDEX = "versions.json"


@dataclass(frozen=True)
class Version:
    """One version: its number (0 is the original), file, parent, fingerprint, and why it exists."""

    number: int
    file: str
    parent: int | None
    fingerprint: str  # sha256 of the table's CSV text (`RawTable.fingerprint`)
    created: str
    note: str = ""
    author: str = ""
    changes: int = 0
    source: str = ""  # version 0: where the original came from, and its bytes' sha256


def _write_new(path: Path, text: str) -> None:
    """Write ``text`` to a file that must not exist yet."""
    with path.open("x", encoding="utf-8", newline="") as handle:
        handle.write(text)


def _write_unindexed(path: Path, text: str) -> None:
    """Write ``text`` to ``path``, replacing a file an interrupted commit left unindexed."""
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    temporary.replace(path)


@contextmanager
def _commit_lock(folder: Path) -> Iterator[None]:
    """Hold the folder's commit lock, so two commits never write the same version."""
    lock = folder / "commit.lock"
    try:
        handle = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise CleaningError(
            f"Another commit to {folder} is running (lock {lock.name}); try again, or remove the "
            "lock file if no other commit is running."
        ) from None
    try:
        yield
    finally:
        os.close(handle)
        lock.unlink(missing_ok=True)


class Versions:
    """A folder of versions of one table.

    ``start`` keeps the original: a file is copied byte for byte and made read-only, and data in
    memory is kept as CSV text. ``commit`` applies a plan to the latest version (or ``base``) and
    writes the next one, with its plan and every change, without touching earlier files. A
    version's file is ``vN.csv``; its plan ``vN.plan.json``; its changes ``vN.changes.csv``.
    A version exists once ``versions.json`` lists it, so a commit that stopped before that is
    retried by committing again, which replaces the files it left.
    """

    def __init__(self, folder: Path | str) -> None:
        self.folder = Path(folder)

    def _index(self) -> list[Version]:
        path = self.folder / INDEX
        if not path.is_file():
            return []
        return [Version(**item) for item in json.loads(path.read_text("utf-8"))]

    def _save_index(self, versions: Sequence[Version]) -> None:
        path = self.folder / INDEX
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps([asdict(v) for v in versions], indent=2) + "\n", "utf-8")
        temporary.replace(path)

    def history(self) -> list[Version]:
        """Every version, the original first."""
        return self._index()

    def start(self, data: Any, *, note: str = "original", author: str = "") -> Version:
        """Keep ``data`` (a path or anything `load` reads) as version 0, the original.

        Starting again with the same original returns version 0; a different one is refused, so
        a folder holds the history of one table.
        """
        raw = load(data)
        existing = self._index()
        if existing:
            if existing[0].fingerprint != raw.fingerprint():
                raise CleaningError(
                    f"{self.folder} already keeps another original ({existing[0].file}); use a new "
                    "folder for another table."
                )
            return existing[0]
        self.folder.mkdir(parents=True, exist_ok=True)
        if isinstance(data, (str, Path)):
            original = Path(data)
            target = self.folder / f"original{original.suffix.lower()}"
            shutil.copyfile(original, target)
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            source = f"{original} (sha256 {digest})"
        else:
            target = self.folder / "original.csv"
            _write_new(target, raw.to_csv())
            source = raw.source or type(data).__name__
        target.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        version = Version(0, target.name, None, raw.fingerprint(), _now(), note, author, 0, source)
        self._save_index([version])
        return version

    def read(self, number: int | None = None) -> RawTable:
        """Version ``number`` as a raw table; the latest when None."""
        versions = self._index()
        if not versions:
            raise CleaningError(f"{self.folder} keeps no versions yet; call start first.")
        chosen = (
            versions[-1]
            if number is None
            else next((v for v in versions if v.number == number), None)
        )
        if chosen is None:
            raise CleaningError(
                f"No version {number} in {self.folder}; it has 0 to {versions[-1].number}."
            )
        return load(self.folder / chosen.file)

    def commit(
        self, plan: Sequence[Fix], *, note: str = "", author: str = "", base: int | None = None
    ) -> Version:
        """Apply ``plan`` to version ``base`` (the latest when None); keep the result as new.

        Raises `CleaningError` while another commit to the same folder is running.
        """
        if not self.folder.is_dir():
            raise CleaningError(f"{self.folder} keeps no versions yet; call start first.")
        with _commit_lock(self.folder):
            return self._commit(plan, note, author, base)

    def _commit(self, plan: Sequence[Fix], note: str, author: str, base: int | None) -> Version:
        versions = self._index()
        if not versions:
            raise CleaningError(f"{self.folder} keeps no versions yet; call start first.")
        parent = versions[-1].number if base is None else base
        before = self.read(parent)
        fixed, changes = fix(before, plan)
        number = versions[-1].number + 1
        stem = f"v{number}"
        # vN is not in the index yet, so any vN file is one an interrupted commit left behind.
        _write_unindexed(self.folder / f"{stem}.csv", fixed.to_csv())
        _write_unindexed(
            self.folder / f"{stem}.plan.json",
            plan_json(plan, before.source, before.fingerprint()),
        )
        _write_unindexed(self.folder / f"{stem}.changes.csv", _changes_csv(changes))
        version = Version(
            number, f"{stem}.csv", parent, fixed.fingerprint(), _now(), note, author, len(changes)
        )
        self._save_index([*versions, version])
        return version

    def changes(self, number: int) -> list[Change]:
        """The changes that made version ``number`` from its parent."""
        path = self.folder / f"v{number}.changes.csv"
        if not path.is_file():
            raise CleaningError(f"No changes recorded for version {number} in {self.folder}.")
        with path.open(newline="", encoding="utf-8") as handle:
            return [
                Change(
                    int(row["line"]), row["column"] or None, row["before"], row["after"], row["op"]
                )
                for row in csv.DictReader(handle)
            ]


def _changes_csv(changes: Sequence[Change]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["line", "column", "before", "after", "op"])
    writer.writerows([c.line, c.column or "", c.before, c.after, c.op] for c in changes)
    return out.getvalue()


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
