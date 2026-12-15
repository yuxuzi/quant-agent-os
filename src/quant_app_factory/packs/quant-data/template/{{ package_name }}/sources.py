"""Reading a source: stage one is the raw text; stage two is the frame the checks and fixes read.

Stage one is `cleaning.load` and `cleaning.check`, which give each column its kind (number, date,
text, and so on) so the table can be typed. Stage two is the frame: dates as the index, one column
per id. A wide source is already that shape; a long one (one row per date and id) is pivoted with
`qf.to_wide`, and an auto source is read with `qf.shape` first. The frame's `attrs` record the
shape it came from, so a report can say "converted from long".
"""

from __future__ import annotations

from typing import Any

from quant_toolbox import cleaning
from quant_toolbox.quality import frame as qf

from .config import Source
from .store import StoreError


def frame_of(raw: cleaning.RawTable, source: Source) -> Any:
    """``raw`` as the frame of ``source``: dates as its index, one numeric column per id."""
    names = list(raw.columns)
    if not names:
        raise StoreError(f"{source.name}: the table has no columns.")
    kinds = cleaning.check(raw).kinds
    table = cleaning.to_frame(raw, kinds)
    if source.shape == "long":
        return _from_long(table, source, date=source.date, id_column=source.id)
    if source.shape == "auto":
        reading = qf.shape(table, date=source.date, id=source.id)
        if reading.kind == "long":
            return _from_long(table, source, date=reading.date, id_column=reading.id)
        if reading.kind != "wide":
            raise StoreError(
                f"{source.name}: the table reads as {reading.kind} ({reading.reason}). Name its "
                'columns in config.toml, or set shape = "wide" or "long".'
            )
    return _from_wide(table, source, names, kinds)


def _from_wide(table: Any, source: Source, names: list[str], kinds: dict[str, str]) -> Any:
    first = names[0]
    if kinds.get(first) not in ("date", "datetime"):
        raise StoreError(
            f"{source.name}: the first column {first!r} reads as {kinds.get(first, 'text')}, not "
            'dates. A wide table has its dates first; fix the file, or set shape = "long" with '
            "its columns named."
        )
    not_numbers = [name for name in names[1:] if kinds.get(name) != "number"]
    if not_numbers:
        raise StoreError(
            f"{source.name}: the columns {', '.join(not_numbers)} do not read as numbers. Fix "
            "them, or remove them from the file."
        )
    frame = table.set_index(first).sort_index()
    frame.index.name = "date"
    frame.attrs["source_shape"] = "wide"
    return frame


def _from_long(table: Any, source: Source, *, date: str | None, id_column: str | None) -> Any:
    """Pivot a long table to dates by ids. A repeated (date, id) is a restatement: the last posting
    is kept, and the restated dates go in the frame's attrs for check and compare to name."""
    wide = qf.to_wide(table, date=date, id=id_column, value=source.value, duplicates="last")
    frame = wide.copy()
    frame.index.name = "date"
    frame.attrs["source_shape"] = "long"
    if "restated" in wide.attrs:
        frame.attrs["restated"] = list(wide.attrs["restated"])
        frame.attrs["duplicates"] = wide.attrs["duplicates"]
    return frame
