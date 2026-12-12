"""`check`: a DataFrame's problems, from the built-in checks, a firm's own functions, or pandera.

The built-in checks run in the numpy engine (`run_checks`), on the same `Subject` as before, so
their findings are the same whatever the frame. A callable returns a boolean DataFrame of the same
shape (True where it flags a value), and a pandera schema is wrapped by `schema_check`. The result
is a `FrameReport`: the numpy `QualityReport`, the findings as a DataFrame, a mask of the
flagged cells that a notebook can slice or style, and the checked data's first and last rows, so a
report shows what it was about.
"""

from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import html
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from quant_toolbox._optional import require
from quant_toolbox.data import TableError, infer_frequency, parse_dates, percent_value
from quant_toolbox.notify import Severity
from quant_toolbox.quality._checks import CHECKS, run_checks
from quant_toolbox.quality._model import (
    Check,
    Finding,
    Kind,
    QualityConfig,
    QualityError,
    QualityReport,
    Subject,
)
from quant_toolbox.quality.pandera import schema_check

_PURPOSE = "a quality check on a DataFrame"
_FLAG = "background-color: #f8d7da"
_FINDING_COLUMNS = ["check", "severity", "column", "dates", "count", "message"]
PREVIEW_ROWS = 5  # rows shown from each end of the checked frame in a report
_PREVIEW_COLUMNS = 8  # columns a text report prints before eliding the middle ones
_SUBJECT_OPTIONS = (
    "calendar",
    "as_of",
    "reference",
    "prices",
    "lifetimes",
    "late_periods",
    "calendars",
    "target_sum",
    "periods_per_year",
)
_CONFIG_FIELDS = frozenset(field.name for field in dataclasses.fields(QualityConfig))
# Text such as 31/01/2026 or 01-31-2026: day first or month first, never read by pandas' guess.
_DAY_OR_MONTH_FIRST = re.compile(r"\s*\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\s*")


@dataclass(frozen=True, eq=False)
class FrameReport:
    """What `check` found: the numpy report, its findings as a DataFrame, and the flagged cells.

    ``findings`` has one row per finding: check, severity (its label), column, dates (a list),
    count, and message. ``mask`` is a boolean DataFrame with the input's index and columns, True
    on each flagged (date, column) cell. A finding with no column flags whole rows, one with no
    dates flags a whole column. ``data`` is a copy of the checked frame's first and last
    `PREVIEW_ROWS` rows (all of them when it is short), and ``overview`` one line on its size,
    dates, blanks, and flagged cells: printing the report or displaying it in a notebook shows
    both, so the findings are read against the data.
    """

    report: QualityReport
    findings: Any
    mask: Any
    data: Any = None
    overview: str = ""

    def style(self, frame: Any) -> Any:
        """``frame.style`` with each flagged cell's background coloured, and nothing else styled.

        ``frame`` must be the frame that was checked, so the mask lines up with it.
        """
        flags = np.asarray(self.mask, dtype=bool)
        if tuple(frame.shape) != flags.shape:
            raise QualityError(
                f"style needs the checked frame, shape {flags.shape}, not {tuple(frame.shape)}."
            )
        colours = np.where(flags, _FLAG, "")
        return frame.style.apply(lambda _: colours, axis=None)

    def headline(self) -> str:
        """One line: the frame's name and what the checks found."""
        name = self.report.name
        checked = len(self.report.checked)
        if self.report.findings:
            return f"{name}: {len(self.report.findings)} finding(s) from {checked} checks"
        return f"{name}: passed {checked} checks"

    def _preview_mask(self) -> Any:
        """The rows of ``mask`` that ``data`` shows: all of them, or the first and last few."""
        rows = len(self.mask)
        if self.data is None or len(self.data) == rows:
            return self.mask
        return self.mask.iloc[np.r_[0:PREVIEW_ROWS, rows - PREVIEW_ROWS : rows]]

    def _shown_findings(self) -> Any:
        """``findings`` for display: a long list of dates shortened to its first and last."""
        shown = self.findings.copy()
        shown["dates"] = [_span(dates) for dates in shown["dates"]]
        return shown

    def _elided(self) -> bool:
        return self.data is not None and len(self.data) < len(self.mask)

    def __str__(self) -> str:
        sections = [self.headline()]
        if self.overview:
            sections.append(self.overview)
        if self.data is not None:
            lines = self.data.to_string(
                max_cols=_PREVIEW_COLUMNS, float_format=lambda value: f"{value:.6g}", na_rep=""
            ).splitlines()
            if self._elided():
                header = len(lines) - len(self.data)
                lines.insert(header + PREVIEW_ROWS, "...")
            sections += ["", *lines]
        if self.report.findings:
            shown = self._shown_findings()
            message = max((len(str(text)) for text in shown["message"]), default=0)
            sections += [
                "",
                shown.to_string(
                    index=False, formatters={"message": lambda text: f"{text:<{message}}"}
                ),
            ]
        return "\n".join(sections)

    def _repr_html_(self) -> str:
        """The headline, the data's first and last rows (flagged cells coloured), the findings."""
        sections = [f"<p><strong>{html.escape(self.headline())}</strong></p>"]
        if self.overview:
            sections.append(f"<p>{html.escape(self.overview)}</p>")
        if self.data is not None:
            if self._elided():
                sections.append(
                    f"<p>First and last {PREVIEW_ROWS} of {len(self.mask)} rows; "
                    "flagged cells coloured:</p>"
                )
            sections.append(self._data_html())
        if self.report.findings:
            sections.append(self._shown_findings().to_html(index=False))
        else:
            sections.append("<p>Nothing found.</p>")
        return "\n".join(sections)

    def _data_html(self) -> str:
        def number(value: float) -> str:
            return f"{value:.6g}"

        try:
            colours = np.where(np.asarray(self._preview_mask(), dtype=bool), _FLAG, "")
            styled = self.data.style.apply(lambda _: colours, axis=None).format(number, na_rep="")
            return str(styled.to_html())
        except ImportError:  # a Styler needs jinja2; without it the table is plain
            return str(self.data.to_html(float_format=number, na_rep=""))


def _day(pd: Any, value: object, columns: int = 0) -> dt.date:
    """A date-like index value as a `datetime.date`; a datetime keeps its date.

    ``columns`` is the frame's width: a one-column frame whose index is not dates may be weights
    filed as a column, and the refusal says how to turn them into a dated row.
    """
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return pd.Timestamp(value).date()  # type: ignore[no-any-return]
    except (TypeError, ValueError) as problem:
        if columns == 1:
            hint = (
                " If this is one column with an asset per row (weights filed as a column), turn "
                "it into a dated row: frame.T, with the date as its index."
            )
        elif isinstance(value, str) and value.strip().isalpha():
            hint = (
                f" If it is a summary row (a total, an average), drop it first: "
                f"frame.drop(index=[{value!r}])."
            )
        else:
            hint = ""
        raise QualityError(
            f"the index must hold dates; {value!r} is not one ({problem}).{hint}"
        ) from problem


EXCEL_SERIALS = (20000, 80000)  # Excel serial dates from 1954 to 2119 (census 1.1d, T-15)
_EPOCH_WINDOW = (0, 1_000_000_000)  # 1970-01-01 00:00:00 to 00:00:01, in nanoseconds


def _excel_serials(pd: Any, index: Any) -> None:
    """Refuse an index of Excel serial dates that pandas read as integers or nanoseconds.

    pandas reads an integer 42704 as 42704 nanoseconds after 1970, so every row lands on the same
    day. An index of integers, or of datetimes within a second of 1970, whose integers are all in
    `EXCEL_SERIALS` is refused, with the conversion that reads them.
    """
    values = list(index)
    if not values or isinstance(values[0], (bool, np.bool_)):
        return
    if all(isinstance(value, (int, np.integer)) for value in values):
        integers = [int(value) for value in values]
    elif all(isinstance(value, pd.Timestamp) for value in values):
        integers = [value.value for value in values]
        if not all(_EPOCH_WINDOW[0] <= value < _EPOCH_WINDOW[1] for value in integers):
            return
    else:
        return
    low, high = EXCEL_SERIALS
    if all(low <= value <= high for value in integers):
        raise QualityError(
            f"the index holds {len(integers)} integers from {min(integers)} to {max(integers)}, "
            "which pandas reads as nanoseconds after 1970, not dates: these are Excel serial "
            "dates. Convert them with frame.index = pd.to_datetime(frame.index, unit='D', "
            "origin='1899-12-30') first."
        )


def _dates(pd: Any, index: Any, columns: int = 0) -> list[dt.date]:
    """The frame's index as dates; ``columns`` is the frame's width, as `_day` takes it.

    Text written day first or month first (31/01/2026, 01-31-2026) is read in whichever order reads
    every value, as `parse_dates` does, never by pandas' month-first guess; when both orders read
    every value the index is refused. Anything else is read as pandas reads one value. Excel
    serial dates are refused (`_excel_serials`).
    """
    _excel_serials(pd, index)
    values = list(index)
    texts = [value for value in values if isinstance(value, str)]
    if texts and len(texts) == len(values) and all(map(_DAY_OR_MONTH_FIRST.fullmatch, texts)):
        try:
            return parse_dates(texts)
        except TableError as problem:
            raise QualityError(
                f"{problem} Or parse the index with its format first, such as "
                "frame.index = pd.to_datetime(frame.index, format='%d/%m/%Y')."
            ) from problem
    return [_day(pd, value, columns) for value in values]


def _numbers(frame: Any, name: str, verb: str) -> Any:
    """The frame's values as floats; a column that is not numeric is refused by name."""
    try:
        return frame.to_numpy(dtype=np.float64)
    except (TypeError, ValueError) as problem:
        bad = next((column for column in frame.columns if not _is_numeric(frame[column])), None)
        which = f"column {bad!r}" if bad is not None else "a column"
        texts = [] if bad is None else [v for v in frame[bad] if isinstance(v, str)]
        percent = [text for text in texts if percent_value(text) is not None]
        if texts and all(text.strip().endswith("%") for text in texts):
            advice = (
                f"it holds percent text such as {texts[0]!r}; convert it to fractions first, such "
                f"as frame[{bad!r}].str.rstrip('%').astype(float) / 100."
            )
        elif percent:
            parentheses = (
                " in parentheses (an accounting negative)"
                if any("(" in text for text in percent)
                else ""
            )
            advice = (
                f"it holds percent text{parentheses}, such as {percent[0]!r}; run "
                "qf.fix(frame, 'percent_text') first, which turns each into its fraction."
            )
        elif frame.select_dtypes("number").shape[1]:
            advice = "pass the numeric columns, such as frame.select_dtypes('number')."
        else:
            advice = "no column is numeric; convert the values to numbers first."
        raise QualityError(
            f"{name}: {verb} reads numbers, but {which} is not numeric ({problem}); {advice}"
        ) from problem


def _is_numeric(column: Any) -> bool:
    """Whether a column converts to floats."""
    try:
        column.to_numpy(dtype=np.float64)
    except (TypeError, ValueError):
        return False
    return True


def _split_options(options: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Keyword options as (config fields, subject fields); ``late_periods`` by its type."""
    config_options: dict[str, Any] = {}
    subject_options: dict[str, Any] = {}
    unknown: list[str] = []
    for key, value in options.items():
        if key == "late_periods":
            target = subject_options if isinstance(value, Mapping) else config_options
            target[key] = value
        elif key in _CONFIG_FIELDS:
            config_options[key] = value
        elif key in _SUBJECT_OPTIONS:
            subject_options[key] = value
        else:
            unknown.append(key)
    if unknown:
        accepted = sorted(_CONFIG_FIELDS | set(_SUBJECT_OPTIONS))
        raise QualityError(
            f"check has no option {', '.join(sorted(unknown))}; the accepted options are "
            f"{', '.join(accepted)}."
        )
    return config_options, subject_options


def _is_schema(item: object) -> bool:
    """A pandera-style schema: it has ``validate``. Checked before callables, since a
    DataFrameModel class is callable too."""
    return not isinstance(item, (Check, str)) and callable(getattr(item, "validate", None))


def _custom_id(function: Callable[..., Any]) -> str:
    """The function's name, or "custom" for a lambda or an unnamed callable."""
    name = getattr(function, "__name__", "")
    return name if isinstance(name, str) and name.isidentifier() else "custom"


def _custom_findings(
    pd: Any, subject: Subject, frame: Any, function: Callable[..., Any], level: Severity
) -> list[Finding]:
    """One finding per column with any flagged cell, from a function's boolean DataFrame."""
    check_id = _custom_id(function)
    flags = function(frame)
    if not isinstance(flags, pd.DataFrame) or flags.shape != frame.shape:
        shape = getattr(flags, "shape", type(flags).__name__)
        raise QualityError(
            f"{check_id} must return a boolean DataFrame the shape of the frame {frame.shape}, "
            f"not {shape}."
        )
    marks = np.asarray(flags.fillna(False).to_numpy(dtype=bool))
    findings = []
    for position, column in enumerate(frame.columns):
        rows = np.flatnonzero(marks[:, position])
        if rows.size == 0:
            continue
        days = tuple(dict.fromkeys(subject.dates[int(row)] for row in rows))
        count = int(rows.size)
        noun = "value" if count == 1 else "values"
        findings.append(
            Finding(
                f"{count} {noun} flagged by {check_id}",
                column=str(column),
                dates=days,
                count=count,
                check=check_id,
                severity=level,
            )
        )
    return findings


def _flag_mask(report: QualityReport, dates: list[dt.date], frame: Any, pd: Any) -> Any:
    """The boolean cells each finding flags, with the frame's index and columns."""
    marks = np.zeros(frame.shape, dtype=bool)
    position = {column: number for number, column in enumerate(frame.columns)}
    for item in report.findings:
        column = position.get(item.column) if item.column else None
        if item.dates:
            wanted = set(item.dates)
            rows = [number for number, day in enumerate(dates) if day in wanted]
            if column is not None:
                marks[rows, column] = True
            elif not item.column:
                marks[rows, :] = True
        elif column is not None:
            marks[:, column] = True
    return pd.DataFrame(marks, index=frame.index, columns=frame.columns)


def _findings_frame(pd: Any, report: QualityReport) -> Any:
    records = [
        {
            "check": item.check,
            "severity": item.severity.label,
            "column": item.column,
            "dates": list(item.dates),
            "count": item.count,
            "message": item.message,
        }
        for item in report.findings
    ]
    return pd.DataFrame(records, columns=_FINDING_COLUMNS)


def check(
    frame: Any,
    *checks: Any,
    kind: Kind = "returns",
    config: QualityConfig | None = None,
    severity: Mapping[str, Severity] | None = None,
    **options: Any,
) -> FrameReport:
    """Check ``frame`` (a DataFrame: dates as its index, one column per asset) and say where.

    ``checks`` may be built-in check ids (keys of `CHECKS`), `Check`s such as `schema_check` builds,
    callables that take the frame and return a boolean DataFrame of the same shape (True where a
    value is flagged), or pandera schemas. With none, every built-in check runs. ``kind`` says what
    the values are ("returns", "prices", or "weights"); ``config`` and ``severity`` are as in
    `run_checks`.

    Keyword options are thresholds (any `QualityConfig` field, such as ``outlier_mads=8``) or the
    other `Subject` fields (``calendar``, ``as_of``, ``reference``, ``prices``, ``lifetimes``,
    ``late_periods`` as a mapping, ``calendars``, ``target_sum``, ``periods_per_year``). Any other
    keyword is refused. Without ``periods_per_year`` the frequency the dates show is used, so the
    percent check scales to it. Text dates written day first or month first are read in whichever
    order reads them all, and refused when both do. The frame is never changed.
    """
    pd = require("pandas", purpose=_PURPOSE)
    if not isinstance(frame, pd.DataFrame):
        raise TypeError(f"check reads a pandas DataFrame, not {type(frame).__name__}.")
    config_options, subject_options = _split_options(options)
    chosen = (
        dataclasses.replace(config or QualityConfig(), **config_options)
        if config_options
        else config
    )
    name = str(frame.attrs.get("name", "frame"))
    if frame.shape[1] == 0:
        raise QualityError(f"{name} has no columns to check; a pass on nothing would mislead.")
    values = _numbers(frame, name, "check")
    dates = _dates(pd, frame.index, frame.shape[1])
    if "periods_per_year" not in subject_options:
        # With no frequency the dates show, the percent check keeps its base threshold.
        with contextlib.suppress(TableError):
            frequency = infer_frequency(sorted(set(dates)))
            subject_options["periods_per_year"] = frequency.periods_per_year
    subject = Subject(name, dates, list(frame.columns), values, kind=kind, **subject_options)

    builtins: list[Any] = []
    customs: list[Callable[..., Any]] = []
    for item in checks:
        if isinstance(item, (Check, str)):
            builtins.append(item)
        elif _is_schema(item):
            builtins.append(schema_check(item))
        elif callable(item):
            customs.append(item)
        else:
            raise QualityError(
                "A check is a built-in check id, a Check, a callable, or a pandera schema, "
                f"not {type(item).__name__}."
            )
    run_all = not checks
    builtin_ids = set(CHECKS) if run_all else {getattr(item, "id", item) for item in builtins}
    custom_ids = [_custom_id(function) for function in customs]
    levels = dict(severity or {})
    unknown = sorted(set(levels) - builtin_ids - set(custom_ids))
    if unknown:
        raise QualityError(f"severity names checks not run: {', '.join(unknown)}.")
    base = run_checks(
        subject,
        checks=None if run_all else builtins,
        config=chosen,
        severity={key: value for key, value in levels.items() if key in builtin_ids},
    )
    extra: list[Finding] = []
    for function, check_id in zip(customs, custom_ids, strict=True):
        extra += _custom_findings(
            pd, subject, frame, function, levels.get(check_id, Severity.WARNING)
        )
    report = QualityReport(
        name,
        base.findings + tuple(extra),
        base.checked + tuple(custom_ids),
        base.skipped,
    )
    mask = _flag_mask(report, dates, frame, pd)
    return FrameReport(
        report=report,
        findings=_findings_frame(pd, report),
        mask=mask,
        data=_preview(frame),
        overview=_overview(frame, values, dates, mask),
    )


def _span(dates: Any) -> str:
    """A finding's dates as text: all of them when few, else the first and the last."""
    days = [str(day) for day in dates or ()]
    if len(days) <= 3:
        return ", ".join(days)
    return f"{days[0]} ... {days[-1]}"


def _preview(frame: Any) -> Any:
    """A copy of ``frame``'s first and last `PREVIEW_ROWS` rows, or all of it when it is short."""
    rows = len(frame)
    if rows <= 2 * PREVIEW_ROWS:
        return frame.copy()
    return frame.iloc[np.r_[0:PREVIEW_ROWS, rows - PREVIEW_ROWS : rows]].copy()


def _overview(frame: Any, values: Any, dates: list[dt.date], mask: Any) -> str:
    """One line on the checked data: its size, its dates, its blanks, and the flagged cells."""
    rows, columns = frame.shape
    parts = [f"{rows} rows x {columns} columns"]
    if dates:
        parts.append(f"{min(dates).isoformat()} to {max(dates).isoformat()}")
    cells = rows * columns
    if cells:
        blank = int(np.isnan(np.asarray(values, dtype=float)).sum())
        parts.append(f"{blank / cells:.1%} of cells blank" if blank else "no blank cells")
        flagged = int(np.asarray(mask, dtype=bool).sum())
        parts.append(f"{flagged} cell(s) flagged" if flagged else "no cell flagged")
    return ", ".join(parts)
