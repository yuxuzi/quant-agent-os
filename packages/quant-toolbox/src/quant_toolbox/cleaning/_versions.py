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
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from quant_toolbox.cleaning._check import Fix, plan_json
from quant_toolbox.cleaning._fix import Change, fix
from quant_toolbox.cleaning._table import CleaningError, RawTable, _text, load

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
    A version made by `record` (a fix no text plan describes) has ``vN.made.json`` in place of
    its plan. A version exists once ``versions.json`` lists it, so a commit or record that
    stopped before that is retried by doing it again, which replaces the files it left.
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
        (self.folder / f"{stem}.made.json").unlink(missing_ok=True)
        _write_unindexed(self.folder / f"{stem}.changes.csv", _changes_csv(changes))
        version = Version(
            number, f"{stem}.csv", parent, fixed.fingerprint(), _now(), note, author, len(changes)
        )
        self._save_index([*versions, version])
        return version

    def record(
        self,
        table: RawTable,
        changes: Sequence[Change],
        *,
        made_by: Mapping[str, Any],
        note: str = "",
        author: str = "",
        base: int | None = None,
    ) -> Version:
        """Keep ``table``, already fixed, as the next version, with its ``changes`` from ``base``.

        For a fix a text plan cannot describe (a scale, a sign flip, a join; see
        `cleaning.from_fixed`). ``made_by`` says what made it, as JSON (say the rules file and its
        sha256); it is kept in ``vN.made.json`` with the parent's source and fingerprint, in place
        of a plan. ``changes`` name lines of ``vN.csv`` (0 for a row no longer in it).

        Raises `CleaningError` while another commit or record to the same folder is running, and
        before writing anything when ``made_by`` is not JSON or ``base`` is not a version.
        """
        if not self.folder.is_dir():
            raise CleaningError(f"{self.folder} keeps no versions yet; call start first.")
        try:
            made = json.dumps({"made_by": dict(made_by)}, indent=2, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as problem:
            raise CleaningError(
                f"made_by must be JSON (text, numbers, booleans, lists, and dicts with text keys): "
                f"{problem}."
            ) from None
        with _commit_lock(self.folder):
            return self._record(table, list(changes), made, note, author, base)

    def _record(
        self,
        table: RawTable,
        changes: list[Change],
        made: str,
        note: str,
        author: str,
        base: int | None,
    ) -> Version:
        versions = self._index()
        if not versions:
            raise CleaningError(f"{self.folder} keeps no versions yet; call start first.")
        parent = versions[-1].number if base is None else base
        before = self.read(parent)  # refuses an unknown base by name
        number = versions[-1].number + 1
        stem = f"v{number}"
        # As in `_commit`: vN is not indexed yet, so any vN file is one an interrupted write left.
        _write_unindexed(self.folder / f"{stem}.csv", table.to_csv())
        (self.folder / f"{stem}.plan.json").unlink(missing_ok=True)
        sidecar = json.loads(made)
        sidecar["parent"] = {"source": before.source, "fingerprint": before.fingerprint()}
        _write_unindexed(
            self.folder / f"{stem}.made.json",
            json.dumps(sidecar, indent=2, sort_keys=True) + "\n",
        )
        _write_unindexed(self.folder / f"{stem}.changes.csv", _changes_csv(changes))
        version = Version(
            number, f"{stem}.csv", parent, table.fingerprint(), _now(), note, author, len(changes)
        )
        self._save_index([*versions, version])
        return version

    def changes(self, number: int) -> list[Change]:
        """The changes that made version ``number`` from its parent.

        A committed version's changes name lines of its parent's file; a recorded one's
        (`record`, with ``vN.made.json``) name lines of its own ``vN.csv``, 0 for a dropped row.
        """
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


def from_fixed(fixed: Any) -> tuple[RawTable, list[Change]]:
    """A `quality.frame` ``Fixed`` as the table and changes `Versions.record` keeps.

    ``fixed`` is what ``qf.fix`` returned: its ``frame`` (dates as the index, one column per
    asset) and its ``changes`` table. The table has a ``date`` column first, dates and values as
    text that reads back to the same numbers (a value is ``repr`` of the float, NaN is blank), and
    its lines are those of the CSV it is written as: the header is line 1, the first row line 2.
    Each changed cell becomes a `Change` named by that line, with its fix as ``op``. A row the fix
    dropped, or one a later fix dropped, is in no line of the table, so its changes are line 0.

    Refuses a frame that repeats a date: a change is named by its date, so a repeated one would
    name the wrong row.
    """
    frame = fixed.frame
    labels = [_text(label) for label in frame.index]
    if len(set(labels)) != len(labels):
        repeated = sorted({label for label in labels if labels.count(label) > 1})
        raise CleaningError(
            f"The fixed frame repeats dates ({', '.join(repeated[:3])}); a version names its "
            "changes by date, so run a keep_last_repeat or drop_repeated_rows fix first."
        )
    columns = ("date", *(str(name) for name in frame.columns))
    rows = tuple(
        (label, *(_text(value) for value in row))
        for label, row in zip(labels, frame.to_numpy(dtype=object), strict=True)
    )
    lines = tuple(range(2, len(rows) + 2))
    table = RawTable(columns, rows, lines, "quality.frame.fix")
    line_of = dict(zip(labels, lines, strict=True))
    changes = [
        Change(
            0 if bool(item["dropped"]) else line_of.get(_text(item["date"]), 0),
            str(item["column"]),
            _text(item["before"]),
            _text(item["after"]),
            str(item["fix"]),
        )
        for item in fixed.changes.to_dict("records")
    ]
    return table, changes


def _changes_csv(changes: Sequence[Change]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["line", "column", "before", "after", "op"])
    writer.writerows([c.line, c.column or "", c.before, c.after, c.op] for c in changes)
    return out.getvalue()


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
