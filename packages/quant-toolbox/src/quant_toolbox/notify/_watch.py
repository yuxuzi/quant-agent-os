"""Heartbeats: a job records each good run, and a separate check sends a notice when none is recent.

A job that crashes can say so (`Notifier.guard`), but one that never starts, or is killed, says
nothing, and silence looks like clean data. `heartbeat` writes the time of a good run to a small
JSON file; `overdue`, run by the scheduler on its own, returns a critical notice when that time is
older than the job's interval, or when the file is missing or unreadable.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from quant_toolbox.notify._notice import Notice, NoticeError, Severity


def _utc_now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def heartbeat(path: Path, *, source: str = "", now: dt.datetime | None = None) -> None:
    """Record a good run of ``source`` at ``now`` (UTC by default) in ``path``, atomically."""
    at = now or _utc_now()
    if at.tzinfo is None:
        raise NoticeError("A heartbeat's time needs a time zone, such as datetime.UTC.")
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".tmp")
    partial.write_text(json.dumps({"source": source, "at": at.isoformat()}), "utf-8")
    partial.replace(path)


def last_beat(path: Path) -> dt.datetime | None:
    """The time of the last good run recorded in ``path``, or None when there is no file."""
    if not path.exists():
        return None
    try:
        at = dt.datetime.fromisoformat(json.loads(path.read_text("utf-8"))["at"])
    except (OSError, ValueError, KeyError, TypeError) as problem:
        raise NoticeError(f"Cannot read the heartbeat {path}: {problem}") from None
    if at.tzinfo is None:
        raise NoticeError(f"The heartbeat {path} has a time with no time zone.")
    return at


def overdue(
    path: Path,
    every: dt.timedelta,
    *,
    source: str,
    now: dt.datetime | None = None,
    link: str = "",
) -> Notice | None:
    """A critical notice when ``source`` has not recorded a good run within ``every``, else None.

    A missing or unreadable heartbeat is overdue too. The notice's key is the same for every
    overdue check of ``source``, so a `Notifier` muting repeats alerts once, not every check.
    """
    if every <= dt.timedelta(0):
        raise NoticeError("every must be a positive interval, such as timedelta(days=1).")
    checked = now or _utc_now()
    key = f"overdue:{source}"
    try:
        last = last_beat(path)
    except NoticeError as problem:
        return Notice(
            f"{source} cannot be checked",
            str(problem),
            Severity.CRITICAL,
            source,
            link=link,
            key=key,
            created=checked,
        )
    if last is None:
        return Notice(
            f"{source} has never reported a good run",
            f"No heartbeat at {path}; the job has not finished a run since it was set up, or "
            "the file was removed.",
            Severity.CRITICAL,
            source,
            link=link,
            key=key,
            created=checked,
        )
    age = checked - last
    if age <= every:
        return None
    return Notice(
        f"{source} is overdue",
        f"Its last good run was {last.isoformat(timespec='minutes')}, {_span(age)} ago; it should "
        f"run every {_span(every)}.",
        Severity.CRITICAL,
        source,
        facts=(
            ("Last good run", last.isoformat(timespec="minutes")),
            ("Expected every", _span(every)),
        ),
        link=link,
        key=key,
        created=checked,
    )


def _span(interval: dt.timedelta) -> str:
    """An interval in the largest whole unit that reads naturally: 26 hours, 3 days."""
    hours = interval.total_seconds() / 3600
    if hours >= 48:
        return f"{hours / 24:.0f} days"
    if hours >= 2:
        return f"{hours:.0f} hours"
    return f"{interval.total_seconds() / 60:.0f} minutes"
