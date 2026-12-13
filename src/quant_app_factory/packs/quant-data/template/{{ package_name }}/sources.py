"""Reading a source: stage one is the raw text (`cleaning.load`); stage two is the frame.

A wide table has its dates in the first column and one numeric column per id. The frame
has the dates as its index, which is what Quant Toolbox's quality checks take.
"""

from __future__ import annotations

from typing import Any

from quant_toolbox import cleaning

from .config import Source
from .store import StoreError


def frame_of(raw: cleaning.RawTable, source: Source) -> Any:
    """``raw`` as a DataFrame with dates as its index. Refuses a table a wide source cannot be."""
    found = cleaning.check(raw)
    kinds = found.kinds
    names = list(raw.columns)
    if not names:
        raise StoreError(f"{source.name}: the table has no columns.")
    first = names[0]
    if kinds.get(first) not in ("date", "datetime"):
        raise StoreError(
            f"{source.name}: the first column {first!r} reads as {kinds.get(first, 'text')}, not "
            "dates. A wide table has its dates first; fix the file, or check the fixes."
        )
    not_numbers = [name for name in names[1:] if kinds.get(name) != "number"]
    if not_numbers:
        raise StoreError(
            f"{source.name}: the columns {', '.join(not_numbers)} do not read as numbers. Fix "
            "them with a fix, or remove them from the file."
        )
    frame = cleaning.to_frame(raw, kinds).set_index(first).sort_index()
    frame.index.name = "date"
    return frame
