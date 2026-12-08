"""What data a call read: each dataset's fingerprint and the dated rows used, for the ledger.

A tool that reads a dataset notes it with `note_read`; the executor collects the notes onto the
call's record, so a study counts and checks its calls from the records, never from the model.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date

from pydantic import BaseModel, Field


class DataRead(BaseModel):
    """One dataset a call read: its fingerprint, and the rows and dates it used.

    ``first`` and ``last`` are None when the rows have no dates; a study cannot then establish
    the call's read window.
    """

    dataset: str
    fingerprint: str
    rows: int = Field(ge=0)
    first: date | None = None
    last: date | None = None


_reads: ContextVar[list[DataRead] | None] = ContextVar("qaos_reads", default=None)


def note_read(dataset: str, fingerprint: str, dates: list[date] | None, rows: int) -> None:
    """Note that the current call read ``rows`` rows of ``dataset``, dated ``dates`` if known."""
    reads = _reads.get()
    if reads is None:
        return
    read = DataRead(
        dataset=dataset,
        fingerprint=fingerprint,
        rows=rows,
        first=min(dates) if dates else None,
        last=max(dates) if dates else None,
    )
    if read not in reads:
        reads.append(read)


@contextmanager
def collecting_reads() -> Iterator[list[DataRead]]:
    """Yield the list reads are noted on; a nested call adds to its outer call's list."""
    existing = _reads.get()
    if existing is not None:
        yield existing
        return
    collected: list[DataRead] = []
    token = _reads.set(collected)
    try:
        yield collected
    finally:
        _reads.reset(token)
