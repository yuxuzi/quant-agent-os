"""`shape` and `to_wide`: what a DataFrame's layout is, and the pivot from long to wide.

A wide frame has dates (its index, or one date column) and numeric columns, one per asset. A long
frame has dates, one text id column whose values repeat across dates, and one or more numeric value
columns. A cross-section has one row per asset and no date. `shape` reads column dtypes and
repetition only, names the columns it chose, and refuses when two readings fit. `to_wide` pivots a
long frame to a wide one, refusing a repeated (date, id) unless the caller keeps the last or the
first row.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import math
import re
from typing import Any

from quant_toolbox._optional import require
from quant_toolbox.data import percent_value
from quant_toolbox.quality._model import QualityError
from quant_toolbox.quality.frame._check import EXCEL_SERIALS, _dates
from quant_toolbox.quality.frame._fix import _SUMMARY_LABELS

_PURPOSE = "reading a DataFrame's shape"
# Text that reads as a date: 2026-01-31, 31/01/2026, 1/31/26, with an optional time after it.
_DATE_TEXT = re.compile(r"\s*\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}(?:[ T].*)?\s*")
_DUPLICATES = ("refuse", "last", "first")
_NAMED_PAIRS = 3  # repeated (date, id) pairs that a refusal names


@dataclasses.dataclass(frozen=True)
class Shape:
    """What `shape` reads a DataFrame as, with the columns it chose; the frame is not changed.

    ``kind`` is ``"wide"`` (dates by ids, numeric columns, one per asset), ``"long"`` (dates, one
    text id column that repeats, and numeric value columns), ``"cross_section"`` (one row per asset
    and no date), or ``"unknown"``, whose ``reason`` says why. ``date`` and ``id`` name the column
    holding them; a date or id in the index is named by the index's name, or ``"index"``.
    ``values`` names the numeric columns (for a wide frame, every numeric column). ``reason`` says
    what the reading rests on.
    """

    kind: str
    date: str | None = None
    id: str | None = None
    values: tuple[str, ...] = ()
    reason: str = ""

    def headline(self) -> str:
        """One line: the kind, then why."""
        return f"{self.kind}: {self.reason}"


def shape(frame: Any, *, date: str | None = None, id: str | None = None) -> Shape:
    """What ``frame`` is: wide, long, a cross-section, or unknown, with the columns it chose.

    ``date`` and ``id`` name the date column and the id column when the default choice is not
    the one wanted (``shape(df, date="asof", id="ticker")``). A named id is the id even when it
    has no repeated value, as in one revision per instrument. Two readings that both fit are
    refused, naming both, as `parse_dates` refuses day-first and month-first dates. A frame that
    fits no reading is ``"unknown"``, with the reason; a name that is not a column is refused.
    """
    pd = require("pandas", purpose=_PURPOSE)
    if not isinstance(frame, pd.DataFrame):
        raise TypeError(f"shape reads a pandas DataFrame, not {type(frame).__name__}.")
    if not all(isinstance(name, str) for name in frame.columns):
        raise QualityError("Column names must be text; rename the columns before reading a shape.")
    if not frame.columns.is_unique:
        raise QualityError("Column names must be unique; rename the repeated ones first.")
    fields = _fields(pd, frame)
    for role, name in (("date", date), ("id", id)):
        if name is not None and name not in fields:
            raise QualityError(
                f"No column or index named {name!r} for {role}=; the frame has "
                f"{', '.join(repr(field) for field in fields)}."
            )
    date_name = _date_name(pd, fields, date)
    rows = len(frame)
    others = {name: series for name, series in fields.items() if name != date_name}
    numeric = [name for name, series in others.items() if _is_numeric(pd, series)]
    texts = [name for name in others if name not in numeric]
    if id is not None:
        if id == date_name:
            raise QualityError(f"{id!r} is the date column; name a different id=.")
        numeric = [name for name in numeric if name != id]
        texts = [id]
    if date_name is not None:
        where = f"in {date_name!r}" if date_name in frame.columns else "in the index"
        return _dated(pd, fields, date_name, where, numeric, texts, id, rows)
    return _undated(pd, fields, numeric, texts, id, rows)


def _dated(
    pd: Any,
    fields: dict[str, Any],
    date_name: str,
    where: str,
    numeric: list[str],
    texts: list[str],
    id: str | None,
    rows: int,
) -> Shape:
    """The reading of a frame with dates: wide, or long when one text column holds the ids."""
    if not numeric and not texts:
        return Shape("unknown", date_name, reason="dates, but no column holds values")
    if id is None and len(texts) > 1:
        raise QualityError(
            f"Two text columns could hold the ids, {', '.join(repr(name) for name in texts)}; "
            "name the id column with id=."
        )
    if texts:
        id_name = texts[0]
        if not numeric:
            return Shape("unknown", date_name, id_name, reason="no numeric column holds values")
        if id is None and fields[id_name].nunique(dropna=False) >= rows:  # a named id is the id
            return Shape(
                "unknown",
                date_name,
                id_name,
                reason=f"the id column {id_name!r} has no repeated value, so it is not a long "
                "frame's id",
            )
        names = tuple(numeric)
        return Shape(
            "long",
            date_name,
            id_name,
            names,
            f"dates {where}, id {id_name!r}, and {len(names)} value column(s): "
            f"{', '.join(repr(name) for name in names)}",
        )
    if fields[date_name].nunique(dropna=False) < rows:
        ambiguous = [
            name
            for name in numeric
            if _whole(fields[name]) and fields[name].nunique(dropna=False) < rows
        ]
        if ambiguous:
            raise QualityError(
                f"The dates repeat and {', '.join(repr(name) for name in ambiguous)} "
                "hold whole numbers that repeat: this could be wide (each as an asset) or long "
                f"with that column as the id. Name the id with id=, such as id={ambiguous[0]!r}."
            )
    names = tuple(numeric)
    notes = []
    if _excel_serial(pd, fields[date_name]):
        notes.append("the dates are Excel serial numbers, to convert before to_wide")
    if any(_percent_text(pd, fields[name]) for name in names):
        notes.append("some values are percent text, which qf.fix percent_text converts")
    detail = f" ({'; '.join(notes)})" if notes else ""
    return Shape(
        "wide",
        date_name,
        None,
        names,
        f"dates {where} and {len(names)} numeric column(s), one per asset{detail}",
    )


def _undated(
    pd: Any,
    fields: dict[str, Any],
    numeric: list[str],
    texts: list[str],
    id: str | None,
    rows: int,
) -> Shape:
    """The reading of a frame without dates: a cross-section, one row per asset."""
    if not numeric:
        return Shape("unknown", reason="no date and no numeric column")
    if id is not None:
        if fields[id].nunique(dropna=False) < rows:
            return Shape(
                "unknown", id=id, reason=f"the id column {id!r} repeats, so a row is not one asset"
            )
        names = tuple(numeric)
        return Shape(
            "cross_section",
            None,
            id,
            names,
            f"no date; one row per asset, id {id!r}, and {len(names)} numeric column(s)",
        )
    unique = [name for name in texts if fields[name].nunique(dropna=False) == rows]
    if len(unique) > 1:
        raise QualityError(
            f"Two text columns hold one value per row, {', '.join(repr(name) for name in unique)}; "
            "either could be the asset id. Name it with id=."
        )
    if not unique:
        return Shape(
            "unknown",
            reason="no date, and no text column with one value per row to name the assets",
        )
    names = tuple(numeric)
    return Shape(
        "cross_section",
        None,
        unique[0],
        names,
        f"no date; one row per asset, id {unique[0]!r}, and {len(names)} numeric column(s)",
    )


def _index_name(frame: Any) -> str:
    """The index's name, or ``"index"`` for an unnamed one."""
    return str(frame.index.name) if frame.index.name is not None else "index"


def _fields(pd: Any, frame: Any) -> dict[str, Any]:
    """Every column, then the index unless it is row numbers, by name, as series."""
    fields: dict[str, Any] = {name: frame[name] for name in frame.columns}
    index = frame.index
    name = _index_name(frame)
    numeric_index = pd.api.types.is_numeric_dtype(index) and not pd.api.types.is_bool_dtype(index)
    if (not numeric_index or _excel_serial(pd, index)) and name not in fields:
        fields[name] = pd.Series(index, index=index, name=name)
    return fields


def _date_name(pd: Any, fields: dict[str, Any], date: str | None) -> str | None:
    """The date column or index, named by ``date=`` or found by its text; two are refused."""
    if date is not None:
        if not _is_date(pd, fields[date]):
            raise QualityError(
                f"date= names {date!r}, whose values are not dates; they must read as dates, "
                "such as 2026-01-31."
            )
        candidates = [date]
    else:
        candidates = [name for name, series in fields.items() if _is_date(pd, series)]
    if len(candidates) > 1:
        raise QualityError(
            f"Two columns hold dates, {', '.join(repr(name) for name in candidates)}; name the "
            "date column with date=."
        )
    if not candidates:
        return None
    series = fields[candidates[0]]
    if not _excel_serial(pd, series):
        dated = [value for value in series if not _is_label(value)]
        _dates(pd, dated)  # refuses a day-first or month-first ambiguity by name
    return candidates[0]


def _is_date(pd: Any, series: Any) -> bool:
    """Whether a column or index holds dates: a datetime dtype, Excel serial numbers, or text
    that reads as dates. A summary label (Total) may sit among them: `drop_summary_rows` removes
    it, and it is not a reason to read the column as anything else."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return True
    if _excel_serial(pd, series):
        return True
    if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
        return False
    values = list(series)
    dates = [
        value
        for value in values
        if isinstance(value, dt.date)
        or (isinstance(value, str) and _DATE_TEXT.fullmatch(value) is not None)
    ]
    labels = [value for value in values if _is_label(value)]
    return bool(dates) and len(dates) + len(labels) == len(values)


def _is_label(value: object) -> bool:
    """Whether a value is a summary label, such as Total, that is not a date."""
    return isinstance(value, str) and value.strip().lower() in _SUMMARY_LABELS


def _excel_serial(pd: Any, series: Any) -> bool:
    """Whether an integer column reads as Excel serial dates: whole numbers all in
    `EXCEL_SERIALS`, which pandas would read as nanoseconds after 1970."""
    if not pd.api.types.is_integer_dtype(series) or not len(series):
        return False
    low, high = EXCEL_SERIALS
    return bool(low <= series.min() and series.max() <= high)


def _percent_text(pd: Any, series: Any) -> bool:
    """Whether a text column holds percent text (0.53%, or an accounting (0.53%)) throughout."""
    if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
        return False
    values = [value for value in series if isinstance(value, str)]
    return (
        bool(values)
        and len(values) == len(series.dropna())
        and all(percent_value(value.strip()) is not None for value in values)
    )


def _is_numeric(pd: Any, series: Any) -> bool:
    """Whether a column holds numbers: a numeric dtype (a bool is not one), or percent text."""
    if pd.api.types.is_numeric_dtype(series):
        return not pd.api.types.is_bool_dtype(series)
    return _percent_text(pd, series)


def _whole(series: Any) -> bool:
    """Whether every value of a numeric column is a whole number (blanks are not counted)."""
    values = series.dropna()
    return bool(len(values)) and bool((values == values.round()).all())


def _series(pd: Any, frame: Any, name: str) -> Any:
    """A column, or the index as a series when ``name`` is the index's name."""
    if name in frame.columns:
        return frame[name]
    return pd.Series(frame.index, index=frame.index, name=name)


def to_wide(
    frame: Any,
    *,
    date: str | None = None,
    id: str | None = None,
    value: str | None = None,
    duplicates: str = "refuse",
) -> Any:
    """A long frame pivoted to dates by ids, for one value column; a wide frame is copied.

    ``date`` and ``id`` are as `shape` takes them. With one value column the result is that
    column's frame; with several, ``value`` names the one wanted, and ``value=None`` returns a dict
    of frames, one per field. A repeated (date, id) is refused by name (the first three), unless
    ``duplicates`` is ``"last"`` (a restatement: the last row is kept) or ``"first"``. The wide
    frame's ``attrs`` record ``source_shape`` (and the value, id, and date), so a report can say
    it was converted from long. When postings were dropped, ``attrs["restated"]`` lists each such
    date with its repeated ids and how many of them changed, and ``attrs["duplicates"]`` the rule
    kept; `compare` names them as a restatement.
    """
    pd = require("pandas", purpose="pivoting a long frame to wide")
    if duplicates not in _DUPLICATES:
        raise QualityError(
            f"duplicates must be one of {', '.join(_DUPLICATES)}, not {duplicates!r}."
        )
    reading = shape(frame, date=date, id=id)
    if reading.kind == "wide":
        if value is not None:
            raise QualityError(
                f"The frame is already wide ({reading.reason}), so value= has nothing to pick."
            )
        if reading.date is not None:
            _dates(pd, _series(pd, frame, reading.date))  # refuses dates it cannot read, by name
        wide = frame.copy()
        wide.attrs["source_shape"] = "wide"
        return wide
    if reading.kind != "long":
        raise QualityError(
            f"to_wide needs a long frame (dates, one id, and values); this frame is "
            f"{reading.kind}: {reading.reason}."
        )
    if value is not None:
        if value not in reading.values:
            raise QualityError(
                f"No numeric value column {value!r}; the values are "
                f"{', '.join(repr(name) for name in reading.values)}."
            )
        return _pivot(pd, frame, reading, value, duplicates)
    if len(reading.values) == 1:
        return _pivot(pd, frame, reading, reading.values[0], duplicates)
    return {field: _pivot(pd, frame, reading, field, duplicates) for field in reading.values}


def _numbers(pd: Any, frame: Any, name: str) -> Any:
    """A value column as floats; percent text reads as its fraction, and other text is refused."""
    column = _series(pd, frame, name)
    if pd.api.types.is_numeric_dtype(column):
        return column.to_numpy(dtype=float)
    fractions: list[float] = []
    for value in column:
        if pd.isna(value):
            fractions.append(math.nan)
            continue
        fraction = percent_value(value.strip()) if isinstance(value, str) else None
        if fraction is None:
            raise QualityError(
                f"Value column {name!r} holds text that is not a number or percent; convert it "
                "to numbers first, or run qf.fix(frame, 'percent_text') for percent text."
            )
        fractions.append(fraction)
    return pd.Series(fractions, index=column.index, dtype=float).to_numpy()


def _pivot(pd: Any, frame: Any, reading: Shape, field: str, duplicates: str) -> Any:
    """One value column of a long frame as a wide frame, with the duplicate rule applied."""
    date_name, id_name = str(reading.date), str(reading.id)  # a long reading names both
    days = _dates(pd, _series(pd, frame, date_name))
    ids = _series(pd, frame, id_name).to_numpy()
    key = pd.DataFrame(
        {"date": pd.to_datetime(days), "id": ids, "value": _numbers(pd, frame, field)}
    )
    repeated = key.duplicated(["date", "id"], keep=False)
    if duplicates == "refuse" and repeated.any():
        pairs = list(key.loc[repeated, ["date", "id"]].drop_duplicates().itertuples(index=False))
        named = ", ".join(f"({pair.date.date()}, {pair.id!r})" for pair in pairs[:_NAMED_PAIRS])
        more = len(pairs) - _NAMED_PAIRS
        extra = f" and {more} more" if more > 0 else ""
        raise QualityError(
            f"{len(pairs)} (date, id) pair(s) repeat, such as {named}{extra}; a pivot would "
            "overwrite one. Keep the last row (a restatement) with duplicates='last', or the first "
            "with duplicates='first'."
        )
    restated = _restated(key, repeated) if duplicates != "refuse" and repeated.any() else []
    if duplicates != "refuse":
        key = key.drop_duplicates(["date", "id"], keep=duplicates)
    wide = key.pivot(index="date", columns="id", values="value")
    wide = wide.reindex(columns=list(dict.fromkeys(ids)))
    wide.index = pd.DatetimeIndex(wide.index, name=date_name)
    wide.columns.name = None
    wide.attrs = {"source_shape": "long", "value": field, "id": id_name, "date": date_name}
    if restated:
        wide.attrs["restated"] = restated
        wide.attrs["duplicates"] = duplicates
    return wide


def _restated(key: Any, repeated: Any) -> list[dict[str, Any]]:
    """Each date with a repeated (date, id): its ids posted more than once, how many of them
    changed between the first posting and the last, and the ids themselves (``names``), so a
    report can say which postings the rule dropped."""
    rows = key.loc[repeated]
    out = []
    for day, group in rows.groupby("date", sort=True):
        firsts = group.groupby("id", sort=False)["value"].first()
        lasts = group.groupby("id", sort=False)["value"].last()
        changed = ~((firsts == lasts) | (firsts.isna() & lasts.isna()))
        out.append(
            {
                "date": str(day.date()),
                "ids": len(firsts),
                "changed": int(changed.sum()),
                "names": [str(name) for name in firsts.index],
            }
        )
    return out
