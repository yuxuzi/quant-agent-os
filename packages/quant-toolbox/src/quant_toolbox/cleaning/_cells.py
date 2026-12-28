"""Reading one text cell: missing, a number, a date, a time, a datetime, a flag, or text.

Each reader returns the cell's canonical text, or None when the cell is not of that kind; nothing
here changes a table. Canonical forms: numbers as Python's shortest ``repr`` of the float, dates as
``YYYY-MM-DD``, times as ``HH:MM:SS``, datetimes as ISO 8601 with their offset if they had
one, and a missing cell as the empty string.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

MISSING_TOKENS = frozenset(
    {"", "na", "n/a", "nan", "null", "none", "nil", "-", "--", "#n/a", "#na", "#n/a n/a"}
    | {"?", "missing"}
)
"""Cells that mean missing, compared stripped and lower-cased; only ``""`` is canonical."""

KINDS = ("missing", "number", "date", "datetime", "time", "boolean", "text")
"""The kinds a cell can be."""

TRUE = frozenset({"true", "yes", "y", "t"})
FALSE = frozenset({"false", "no", "n", "f"})
MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ),
        1,
    )
    for name in names
}
# Excel's day 0 is 1899-12-30 (its 1900 leap-year bug folded in); these serials are 1954 to 2119.
EXCEL_EPOCH = dt.date(1899, 12, 30)
EXCEL_SERIALS = (20_000, 80_000)

_PLAIN = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_THOUSANDS = re.compile(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?")
_COMMA_DECIMAL = re.compile(r"[+-]?\d+,\d+")
_CURRENCY = "$€£¥"
_ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_YMD = re.compile(r"(\d{4})[/.](\d{1,2})[/.](\d{1,2})")
_DMY_OR_MDY = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})")
_COMPACT = re.compile(r"(\d{4})(\d{2})(\d{2})")
_D_MON_Y = re.compile(r"(\d{1,2})[- ]([A-Za-z]{3,9})[- ,]*(\d{4})")
_MON_D_Y = re.compile(r"([A-Za-z]{3,9})[- ](\d{1,2}),?[- ](\d{4})")
_DATETIME = re.compile(
    r"(\d{4}-\d{2}-\d{2})[T ](\d{1,2}):(\d{2})(?::(\d{2})(\.\d+)?)?\s*(Z|[+-]\d{2}:?\d{2})?"
)
_TIME = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp][Mm])?")


@dataclass(frozen=True)
class Number:
    """A number cell: its value and the forms it was written in (``plain`` when none other)."""

    value: float
    forms: frozenset[str]


@dataclass(frozen=True)
class Day:
    """A date cell: its date and its format; ``ambiguous`` when day and month could swap."""

    value: dt.date
    form: str
    ambiguous: bool = False


def is_missing(cell: str) -> bool:
    """Whether ``cell`` means missing, however it is spelled."""
    return cell.strip().lower() in MISSING_TOKENS


def read_number(
    cell: str, *, comma_decimal: bool = False, percent: str = "fraction"
) -> Number | None:
    """The number in ``cell``, or None. ``percent="fraction"`` reads ``12%`` as 0.12.

    Forms: ``thousands`` (1,234.5), ``percent``, ``parentheses`` (an accounting negative),
    ``currency`` ($, €, £, ¥), ``unicode_minus``, ``comma_decimal`` (1,5, read only when asked),
    and ``spaced`` (blanks around it).
    """
    forms: set[str] = set()
    text = cell
    if text != text.strip():
        forms.add("spaced")
        text = text.strip()
    if "\u2212" in text:
        forms.add("unicode_minus")
        text = text.replace("\u2212", "-")
    negative = False
    if len(text) > 2 and text[0] == "(" and text[-1] == ")":
        forms.add("parentheses")
        negative, text = True, text[1:-1].strip()
    if text[:1] in _CURRENCY or text[-1:] in _CURRENCY:
        forms.add("currency")
        text = text.strip(_CURRENCY).strip()
    scale = 1.0
    if text.endswith("%"):
        forms.add("percent")
        text = text[:-1].strip()
        scale = 0.01 if percent == "fraction" else 1.0
    if _THOUSANDS.fullmatch(text):
        forms.add("thousands")
        text = text.replace(",", "")
    elif _COMMA_DECIMAL.fullmatch(text):
        if not comma_decimal:
            return None
        forms.add("comma_decimal")
        text = text.replace(",", ".")
    if not _PLAIN.fullmatch(text):
        return None
    value = float(text) * scale
    return Number(-value if negative else value, frozenset(forms or {"plain"}))


def canonical_number(value: float) -> str:
    """The canonical text of a number: the shortest repr that reads back the same float."""
    return repr(float(value))


def _date(year: int, month: int, day: int) -> dt.date | None:
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def read_date(cell: str, *, day_first: bool | None = None) -> Day | None:
    """The date in ``cell``, or None. Compact ``YYYYMMDD`` and Excel serials are not read here.

    ``01/02/2024`` is ambiguous: with ``day_first`` None it reads month first and says so, unless
    one part is over 12, which settles it.
    """
    text = cell.strip()
    if match := _ISO_DATE.fullmatch(text):
        found = _date(*map(int, match.groups()))
        return Day(found, "iso") if found else None
    if match := _YMD.fullmatch(text):
        found = _date(*map(int, match.groups()))
        return Day(found, "ymd") if found else None
    if match := _DMY_OR_MDY.fullmatch(text):
        first, second, year = map(int, match.groups())
        if first > 12 or (day_first and second <= 12):
            found, form, ambiguous = _date(year, second, first), "dmy", first <= 12
        else:
            found, form = _date(year, first, second), "mdy"
            ambiguous = second <= 12 and first != second and day_first is None
        if found is None:
            return None
        return Day(found, form, ambiguous and day_first is None)
    if match := _D_MON_Y.fullmatch(text):
        day_text, name, year_text = match.groups()
        month = MONTHS.get(name.lower())
        found = _date(int(year_text), month, int(day_text)) if month else None
        return Day(found, "d_mon_y") if found else None
    if match := _MON_D_Y.fullmatch(text):
        name, day_text, year_text = match.groups()
        month = MONTHS.get(name.lower())
        found = _date(int(year_text), month, int(day_text)) if month else None
        return Day(found, "mon_d_y") if found else None
    return None


def read_compact_date(cell: str) -> dt.date | None:
    """``YYYYMMDD`` as a date, or None; a column decides whether such a number is a date."""
    match = _COMPACT.fullmatch(cell.strip())
    return _date(*map(int, match.groups())) if match else None


def read_excel_serial(cell: str) -> dt.date | None:
    """An Excel day serial (a whole number from 20,000 to 80,000) as a date, or None."""
    text = cell.strip()
    if not re.fullmatch(r"\d{5}(?:\.0+)?", text):
        return None
    serial = int(float(text))
    if not EXCEL_SERIALS[0] <= serial <= EXCEL_SERIALS[1]:
        return None
    return EXCEL_EPOCH + dt.timedelta(days=serial)


def read_datetime(cell: str) -> tuple[str, bool] | None:
    """The ISO 8601 text of a datetime cell and whether it carries an offset, or None."""
    match = _DATETIME.fullmatch(cell.strip())
    if not match:
        return None
    day, hour, minute, second, fraction, zone = match.groups()
    if _date(*map(int, day.split("-"))) is None or int(hour) > 23 or int(minute) > 59:
        return None
    if second is not None and int(second) > 59:
        return None
    text = f"{day}T{int(hour):02d}:{minute}:{second or '00'}{fraction or ''}"
    if zone is None:
        return text, False
    if zone == "Z":
        return text + "+00:00", True
    zone = zone if ":" in zone else f"{zone[:3]}:{zone[3:]}"
    return text + zone, True


def read_time(cell: str) -> str | None:
    """A time of day as ``HH:MM:SS``, or None. ``9:30 PM`` is ``21:30:00``."""
    match = _TIME.fullmatch(cell.strip())
    if not match:
        return None
    hour, minute, second = int(match[1]), int(match[2]), int(match[3] or 0)
    meridiem = (match[4] or "").lower()
    if meridiem:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if meridiem == "pm" else 0)
    if hour > 23 or minute > 59 or second > 59:
        return None
    return f"{hour:02d}:{minute:02d}:{second:02d}"


def read_boolean(cell: str) -> bool | None:
    """True or False for yes/no, true/false, y/n, t/f (any case), else None. 0 and 1 are numbers."""
    text = cell.strip().lower()
    return True if text in TRUE else False if text in FALSE else None


def kind_of(cell: str) -> str:
    """The kind of one cell on its own (see `KINDS`); a column may read it otherwise."""
    if is_missing(cell):
        return "missing"
    if read_datetime(cell):
        return "datetime"
    if read_date(cell):
        return "date"
    if read_time(cell):
        return "time"
    if read_boolean(cell) is not None:
        return "boolean"
    if read_number(cell, comma_decimal=True):
        return "number"
    return "text"


def normalize_cell(
    cell: str,
    kind: str,
    *,
    day_first: bool | None = None,
    percent: str = "fraction",
    comma_decimal: bool = False,
    assume_offset: str | None = None,
) -> str | None:
    """The canonical text of ``cell`` read as ``kind``, or None when it is not of that kind.

    Missing cells, however spelled, become ``""``; plain numbers keep their text (``1`` stays
    ``1``); every other form becomes its canonical one. A cell is well formed when this returns
    it unchanged.
    """
    if is_missing(cell):
        return ""
    text = cell.strip()
    if kind == "number":
        read = read_number(text, comma_decimal=comma_decimal, percent=percent)
        if read is None:
            return None
        return text if read.forms == {"plain"} else canonical_number(read.value)
    if kind == "date":
        day = read_date(text, day_first=day_first)
        found = day.value if day else read_compact_date(text) or read_excel_serial(text)
        return found.isoformat() if found else None
    if kind == "datetime":
        stamp = read_datetime(text)
        if stamp is None:
            return None
        value, offset = stamp
        return value if offset or not assume_offset else value + assume_offset
    if kind == "time":
        return read_time(text)
    if kind == "boolean":
        flag = read_boolean(text)
        return None if flag is None else ("true" if flag else "false")
    return text
