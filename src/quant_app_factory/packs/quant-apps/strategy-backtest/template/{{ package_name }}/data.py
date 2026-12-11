"""Price panels: prices by date and asset, read through the shared table format."""

from __future__ import annotations

from pathlib import Path

from quant_toolbox.data import (
    Panel,
    TableError,
    aligned,
    check_frequency,
    demo_panel,
    infer_frequency,
    load_table,
)

from . import config
from .firm.loaders import LOADERS

DataError = TableError
__all__ = ["DataError", "Panel", "aligned", "open_panel"]


def open_panel(source: str, base: Path = Path()) -> Panel:
    """Load what a ``data`` setting names: "demo" or a price file, relative to ``base``."""
    if source == "demo":
        return demo_panel()
    path = base / source
    if not path.is_file():
        raise DataError(f"No price file at {path}; set data in config.toml or pass --prices.")
    return _checked(Panel.from_table(load_table(path, LOADERS)), path)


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
            shown = infer_frequency(panel.dates)
            fact += f" They look {shown.name}, {shown.periods_per_year} a year."
        except TableError:
            pass
        raise DataError(
            f"{path}: {fact} This application runs on {config.PERIODS_PER_YEAR} bars a year "
            "(PERIODS_PER_YEAR in config.py), so its lookbacks and annualized figures would be "
            "wrong for these prices; change it there, or resample the prices."
        ) from None
    return panel
