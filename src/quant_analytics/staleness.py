"""What each dataset a call read says of its source, and whether it is stale (decision 0038).

The facts come from the dataset (`DatasetInfo`'s context fields) and the counting from Quant Toolbox
(`data.periods_behind`); this module words them as a `DataContext` and warnings.
"""

from __future__ import annotations

import math
from collections.abc import Collection
from datetime import date

from quant_agent_os.data import Dataset, parse_date
from quant_analytics.computed import DataContext
from quant_toolbox.data import STALE_PERIODS, Frequency, periods_behind

# Toolbox frequency names, which `periods_behind` reads: daily counts weekdays.
_TOOLBOX_NAMES = {252: "daily", 52: "weekly", 12: "monthly", 4: "quarterly", 1: "annual"}


def data_context(table: Dataset, as_of: date | None, columns: Collection[str] = ()) -> DataContext:
    """Return ``table``'s context; with ``as_of``, how many periods its last value is behind.

    With ``columns``, the last value is the last of those columns, the ones a call read, so a
    column that stopped early is not hidden by another that goes on.
    """
    info = table.info()
    source_date = _last_index(table, columns) if columns else info.source_date
    context = DataContext(
        dataset=table.id,
        frequency=info.frequency,
        source_date=source_date,
        currency=info.currency,
        vintage=info.vintage,
        as_of=as_of.isoformat() if as_of else None,
    )
    last = parse_date(source_date) if source_date else None
    periods = info.periods_per_year
    if as_of is None or last is None or periods is None:
        return context
    behind = periods_behind(last, as_of, Frequency(_TOOLBOX_NAMES.get(periods, ""), periods))
    return context.model_copy(
        update={"periods_behind": round(behind, 2), "stale": behind > STALE_PERIODS}
    )


def stale_warnings(context: DataContext) -> list[str]:
    """A warning when the dataset is stale on ``as_of``, cannot be judged, or runs past it."""
    if context.as_of is None:
        return []
    if context.source_date is None:
        return [f"Dataset '{context.dataset}' has no dated value, so its age is unknown."]
    last, as_of = parse_date(context.source_date), parse_date(context.as_of)
    if last is None or as_of is None:
        return []
    if last > as_of:
        return [
            f"Dataset '{context.dataset}' has values after as_of {context.as_of} (to "
            f"{context.source_date}); they are included."
        ]
    if context.stale:
        periods = context.periods_behind or 0.0
        return [
            f"Dataset '{context.dataset}' is stale: its last value is on {context.source_date}, "
            f"{periods:g} {_noun(context.frequency, periods)} before as_of {context.as_of}."
        ]
    if context.periods_behind is None and last < as_of:
        return [
            f"Dataset '{context.dataset}' ends on {context.source_date}, "
            f"{(as_of - last).days} days before as_of {context.as_of}; its frequency is unknown, "
            "so whether that is stale is not judged."
        ]
    return []


def _last_index(table: Dataset, columns: Collection[str]) -> str | None:
    """The index of the last row where any of ``columns`` holds a value, or None."""
    series = [table.columns[name] for name in columns if name in table.columns]
    for row in range(table.rows - 1, -1, -1):
        if any(not math.isnan(values[row]) for values in series):
            return table.index[row] if table.index else None
    return None


def _noun(frequency: str | None, periods: float) -> str:
    """The unit of ``periods`` for ``frequency``: weekdays for daily data, else its periods."""
    units = {
        "daily": "weekday",
        "daily, calendar days": "day",
        "weekly": "week",
        "monthly": "month",
        "quarterly": "quarter",
        "semiannual": "half-year",
        "annual": "year",
    }
    unit = units.get(frequency or "", "period")
    return unit if periods == 1 else unit + "s"
