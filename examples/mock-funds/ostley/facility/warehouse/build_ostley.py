"""Build Ostley Pension Investments' estate: an Azure SQL stand-in (SQLite) and known answers.

Fictional. Deterministic for a fixed seed (stdlib and numpy only). The database holds the fund's
own tables as its valuation and risk systems write them; ``known_answers.json`` holds the numbers
the tools must reproduce, computed here by code that shares nothing with the tools.

Conventions (stated once, used by the tools and the answers):
- Rates are continuously compounded zero rates by tenor in years, linearly interpolated, flat
  beyond the last tenor. A discount factor is exp(-r t), with t in years of 365.25 days from the
  valuation date.
- The nominal curve discounts fixed amounts; the real curve discounts inflation-linked amounts.
  Breakeven inflation is nominal minus real; an inflation-linked amount paid at t is its real
  amount times exp(breakeven * t), so discounting it at the real curve is the same as indexing it
  and discounting at the nominal curve.
- PV01: both curves up 1 bp in parallel (a rates move, breakeven unchanged).
- IE01: the real curve down 1 bp with the nominal curve fixed (breakeven up 1 bp); a PV increase.
- Amounts are in GBP millions. A receiver swap is worth N * (K * A - (1 - DF_T)) with an annual
  fixed leg, A the sum of DF over the fixed dates, and a par floating leg.
"""

from __future__ import annotations

import calendar
import datetime as dt
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

import numpy as np

DEFAULT_SEED = 20261130
AS_OF = dt.date(2026, 11, 30)
TENORS = (1, 2, 3, 5, 7, 10, 15, 20, 30, 50)
SHOCK_BP = 100
DAYS_PER_YEAR = 365.25


def month_ends(count: int = 36, last: dt.date = AS_OF) -> list[dt.date]:
    """Return ``count`` month-ends ending at ``last``'s month."""
    index = last.year * 12 + last.month - 1
    out = []
    for k in range(count):
        year, month0 = divmod(index - (count - 1 - k), 12)
        out.append(dt.date(year, month0 + 1, calendar.monthrange(year, month0 + 1)[1]))
    return out


def _years(day: dt.date, base: dt.date) -> float:
    return (day - base).days / DAYS_PER_YEAR


def _interp(rates: np.ndarray, t: float) -> float:
    return float(np.interp(t, np.array(TENORS, dtype=float), rates))


def _curves(seed: int) -> tuple[list[dt.date], np.ndarray, np.ndarray]:
    """Return the 36 month-ends and the nominal and real rates, shape (36, len(TENORS))."""
    rng = np.random.default_rng(seed)
    dates = month_ends()
    count = len(dates)
    level = (
        0.0415
        + 0.004 * np.sin(2 * np.pi * np.arange(count) / count)
        + np.cumsum(rng.normal(0.0, 0.0008, count))
    )
    tenors = np.array(TENORS, dtype=float)
    nominal = np.zeros((count, len(TENORS)))
    real = np.zeros((count, len(TENORS)))
    for k in range(count):
        nominal[k] = np.round(level[k] + 0.004 * (1 - np.exp(-tenors / 4.0)), 6)
        bei = 0.0335 - 0.006 * np.exp(-tenors / 8.0) + 0.0004 * np.sin(k / 5.0)
        real[k] = np.round(nominal[k] - bei, 6)
    return dates, nominal, real


def _liability_flows() -> tuple[list[tuple[dt.date, str, float]], list[dt.date]]:
    """Annual scheme payments for 60 years: fixed and inflation-linked (real, GBP m)."""
    rows: list[tuple[dt.date, str, float]] = []
    for year in range(1, 61):
        pay = dt.date(AS_OF.year + year, 3, 31)
        rows.append((pay, "fixed", round(60.0 * 0.98 ** (year - 1), 6)))
        rows.append((pay, "linked", round(90.0 * 0.975 ** (year - 1), 6)))
    return rows, sorted({row[0] for row in rows})


def _gilts(seed: int) -> list[dict[str, Any]]:
    """Thirty gilts and index-linked gilts: face value, coupon, and maturity (fictional)."""
    rng = np.random.default_rng(seed + 1)
    out: list[dict[str, Any]] = []
    for i in range(30):
        linked = int(i >= 20)
        maturity = dt.date(2027 + i, 7, 22)
        out.append(
            {
                "instrument": f"OSG{i + 1:02d}",
                "isin": f"GB00OST{i + 1:05d}",
                "linked": linked,
                "face": round(float(rng.uniform(60, 160)), 2),
                "coupon": round(
                    float(rng.uniform(0.00125, 0.0125) if linked else rng.uniform(0.01, 0.045)), 5
                ),
                "maturity": maturity,
            }
        )
    return out


def _gilt_flows(gilts: list[dict[str, Any]]) -> list[tuple[dt.date, str, float]]:
    rows: list[tuple[dt.date, str, float]] = []
    for gilt in gilts:
        for year in range(2027, gilt["maturity"].year + 1):
            for month in (1, 7):
                day = dt.date(year, month, 22)
                if day <= AS_OF or day > gilt["maturity"]:
                    continue
                amount = gilt["face"] * gilt["coupon"] / 2
                if day == gilt["maturity"]:
                    amount += gilt["face"]
                rows.append((day, gilt["instrument"], round(amount, 6)))
    return rows


def _swaps(nominal_now: np.ndarray) -> list[dict[str, Any]]:
    """Six receiver swaps on the nominal curve: receive fixed K, pay the floating leg."""
    plan = [(10, 300.0), (15, 250.0), (20, 400.0), (25, 200.0), (30, 350.0), (40, 150.0)]
    out = []
    for number, (years, notional) in enumerate(plan, 1):
        rate = round(_interp(nominal_now, float(years)) + 0.001, 4)
        out.append(
            {
                "swap_id": f"RCV-{years}Y-{number:02d}",
                "notional": notional,
                "fixed_rate": rate,
                "maturity_years": years,
            }
        )
    return out


def swap_value(notional: float, rate: float, years: int, curve: np.ndarray) -> float:
    """A receiver swap's value (GBP m) on a curve of tenor rates, annual fixed leg."""
    dfs = [np.exp(-_interp(curve, float(k)) * k) for k in range(1, years + 1)]
    annuity = float(sum(dfs))
    return float(notional * (rate * annuity - (1 - dfs[-1])))


def _valuations() -> list[tuple[str, str, float, str, int]]:
    """Quarterly actuarial valuations of assets and liabilities; one restated (2025-09-30)."""
    quarters = []
    for year in (2023, 2024, 2025, 2026):
        for month, last_day in ((3, 31), (6, 30), (9, 30), (12, 31)):
            quarter_end = dt.date(year, month, last_day)
            if dt.date(2023, 12, 31) <= quarter_end <= dt.date(2026, 9, 30):
                quarters.append(quarter_end)
    rows: list[tuple[str, str, float, str, int]] = []
    for q, day in enumerate(quarters):
        assets = round(2510.0 + 38.0 * q + 22.0 * np.sin(q), 4)
        liabilities = round(2440.0 + 30.0 * q - 14.0 * np.cos(q), 4)
        as_of = day + dt.timedelta(days=45)
        if day == dt.date(2025, 9, 30):
            rows.append((day.isoformat(), "liabilities", liabilities, as_of.isoformat(), 0))
            restated = round(liabilities * 1.018, 4)
            rows.append(
                (day.isoformat(), "liabilities", restated, dt.date(2025, 12, 18).isoformat(), 1)
            )
        else:
            rows.append((day.isoformat(), "liabilities", liabilities, as_of.isoformat(), 0))
        rows.append((day.isoformat(), "assets", assets, as_of.isoformat(), 0))
    return rows


def _growth(seed: int) -> list[tuple[dt.date, float]]:
    rng = np.random.default_rng(seed + 2)
    returns = np.round(rng.normal(0.006, 0.025, 36), 6)
    return list(zip(month_ends(), (float(x) for x in returns), strict=True))


def known_answers(
    nominal: np.ndarray,
    real: np.ndarray,
    flows: list[tuple[dt.date, str, float]],
    gilts: list[dict[str, Any]],
    gilt_rows: list[tuple[dt.date, str, float]],
    swaps: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute the planted answers from the stored rates and amounts, with plain loops."""
    n_now, r_now = nominal[-1], real[-1]

    def liab_pv(n_shift: float = 0.0, r_shift: float = 0.0) -> float:
        total = 0.0
        for day, leg, amount in flows:
            t = _years(day, AS_OF)
            if leg == "fixed":
                total += amount * np.exp(-(_interp(n_now, t) + n_shift) * t)
            else:
                total += amount * np.exp(-(_interp(r_now, t) + r_shift) * t)
        return total

    def gilt_pv(n_shift: float = 0.0, r_shift: float = 0.0) -> float:
        total = 0.0
        linked = {g["instrument"] for g in gilts if g["linked"]}
        for day, name, amount in gilt_rows:
            t = _years(day, AS_OF)
            if name in linked:
                total += amount * np.exp(-(_interp(r_now, t) + r_shift) * t)
            else:
                total += amount * np.exp(-(_interp(n_now, t) + n_shift) * t)
        return total

    def swap_pv(shift: float = 0.0) -> float:
        return sum(
            swap_value(s["notional"], s["fixed_rate"], s["maturity_years"], n_now + shift)
            for s in swaps
        )

    bp = 1e-4
    liab = liab_pv()
    liab_pv01 = liab_pv(bp, bp) - liab
    liab_ie01 = liab_pv(0.0, -bp) - liab
    gilt_pv01 = gilt_pv(bp, bp) - gilt_pv()
    gilt_ie01 = gilt_pv(0.0, -bp) - gilt_pv()
    swap_base = swap_pv()
    swap_pv01 = swap_pv(bp) - swap_base
    shock = SHOCK_BP * bp
    swap_shock = swap_pv(shock) - swap_base
    # Collateral: the receiver swaps lose on a rise; cash held covers the loss.
    cash_held = 420.0
    headroom = cash_held + swap_shock
    matching: dict[int, float] = {}
    liab_year: dict[int, float] = {}
    asset_year: dict[int, float] = {}
    for day, leg, amount in flows:
        t = _years(day, AS_OF)
        nominal_amount = (
            amount * np.exp(_breakeven(n_now, r_now, t) * t) if leg == "linked" else amount
        )
        liab_year[day.year] = liab_year.get(day.year, 0.0) + nominal_amount
    linked = {g["instrument"] for g in gilts if g["linked"]}
    for day, name, amount in gilt_rows:
        t = _years(day, AS_OF)
        nominal_amount = (
            amount * np.exp(_breakeven(n_now, r_now, t) * t) if name in linked else amount
        )
        asset_year[day.year] = asset_year.get(day.year, 0.0) + nominal_amount
    for year in sorted(liab_year):
        matching[year] = asset_year.get(year, 0.0) - liab_year[year]
    first_short = min((y for y, v in matching.items() if v < 0), default=None)
    return {
        "as_of": AS_OF.isoformat(),
        "conventions": {
            "shock_bp": SHOCK_BP,
            "bump_bp": 1,
            "ie01": "real curve down 1 bp, nominal fixed",
            "pv01": "both curves up 1 bp",
        },
        "liability_pv": round(liab, 6),
        "liability_pv01": round(liab_pv01, 6),
        "liability_ie01": round(liab_ie01, 6),
        "gilt_pv01": round(gilt_pv01, 6),
        "gilt_ie01": round(gilt_ie01, 6),
        "swap_mtm": round(swap_base, 6),
        "swap_pv01": round(swap_pv01, 6),
        "ir_hedge_ratio": round((gilt_pv01 + swap_pv01) / liab_pv01, 6),
        "inflation_hedge_ratio": round(gilt_ie01 / liab_ie01, 6),
        "swap_change_under_shock": round(swap_shock, 6),
        "collateral_headroom_under_shock": round(headroom, 6),
        "cash_held": cash_held,
        "first_shortfall_year": first_short,
        "matching_surplus_2035": round(matching.get(2035, 0.0), 6),
        "matching_surplus_2040": round(matching.get(2040, 0.0), 6),
    }


def _breakeven(n_now: np.ndarray, r_now: np.ndarray, t: float) -> float:
    return _interp(n_now, t) - _interp(r_now, t)


def build(out: Path, seed: int = DEFAULT_SEED) -> dict[str, Any]:
    """Write ``ostley.db`` and ``known_answers.json`` under ``out``; return the answers."""
    out.mkdir(parents=True, exist_ok=True)
    db_path = out / "ostley.db"
    db_path.unlink(missing_ok=True)
    dates, nominal, real = _curves(seed)
    flows, _ = _liability_flows()
    gilts = _gilts(seed)
    gilt_rows = _gilt_flows(gilts)
    swaps = _swaps(nominal[-1])
    growth = _growth(seed)
    valuations = _valuations()
    answers = known_answers(nominal, real, flows, gilts, gilt_rows, swaps)

    db = sqlite3.connect(db_path)
    try:
        db.executescript(
            """
                CREATE TABLE curve_point (curve_date TEXT, curve TEXT, tenor_years INTEGER,
                    zero_rate REAL, PRIMARY KEY (curve_date, curve, tenor_years));
                CREATE TABLE liability_cashflow (payment_date TEXT, leg TEXT, amount_gbp_m REAL,
                    PRIMARY KEY (payment_date, leg));
                CREATE TABLE gilt (instrument TEXT PRIMARY KEY, isin TEXT, linked INTEGER,
                    face_gbp_m REAL, coupon REAL, maturity_date TEXT);
                CREATE TABLE gilt_cashflow (payment_date TEXT, instrument TEXT, amount_gbp_m REAL,
                    PRIMARY KEY (payment_date, instrument));
                CREATE TABLE swap (swap_id TEXT PRIMARY KEY, notional_gbp_m REAL, fixed_rate REAL,
                    maturity_years INTEGER);
                CREATE TABLE growth_return (month_end TEXT PRIMARY KEY, portfolio TEXT,
                    monthly_return REAL);
                CREATE TABLE valuation (valuation_date TEXT, measure TEXT, value_gbp_m REAL,
                    as_of TEXT, restated INTEGER, PRIMARY KEY (valuation_date, measure, as_of));
                CREATE TABLE collateral (account TEXT PRIMARY KEY, cash_gbp_m REAL);
                """
        )
        for k, day in enumerate(dates):
            for j, tenor in enumerate(TENORS):
                db.execute(
                    "INSERT INTO curve_point VALUES (?, 'nominal', ?, ?)",
                    (day.isoformat(), tenor, float(nominal[k, j])),
                )
                db.execute(
                    "INSERT INTO curve_point VALUES (?, 'real', ?, ?)",
                    (day.isoformat(), tenor, float(real[k, j])),
                )
        db.executemany(
            "INSERT INTO liability_cashflow VALUES (?, ?, ?)",
            [(d.isoformat(), leg, amt) for d, leg, amt in flows],
        )
        db.executemany(
                "INSERT INTO gilt VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (g["instrument"], g["isin"], g["linked"], g["face"], g["coupon"],
                     g["maturity"].isoformat())
                    for g in gilts
                ],
            )  # fmt: skip
        db.executemany(
            "INSERT INTO gilt_cashflow VALUES (?, ?, ?)",
            [(d.isoformat(), name, amt) for d, name, amt in gilt_rows],
        )
        db.executemany(
                "INSERT INTO swap VALUES (?, ?, ?, ?)",
                [
                    (s["swap_id"], s["notional"], s["fixed_rate"], s["maturity_years"])
                    for s in swaps
                ],
            )  # fmt: skip
        db.executemany(
            "INSERT INTO growth_return VALUES (?, 'growth', ?)",
            [(d.isoformat(), r) for d, r in growth],
        )
        db.executemany(
            "INSERT INTO valuation VALUES (?, ?, ?, ?, ?)",
            valuations,
        )
        db.executemany(
            "INSERT INTO collateral VALUES (?, ?)",
            [("CSA-1", 420.0), ("CSA-2", 0.0)],  # CSA-2 is collateralised in gilts, no cash
        )
    finally:
        db.commit()
        db.close()
    (out / "known_answers.json").write_text(json.dumps(answers, indent=2, sort_keys=True) + "\n")
    return answers


def main(argv: list[str]) -> int:
    """Build the estate under the directory given, or ./ostley-estate."""
    target = Path(argv[0]) if argv else Path("ostley-estate")
    answers = build(target)
    print(json.dumps(answers, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
