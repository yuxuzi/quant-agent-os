"""Checks of long tables: the schema of one of the standard tables, and restated figures.

`check_model` names every problem `data.model.validate` finds, as error findings. A long table
keeps one row per key with an ``as_of`` vintage, so `check_restatements` compares each key's
vintages in order and reports a value that changed when it was restated.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from typing import Any

from quant_toolbox.data import parse_date
from quant_toolbox.data.model import validate
from quant_toolbox.notify import Severity
from quant_toolbox.quality._model import (
    Finding,
    QualityConfig,
    QualityError,
    QualityReport,
)


def _number(cell: Any) -> float:
    """A cell as a float, with an empty cell (None or blank text) as NaN."""
    if cell is None or (isinstance(cell, str) and not cell.strip()):
        return math.nan
    return float(cell)


def check_model(
    table_name: str, columns: Mapping[str, Sequence[Any]], *, name: str = ""
) -> QualityReport:
    """Every schema problem of ``columns`` as the standard table ``table_name``, as errors."""
    findings = tuple(
        Finding(problem, check="schema", severity=Severity.ERROR)
        for problem in validate(table_name, columns)
    )
    return QualityReport(name or table_name, findings, ("schema",))


def check_restatements(
    rows: Sequence[Mapping[str, Any]],
    *,
    key: Sequence[str] = ("entity", "date"),
    value: str = "value",
    config: QualityConfig | None = None,
    name: str = "",
) -> QualityReport:
    """Each key's consecutive vintages, compared: a value that changed beyond the tolerance.

    ``key`` must name ``date``; its first name holds the entity, which is the finding's column.
    Rows carry their vintage in ``as_of``. A pair of finite values is compared; a value missing
    in either vintage is not.
    """
    if not key or "date" not in key:
        raise QualityError("The key must include 'date' and name the entity first.")
    chosen = config or QualityConfig()
    groups: dict[tuple[Any, ...], list[Mapping[str, Any]]] = {}
    for row in rows:
        if "as_of" not in row:
            raise QualityError("Each row needs an 'as_of' vintage; add the date it was published.")
        identity = tuple(parse_date(row[part]) if part == "date" else row[part] for part in key)
        groups.setdefault(identity, []).append(row)
    findings: list[Finding] = []
    for group in groups.values():
        if len(group) < 2:
            continue
        ordered = sorted(group, key=lambda found: parse_date(found["as_of"]))
        for earlier, later in itertools.pairwise(ordered):
            before, after = _number(earlier.get(value)), _number(later.get(value))
            if not (math.isfinite(before) and math.isfinite(after)):
                continue
            if abs(after - before) <= chosen.restatement_tolerance:
                continue
            entity = str(later[key[0]])
            day = parse_date(later["date"])
            findings.append(
                Finding(
                    f"{entity} on {day} was restated from {before:g} (vintage "
                    f"{parse_date(earlier['as_of'])}) to {after:g} (vintage "
                    f"{parse_date(later['as_of'])}).",
                    column=entity,
                    dates=(day,),
                    severity=Severity.WARNING,
                    check="restatement",
                )
            )
    return QualityReport(name or "restatements", tuple(findings), ("restatement",))
