"""`Rules` and `run`: a notebook's quality rules, saved as TOML data, and applied to a DataFrame.

A `Rules` names built-in checks, their options and severities, the fixes to apply, and the fix
classes allowed. It is data, never code: a firm's own check or pandera schema is named in the rules
and supplied by name at `run` time (``functions=``), and nothing is imported from the file. `run`
is `check` followed by `fix` on that report, with no semantics of its own.
"""

from __future__ import annotations

import json
import math
import re
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from quant_toolbox._optional import require
from quant_toolbox.notify import Severity
from quant_toolbox.quality._checks import CHECKS
from quant_toolbox.quality._model import KINDS, Kind, QualityError
from quant_toolbox.quality.frame._check import FrameReport, _is_schema, _split_options
from quant_toolbox.quality.frame._check import check as check_frame
from quant_toolbox.quality.frame._compare import DATE_MODES
from quant_toolbox.quality.frame._fix import (
    _CLASSES,
    _OPTIONS,
    _TEXT_FIXES,
    FIXES,
    Fixed,
    _apply,
    _successors,
)
from quant_toolbox.quality.pandera import schema_check

# A list is a tuple of scalars; join_ids' successors is a tuple of (old, new) pairs, sorted.
Value = str | int | float | bool | tuple[Any, ...]
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")  # a check id: a TOML bare key and a Python name
_TOP_KEYS = ("kind", "allow", "checks", "severity", "compare", "fixes")
_COMPARE_OPTIONS = ("atol", "rtol", "dates", "ids")  # the keyword options of `qf.compare`
# The id of the step that holds the `[compare]` settings. It is kept last in `check_steps`, is never
# a check, and is written as the `[compare]` table, not as a check.
_COMPARE = "compare"
_SEVERITIES = {level.label: level for level in Severity}


@dataclass(frozen=True)
class _Step:
    """One check or fix as the rules name it: its id and its options, in the order given."""

    id: str
    options: tuple[tuple[str, Value], ...] = ()


def _same(left: Value, right: Value) -> bool:
    """Whether two option values are the same value of the same type (True is not 1)."""
    if isinstance(left, tuple) and isinstance(right, tuple):
        return len(left) == len(right) and all(map(_same, left, right))
    return type(left) is type(right) and left == right


def _scalar(value: Any, where: str) -> str | int | float | bool:
    """``value`` as a plain str, int, float, or bool; anything else is refused with ``where``."""
    if isinstance(value, bool):
        return bool(value)
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        if math.isnan(value):
            raise QualityError(f"{where} is not a number a rule can hold (nan).")
        return float(value)
    if isinstance(value, str):
        return str(value)
    raise QualityError(
        f"{where} must be a str, int, float, bool, or a list of them, not {type(value).__name__}."
    )


def _value(value: Any, where: str) -> Value:
    """An option value as a rule holds it: a scalar, or a tuple of scalars for a list."""
    if isinstance(value, (list, tuple)):
        return tuple(_scalar(item, where) for item in value)
    return _scalar(value, where)


def _pairs(options: Mapping[str, Any], where: str) -> tuple[tuple[str, Value], ...]:
    """Options as (name, value) pairs in the order given, each value checked."""
    pairs = []
    for name, value in options.items():
        if not _IDENTIFIER.fullmatch(name):
            raise QualityError(f"{where}: option {name!r} is not a plain name.")
        if name == "successors":  # already checked and sorted by `Rules.fix`
            pairs.append((name, value))
            continue
        pairs.append((name, _value(value, f"{where}: {name}")))
    return tuple(pairs)


def _merge(existing: tuple[_Step, ...], new: tuple[tuple[str, Value], ...], owner: str) -> None:
    """Refuse an option that a step already gives a different value (qf.check takes one value)."""
    given = {name: value for step in existing for name, value in step.options}
    for name, value in new:
        if name in given and not _same(given[name], value):
            raise QualityError(
                f"{owner}: {name} is {value!r}, but another rule gives it {given[name]!r}; "
                "qf.check takes one value per option, so give it one value."
            )


def _toml(value: Value) -> str:
    """A rule value as TOML text; successors (a tuple of pairs) as an inline table."""
    if isinstance(value, tuple) and value and all(isinstance(item, tuple) for item in value):
        pairs = ", ".join(f"{_toml(old)} = {_toml(new)}" for old, new in value)
        return "{ " + pairs + " }"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)  # inf and -inf are TOML floats too
    return "[" + ", ".join(_toml(item) for item in value) + "]"


@dataclass(frozen=True, kw_only=True)
class Rules:
    """Quality rules: the kind of data, the checks and their options, severities, fixes, and the
    fix classes allowed. Each builder method returns a new `Rules`; two rules that are equal run
    the same way, and a `Rules` written with `to_toml` and read back with `from_toml` equals it.

    With no ``check`` at all, a run uses every built-in check, as `qf.check` does with none.
    """

    kind: Kind = "returns"
    check_steps: tuple[_Step, ...] = ()
    levels: tuple[tuple[str, Severity], ...] = ()
    fix_steps: tuple[_Step, ...] = ()
    allowed: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise QualityError(f"kind must be one of {', '.join(KINDS)}, not {self.kind!r}.")
        for name in self.allowed:
            if name not in _CLASSES:
                raise QualityError(
                    f"allow names {name!r}; the fix classes are {', '.join(_CLASSES)}."
                )

    def check(self, check_id: str, /, **options: Any) -> Rules:
        """Add a check: a built-in id, or the name of a firm's function given to `run`.

        ``options`` are thresholds and subject options as `qf.check` takes them, checked for a
        built-in id here. A firm's function takes no options, so `run` refuses any given to one.
        A check is named once, and two checks cannot give one option two values.
        """
        if not _IDENTIFIER.fullmatch(check_id):
            raise QualityError(f"a check id is a plain name such as outliers, not {check_id!r}.")
        if check_id == _COMPARE:
            raise QualityError(
                "compare is reserved for the [compare] settings, set by Rules.compare(...); "
                "name the check another way."
            )
        checks = _checks_only(self.check_steps)
        if any(step.id == check_id for step in checks):
            raise QualityError(f"{check_id} is already in the rules; name each check once.")
        pairs = _pairs(options, f"check {check_id!r}")
        if check_id in CHECKS:
            _split_options(dict(pairs))  # refuses an option qf.check does not take, by name
        _merge(checks, pairs, check_id)
        return replace(
            self,
            check_steps=(*checks, _Step(check_id, pairs), *_compare_steps(self.check_steps)),
        )

    def severity(self, **levels: str | Severity) -> Rules:
        """Set the severity of checks by id: "info", "warning", "error", or "critical"."""
        merged = dict(self.levels)
        for check_id, level in levels.items():
            if not _IDENTIFIER.fullmatch(check_id):
                raise QualityError(f"a check id is a plain name, not {check_id!r}.")
            merged[check_id] = _severity(level, check_id)
        return replace(self, levels=tuple(merged.items()))

    def fix(self, fix_id: str, /, **options: Any) -> Rules:
        """Add a fix, run in the order added; its options are those `qf.fix` takes for it."""
        if fix_id not in FIXES:
            raise QualityError(f"unknown fix {fix_id!r}; the fix ids are {', '.join(FIXES)}.")
        accepted = _OPTIONS.get(fix_id, ())
        refused = sorted(set(options) - set(accepted))
        if refused:
            raise QualityError(
                f"fix {fix_id!r} has no option {', '.join(refused)}; its options are "
                f"{', '.join(accepted) or 'none'}."
            )
        if "successors" in options:  # a dict of old to new id, saved as sorted pairs
            options = {**options, "successors": tuple(sorted(_successors(options["successors"])))}
        pairs = _pairs(options, f"fix {fix_id!r}")
        _merge(self.fix_steps, pairs, fix_id)
        return replace(self, fix_steps=(*self.fix_steps, _Step(fix_id, pairs)))

    def compare(self, **options: Any) -> Rules:
        """Set how `qf.compare` compares two tables: ``atol`` and ``rtol`` (a number, or a mapping
        of column to number), ``dates`` ("exact" or "period"), and ``ids`` (a mapping of column
        names, or the name of a function given to `compare_options`). An option set again replaces
        the earlier value. `run` does not apply these; `compare_options` returns them for `compare`.
        """
        existing = _compare_steps(self.check_steps)
        merged = dict(existing[0].options) if existing else {}
        for name, value in options.items():
            if name not in _COMPARE_OPTIONS:
                listed = ", ".join(_COMPARE_OPTIONS)
                raise QualityError(f"compare has no option {name!r}; its options are {listed}.")
            if name in ("atol", "rtol"):
                merged[name] = _tolerance(value, name)
            elif name == "dates":
                if value not in DATE_MODES:
                    raise QualityError(
                        f"compare dates must be one of {', '.join(DATE_MODES)}, not {value!r}."
                    )
                merged[name] = str(value)
            else:
                merged[name] = _ids_rule(value)
        step = _Step(_COMPARE, tuple(merged.items()))
        return replace(self, check_steps=(*_checks_only(self.check_steps), step))

    def compare_options(
        self, functions: Mapping[str, Callable[..., Any]] | None = None
    ) -> dict[str, Any]:
        """The keyword options these rules set for `qf.compare`, ready to unpack:
        ``qf.compare(left, right, **rules.compare_options(functions={...}))``.

        An ``ids`` named as a function is taken from ``functions`` by that name, and a name that is
        not supplied is refused. Options the rules do not set are left to `compare`'s defaults.
        """
        supplied = dict(functions or {})
        options: dict[str, Any] = {}
        for name, value in _compare_steps_options(self.check_steps):
            if isinstance(value, str) and name == "ids":
                if not callable(supplied.get(value)):
                    raise QualityError(
                        f"compare ids names {value!r}, which is not given in functions=; pass the "
                        f"function as functions={{{value!r}: ...}}."
                    )
                options[name] = supplied[value]
            elif isinstance(value, tuple):
                options[name] = dict(value)
            else:
                options[name] = value
        return options

    def allow(self, *classes: str) -> Rules:
        """Allow fix classes ("semantic", "lossy") to run; fix ids themselves are not allowed."""
        for name in classes:
            if name not in _CLASSES:
                raise QualityError(
                    f"allow names {name!r}, which is not a fix class; the classes are "
                    f"{', '.join(_CLASSES)} (the fix ids are not allowed, only their classes)."
                )
        return replace(self, allowed=tuple(dict.fromkeys((*self.allowed, *classes))))

    def to_toml(self, path: str | Path) -> None:
        """Write the rules to ``path`` as TOML; `from_toml` reads them back equal."""
        Path(path).write_text(self.to_text(), encoding="utf-8")

    def to_text(self) -> str:
        """The rules as TOML text, as `to_toml` writes them."""
        lines = [f"kind = {_toml(self.kind)}"]
        if self.allowed:
            lines.append(f"allow = {_toml(self.allowed)}")
        for step in self.check_steps:
            header = "[compare]" if step.id == _COMPARE else f"[checks.{step.id}]"
            lines += ["", header]
            lines += [f"{name} = {_toml(value)}" for name, value in step.options]
        if self.levels:
            lines += ["", "[severity]"]
            lines += [f"{name} = {_toml(level.label)}" for name, level in self.levels]
        for step in self.fix_steps:
            lines += ["", "[[fixes]]", f"id = {_toml(step.id)}"]
            lines += [f"{name} = {_toml(value)}" for name, value in step.options]
        return "\n".join(lines) + "\n"

    @classmethod
    def from_toml(cls, path: str | Path) -> Rules:
        """Read rules written by `to_toml` (or by hand); a missing or invalid file is refused."""
        location = Path(path)
        if not location.is_file():
            raise QualityError(f"no rules file at {location}; save one with Rules.to_toml(...).")
        try:
            text = location.read_text(encoding="utf-8")
        except UnicodeDecodeError as problem:
            raise QualityError(f"{location} is not valid TOML: {problem}") from problem
        return cls.from_text(text, where=str(location))

    @classmethod
    def from_text(cls, text: str, *, where: str = "the rules") -> Rules:
        """Read rules from TOML ``text``, as `from_toml` reads a file; ``where`` names it."""
        location = where
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as problem:
            raise QualityError(f"{location} is not valid TOML: {problem}") from problem
        unknown = sorted(set(data) - set(_TOP_KEYS))
        if unknown:
            raise QualityError(
                f"{location} has keys {', '.join(unknown)}; the keys are {', '.join(_TOP_KEYS)}."
            )
        rules = cls(kind=data.get("kind", "returns"))
        allowed = data.get("allow", [])
        if not isinstance(allowed, list) or not all(isinstance(item, str) for item in allowed):
            raise QualityError(f"{location}: allow is a list of fix classes.")
        rules = rules.allow(*allowed)
        checks = data.get("checks", {})
        if not isinstance(checks, dict) or not all(isinstance(v, dict) for v in checks.values()):
            raise QualityError(f"{location}: checks is a table with one table per check.")
        for name, options in checks.items():
            rules = rules.check(name, **options)
        levels = data.get("severity", {})
        if not isinstance(levels, dict):
            raise QualityError(f"{location}: severity is a table of check id to level.")
        rules = rules.severity(**levels)
        compared = data.get("compare", {})
        if not isinstance(compared, dict):
            raise QualityError(f"{location}: compare is a table of compare options.")
        if compared:
            rules = rules.compare(**compared)  # kept last, so the file's order does not matter
        fixes = data.get("fixes", [])
        if not isinstance(fixes, list) or not all(isinstance(item, dict) for item in fixes):
            raise QualityError(f"{location}: fixes is a list of tables, each with an id.")
        for item in fixes:
            if not isinstance(item.get("id"), str):
                raise QualityError(f"{location}: each [[fixes]] table needs an id, a fix name.")
            options = {key: value for key, value in item.items() if key != "id"}
            rules = rules.fix(item["id"], **options)
        return rules


def _number(value: Any, label: str) -> float:
    """A tolerance: a finite number of zero or more, as a float."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise QualityError(f"compare {label} must be a number, not {value!r}.")
    if not math.isfinite(value) or value < 0:
        raise QualityError(
            f"compare {label} must be a finite number of zero or more; got {value!r}."
        )
    return float(value)


def _tolerance(value: Any, option: str) -> float | tuple[tuple[str, float], ...]:
    """A tolerance as a rule holds it: a number, or column-to-number pairs, sorted."""
    if not isinstance(value, Mapping):
        return _number(value, option)
    if not value:
        raise QualityError(f"compare {option} is an empty mapping; give a column or a number.")
    pairs: list[tuple[str, float]] = []
    for column, amount in value.items():
        if not isinstance(column, str):
            raise QualityError(f"compare {option} maps column names (str), not {column!r}.")
        pairs.append((column, _number(amount, f"{option} for {column}")))
    return tuple(sorted(pairs))


def _ids_rule(value: Any) -> str | tuple[tuple[str, str], ...]:
    """The ids option as a rule holds it: a mapping of names as sorted pairs, or the name of a
    function that `compare_options` takes from ``functions=`` at run time."""
    if isinstance(value, str):
        if not _IDENTIFIER.fullmatch(value):
            raise QualityError(f"compare ids names a function as a plain name, not {value!r}.")
        return value
    if isinstance(value, Mapping):
        if not value:
            raise QualityError("compare ids is an empty mapping; give at least one name to change.")
        for old, new in value.items():
            if not (isinstance(old, str) and isinstance(new, str)):
                raise QualityError(f"compare ids maps names to names, not {old!r} to {new!r}.")
        return tuple(sorted((str(old), str(new)) for old, new in value.items()))
    if callable(value):
        raise QualityError(
            "compare ids is a function given at run time: name it here as a string, and pass the "
            "function as functions={'<name>': ...} to compare_options."
        )
    raise QualityError(f"compare ids must be a mapping or a function name, not {value!r}.")


def _checks_only(steps: tuple[_Step, ...]) -> tuple[_Step, ...]:
    """The check steps, without the `[compare]` settings step."""
    return tuple(step for step in steps if step.id != _COMPARE)


def _compare_steps(steps: tuple[_Step, ...]) -> tuple[_Step, ...]:
    """The `[compare]` settings step, as a tuple of zero or one, so it can be unpacked last."""
    return tuple(step for step in steps if step.id == _COMPARE)


def _compare_steps_options(steps: tuple[_Step, ...]) -> tuple[tuple[str, Any], ...]:
    """The options of the `[compare]` settings step, or none when there is none."""
    return tuple(option for step in _compare_steps(steps) for option in step.options)


def _severity(level: object, check_id: str) -> Severity:
    """A severity from its name; anything else is refused with the names that are valid."""
    if isinstance(level, Severity):
        return level
    if isinstance(level, str) and level in _SEVERITIES:
        return _SEVERITIES[level]
    raise QualityError(
        f"severity for {check_id} is {level!r}; the levels are {', '.join(_SEVERITIES)}."
    )


@dataclass(frozen=True, eq=False)
class Run:
    """What `run` returned: the report of the input, the fixes (None without any), and the frame.

    ``frame`` is the fixed frame, or the input itself when no fix ran.
    """

    report: FrameReport
    fixed: Fixed | None
    frame: Any

    def __str__(self) -> str:
        return str(self.report) + ("\n\n" + self.fixed.headline() if self.fixed else "")

    def _repr_html_(self) -> str:
        """The report of the input, with its data, then the fixes."""
        fixes = "\n" + self.fixed._repr_html_() if self.fixed is not None else ""
        return self.report._repr_html_() + fixes


def run(frame: Any, rules: Rules, *, functions: Mapping[str, Any] | None = None) -> Run:
    """Apply ``rules`` to ``frame``: `check` for the findings, then `fix` on that report.

    The rules' leading text fixes (``drop_summary_rows``, ``percent_text``) run first, since `check`
    reads dates and numbers and would refuse the frame as it arrives; the findings are then those
    of the frame they leave, and the change table lists the text fixes' changes too.

    ``functions`` supplies, by the name the rules give it, each firm's own check: a callable that
    takes the frame and returns a boolean DataFrame, or a pandera schema. A check the rules name
    that is neither built in nor supplied is refused, naming it, and so is a supplied function the
    rules do not name. Findings equal those of the equivalent `qf.check` call, and fixes those of
    `qf.fix(..., on=report, allow=...)`.
    """
    if not isinstance(rules, Rules):
        raise TypeError(
            f"run takes Rules, not {type(rules).__name__}; build them with qf.Rules(...) or "
            "qf.Rules.from_toml(...)."
        )
    if _compare_steps(rules.check_steps):
        raise QualityError(
            "the rules have [compare], which run does not apply: compare with "
            "qf.compare(left, right, **rules.compare_options(...)), and run the checks on their "
            "own without it."
        )
    supplied = dict(functions or {})
    for name, item in supplied.items():
        if name in CHECKS:
            raise QualityError(f"functions names {name!r}, which is a built-in check; rename it.")
        if not (_is_schema(item) or callable(item)):
            raise QualityError(
                f"functions[{name!r}] must be a callable or a pandera schema, not "
                f"{type(item).__name__}."
            )
    named = {step.id for step in rules.check_steps if step.id not in CHECKS}
    missing = sorted(named - set(supplied))
    if missing:
        raise QualityError(
            f"the rules name check(s) {', '.join(missing)} that are neither built in nor given "
            "as functions=; pass each one by its name."
        )
    unused = sorted(set(supplied) - named)
    if unused:
        raise QualityError(
            f"functions names {', '.join(unused)}, which the rules do not check; add the check "
            "to the rules or remove the function."
        )
    options: dict[str, Any] = {}
    items: list[Any] = []
    for step in rules.check_steps:
        if step.id in CHECKS:
            items.append(step.id)
            options.update(step.options)
            continue
        if step.options:
            raise QualityError(
                f"check {step.id!r} is a firm's function and takes no options; its options are "
                "the function's own."
            )
        function = supplied[step.id]
        if _is_schema(function):
            items.append(schema_check(function, id=step.id))
        else:
            items.append(_named(function, step.id))
    lead = _leading_text(rules.fix_steps)
    staged = _apply(frame, lead, on=None, allow=rules.allowed, options={}) if lead else None
    source = staged.frame if staged is not None else frame
    report = check_frame(
        source,
        *items,
        kind=rules.kind,
        severity=dict(rules.levels) or None,
        **options,
    )
    fixed: Fixed | None = None
    rest = rules.fix_steps[len(lead) :]
    if rest:
        fix_options: dict[str, Any] = {}
        for step in rest:
            for name, value in step.options:
                fix_options[name] = dict(value) if name == "successors" else value  # type: ignore[arg-type]
        fixed = _apply(
            source,
            tuple(step.id for step in rest),
            on=report,
            allow=rules.allowed,
            options=fix_options,
        )
    if staged is not None:
        fixed = _after(staged, fixed)
    return Run(report=report, fixed=fixed, frame=fixed.frame if fixed is not None else frame)


def _leading_text(steps: tuple[_Step, ...]) -> tuple[str, ...]:
    """The ids of the text fixes that open the steps; a text fix later in them is left to `fix`."""
    lead: list[str] = []
    for step in steps:
        if step.id not in _TEXT_FIXES:
            break
        lead.append(step.id)
    return tuple(lead)


def _after(first: Fixed, second: Fixed | None) -> Fixed:
    """``first`` and then ``second`` as one `Fixed`: the last frame, and both sets of changes."""
    if second is None:
        return first
    pd = require("pandas", purpose="qf.run")
    changes = [table for table in (first.changes, second.changes) if len(table)]
    return Fixed(
        frame=second.frame,
        changes=pd.concat(changes, ignore_index=True) if changes else second.changes,
        applied=(*first.applied, *second.applied),
        moved=first.moved + second.moved,
        dropped=first.dropped + second.dropped,
    )


def _named(function: Any, check_id: str) -> Any:
    """``function`` under the rule's name, so its findings and severity carry that name."""

    def named(frame: Any) -> Any:
        return function(frame)

    named.__name__ = check_id
    return named
