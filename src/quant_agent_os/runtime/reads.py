"""What data a call read, and the series a study's backtest made, for the ledger.

A tool that reads a dataset notes it with `note_read`, and a backtest in a study notes its
per-bar series with `note_series`; the executor collects the notes onto the call's record, so a
study counts and checks its calls from the records, never from the model.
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


class CallSeries(BaseModel):
    """A backtest's per-bar series, kept on its record so a study rebuilds its statistics.

    ``gross`` is the return before costs and ``turnover`` the one-way turnover traded, per bar:
    the backtest charges cost linearly, so the net return at a cost of ``c`` basis points is
    ``gross - turnover * c / 10000``. ``periods_per_year`` annualises them. A firm's strategy
    notes its own ``candidate`` (its spec hash), ``strategy`` (name and version), and ``lag``; a
    served backtest leaves them None, and its candidate is computed from the call's arguments.
    """

    dates: list[date]
    gross: list[float]
    turnover: list[float]
    cost_bps: float
    periods_per_year: int
    candidate: str | None = None
    strategy: str | None = None
    lag: int | None = None

    def net(self, cost_bps: float) -> list[float]:
        """Return the net return of each bar at ``cost_bps`` per unit of turnover."""
        return [g - t * cost_bps / 10_000 for g, t in zip(self.gross, self.turnover, strict=True)]


class Noted(BaseModel):
    """What the current call noted: the datasets it read, and its series."""

    reads: list[DataRead] = Field(default_factory=list)
    series: CallSeries | None = None


_noted: ContextVar[Noted | None] = ContextVar("qaos_noted", default=None)


def note_series(series: CallSeries) -> None:
    """Note the current call's per-bar series; a later note replaces an earlier one."""
    noted = _noted.get()
    if noted is not None:
        noted.series = series


def note_read(dataset: str, fingerprint: str, dates: list[date] | None, rows: int) -> None:
    """Note that the current call read ``rows`` rows of ``dataset``, dated ``dates`` if known."""
    noted = _noted.get()
    if noted is None:
        return
    reads = noted.reads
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
def collecting_reads() -> Iterator[Noted]:
    """Yield what the current call notes; a nested call adds to its outer call's notes."""
    existing = _noted.get()
    if existing is not None:
        yield existing
        return
    collected = Noted()
    token = _noted.set(collected)
    try:
        yield collected
    finally:
        _noted.reset(token)
