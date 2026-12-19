"""The dashboard's settings, from ``config.toml``. Unknown keys are refused, so a typo shows."""

from __future__ import annotations

import dataclasses
import datetime as dt
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from quant_toolbox.report import CHART_MODES


class SettingsError(ValueError):
    """Raised when settings are invalid; the message says which and why."""


DEFAULT_PANELS = ["status", "headline", "growth", "drawdown", "rolling_sharpe", "exposures"]
ALERTS = {
    "drawdown_stop": "A book at or below this drawdown from its peak is flagged",
    "stale_periods": "A book whose last return is more periods than this before the as-of date",
}


@dataclass(frozen=True)
class Settings:
    """Everything a dashboard needs besides the files themselves."""

    returns: str = "demo"  # a table of returns by date and book, or "demo"
    date_format: str = ""  # a strptime pattern for every date of a CSV returns file; "" reads them
    benchmark: str = ""  # a column of the returns file to compare against
    positions: str = ""  # a table of weights of NAV by date and asset
    periods_per_year: int = 0  # 0 reads it from the dates
    title: str = "Fund dashboard"
    charts: str = "static"  # static (SVG), or interactive / interactive-cdn (plotly)
    refresh_seconds: int = 300  # how often an open page reloads under `serve`; 0 never
    panels: list[str] = field(default_factory=lambda: list(DEFAULT_PANELS))
    alerts: dict[str, float] = field(default_factory=lambda: {"stale_periods": 2.0})

    def __post_init__(self) -> None:
        problems = [
            message
            for failed, message in (
                (self.periods_per_year < 0, "periods_per_year must be 0 (from the dates) or more"),
                (self.refresh_seconds < 0, "refresh_seconds must be 0 (never) or more"),
                (
                    bool(self.date_format) and not _is_date_format(self.date_format),
                    "date_format must be a strptime pattern such as %d/%m/%Y",
                ),
                (
                    self.charts not in CHART_MODES,
                    f"charts must be one of {', '.join(CHART_MODES)}",
                ),
            )
            if failed
        ]
        unknown = sorted(set(self.alerts) - set(ALERTS))
        if unknown:
            problems.append(f"unknown alerts {', '.join(unknown)}; use {', '.join(ALERTS)}")
        if problems:
            raise SettingsError("; ".join(problems) + ".")


_FLAT = {
    "returns": str,
    "date_format": str,
    "benchmark": str,
    "positions": str,
    "periods_per_year": int,
    "title": str,
    "charts": str,
    "refresh_seconds": int,
}


def load_settings(path: Path) -> Settings:
    """Read ``path``, or return the defaults when it does not exist."""
    if not path.is_file():
        return Settings()
    try:
        data = tomllib.loads(path.read_text("utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise SettingsError(f"Cannot read {path}: {error}") from error
    known = {*_FLAT, "panels", "alerts"}
    unknown = sorted(set(data) - known)
    if unknown:
        raise SettingsError(f"{path}: unknown keys {', '.join(unknown)}; use {', '.join(known)}.")
    chosen: dict[str, Any] = {}
    for key, kind in _FLAT.items():
        if key in data:
            value = data[key]
            if not isinstance(value, kind) or isinstance(value, bool):
                raise SettingsError(f"{path}: {key} must be {kind.__name__}, not {value!r}.")
            chosen[key] = value
    if "panels" in data:
        panels = data["panels"]
        if not isinstance(panels, list) or not all(isinstance(p, str) for p in panels):
            raise SettingsError(f"{path}: panels must be a list of text.")
        chosen["panels"] = panels
    if "alerts" in data:
        alerts = data["alerts"]
        if not isinstance(alerts, dict):
            raise SettingsError(f"{path}: alerts must be a table of numbers.")
        chosen["alerts"] = {key: _number(path, key, value) for key, value in alerts.items()}
    return dataclasses.replace(Settings(), **chosen)


def _is_date_format(pattern: str) -> bool:
    """Whether ``pattern`` is a strptime pattern: it reads back the date it writes."""
    sample = dt.date(2000, 1, 2)
    try:
        return dt.datetime.strptime(sample.strftime(pattern), pattern).date() == sample
    except ValueError:
        return False


def _number(path: Path, key: str, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise SettingsError(f"{path}: {key} must be a number, not {value!r}.")
    return float(value)
