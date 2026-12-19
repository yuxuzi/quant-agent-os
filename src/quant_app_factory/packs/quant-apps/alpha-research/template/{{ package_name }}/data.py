"""Price panels: prices by date and asset, read through the shared table format."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from quant_toolbox.data import (
    Panel,
    Table,
    TableError,
    aligned,
    check_frequency,
    demo_panel,
    infer_frequency,
    load_table,
)
from quant_toolbox.quality import Kind, Subject, run_checks
from quant_toolbox.research import prices_from_returns

from . import config
from .firm.loaders import LOADERS
from .parameters import Parameters

DataError = TableError
__all__ = ["DataError", "Panel", "aligned", "open_panel", "open_returns", "open_source"]


def open_source(
    parameters: Parameters, base: Path = Path(), notes: list[str] | None = None
) -> Panel:
    """The prices a configuration names: ``returns`` (compounded into prices), else ``data``.

    ``notes``, when given, receives the file's quality findings; they never stop the run.
    """
    if parameters.returns is not None:
        return open_returns(parameters.returns, base, notes)
    return open_panel(parameters.data or "demo", base, notes)


def quality_notes(name: str, table: Table, kind: Kind) -> list[str]:
    """Quant Toolbox's quality findings on ``table``: each message once, ten shown and a count."""
    found = run_checks(Subject.from_table(name, table, kind))
    messages = list(dict.fromkeys(finding.message for finding in found.findings))
    notes = messages[:10]
    if len(messages) > 10:
        notes.append(f"{len(messages) - 10} more quality findings on {name} are not shown.")
    return notes


def open_panel(source: str, base: Path = Path(), notes: list[str] | None = None) -> Panel:
    """Load what a ``data`` setting names: "demo" or a price file, relative to ``base``."""
    if source == "demo":
        return demo_panel()
    path = base / source
    if not path.is_file():
        raise DataError(f"No price file at {path}; set data in config.toml or pass --prices.")
    table = load_table(path, LOADERS)
    if notes is not None:
        notes += quality_notes(path.name, table, "prices")
    try:
        panel = Panel.from_table(table)
    except TableError as error:
        if "a file of returns" not in str(error):
            raise
        raise DataError(
            f'{error} If {path.name} holds returns, set returns = "{path.name}" instead of data '
            "in config.toml."
        ) from None
    return _checked(panel, path)


def open_returns(source: str, base: Path = Path(), notes: list[str] | None = None) -> Panel:
    """Prices compounded from a returns file: one more row, dated one typical gap before the first.

    `prices_from_returns` gives the close before the first return as its first row; its date is
    not in the file, so it is one median gap of the file's dates before the first date. The
    quality findings are those of the returns as read, before they are compounded.
    """
    path = base / source
    if not path.is_file():
        raise DataError(f"No returns file at {path}; set returns in config.toml.")
    table = load_table(path, LOADERS)
    if notes is not None:
        notes += quality_notes(path.name, table, "returns")
    pairs = zip(table.dates, table.dates[1:], strict=False)
    gaps = sorted((later - earlier).days for earlier, later in pairs)
    step = gaps[len(gaps) // 2] if gaps else 1
    dates = [table.dates[0] - dt.timedelta(days=step), *table.dates]
    return _checked(Panel(dates, table.columns, prices_from_returns(table.values)), path)


def _checked(panel: Panel, path: Path) -> Panel:
    """``panel``, once its dates agree with the bars a year this application was made for."""
    try:
        check_frequency(panel.dates, config.PERIODS_PER_YEAR)
        shown = infer_frequency(panel.dates).periods_per_year
        if {shown, config.PERIODS_PER_YEAR} == {252, 365}:  # daily, but not the same days
            raise TableError(
                f"The dates are daily on {'calendar' if shown == 365 else 'business'} days, "
                f"{shown} a year."
            )
    except TableError as error:
        # The toolbox's advice names a setting this application does not have; keep the fact.
        fact = str(error).split(" Set periods_per_year")[0]
        try:
            seen = infer_frequency(panel.dates)
            fact += f" They look {seen.name}, {seen.periods_per_year} a year."
        except TableError:
            pass
        raise DataError(
            f"{path}: {fact} This application runs on {config.PERIODS_PER_YEAR} bars a year "
            "(PERIODS_PER_YEAR in config.py), so its lookbacks and annualized figures would be "
            "wrong for these prices; change it there, or resample the prices."
        ) from None
    return panel
