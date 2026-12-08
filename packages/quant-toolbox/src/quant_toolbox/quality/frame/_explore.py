"""`explore`: what a DataFrame holds, as pandas sees it, before anything judges it."""

from __future__ import annotations

import datetime as dt
import html
import io
from dataclasses import dataclass
from typing import Any

from quant_toolbox._optional import require
from quant_toolbox.data import TableError, infer_frequency

_PURPOSE = "exploring a DataFrame"
SHOWN = 10  # dates with missing values, and repeated dates, that the display lists


@dataclass(frozen=True)
class Profile:
    """What `explore` found: every part is a pandas object, so a notebook can slice it further.

    ``summary`` has one row per column: dtype, values, missing, share missing, distinct, first and
    last date with a value, then `DataFrame.describe` (count, mean, std, quartiles; top and freq
    for text). ``missing_by_date`` counts the missing cells on each date that has any.
    ``duplicates`` lists the dates on more than one row. ``frequency`` is the toolbox's name for
    the dates' spacing ("daily", "monthly"), or empty when the index is not dates or has no
    regular spacing. ``info`` is the text `DataFrame.info` prints.
    """

    name: str
    rows: int
    columns: int
    summary: Any
    missing_by_date: Any
    duplicates: Any
    frequency: str
    dates_sorted: bool
    info: str

    def headline(self) -> str:
        """One line: the size, the dates' frequency and order, and what is missing or repeated."""
        parts = [f"{self.name}: {self.rows} rows x {self.columns} columns"]
        if self.frequency:
            parts.append(f"{self.frequency} dates")
        parts.append("sorted" if self.dates_sorted else "not sorted")
        parts.append(
            f"{len(self.duplicates)} repeated date(s)" if len(self.duplicates) else "no repeats"
        )
        missing = int(self.summary["missing"].sum()) if self.columns else 0
        parts.append(f"{missing} missing value(s)" if missing else "nothing missing")
        return ", ".join(parts)

    def __str__(self) -> str:
        sections = [self.headline(), "", self.summary.to_string(na_rep="")]
        if len(self.missing_by_date):
            shown = self.missing_by_date.head(SHOWN).to_string()
            sections += ["", "Missing values by date:", shown]
        if len(self.duplicates):
            repeated = ", ".join(_label(day) for day in self.duplicates[:SHOWN])
            sections += ["", "Repeated dates:", repeated]
        return "\n".join(sections)

    def _repr_html_(self) -> str:
        sections = [
            f"<p><strong>{html.escape(self.headline())}</strong></p>",
            self.summary.to_html(float_format=lambda value: f"{value:.6g}", na_rep=""),
        ]
        if len(self.missing_by_date):
            more = len(self.missing_by_date) - SHOWN
            sections += [
                "<p>Missing values by date"
                + (f" (first {SHOWN} of {len(self.missing_by_date)})" if more > 0 else "")
                + ":</p>",
                self.missing_by_date.head(SHOWN).to_frame().to_html(),
            ]
        if len(self.duplicates):
            shown = ", ".join(html.escape(_label(day)) for day in self.duplicates[:SHOWN])
            sections.append(f"<p>Repeated dates: {shown}</p>")
        return "\n".join(sections)


def _label(day: object) -> str:
    """A date as ISO text, without the midnight time pandas gives a date-only timestamp."""
    to_date = getattr(day, "date", None)
    if callable(to_date) and getattr(day, "time", lambda: None)() == dt.time():
        return str(to_date())
    return str(day)


def _frequency(pd: Any, index: Any) -> str:
    """The toolbox's frequency name for a date index, or empty when there is none."""
    if not (pd.api.types.is_datetime64_any_dtype(index) or _all_dates(index)):
        return ""
    days = sorted({pd.Timestamp(day).date() for day in index if not pd.isna(day)})
    try:
        return infer_frequency(days).name
    except TableError:
        return ""


def _all_dates(index: Any) -> bool:
    return len(index) > 0 and all(isinstance(day, dt.date) for day in index)


def _summary(pd: Any, frame: Any) -> Any:
    """One row per column: our counts and dates first, then `describe`'s statistics."""
    dated = pd.api.types.is_datetime64_any_dtype(frame.index) or _all_dates(frame.index)
    rows = []
    for name in frame.columns:
        column = frame[name]
        values = int(column.notna().sum())
        rows.append(
            {
                "dtype": str(column.dtype),
                "values": values,
                "missing": len(column) - values,
                "missing_share": (len(column) - values) / len(column) if len(column) else 0.0,
                "distinct": int(column.nunique(dropna=True)),
                "first": column.first_valid_index() if dated else None,
                "last": column.last_valid_index() if dated else None,
            }
        )
    fields = ["dtype", "values", "missing", "missing_share", "distinct"]
    ours = pd.DataFrame(rows, index=frame.columns, columns=[*fields, "first", "last"])
    if not dated:
        ours = ours[fields]
    if frame.columns.empty or frame.empty:
        return ours
    described = frame.describe(include="all").T.drop(columns="count", errors="ignore")
    return ours.join(described)


def explore(data: Any, *, name: str = "data") -> Profile:
    """Profile ``data`` (a DataFrame, or a Series), with dates as its index and one column each.

    Nothing is judged and nothing is changed: `Profile` holds what pandas reports, plus the
    repeated dates, the missing cells by date, and the dates' frequency. Refused, naming the
    extra, when pandas is not installed.
    """
    pd = require("pandas", purpose=_PURPOSE)
    frame = data.to_frame() if isinstance(data, pd.Series) else data
    if not isinstance(frame, pd.DataFrame):
        raise TypeError(f"explore reads a pandas DataFrame or Series, not {type(data).__name__}.")
    buffer = io.StringIO()
    frame.info(buf=buffer)
    missing = frame.isna().sum(axis=1)
    index = frame.index
    return Profile(
        name=name,
        rows=len(frame),
        columns=len(frame.columns),
        summary=_summary(pd, frame),
        missing_by_date=missing[missing > 0].rename("missing"),
        duplicates=index[index.duplicated()].unique(),
        frequency=_frequency(pd, index),
        dates_sorted=bool(index.is_monotonic_increasing),
        info=buffer.getvalue(),
    )
