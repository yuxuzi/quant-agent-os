"""A firm's pandera schema as a quality check: each failing cell becomes a finding with its date.

Pandera (the ``pandera`` extra, which brings pandas) validates a DataFrame against a
`DataFrameSchema` or a `DataFrameModel` class. `schema_check` runs one on a `Subject`: the
subject's columns, plus a ``date`` column, go in as a DataFrame, and every failure comes back as a
`Finding` naming the column, the check, and the date of the row it failed on. A schema that
cannot be run on the subject's frame is a finding too, never a crash. Pandas and pandera load
only inside the functions that need them, so this module imports with numpy alone.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from typing import Any, Protocol

import numpy as np

from quant_toolbox._optional import require
from quant_toolbox.notify import Severity
from quant_toolbox.quality._model import KINDS, Check, Finding, Kind, QualityConfig, Subject

_EXTRA = "pandera"
_PURPOSE = "a pandera schema check"


class SchemaLike(Protocol):
    """Anything with pandera's ``validate``: a `DataFrameSchema`, or a `DataFrameModel` class."""

    def validate(self, check_obj: Any, lazy: bool = ...) -> Any:
        """Return the validated frame, or raise pandera's error."""
        ...


def _text(pd: Any, value: object) -> str:
    if value is None or (pd.api.types.is_scalar(value) and pd.isna(value)):
        return ""
    return str(value)


def _day(dates: Sequence[dt.date], index: object) -> dt.date | None:
    if isinstance(index, bool) or not isinstance(index, (int, np.integer)):
        return None
    return dates[int(index)] if 0 <= int(index) < len(dates) else None


def schema_check(
    schema: SchemaLike,
    *,
    id: str = "pandera",
    severity: Severity = Severity.ERROR,
    kinds: tuple[Kind, ...] = KINDS,
) -> Check:
    """A quality check that validates each subject with ``schema``, and reports every failure.

    The frame has one column per subject column, then ``date``. Failures are grouped by column and
    check: one finding each, with its count and the dates of the rows that failed. Refused at
    call time when pandas or pandera is not installed.
    """
    require("pandas", extra=_EXTRA, purpose=_PURPOSE)
    require("pandera.pandas", extra=_EXTRA, purpose=_PURPOSE)

    def run(subject: Subject, config: QualityConfig) -> list[Finding]:
        pd = require("pandas", extra=_EXTRA, purpose=_PURPOSE)
        errors = require("pandera.errors", extra=_EXTRA, purpose=_PURPOSE)
        values = np.asarray(subject.values, dtype=np.float64)
        frame = pd.DataFrame(
            {column: values[:, number] for number, column in enumerate(subject.columns)}
            | {"date": list(subject.dates)}
        )
        try:
            schema.validate(frame, lazy=True)
        except (errors.SchemaErrors, errors.SchemaError) as problem:
            cases = problem.failure_cases
            if cases is None:
                return [Finding(f"pandera failed on {subject.name}: {problem}")]
        else:
            return []
        groups: dict[tuple[str, str], list[tuple[dt.date | None, str]]] = {}
        for record in cases.to_dict("records"):
            key = (_text(pd, record.get("column")), _text(pd, record.get("check")))
            day = _day(subject.dates, record.get("index"))
            groups.setdefault(key, []).append((day, _text(pd, record.get("failure_case"))))
        findings = []
        for (column, check), hits in groups.items():
            first_day, first_value = hits[0]
            where = f" at {first_day.isoformat()}" if first_day is not None else ""
            more = f" ({len(hits)} cases)" if len(hits) > 1 else ""
            findings.append(
                Finding(
                    f"pandera {check} failed on {column or 'the table'}{where}: "
                    f"{first_value}{more}",
                    column=column,
                    dates=tuple(sorted({day for day, _ in hits if day is not None})),
                    count=len(hits),
                )
            )
        return findings

    return Check(
        id=id,
        severity=severity,
        run=run,
        kinds=kinds,
        description="A firm's pandera schema, validated on each subject's columns and dates.",
    )
