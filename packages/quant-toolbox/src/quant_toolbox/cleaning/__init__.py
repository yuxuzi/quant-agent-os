"""Cleaning: profile a table, find its issues, fix them by plan, and keep every version.

Four steps, each one call::

    from quant_toolbox import cleaning
    raw = cleaning.load("prices.csv")              # also .json, a DataFrame, a dict, records
    found = cleaning.check(raw)                     # profiles, issues, and a suggested plan
    report.write_report(found.document(), "check.html")
    versions = cleaning.Versions("work/prices")
    versions.start("prices.csv")                    # the original, kept read-only
    versions.commit(found.plan, note="formats")     # v1.csv, its plan, and every change

`load` keeps every cell as text, so a date written three ways or a number with a stray letter
can be seen before anything parses it. `check` reads each column's kind (number, date, datetime,
time, boolean, or text) and profiles it: count, missing (however spelled), distinct, mean,
median, standard deviation, range, suspicious outliers (more than 10 median absolute deviations),
the forms its cells are written in, and the cells that are not of its kind. Its issues say what is
wrong and on which source lines; its plan says how to fix each one. A lossless step (one standard
form, exact repeats, sorting) is on; a step that loses information is off until you turn it on;
an ambiguous one (01/02/2024, 1,5, times with and without an offset) waits for your choice.

`fix` applies a plan and returns a new table with every change; nothing is changed in place.
`Versions` keeps the original byte for byte and each fixed version beside it, never overwriting
a file. `to_frame` returns a typed pandas DataFrame. Run ``python -m quant_toolbox.cleaning`` for
the same steps from a shell. Only numpy is needed; pandas only to read or return a DataFrame.
"""

from quant_toolbox.cleaning._cells import KINDS, MISSING_TOKENS
from quant_toolbox.cleaning._check import (
    OPS,
    Check,
    ColumnProfile,
    Fix,
    Issue,
    check,
    enable,
    load_plan,
)
from quant_toolbox.cleaning._fix import Change, fix
from quant_toolbox.cleaning._table import CleaningError, RawTable, load, to_frame
from quant_toolbox.cleaning._versions import Version, Versions, from_fixed

__all__ = [
    "KINDS",
    "MISSING_TOKENS",
    "OPS",
    "Change",
    "Check",
    "CleaningError",
    "ColumnProfile",
    "Fix",
    "Issue",
    "RawTable",
    "Version",
    "Versions",
    "check",
    "enable",
    "fix",
    "from_fixed",
    "load",
    "load_plan",
    "to_frame",
]
