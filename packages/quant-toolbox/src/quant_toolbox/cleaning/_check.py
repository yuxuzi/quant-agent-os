"""`check`: each column's profile, the issues found, and a plan that fixes them, in one result."""

from __future__ import annotations

import json
import statistics
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from quant_toolbox.cleaning._cells import (
    KINDS,
    is_missing,
    kind_of,
    normalize_cell,
    read_compact_date,
    read_date,
    read_datetime,
    read_excel_serial,
    read_number,
)
from quant_toolbox.cleaning._table import CleaningError, RawTable

OUTLIER_MADS = 10.0  # this many median absolute deviations from the median is suspicious
SHOWN = 5  # lines and examples a message names
OPS = ("normalize", "set_missing", "drop_duplicates", "keep_last", "sort")
"""What a fix can do, in the order a plan applies it: cells first, then rows."""
READ_OPTIONS = ("day_first", "percent", "comma_decimal", "assume_offset")
"""How a step reads a cell, besides its ``kind``; the params a step may set."""
PARAM_CHOICES: dict[str, tuple[Any, ...]] = {
    "kind": KINDS,
    "percent": ("fraction", "points"),
    "day_first": (True, False),
    "comma_decimal": (True, False),
}
PLAN_FORMAT = 1  # the version of the JSON `Check.save_plan` writes


@dataclass(frozen=True)
class ColumnProfile:
    """One column: its kind, counts, statistics (numbers) or range (dates), and odd cells."""

    name: str
    kind: str  # number, date, datetime, time, boolean, text, or empty
    count: int
    missing: int
    distinct: int
    mean: float | None = None
    median: float | None = None
    std: float | None = None
    minimum: float | str | None = None
    maximum: float | str | None = None
    formats: dict[str, int] = field(default_factory=dict)  # how the present cells are written
    outliers: list[int] = field(default_factory=list)  # lines
    unreadable: list[str] = field(default_factory=list)  # "line N: 'cell'", not of the kind


@dataclass(frozen=True)
class Fix:
    """One step of a plan: what to do (`OPS`), to which column, how, and on which lines.

    Steps that lose information start disabled; a step whose ``decision`` names a parameter still
    set to None waits for a person's choice, and `fix` refuses it while it is enabled.
    """

    op: str
    column: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    lines: list[int] = field(default_factory=list)
    enabled: bool = True
    reason: str = ""
    decision: str = ""

    def __post_init__(self) -> None:
        _require(isinstance(self.op, str), f"op must be text, not {self.op!r}")
        _require(
            self.column is None or isinstance(self.column, str),
            f"column must be text or null, not {self.column!r}",
        )
        _require(isinstance(self.params, dict), f"params must be an object, not {self.params!r}")
        for key, value in self.params.items():
            _require(
                key in ("kind", *READ_OPTIONS),
                f"params has {key!r}; a step takes {', '.join(('kind', *READ_OPTIONS))}",
            )
            if key == "assume_offset":  # an offset such as +00:00, or none
                _require(value is None or isinstance(value, str), f"{key} must be text or null")
                continue
            # None is an open decision; 1 is not true, so compare the type as well as the value.
            choices = (*PARAM_CHOICES[key], *(() if key == "kind" else (None,)))
            _require(
                any(type(value) is type(choice) and value == choice for choice in choices),
                f"{key} must be one of {', '.join(map(json.dumps, choices))}, "
                f"not {json.dumps(value)}",
            )
        _require(
            isinstance(self.lines, (list, tuple))
            and all(isinstance(line, int) and not isinstance(line, bool) for line in self.lines),
            f"lines must be a list of line numbers, not {self.lines!r}",
        )
        _require(
            isinstance(self.enabled, bool), f"enabled must be true or false, not {self.enabled!r}"
        )
        _require(isinstance(self.reason, str), f"reason must be text, not {self.reason!r}")
        _require(
            self.decision in ("", *READ_OPTIONS),
            f"decision must name one of {', '.join(READ_OPTIONS)}, not {self.decision!r}",
        )


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise CleaningError(f"A plan step's {message}.")


@dataclass(frozen=True)
class Issue:
    """A problem found: its code, column, severity, the lines, and a sentence saying what it is."""

    code: str
    column: str | None
    severity: str  # error, warning, or info
    lines: list[int]
    message: str


@dataclass(frozen=True)
class Check:
    """What `check` found in one table: profiles, issues, and the suggested plan."""

    source: str
    rows: int
    fingerprint: str
    columns: list[ColumnProfile]
    issues: list[Issue]
    plan: list[Fix]

    @property
    def kinds(self) -> dict[str, str]:
        """Each column's kind, as `to_frame` takes it."""
        return {column.name: column.kind for column in self.columns}

    def counts(self) -> dict[str, int]:
        """Issues by severity."""
        found = Counter(issue.severity for issue in self.issues)
        return {level: found.get(level, 0) for level in ("error", "warning", "info")}

    def to_dict(self) -> dict[str, Any]:
        """Everything as JSON-ready data."""
        return asdict(self)

    def save_plan(self, path: Path) -> Path:
        """Write the plan as JSON to edit by hand; `load_plan` reads it back.

        The file names the table it was made for, by its fingerprint, so the command line's
        ``fix`` refuses it for any other table, or another version of this one.
        """
        path.write_text(plan_json(self.plan, self.source, self.fingerprint), "utf-8")
        return path

    def document(self) -> Any:
        """The analysis report: a `report.Document` for `report.write_report`."""
        from quant_toolbox.cleaning._report import check_document

        return check_document(self)


def plan_json(plan: Sequence[Fix], source: str, fingerprint: str) -> str:
    """A plan as the JSON `load_plan` reads: its steps and the table they were made for."""
    made_for = {"format": PLAN_FORMAT, "source": source, "fingerprint": fingerprint}
    return json.dumps({**made_for, "steps": [asdict(step) for step in plan]}, indent=2) + "\n"


def read_plan(path: Path) -> tuple[list[Fix], str]:
    """A plan file's steps and the fingerprint of the table it was made for ("" when unnamed).

    Every step is checked: a step that is not an object, a field of the wrong type, an unknown
    param, or an unknown op is refused with `CleaningError`. A bare list of steps (an older plan)
    reads, with no fingerprint.
    """
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError) as error:
        raise CleaningError(f"Cannot read the plan in {path}: {error}") from None
    fingerprint = ""
    if isinstance(data, dict):
        extra = set(data) - {"format", "source", "fingerprint", "steps"}
        if extra or data.get("format") != PLAN_FORMAT or not isinstance(data.get("steps"), list):
            raise CleaningError(
                f"{path} is not a plan: give the JSON check --plan writes, an object with format "
                f"{PLAN_FORMAT}, source, fingerprint, and a list of steps."
            )
        fingerprint = data.get("fingerprint", "")
        if not isinstance(fingerprint, str):
            raise CleaningError(f"The plan in {path} has a fingerprint that is not text.")
        data = data["steps"]
    if not isinstance(data, list):
        raise CleaningError(f"{path} is not a plan: give the JSON check --plan writes.")
    plan = []
    for number, step in enumerate(data, 1):
        if not isinstance(step, dict):
            raise CleaningError(f"Step {number} in {path} is not an object: {step!r}.")
        try:
            plan.append(Fix(**step))
        except TypeError as error:  # a field Fix does not have, or a missing op
            raise CleaningError(f"Step {number} in {path}: {error}.") from None
        except CleaningError as error:
            raise CleaningError(f"Step {number} in {path}: {error}") from None
        if plan[-1].op not in OPS:
            raise CleaningError(
                f"Unknown step {plan[-1].op!r} in {path}; steps are {', '.join(OPS)}."
            )
    return plan, fingerprint


def load_plan(path: Path) -> list[Fix]:
    """Read a plan written by `Check.save_plan` (and perhaps edited), refusing malformed steps."""
    return read_plan(path)[0]


def _lines(lines: Sequence[int]) -> str:
    shown = ", ".join(map(str, lines[:SHOWN]))
    return shown + (f" and {len(lines) - SHOWN} more" if len(lines) > SHOWN else "")


def _kind(name: str, cells: Sequence[str]) -> str:
    kinds = Counter(kind_of(cell) for cell in cells if not is_missing(cell))
    if not kinds:
        return "empty"
    # A compact YYYYMMDD or an Excel serial is a number on its own, and a date in a date column.
    dated = sum(
        read_compact_date(cell) is not None or read_excel_serial(cell) is not None for cell in cells
    )
    named = any(word in name.lower() for word in ("date", "day", "asof", "as_of"))
    if kinds["number"] and dated == kinds["number"] and (kinds["date"] or named):
        return "date"
    return max(kinds, key=lambda kind: (kinds[kind], kind != "text"))


def _form(cell: str, kind: str) -> str:
    """How a present cell is written, for the profile's formats."""
    if kind == "number":
        read = read_number(cell, comma_decimal=True)
        return "+".join(sorted(read.forms)) if read else "other"
    if kind == "date":
        day = read_date(cell)
        if day:
            return day.form + (" (ambiguous)" if day.ambiguous else "")
        return (
            "compact"
            if read_compact_date(cell)
            else "excel serial"
            if read_excel_serial(cell)
            else "other"
        )
    if kind == "datetime":
        stamp = read_datetime(cell)
        return "other" if stamp is None else "iso" if stamp[0] == cell else "short or spaced"
    if kind == "boolean":
        return cell.strip().lower()
    return "as written"


def _profile(name: str, cells: list[str], lines: tuple[int, ...]) -> ColumnProfile:
    kind = _kind(name, cells)
    present = [
        (line, cell) for line, cell in zip(lines, cells, strict=True) if not is_missing(cell)
    ]
    unreadable = [
        f"line {line}: {cell!r}"
        for line, cell in present
        if normalize_cell(cell, kind, comma_decimal=True, day_first=False) is None
    ]
    extra: dict[str, Any] = {}
    if kind == "number":
        values = [
            (line, read.value)
            for line, cell in present
            if (read := read_number(cell, comma_decimal=True)) is not None
        ]
        numbers = [value for _, value in values]
        if numbers:
            median = statistics.median(numbers)
            spread = statistics.median(abs(value - median) for value in numbers)
            extra = {
                "mean": statistics.fmean(numbers),
                "median": median,
                "std": statistics.stdev(numbers) if len(numbers) > 1 else None,
                "minimum": min(numbers),
                "maximum": max(numbers),
                "outliers": [
                    line
                    for line, value in values
                    if spread and abs(value - median) > OUTLIER_MADS * spread
                ],
            }
    elif kind == "date":
        days = sorted(
            found for _, cell in present if (found := normalize_cell(cell, "date", day_first=False))
        )
        if days:
            extra = {"minimum": days[0], "maximum": days[-1]}
    return ColumnProfile(
        name=name,
        kind=kind,
        count=len(cells),
        missing=len(cells) - len(present),
        distinct=len({cell for _, cell in present}),
        formats=dict(Counter(_form(cell, kind) for _, cell in present)),
        unreadable=unreadable,
        **extra,
    )


def _column_findings(raw: RawTable, column: ColumnProfile) -> tuple[list[Issue], list[Fix]]:
    name, kind, lines = column.name, column.kind, raw.lines
    cells = raw.column(name)
    issues: list[Issue] = []
    fixes: list[Fix] = []
    if kind == "empty":
        issues.append(Issue("empty_column", name, "info", [], f"{name} has no values."))
        return issues, fixes
    params: dict[str, Any] = {}
    decision = ""
    if kind == "date":
        days = [read_date(cell) for cell in cells]
        ambiguous = [line for line, day in zip(lines, days, strict=True) if day and day.ambiguous]
        settled = {
            day.form for day in days if day and day.form in ("dmy", "mdy") and not day.ambiguous
        }
        params = {"day_first": settled == {"dmy"} if len(settled) == 1 else None}
        if ambiguous and params["day_first"] is None:
            decision = "day_first"
            issues.append(
                Issue(
                    "ambiguous_dates",
                    name,
                    "error",
                    ambiguous,
                    f"{name} has {len(ambiguous)} dates that read day first or month first "
                    f"(01/02/2024), at lines {_lines(ambiguous)}, and no date settles it. Set "
                    "day_first in the plan.",
                )
            )
        elif not ambiguous:
            params = {"day_first": False}
    if kind == "number":
        comma = [
            line
            for line, cell in zip(lines, cells, strict=True)
            if read_number(cell) is None and read_number(cell, comma_decimal=True) is not None
        ]
        params = {"percent": "fraction", "comma_decimal": None if comma else False}
        if comma:
            decision = "comma_decimal"
            issues.append(
                Issue(
                    "comma_decimals",
                    name,
                    "error",
                    comma,
                    f"{name} has {len(comma)} numbers with a decimal comma (1,5), at lines "
                    f"{_lines(comma)}. Set comma_decimal in the plan.",
                )
            )
    if kind == "datetime":
        offsets = {stamp[1] for cell in cells if (stamp := read_datetime(cell)) is not None}
        params = {"assume_offset": None if len(offsets) > 1 else ""}
        if len(offsets) > 1:
            decision = "assume_offset"
            naive = [
                line
                for line, cell in zip(lines, cells, strict=True)
                if (stamp := read_datetime(cell)) and not stamp[1]
            ]
            issues.append(
                Issue(
                    "mixed_offsets",
                    name,
                    "error",
                    naive,
                    f"{name} mixes times with and without a UTC offset; {len(naive)} have none, at "
                    f"lines {_lines(naive)}. Set assume_offset in the plan (+00:00 for UTC).",
                )
            )
    # Read undecided cells one way to find what needs restyling; the plan keeps the choice open.
    reading = {key: value for key, value in params.items() if value is not None}
    if kind == "number":
        reading.setdefault("comma_decimal", True)
    if kind == "date":
        reading.setdefault("day_first", False)
    restyled = [
        line
        for line, cell in zip(lines, cells, strict=True)
        if (canonical := normalize_cell(cell, kind, **reading)) is not None and canonical != cell
    ]
    if restyled:
        spelled = sorted({cell.strip() for cell in cells if is_missing(cell) and cell})
        standard = ("plain", "iso", "as written", "other", "true", "false")
        written = ", ".join(form for form in column.formats if form not in standard)
        parts = [f"{len(restyled)} cells of {name} are not written in one standard form"]
        if spelled:
            parts.append("missing spelled " + ", ".join(repr(token) for token in spelled))
        if written:
            parts.append(f"written as {written}")
        issues.append(
            Issue(
                "formats",
                name,
                "warning",
                restyled,
                "; ".join(parts) + f" (lines {_lines(restyled)}).",
            )
        )
        fixes.append(
            Fix(
                "normalize",
                name,
                {"kind": kind, **params},
                enabled=True,
                reason=f"Write every {kind} cell one way; missing cells empty.",
                decision=decision,
            )
        )
    elif decision:
        fixes.append(
            Fix(
                "normalize",
                name,
                {"kind": kind, **params},
                reason=f"Read every {kind} cell once the choice is made.",
                decision=decision,
            )
        )
    if column.unreadable and kind != "text":
        bad = [
            line
            for line, cell in zip(lines, cells, strict=True)
            if not is_missing(cell)
            and normalize_cell(cell, kind, comma_decimal=True, day_first=False) is None
        ]
        issues.append(
            Issue(
                "unreadable",
                name,
                "error",
                bad,
                f"{name} is a {kind} column with {len(bad)} cells that are not: "
                f"{'; '.join(column.unreadable[:SHOWN])}.",
            )
        )
        fixes.append(
            Fix(
                "set_missing",
                name,
                lines=bad,
                enabled=False,
                reason="Make these cells missing (this version only; the original keeps them).",
            )
        )
    if column.outliers:
        issues.append(
            Issue(
                "outliers",
                name,
                "warning",
                column.outliers,
                f"{name} has {len(column.outliers)} values more than {OUTLIER_MADS:g} median "
                f"absolute deviations from its median {column.median:g}, at lines "
                f"{_lines(column.outliers)}. Check them against the source; a real move stays.",
            )
        )
        fixes.append(
            Fix(
                "set_missing",
                name,
                lines=column.outliers,
                enabled=False,
                reason="Only if the source shows these values are errors.",
            )
        )
    if kind == "date":
        found = [
            (line, day)
            for line, cell in zip(lines, cells, strict=True)
            if (day := normalize_cell(cell, "date", day_first=bool(params.get("day_first"))))
        ]
        counted = Counter(day for _, day in found)
        repeated = [line for line, day in found if counted[day] > 1]
        if repeated:
            issues.append(
                Issue(
                    "repeated_dates",
                    name,
                    "error",
                    repeated,
                    f"{name} repeats dates at lines {_lines(repeated)}; a reader needs one row "
                    "per date.",
                )
            )
            fixes.append(
                Fix(
                    "keep_last",
                    name,
                    enabled=False,
                    reason="Keep the last row of each date (a correction usually follows the "
                    "error); the earlier rows leave this version.",
                )
            )
        backward = [
            found[at + 1][0] for at in range(len(found) - 1) if found[at + 1][1] < found[at][1]
        ]
        if backward:
            issues.append(
                Issue(
                    "unsorted_dates",
                    name,
                    "warning",
                    backward,
                    f"{name} goes back in time at lines {_lines(backward)}.",
                )
            )
            fixes.append(Fix("sort", name, reason="Sort the rows by date; no cell changes."))
    return issues, fixes


def check(data: Any) -> Check:
    """Profile ``data`` (anything `load` reads), find its issues, and suggest a plan to fix them.

    Nothing is changed. Lossless steps in the plan (standard formats, exact repeats, sorting) are
    enabled; steps that lose information are disabled; a step that needs a choice names it.
    """
    from quant_toolbox.cleaning._table import load

    raw = load(data)
    profiles = [_profile(name, raw.column(name), raw.lines) for name in raw.columns]
    issues = [Issue("ragged_rows", None, "warning", [], note) for note in raw.notes]
    plan: list[Fix] = []
    for column in profiles:
        found, fixes = _column_findings(raw, column)
        issues += found
        plan += fixes
    seen: set[tuple[str, ...]] = set()
    repeats = []
    for line, row in zip(raw.lines, raw.rows, strict=True):
        if row in seen:
            repeats.append(line)
        seen.add(row)
    if repeats:
        issues.append(
            Issue(
                "duplicate_rows",
                None,
                "warning",
                repeats,
                f"{len(repeats)} rows repeat an earlier row exactly, at lines {_lines(repeats)}.",
            )
        )
        plan.append(Fix("drop_duplicates", reason="Drop exact repeats; nothing else is lost."))
    plan.sort(key=lambda step: OPS.index(step.op))
    return Check(raw.source, len(raw.rows), raw.fingerprint(), profiles, issues, plan)


def enable(plan: Sequence[Fix], op: str, column: str | None = None, **params: Any) -> list[Fix]:
    """A copy of ``plan`` with the steps ``op`` (on ``column``) enabled and ``params`` set."""
    return [
        replace(step, enabled=True, params={**step.params, **params})
        if step.op == op and (column is None or step.column == column)
        else step
        for step in plan
    ]
