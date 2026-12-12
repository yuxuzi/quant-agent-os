"""Data: tables, price panels, configuration files, checks on returns, and synthetic data.

A table is one file: a date column, then one numeric column per name, with missing values as NaN.
Signals, weights, returns, positions, and prices all use it, so one application's output is the
next one's input. `save_table` writes ``<file>.meta.json`` beside it, recording what made the
file and from what.

`load_csv` reads its dates with `parse_dates`: ISO dates, or a column written day first or month
first (``31/01/2026``) when only one of the two reads every date. `load_cross_section` reads a file
with one row per asset (holdings, weights) as a one-row table. `unusual_returns` names returns a
metric would take at face value: a total loss, a value far outside its series' history (a fat
finger, or percent among fractions), and smoothing.

Optional leaves: `quant_toolbox.data.excel` reads workbooks (openpyxl, the ``excel`` extra),
`quant_toolbox.data.frames` converts to and from pandas, and `quant_toolbox.data.sql` reads a SQL
database through SQLAlchemy (the ``sql`` extra): `sql.connect` makes an engine, `fetch_rows` runs
SQL with binds, `pivot_long` turns long rows wide, and a `SqlDataset` declares one dataset.

A trading calendar is a `SessionCalendar`: `as_calendar` reads one from exchange_calendars,
pandas_market_calendars, pandas holiday rules, a numpy business-day calendar, or a list of holidays,
adds the caller's holidays to the source's, and lets listed open days override them. `joint` and
`either` combine calendars. `set_default_calendar` sets the fund's calendar once, `using_calendar`
another for one block, and `align_to_calendar` and `session_gaps` use it when given none.
`business_days` is weekdays only, for synthetic data.

A series' frequency is `infer_frequency` from its dates, or `check_frequency` for a stated count;
`periods_behind` counts how many periods a last date lies before an as-of date. `carried_forward`
reports the returns that suggest carried-forward prices: zero runs, and closed weekdays.

`quant_toolbox.data.model` describes the six standard tables a fund maps its data into (decision
0037): `TABLES` gives each one's columns and key, `validate` names every problem with a set of
columns, `as_of` picks each row's latest vintage on or before a date, and `to_wide` pivots a long
table to a `Table`.
"""

from quant_toolbox._types import FloatArray
from quant_toolbox.data import sql
from quant_toolbox.data._calendar import (
    Calendar,
    CalendarError,
    SessionCalendar,
    align_to_calendar,
    as_calendar,
    business_days,
    configured_calendar,
    default_calendar,
    either,
    joint,
    session_gaps,
    set_default_calendar,
    using_calendar,
)
from quant_toolbox.data._carried import (
    SCATTERED_SHARE,
    CarriedForward,
    ZeroRuns,
    carried_forward,
    rounding_zeros,
)
from quant_toolbox.data._checks import (
    MIN_OBSERVATIONS,
    OUTLIER,
    OUTLIER_MADS,
    PERCENT_LIKE,
    percent_like,
    percent_threshold,
    return_notes,
    short_sample,
    unusual_returns,
)
from quant_toolbox.data._config import ConfigError, dump_config, load_config, read_toml
from quant_toolbox.data._frequency import (
    STALE_PERIODS,
    Frequency,
    check_frequency,
    infer_frequency,
    period_noun,
    periods_behind,
)
from quant_toolbox.data._successors import Successor, join_successors, merge_identifiers
from quant_toolbox.data._synthetic import demo_book, demo_panel, demo_returns, random_walk_panel
from quant_toolbox.data._tables import (
    Loader,
    Panel,
    Table,
    TableError,
    aligned,
    load_cross_section,
    load_csv,
    load_table,
    meta_path,
    parse_date,
    parse_dates,
    percent_value,
    read_meta,
    save_table,
)
from quant_toolbox.data.sql import (
    Rows,
    SqlDataset,
    SqlError,
    fetch_rows,
    pivot_long,
    rows_to_csv,
    shape_rows,
)

__all__ = [
    "MIN_OBSERVATIONS",
    "OUTLIER",
    "OUTLIER_MADS",
    "PERCENT_LIKE",
    "SCATTERED_SHARE",
    "STALE_PERIODS",
    "Calendar",
    "CalendarError",
    "CarriedForward",
    "ConfigError",
    "FloatArray",
    "Frequency",
    "Loader",
    "Panel",
    "Rows",
    "SessionCalendar",
    "SqlDataset",
    "SqlError",
    "Successor",
    "Table",
    "TableError",
    "ZeroRuns",
    "align_to_calendar",
    "aligned",
    "as_calendar",
    "business_days",
    "carried_forward",
    "check_frequency",
    "configured_calendar",
    "default_calendar",
    "demo_book",
    "demo_panel",
    "demo_returns",
    "dump_config",
    "either",
    "fetch_rows",
    "infer_frequency",
    "join_successors",
    "joint",
    "load_config",
    "load_cross_section",
    "load_csv",
    "load_table",
    "merge_identifiers",
    "meta_path",
    "parse_date",
    "parse_dates",
    "percent_like",
    "percent_threshold",
    "percent_value",
    "period_noun",
    "periods_behind",
    "pivot_long",
    "random_walk_panel",
    "read_meta",
    "read_toml",
    "return_notes",
    "rounding_zeros",
    "rows_to_csv",
    "save_table",
    "session_gaps",
    "set_default_calendar",
    "shape_rows",
    "short_sample",
    "sql",
    "unusual_returns",
    "using_calendar",
]
