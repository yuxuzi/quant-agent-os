"""The census's scenarios: 20 named changes to every fund's market or to how its files arrive.

A seed redraws a fund's values; a scenario changes what the fund goes through. Each one is applied
to every census fund on top of the fund's own habits, so one scenario is measured at 125 shapes.
This is the funds' side and imports nothing of the platform.

Market scenarios change the true returns (``census_build.build_fund(market=...)``), so the known
answers, computed with numpy alone, are those of the changed market:

==================  ==========================================================================
``gfc_drawdown``    Every asset loses half over six months, halfway through (2008)
``vol_spike``       Volatility four times as large over the last 15% of the history (2020)
``flash_crash``     Every asset loses 20% on one bar and gains 22% on the next (2010)
``real_squeeze``    The first asset gains 400% on one bar, a real move (2021's squeezes)
``near_wipeout``    Every asset loses 95% over six bars (a fund that nearly closes)
``market_halt``     Every asset returns exactly 0.0 for a run of bars (an exchange shut, 2001)
``bear_market``     A steady loss of 30% a year on top of every return
``tbill_scale``     Returns a hundredth of their size (a money-market fund)
``crypto_scale``    Returns five times their size, a loss never past 95% (a crypto book)
``short_history``   Only the last 40 bars (a fund launched recently)
==================  ==========================================================================

Delivery scenarios change only the files a fund delivers (``deliver(name, folder)``), so the truth
is the fund's own. The platform must either answer as it does without the scenario
(``invariant``) or refuse, naming the cause (``refused``):

=======================  =====================================================================
``bom_crlf``             invariant: a byte-order mark and Windows line ends (an Excel export)
``padded_cells``         invariant: a space after each comma, blank lines at the end
``datetime_stamps``      invariant: dates written ``2026-11-30 00:00:00`` (pandas' to_csv)
``na_tokens``            invariant: blanks written NaN, N/A, #N/A, or NA by turns
``weights_reordered``    invariant: the weights' assets in reverse order
``newest_first``         refused: rows newest first (a statement export)
``truncated_transfer``   refused: the file cut off mid-row (an interrupted copy)
``header_only``          refused: a header and no rows (a job that wrote before its data)
``european_csv``         refused: semicolons between cells and decimal commas
``weights_extra_asset``  refused: the weights name an asset the returns do not have
=======================  =====================================================================

What the platform must do in each is in ``scenarios.toml``; ``census_eval.py --scenarios``
judges it.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from census_build import FundSpec, Market

# What a market scenario returns: the fund's dates and true returns, changed.
Changed = tuple[pd.DatetimeIndex, np.ndarray]

SHORT_BARS = 40
EXTRA_ASSET = "ZZZ999"
NA_TOKENS = ("NaN", "N/A", "#N/A", "NA")
# Lines a fund's NAV file may carry below its rows (summary_row, header_notes): kept at the end.
TRAILERS = ("Total", "Source:")


def _six_months(spec: FundSpec) -> int:
    return max(2, spec.periods_per_year // 2)


def _gfc(spec: FundSpec, dates: pd.DatetimeIndex, values: np.ndarray) -> Changed:
    bars, at = _six_months(spec), len(values) // 2
    values[at : at + bars] += 0.5 ** (1 / bars) - 1
    return dates, values


def _vol_spike(spec: FundSpec, dates: pd.DatetimeIndex, values: np.ndarray) -> Changed:
    start = len(values) - max(4, len(values) * 15 // 100)
    tail = values[start:]
    values[start:] = tail.mean() + 4.0 * (tail - tail.mean())
    return dates, np.maximum(values, -0.95)


def _flash_crash(spec: FundSpec, dates: pd.DatetimeIndex, values: np.ndarray) -> Changed:
    at = len(values) * 3 // 5
    values[at], values[at + 1] = -0.20, 0.22
    return dates, values


def _real_squeeze(spec: FundSpec, dates: pd.DatetimeIndex, values: np.ndarray) -> Changed:
    values[len(values) * 2 // 3, 0] = 4.0
    return dates, values


def _near_wipeout(spec: FundSpec, dates: pd.DatetimeIndex, values: np.ndarray) -> Changed:
    bars, at = 6, len(values) // 2
    values[at : at + bars] = 0.05 ** (1 / bars) - 1
    return dates, values


def _market_halt(spec: FundSpec, dates: pd.DatetimeIndex, values: np.ndarray) -> Changed:
    at = len(values) // 2
    values[at : at + max(3, len(values) // 25)] = 0.0
    return dates, values


def _bear_market(spec: FundSpec, dates: pd.DatetimeIndex, values: np.ndarray) -> Changed:
    return dates, values - 0.30 / spec.periods_per_year


def _tbill_scale(spec: FundSpec, dates: pd.DatetimeIndex, values: np.ndarray) -> Changed:
    return dates, values * 0.01


def _crypto_scale(spec: FundSpec, dates: pd.DatetimeIndex, values: np.ndarray) -> Changed:
    return dates, np.maximum(values * 5.0, -0.95)


def _short_history(spec: FundSpec, dates: pd.DatetimeIndex, values: np.ndarray) -> Changed:
    return dates[-SHORT_BARS:], values[-SHORT_BARS:]


def _files(folder: Path) -> list[Path]:
    """The files the runner reads: every CSV but a second vendor's."""
    return sorted(path for path in folder.glob("*.csv") if "_vendor_" not in path.name)


def _split(text: str) -> tuple[list[str], list[str], list[str]]:
    """A file's lines to its header (title lines included), its rows, and its trailing lines."""
    lines = text.splitlines()
    at = next((i for i, line in enumerate(lines) if line.startswith("date,")), 0)
    head, rest = lines[: at + 1], lines[at + 1 :]
    trailers = [line for line in rest if line.startswith(TRAILERS)]
    return head, [line for line in rest if line not in trailers], trailers


def _write(path: Path, lines: list[str]) -> None:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _bom_crlf(folder: Path) -> None:
    for path in _files(folder):
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes().replace(b"\n", b"\r\n"))


def _padded_cells(folder: Path) -> None:
    for path in _files(folder):
        lines = [", ".join(cell.strip() for cell in line.split(",")) for line in _lines(path)]
        path.write_text("\n".join(lines) + "\n\n\n", encoding="utf-8")


def _datetime_stamps(folder: Path) -> None:
    iso = re.compile(r"^(\d{4}-\d{2}-\d{2}),", re.M)
    for path in _files(folder):
        path.write_text(iso.sub(r"\1 00:00:00,", path.read_text(encoding="utf-8")), "utf-8")


def _na_tokens(folder: Path) -> None:
    for path in _files(folder):
        lines = []
        for row, line in enumerate(_lines(path)):
            cells = line.split(",")
            lines.append(
                ",".join(
                    NA_TOKENS[(row + at) % len(NA_TOKENS)] if at and cell == "" else cell
                    for at, cell in enumerate(cells)
                )
            )
        _write(path, lines)


def _weights_reordered(folder: Path) -> None:
    for path in folder.glob("*_weights.csv"):
        frame = pd.read_csv(path, index_col=0)
        frame = frame.iloc[::-1] if frame.shape[1] == 1 else frame[frame.columns[::-1]]
        frame.to_csv(path)


def _newest_first(folder: Path) -> None:
    for path in _files(folder):
        if path.name.endswith("_weights.csv"):  # one dated row, or assets as rows
            continue
        head, rows, trailers = _split(path.read_text(encoding="utf-8"))
        _write(path, [*head, *reversed(rows), *trailers])


def _truncated_transfer(folder: Path) -> None:
    for path in _files(folder):
        if path.name.endswith(("_returns.csv", "_nav.csv")):
            text = path.read_text(encoding="utf-8").rstrip("\n")
            path.write_text(text[: text.rfind(",") - 3], encoding="utf-8")


def _header_only(folder: Path) -> None:
    for path in _files(folder):
        if path.name.endswith(("_returns.csv", "_nav.csv")):
            _write(path, _lines(path)[:1])


def _european_csv(folder: Path) -> None:
    for path in _files(folder):
        path.write_text(
            path.read_text(encoding="utf-8").replace(",", ";").replace(".", ","), "utf-8"
        )


def _weights_extra_asset(folder: Path) -> None:
    for path in folder.glob("*_weights.csv"):
        frame = pd.read_csv(path, index_col=0)
        if frame.shape[1] == 1:
            frame.loc[EXTRA_ASSET] = 0.05
        else:
            frame = pd.concat([frame, pd.DataFrame({EXTRA_ASSET: 0.05}, index=frame.index)], axis=1)
        frame.to_csv(path)


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


@dataclass(frozen=True)
class Scenario:
    """One scenario: its name, kind, the real event it stands for, and how it is applied."""

    name: str
    kind: str  # market | delivery
    story: str
    market: Market | None = None
    deliver: Callable[[Path], None] | None = None


SCENARIOS: dict[str, Scenario] = {
    item.name: item
    for item in (
        Scenario("gfc_drawdown", "market", "half lost over six months (2008)", market=_gfc),
        Scenario("vol_spike", "market", "volatility four times over (2020)", market=_vol_spike),
        Scenario("flash_crash", "market", "-20% then +22% (2010)", market=_flash_crash),
        Scenario("real_squeeze", "market", "a real +400% bar (2021)", market=_real_squeeze),
        Scenario("near_wipeout", "market", "95% lost over six bars", market=_near_wipeout),
        Scenario("market_halt", "market", "an exchange shut: true zeros", market=_market_halt),
        Scenario("bear_market", "market", "a 30% a year loss", market=_bear_market),
        Scenario("tbill_scale", "market", "a money-market fund", market=_tbill_scale),
        Scenario("crypto_scale", "market", "a crypto book", market=_crypto_scale),
        Scenario("short_history", "market", "launched 40 bars ago", market=_short_history),
        Scenario("bom_crlf", "delivery", "an Excel export on Windows", deliver=_bom_crlf),
        Scenario("padded_cells", "delivery", "spaces and blank lines", deliver=_padded_cells),
        Scenario(
            "datetime_stamps", "delivery", "pandas' midnight stamps", deliver=_datetime_stamps
        ),
        Scenario("na_tokens", "delivery", "NaN, N/A, #N/A, NA for blanks", deliver=_na_tokens),
        Scenario(
            "weights_reordered", "delivery", "weights in another order", deliver=_weights_reordered
        ),
        Scenario("newest_first", "delivery", "a statement export", deliver=_newest_first),
        Scenario(
            "truncated_transfer", "delivery", "an interrupted copy", deliver=_truncated_transfer
        ),
        Scenario("header_only", "delivery", "a job that wrote no rows", deliver=_header_only),
        Scenario("european_csv", "delivery", "semicolons, decimal commas", deliver=_european_csv),
        Scenario(
            "weights_extra_asset",
            "delivery",
            "weights name an unknown asset",
            deliver=_weights_extra_asset,
        ),
    )
}
