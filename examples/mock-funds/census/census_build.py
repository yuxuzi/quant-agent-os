"""The census funds' own data: a deterministic generator that writes each fund's files.

This is the funds' side and imports nothing of the platform. For each fund in ``funds.toml`` it
writes, under ``<root>/<slug>/``:

- ``<slug>_returns.csv``: simple returns, dates by assets;
- ``<slug>_nav.csv``: the fund's return and its benchmark's, by date;
- ``<slug>_weights.csv``: the book's weights, a dated row (or a column of assets as rows);
- ``<slug>_signal.csv``: for ``signal`` funds, a trailing-return score, dates by assets;
- ``<slug>_holdings.csv``: for ``text_column`` funds, holdings with a sector name per asset;
- ``<slug>_vendor_returns.csv``: for ``vendor_pair`` funds, a second vendor's returns in long form
  (``date,id,value``), with the planted differences described under ``vendor_plan``;
- ``report.toml``: the fund's report brand;
- ``known_answers.json``: figures computed here with numpy alone, where they are well defined; for
  ``vendor_pair`` funds, the planted causes, the renames, and the five planted real breaks.

The quirks a fund can have:

==================  ==========================================================================
``fat_tails``       Student-t returns with 3 degrees of freedom, scaled to the stated volatility
``jumps``           A few one-period losses of 25% to 60% on single assets (a broken deal, a
                    hurricane, a failed trial)
``late_asset``      The last asset starts halfway through the history (blank before)
``gaps``            About 2% of asset returns are blank, at random
``cash_asset``      The last asset returns exactly zero every period
``smoothed``        Appraisal smoothing: each return is 0.6 of the last plus 0.4 of the new
``crash``           A 45% loss spread over four periods two thirds of the way through
``long_short``      Half the weights are short; net near zero
``many_assets``     More than 250 assets
``stale_asset``     The last asset's final period is blank (a private sleeve reported late)
``exchange_holidays`` Tokyo's fixed holidays are left out of the business days
``leverage``        Weights sum to several times capital
``early_end``       Two assets stop before the end (a default, an exit); blank after
``percent_units``   The administrator writes the NAV file's returns in percent (1.5 for 1.5%)
``positive_skew``   Returns are a steady small loss with rare large gains
``weights_column``  Weights are filed as one column with an asset per row, not a dated row
``repeated_date``   The NAV file repeats one date (an administrator's double posting)
``text_column``     Holdings carry a ``sector`` text column
``outlier``         One asset return in the returns file is 100 times too large (a fat finger);
                    the fund's own return is unaffected
``day_first_dates`` The NAV file's dates are written day first (``31/01/2026``)
``delisting``       The last asset loses 100% at three quarters of the history and is blank after
``duplicate_column`` The returns file repeats its first asset's column at the end
``stale_run``       The first asset is unpriced for a run of periods: the returns file shows 0.0
``split_unadjusted`` A 2-for-1 split on the second asset is filed unadjusted: about -50% in one bar
``ticker_change``   The last asset changes its id at 60% of the history: the old id is blank after,
                    the new id (``...N``) is blank before; the weights name the new id
``zero_for_missing`` About 2% of asset returns are missing and the file writes 0.0, not a blank
``month_start_dates`` The NAV file is dated the first of each period's month; the returns file
                    keeps period ends
``percent_text``    The NAV file's returns are text with a percent sign (``"0.53%"``)
``summary_row``     The NAV file ends with a ``Total`` row (the sum of each column)
``ticker_chain``    The last asset changes its id twice, at 40% and 70% of the history (``...N``,
                    then ``...NN``); each id is blank outside its own span; the weights name the
                    newest
``ticker_overlap``  The second-to-last asset changes its id at 60%, but both ids carry the same
                    return for three periods around the change; the weights name the new id
``reverse_split``   A 1-for-10 reverse split on the third asset is filed unadjusted: about +900%
``holiday_zeros``   Daily only: the first third of the assets trade in Tokyo and return exactly 0.0
                    on its fixed holidays; these zeros are true, not missing data
``nav_levels``      The NAV file holds each column's level (100 at the start), not its returns
``paren_negatives`` The NAV file's returns are percent text, negatives in accounting parentheses
                    (``"(0.5300%)"``)
``excel_serial_dates`` The NAV file's dates are Excel serial numbers (``46356``)
``header_notes``    The NAV file has two title lines above its header and a ``Source:`` line below
``restated_row``    The NAV file repeats one date: first a wrong value, then the administrator's
                    restatement (the truth) on the next row
``vendor_pair``     A second vendor's returns file, long form, with renamed ids and five planted
                    real breaks; the systematic differences are chosen by ``vendor_plan``
==================  ==========================================================================

Usage: ``python census_build.py OUT_DIR`` builds every fund.
"""

from __future__ import annotations

import csv
import json
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
FUNDS_FILE = HERE / "funds.toml"
END = pd.Timestamp("2026-11-30")
DEFAULT_SEED = 2026
MISFILED = frozenset({"stale_run", "split_unadjusted", "zero_for_missing", "reverse_split"})
PERIODS_PER_YEAR = {"D": 252, "D365": 365, "W": 52, "M": 12, "Q": 4}
# The systematic differences a vendor pair can plant, in the order the answers list them.
VENDOR_CAUSES = (
    "percent_units",
    "month_start_dates",
    "one_day_lag",
    "restated_date",
    "zeros_for_blanks",
)
VENDOR_BREAKS = 5  # real breaks planted per vendor pair, on cells no cause explains
VENDOR_SCALE = 100.0  # percent units: 0.12 for 0.12% is written 12.0
RESTATED_OFFSET = 0.01  # the restated date's first posting is this far (a fraction) off
BLANK_QUIRKS = frozenset({"gaps", "late_asset", "early_end", "stale_asset"})
SECTORS = ("Energy", "Materials", "Industrials", "Health Care", "Financials", "Technology")
# Tokyo's fixed-date holidays (month, day); a business day on one of them is not a trading day.
TOKYO_HOLIDAYS = frozenset(
    {(1, 1), (1, 2), (1, 3), (2, 11), (2, 23), (4, 29), (5, 3), (5, 4), (5, 5), (8, 11), (11, 3)}
    | {(11, 23), (12, 31)}
)


# A market scenario (census_scenarios.py): the fund's dates and true returns in, both changed out.
Market = Callable[["FundSpec", pd.DatetimeIndex, np.ndarray], tuple[pd.DatetimeIndex, np.ndarray]]


@dataclass(frozen=True)
class FundSpec:
    """One fund of the census, as ``funds.toml`` describes it."""

    slug: str
    name: str
    kind: str
    currency: str
    frequency: str
    years: int
    assets: int
    vol: float
    accent: str
    quirks: tuple[str, ...] = ()
    signal: bool = False

    @property
    def periods_per_year(self) -> int:
        """Periods per year of the fund's frequency."""
        return PERIODS_PER_YEAR[self.frequency]


def load_funds(path: Path = FUNDS_FILE) -> list[FundSpec]:
    """Return the census funds in file order."""
    funds = []
    for entry in tomllib.loads(path.read_text(encoding="utf-8"))["fund"]:
        entry = dict(entry)
        entry["quirks"] = tuple(entry.get("quirks", ()))
        funds.append(FundSpec(**entry))
    return funds


def _dates(spec: FundSpec) -> pd.DatetimeIndex:
    start = END - pd.DateOffset(years=spec.years)
    if spec.frequency == "D":
        days = pd.bdate_range(start, END)
        if "exchange_holidays" in spec.quirks:
            days = days[[(day.month, day.day) not in TOKYO_HOLIDAYS for day in days]]
        return days
    rule = {"D365": "D", "W": "W-FRI", "M": "ME", "Q": "QE"}[spec.frequency]
    return pd.date_range(start, END, freq=rule)


def _returns(spec: FundSpec, rng: np.random.Generator, rows: int) -> np.ndarray:
    n = spec.assets
    per_period = spec.vol / np.sqrt(spec.periods_per_year)
    drift = 0.04 / spec.periods_per_year
    common = rng.normal(0.0, 1.0, (rows, 1))
    if "fat_tails" in spec.quirks:
        shocks = rng.standard_t(3, (rows, n)) / np.sqrt(3.0)
    else:
        shocks = rng.normal(0.0, 1.0, (rows, n))
    values = drift + per_period * (0.5 * common + 0.85 * shocks)
    if "positive_skew" in spec.quirks:
        values = np.full((rows, n), -0.25 / spec.periods_per_year)
        hits = rng.random((rows, n)) < 0.01
        values[hits] += rng.uniform(0.05, 0.20, int(hits.sum()))
    if "smoothed" in spec.quirks:
        for row in range(1, rows):
            values[row] = 0.6 * values[row - 1] + 0.4 * values[row]
    if "jumps" in spec.quirks:
        for _ in range(max(2, n // 8)):
            values[rng.integers(rows // 4, rows), rng.integers(0, n)] = -rng.uniform(0.25, 0.60)
    if "crash" in spec.quirks:
        at = 2 * rows // 3
        values[at : at + 4] = (1 - 0.45) ** 0.25 - 1  # four losses compounding to -45%
    if "cash_asset" in spec.quirks:
        values[:, -1] = 0.0
    if "holiday_zeros" in spec.quirks and spec.frequency == "D":
        holidays = [(day.month, day.day) in TOKYO_HOLIDAYS for day in _dates(spec)]
        values[np.asarray(holidays), : max(1, n // 3)] = 0.0
    if "delisting" in spec.quirks:
        at = 3 * rows // 4
        values[at, -1] = -1.0
        values[at + 1 :, -1] = 0.0  # nothing left to lose; the file leaves these blank
    return np.asarray(values, dtype=float)


def _blank(spec: FundSpec, rng: np.random.Generator, values: np.ndarray) -> np.ndarray:
    values = values.copy()
    rows, n = values.shape
    if "late_asset" in spec.quirks:
        values[: rows // 2, -1] = np.nan
    if "gaps" in spec.quirks:
        values[rng.random((rows, n)) < 0.02] = np.nan
    if "stale_asset" in spec.quirks:
        values[-1, -1] = np.nan
    if "early_end" in spec.quirks:
        values[rows - rows // 5 :, 0] = np.nan
        values[rows - rows // 3 :, 1] = np.nan
    if "delisting" in spec.quirks:
        values[3 * rows // 4 + 1 :, -1] = np.nan
    if "outlier" in spec.quirks:
        row, column = rows // 2, n // 2
        values[row, column] = values[row, column] * 100.0
    if "stale_run" in spec.quirks:
        start = rows // 3
        values[start : start + max(4, rows // 20), 0] = 0.0
    if "split_unadjusted" in spec.quirks:
        row = rows // 2 + 7
        values[row, 1 % n] = (1.0 + values[row, 1 % n]) * 0.5 - 1.0
    if "zero_for_missing" in spec.quirks:
        values[rng.random((rows, n)) < 0.02] = 0.0
    if "reverse_split" in spec.quirks:
        row = rows // 2 + 11
        values[row, 2 % n] = (1.0 + values[row, 2 % n]) * 10.0 - 1.0
    return values


def _weights(spec: FundSpec, rng: np.random.Generator) -> np.ndarray:
    raw = rng.uniform(0.5, 1.5, spec.assets)
    weights = raw / raw.sum()
    if "long_short" in spec.quirks:
        weights[1::2] *= -1
        weights /= np.abs(weights).sum()
    if "leverage" in spec.quirks:
        weights *= 6.0 if "long_short" in spec.quirks else 2.5
    return np.asarray(weights, dtype=float)


def _known(
    spec: FundSpec, fund: np.ndarray, assets: np.ndarray, weights: np.ndarray
) -> dict[str, Any]:
    """Figures computed here, independently of any library, where they are well defined."""
    ppy = spec.periods_per_year
    wealth = np.concatenate([[1.0], np.cumprod(1.0 + fund)])  # from the starting capital
    known: dict[str, Any] = {
        "periods_per_year": ppy,
        "rows": len(fund),
        "annualized_return": float(wealth[-1] ** (ppy / len(fund)) - 1.0),
        "annualized_volatility": float(np.std(fund, ddof=1) * np.sqrt(ppy)),
        "max_drawdown": float(np.min(wealth / np.maximum.accumulate(wealth) - 1.0)),
    }
    if not np.isnan(assets).any():
        covariance = np.cov(assets, rowvar=False, ddof=1)
        known["portfolio_volatility"] = float(np.sqrt(weights @ covariance @ weights * ppy))
    known["gross_exposure"] = float(np.abs(weights).sum())
    known["net_exposure"] = float(weights.sum())
    return known


def vendor_plan(specs: list[FundSpec] | None = None) -> dict[str, tuple[str, ...]]:
    """The systematic differences each vendor pair plants, by fund slug, in file order.

    Each cause is planted at a share of the pairs it can apply to, counted in file order: percent
    units at every other pair; a one-day lag at every other daily pair; a restated date at two in
    three pairs; month-start dates at every monthly pair; zeros for blanks at every pair whose fund
    has blanks. Every pair also gets the id rename and the five real breaks.
    """
    seen = dict.fromkeys(VENDOR_CAUSES, 0)
    plan: dict[str, tuple[str, ...]] = {}
    for spec in specs if specs is not None else load_funds():
        if "vendor_pair" not in spec.quirks:
            continue
        chosen: set[str] = set()
        if spec.frequency == "M":
            chosen.add("month_start_dates")
        if spec.frequency in ("D", "D365"):
            seen["one_day_lag"] += 1
            if seen["one_day_lag"] % 2 == 1:
                chosen.add("one_day_lag")
        seen["percent_units"] += 1
        if seen["percent_units"] % 2 == 1:
            chosen.add("percent_units")
        seen["restated_date"] += 1
        if seen["restated_date"] % 3 != 0:
            chosen.add("restated_date")
        if BLANK_QUIRKS & set(spec.quirks):
            chosen.add("zeros_for_blanks")
        plan[spec.slug] = tuple(cause for cause in VENDOR_CAUSES if cause in chosen)
    return plan


def _vendor(
    spec: FundSpec,
    folder: Path,
    values: np.ndarray,
    dates: pd.DatetimeIndex,
    assets: list[str],
    seed: int,
) -> dict[str, Any]:
    """Write a second vendor's returns for one fund, and return the pair's known answers.

    The vendor's base is the fund's own returns file (the same blanks, the same ids before the
    rename), so every difference between the two files is one the answers name.
    """
    plan = vendor_plan()
    causes = plan[spec.slug]
    index = list(plan).index(spec.slug)
    lag = 1 if "one_day_lag" in causes else 0
    scale = VENDOR_SCALE if "percent_units" in causes else 1.0
    rows = len(dates) - lag  # a lagged vendor stamps each return one period later
    source_dates = dates[:rows]
    stamps = dates[lag:]
    if "month_start_dates" in causes:
        labels = list(stamps.to_period("M").to_timestamp().strftime("%Y-%m-%d"))
    else:
        labels = list(stamps.strftime("%Y-%m-%d"))
    style = "suffix" if index % 2 == 0 else "code"
    ids = [f"{asset} US Equity" if style == "suffix" else f"V{asset}" for asset in assets]

    vendor = values[:rows] * scale
    zeros = int(np.isnan(vendor).sum()) if "zeros_for_blanks" in causes else 0
    restated = rows // 2 if "restated_date" in causes else None

    rng = np.random.default_rng([seed, sum(map(ord, spec.slug)), 7])
    delta = min(0.25, max(0.05, 4.0 * spec.vol / np.sqrt(spec.periods_per_year)))
    candidates = [
        (r, c)
        for r in range(rows)
        if r != restated
        for c in range(len(assets))
        if not np.isnan(values[r, c])
    ]
    picked = sorted(rng.choice(len(candidates), VENDOR_BREAKS, replace=False).tolist())
    breaks = []
    for k in picked:
        r, c = candidates[k]
        sign = float(rng.choice([-1.0, 1.0]))
        vendor[r, c] = vendor[r, c] + sign * delta * scale
        breaks.append(
            {
                "date": source_dates[r].strftime("%Y-%m-%d"),
                "asset": assets[c],
                "vendor_date": labels[r],
                "vendor_id": ids[c],
                "ours": float(values[r, c]),
                "vendor": round(float(vendor[r, c]), 8),
                "delta": round(sign * delta, 8),
            }
        )

    written = 0
    with (folder / f"{spec.slug}_vendor_returns.csv").open(
        "w", newline="", encoding="utf-8"
    ) as handle:
        out = csv.writer(handle)
        out.writerow(["date", "id", "value"])
        for r in range(rows):
            postings = [vendor[r]]
            if r == restated:  # the first posting is wrong; the restatement follows it
                wrong = vendor[r] + RESTATED_OFFSET * scale
                postings = [np.where(np.isnan(vendor[r]), np.nan, wrong), vendor[r]]
            for posting in postings:
                for c, value in enumerate(posting):
                    if np.isnan(value):
                        if "zeros_for_blanks" in causes:
                            out.writerow([labels[r], ids[c], "0.00000000"])
                        else:
                            out.writerow([labels[r], ids[c], ""])
                    else:
                        out.writerow([labels[r], ids[c], f"{value:.8f}"])
                    written += 1
    answers: dict[str, Any] = {
        "file": f"{spec.slug}_vendor_returns.csv",
        "rows": written,
        "planted": list(causes),
        "renames": {
            "style": style,
            "rule": "' US Equity' appended" if style == "suffix" else "'V' prefixed",
            "example": [assets[0], ids[0]],
        },
        "breaks": breaks,
    }
    if "percent_units" in causes:
        answers["percent_units"] = {"scale": VENDOR_SCALE, "rule": "written in percent"}
    if "month_start_dates" in causes:
        answers["month_start_dates"] = {"rule": "dated the first day of the period's month"}
    if lag:
        answers["one_day_lag"] = {"periods": 1, "rule": "each return stamped one period later"}
    if restated is not None:
        answers["restated_date"] = {
            "date": labels[restated],
            "first_posting_offset": RESTATED_OFFSET,
            "rule": "posted twice: first with the offset, then the restatement (the truth)",
        }
    if "zeros_for_blanks" in causes:
        answers["zeros_for_blanks"] = {"count": zeros, "rule": "blank returns written as 0.0"}
    return answers


def build_fund(
    spec: FundSpec, out: Path, seed: int = DEFAULT_SEED, market: Market | None = None
) -> dict[str, Any]:
    """Write one fund's files under ``out / spec.slug`` and return its known answers.

    ``market`` (a census scenario) changes the true returns, and may shorten the dates, before the
    fund's habits are applied, so the known answers are those of the changed market.
    """
    rng = np.random.default_rng([seed, sum(map(ord, spec.slug))])
    dates = _dates(spec)
    assets = [f"{spec.slug[:3].upper()}{i:03d}" for i in range(spec.assets)]
    full = _returns(spec, rng, len(dates))
    if market is not None:
        dates, full = market(spec, dates, full.copy())
    values = _blank(spec, rng, full)
    weights = _weights(spec, rng)
    # The fund's own return uses every asset's true return; blanks are what the files lose.
    fund = full @ weights
    benchmark = full.mean(axis=1)
    folder = out / spec.slug
    folder.mkdir(parents=True, exist_ok=True)
    index = pd.Index(dates.strftime("%Y-%m-%d"), name="date")
    filed = pd.DataFrame(values, index=index, columns=assets)
    if "duplicate_column" in spec.quirks:
        filed = pd.concat([filed, filed.iloc[:, [0]]], axis=1)
    held = list(assets)
    if "ticker_change" in spec.quirks:
        old, cut = assets[-1], int(len(dates) * 0.6)
        held[-1] = f"{old}N"
        filed[held[-1]] = filed[old]
        filed.iloc[cut:, filed.columns.get_loc(old)] = np.nan
        filed.iloc[:cut, filed.columns.get_loc(held[-1])] = np.nan
    if "ticker_chain" in spec.quirks:
        old, first, second = assets[-1], int(len(dates) * 0.4), int(len(dates) * 0.7)
        middle, held[-1] = f"{old}N", f"{old}NN"
        filed[middle] = filed[old]
        filed[held[-1]] = filed[old]
        filed.iloc[first:, filed.columns.get_loc(old)] = np.nan
        filed.iloc[np.r_[0:first, second : len(dates)], filed.columns.get_loc(middle)] = np.nan
        filed.iloc[:second, filed.columns.get_loc(held[-1])] = np.nan
    if "ticker_overlap" in spec.quirks:
        old, cut = assets[-2], int(len(dates) * 0.6)
        held[-2] = f"{old}N"
        filed[held[-2]] = filed[old]
        filed.iloc[cut + 2 :, filed.columns.get_loc(old)] = np.nan
        filed.iloc[: cut - 1, filed.columns.get_loc(held[-2])] = np.nan
    filed.to_csv(folder / f"{spec.slug}_returns.csv")

    scale = 100.0 if "percent_units" in spec.quirks else 1.0
    nav = pd.DataFrame({"fund": fund * scale, "benchmark": benchmark * scale}, index=index)
    if "nav_levels" in spec.quirks:
        nav = (100.0 * (1.0 + nav).cumprod()).round(4)
    if "day_first_dates" in spec.quirks:
        nav.index = pd.Index(dates.strftime("%d/%m/%Y"), name="date")
    if "month_start_dates" in spec.quirks:
        nav.index = pd.Index(dates.strftime("%Y-%m-01"), name="date")
    if "excel_serial_dates" in spec.quirks:
        nav.index = pd.Index((dates - pd.Timestamp("1899-12-30")).days, name="date")
    if "restated_row" in spec.quirks:
        at = len(nav) // 2
        wrong = nav.iloc[[at]] + 0.01
        nav = pd.concat([nav.iloc[:at], wrong, nav.iloc[at:]])
    if "repeated_date" in spec.quirks:
        nav = pd.concat([nav.iloc[:-1], nav.iloc[[-2]], nav.iloc[[-1]]])
    if "summary_row" in spec.quirks:
        nav.loc["Total"] = nav.sum()
    if "percent_text" in spec.quirks:
        nav = nav.map(lambda value: f"{value * 100:.4f}%")
    if "paren_negatives" in spec.quirks:
        nav = nav.map(
            lambda value: f"({-value * 100:.4f}%)" if value < 0 else f"{value * 100:.4f}%"
        )
    nav.to_csv(folder / f"{spec.slug}_nav.csv")
    if "header_notes" in spec.quirks:
        path = folder / f"{spec.slug}_nav.csv"
        body = path.read_text(encoding="utf-8")
        path.write_text(
            f"{spec.name}\nPerformance report, {spec.currency}\n{body}"
            "Source: fund administrator; figures unaudited\n",
            encoding="utf-8",
        )

    if "weights_column" in spec.quirks:
        frame = pd.DataFrame({"weight": weights}, index=pd.Index(held, name="asset"))
    else:
        frame = pd.DataFrame([weights], index=index[-1:], columns=held)
    frame.to_csv(folder / f"{spec.slug}_weights.csv")

    if spec.signal:
        lookback = {"D": 63, "D365": 30, "W": 13, "M": 6, "Q": 2}[spec.frequency]
        score = filed.loc[:, ~filed.columns.duplicated()].rolling(lookback).sum()
        score.round(8).to_csv(folder / f"{spec.slug}_signal.csv")
    if "text_column" in spec.quirks:
        pd.DataFrame(
            {
                "weight": weights,
                "sector": [SECTORS[i % len(SECTORS)] for i in range(spec.assets)],
            },
            index=pd.Index(assets, name="asset"),
        ).to_csv(folder / f"{spec.slug}_holdings.csv")

    (folder / "report.toml").write_text(
        f'accent = "{spec.accent}"\nnumbered = true\n', encoding="utf-8"
    )
    # Round 1.1c's habits corrupt filed values without blanking them; the answers stay the truth.
    truth = full if MISFILED & set(spec.quirks) else values
    known = _known(spec, fund, truth, weights)
    if "vendor_pair" in spec.quirks:
        if set(spec.quirks) & (MISFILED | {"ticker_change", "ticker_chain", "ticker_overlap"}):
            raise ValueError(
                f"{spec.slug}: a vendor pair needs a returns file that is not misfiled"
            )
        known["vendor_pair"] = _vendor(spec, folder, values, dates, assets, seed)
    (folder / "known_answers.json").write_text(
        json.dumps(known, indent=2, sort_keys=True), encoding="utf-8"
    )
    return known


def build(
    out: Path, seed: int = DEFAULT_SEED, market: Market | None = None
) -> dict[str, dict[str, Any]]:
    """Build every census fund under ``out`` and return their known answers by slug."""
    return {spec.slug: build_fund(spec, out, seed, market) for spec in load_funds()}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python census_build.py OUT_DIR")
    answers = build(Path(sys.argv[1]))
    print(f"Built {len(answers)} funds under {sys.argv[1]}")
