"""Build Halyard Systematic Macro's data estate: a local SQLite database, fictional, deterministic.

    python build_halyard.py [OUT_DIR] [--seed N]

OUT_DIR holds:

- ``halyard.sqlite``: the fund's own database, on its own servers. Tables: ``contracts`` (one row
  per listed contract: root, expiry, multiplier, currency, initial margin in local currency),
  ``prices`` (daily close and volume per contract, in the contract's currency), ``fx`` (USD per
  unit of each currency, daily) and ``holdings`` (the book's quantity in the contract it holds).
- ``known_answers.json``: the planted truths, each computed here by plain loops that share nothing
  with the fund's tools or its store.

Conventions: a weekday calendar with no holidays, 300 days from 2026-01-02. A contract trades from
``first_trade`` to its expiry, inclusive. The calendar roll switches to the next contract on the
roll date, five business days before the expiry; the continuous series is back-adjusted
multiplicatively, so its day-to-day returns are the held contract's returns.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

DEFAULT_SEED = 20261130
START = dt.date(2026, 1, 2)
DAYS = 300
AS_OF = dt.date(2026, 10, 30)
CARRY_AS_OF = dt.date(2026, 2, 2)
ROLL_BDAYS = 5
LISTING_WEEKDAYS = 300
TARGET_VOL = 0.10
VOL_WINDOW = 60
LOOKBACKS = (21, 63, 126)
CAP = 2.0
CAPITAL_USD = 100_000_000.0
BOOK = "HAL-MAC"
CURRENCIES = ("AUD", "EUR", "GBP", "JPY", "USD")  # currency_code is the 1-based position
FX_START = {"AUD": 0.66, "EUR": 1.17, "GBP": 1.35, "JPY": 0.0068, "USD": 1.0}
FX_SIGMA = 0.005
MONTH_CODE = "FGHJKMNQUVXZ"


@dataclass(frozen=True)
class Root:
    """A futures root: its contract, currency, size, margin, daily volatility, and start level."""

    code: str
    name: str
    asset_class: str
    currency: str
    multiplier: float
    margin_local: float
    sigma: float
    start: float


ROOTS: tuple[Root, ...] = (
    Root("ES", "S&P 500 E-mini", "equity_index", "USD", 50, 13200, 0.011, 5000),
    Root("NQ", "Nasdaq 100 E-mini", "equity_index", "USD", 20, 18000, 0.014, 17500),
    Root("RTY", "Russell 2000 E-mini", "equity_index", "USD", 50, 8000, 0.015, 2200),
    Root("DAX", "DAX Index", "equity_index", "EUR", 25, 20000, 0.012, 18000),
    Root("FTSE", "FTSE 100 Index", "equity_index", "GBP", 10, 8000, 0.010, 8300),
    Root("NKY", "Nikkei 225", "equity_index", "JPY", 500, 1500000, 0.013, 38000),
    Root("ZN", "10-Year T-Note", "rates", "USD", 1000, 2000, 0.005, 110),
    Root("ZB", "30-Year T-Bond", "rates", "USD", 1000, 4000, 0.009, 115),
    Root("FGBL", "Euro-Bund", "rates", "EUR", 1000, 3000, 0.005, 130),
    Root("GILT", "Long Gilt", "rates", "GBP", 1000, 2500, 0.006, 95),
    Root("JGB", "JGB 10-Year", "rates", "JPY", 1000000, 600000, 0.003, 145),
    Root("YT", "Australia 10-Year", "rates", "AUD", 1000, 2200, 0.006, 96),
    Root("6E", "Euro FX", "fx", "USD", 125000, 2500, 0.006, 1.17),
    Root("6B", "British Pound", "fx", "USD", 62500, 2000, 0.006, 1.35),
    Root("6J", "Japanese Yen", "fx", "USD", 12500000, 2000, 0.006, 0.0068),
    Root("6A", "Australian Dollar", "fx", "USD", 100000, 1800, 0.007, 0.66),
    Root("CL", "WTI Crude", "commodity", "USD", 1000, 6000, 0.020, 70),
    Root("NG", "Natural Gas", "commodity", "USD", 10000, 3000, 0.030, 3.5),
    Root("GC", "Gold", "commodity", "USD", 100, 9000, 0.011, 2400),
    Root("SI", "Silver", "commodity", "USD", 5000, 12000, 0.020, 28),
    Root("HG", "Copper", "commodity", "USD", 25000, 5000, 0.016, 4.6),
    Root("ZC", "Corn", "commodity", "USD", 5000, 1200, 0.012, 4.5),
    Root("ZS", "Soybeans", "commodity", "USD", 5000, 2500, 0.011, 11),
    Root("BRN", "Brent Crude", "commodity", "USD", 1000, 6000, 0.020, 74),
)


@dataclass(frozen=True)
class Contract:
    """One listed contract: its code, root index, expiry, and first trading day."""

    code: str
    root: int
    expiry: dt.date
    first_trade: dt.date


def business_days(count: int = DAYS) -> list[dt.date]:
    """Return ``count`` weekdays from START."""
    days: list[dt.date] = []
    day = START
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += dt.timedelta(days=1)
    return days


def shift_weekdays(day: dt.date, count: int) -> dt.date:
    """Return the weekday ``count`` weekdays before ``day`` (``count`` is positive)."""
    left = count
    current = day
    while left:
        current -= dt.timedelta(days=1)
        if current.weekday() < 5:
            left -= 1
    return current


def third_friday(year: int, month: int) -> dt.date:
    """Return the third Friday of a month: the expiry day of every contract here."""
    day = dt.date(year, month, 1)
    fridays: list[dt.date] = []
    while len(fridays) < 3:
        if day.weekday() == 4:
            fridays.append(day)
        day += dt.timedelta(days=1)
    return fridays[2]


def contracts_for(index: int, root: Root) -> list[Contract]:
    """Return a root's contracts: March 2026, then September 2026 and March 2027 (three), or
    March 2027 (two). Even-numbered roots list three; odd-numbered, two."""
    count = 3 if index % 2 == 0 else 2
    step = 6 if count == 3 else 12
    out: list[Contract] = []
    for k in range(count):
        total = 2 + step * k  # months after January 2026, counting March as 2
        year = 2026 + total // 12
        month = total % 12 + 1
        expiry = third_friday(year, month)
        code = f"{root.code}_{MONTH_CODE[month - 1]}{year % 10}"
        out.append(Contract(code, index, expiry, shift_weekdays(expiry, LISTING_WEEKDAYS)))
    return out


def build(out: Path, seed: int = DEFAULT_SEED) -> dict[str, Any]:
    """Write the database and known answers under ``out``; return the known answers."""
    out.mkdir(parents=True, exist_ok=True)
    days = business_days()
    index_of = {day: j for j, day in enumerate(days)}
    rng_fx = np.random.default_rng(seed)
    fx: dict[str, np.ndarray] = {}
    for currency in CURRENCIES:
        if currency == "USD":
            fx[currency] = np.ones(DAYS)
        else:
            steps = rng_fx.normal(0.0, FX_SIGMA, DAYS)
            steps[0] = 0.0
            fx[currency] = FX_START[currency] * np.exp(np.cumsum(steps))

    roots_out: list[dict[str, Any]] = []
    contract_rows: list[tuple[Any, ...]] = []
    price_rows: list[tuple[Any, ...]] = []
    holding_rows: list[tuple[Any, ...]] = []
    prices: dict[str, np.ndarray] = {}  # contract code -> close on each window day, NaN if none
    fair_all: dict[int, np.ndarray] = {}
    rolls_all: dict[int, list[dt.date]] = {}
    contracts_all: dict[int, list[Contract]] = {}

    for i, root in enumerate(ROOTS):
        rng = np.random.default_rng(seed * 1000 + i)
        steps = rng.normal(0.0, root.sigma, DAYS)
        steps[0] = 0.0
        fair = root.start * np.exp(np.cumsum(steps))
        carry = float(rng.uniform(-0.04, 0.04))  # annual; contango when positive
        fair_all[i] = fair
        contracts = contracts_for(i, root)
        contracts_all[i] = contracts
        rolls_all[i] = [roll_date(c.expiry) for c in contracts[:-1]]
        for contract in contracts:
            close = np.full(DAYS, np.nan)
            volume = rng.integers(1_000, 50_000, DAYS)
            for j, day in enumerate(days):
                if contract.first_trade <= day <= contract.expiry:
                    years = (contract.expiry - day).days / 365.25
                    close[j] = fair[j] * math.exp(carry * years)
                    price_rows.append(
                        (contract.code, day.isoformat(), float(close[j]), int(volume[j]))
                    )
            prices[contract.code] = close
            contract_rows.append(
                (
                    contract.code,
                    root.code,
                    root.name,
                    root.asset_class,
                    root.currency,
                    root.multiplier,
                    contract.first_trade.isoformat(),
                    contract.expiry.isoformat(),
                    root.margin_local,
                    CURRENCIES.index(root.currency) + 1,
                )
            )
        roots_out.append(
            {"root": root.code, "carry_annual": carry, "contracts": [c.code for c in contracts]}
        )

    # The continuous series and the book, by plain loops (the fund's own reference answers).
    continuous: dict[int, np.ndarray] = {}
    for i in range(len(ROOTS)):
        contracts = contracts_all[i]
        rolls = rolls_all[i]
        cont = np.full(DAYS, np.nan)
        for j, day in enumerate(days):
            held = next((k for k, r in enumerate(rolls) if day < r), len(rolls))
            raw = prices[contracts[held].code][j]
            factor = 1.0
            for k, r in enumerate(rolls):
                if r > day:
                    prev = previous_weekday(r)
                    pj = index_of[prev]
                    factor *= prices[contracts[k + 1].code][pj] / prices[contracts[k].code][pj]
            cont[j] = raw * factor
        continuous[i] = cont

    weights: dict[int, np.ndarray] = {}
    for i in range(len(ROOTS)):
        cont = continuous[i]
        logs = np.log(cont)
        w = np.full(DAYS, np.nan)
        for j in range(max(LOOKBACKS), DAYS):
            signs = [math.copysign(1.0, logs[j] - logs[j - lb]) for lb in LOOKBACKS]
            combined = sum(signs) / len(signs)
            if j < VOL_WINDOW:
                continue
            returns = np.diff(logs[j - VOL_WINDOW : j + 1])
            vol = float(np.std(returns, ddof=1)) * math.sqrt(252)
            w[j] = combined * min(CAP, TARGET_VOL / vol)
        weights[i] = w
        contracts = contracts_all[i]
        rolls = rolls_all[i]
        for j, day in enumerate(days):
            if math.isnan(w[j]):
                continue
            held = next((k for k, r in enumerate(rolls) if day < r), len(rolls))
            code = contracts[held].code
            usd = w[j] * CAPITAL_USD
            currency = ROOTS[i].currency
            quantity = round(usd / (ROOTS[i].multiplier * prices[code][j] * fx[currency][j]))
            holding_rows.append((BOOK, code, day.isoformat(), float(quantity)))

    pnl = 0.0
    per_root_pnl = {root.code: 0.0 for root in ROOTS}
    root_of = {c.code: i for i, cs in contracts_all.items() for c in cs}
    book_qty: dict[str, np.ndarray] = {}
    for _, code, day, quantity in holding_rows:
        book_qty.setdefault(code, np.zeros(DAYS))[index_of[dt.date.fromisoformat(day)]] = quantity
    for code, qty in book_qty.items():
        root = ROOTS[root_of[code]]
        close = prices[code]
        for j in range(1, DAYS):
            if math.isnan(close[j]) or math.isnan(close[j - 1]):
                continue
            contribution = (
                qty[j - 1] * root.multiplier * (close[j] - close[j - 1]) * fx[root.currency][j]
            )
            pnl += contribution
            per_root_pnl[root.code] += contribution
    peak_margin = 0.0
    for j in range(DAYS):
        margin = sum(
            abs(qty[j]) * ROOTS[root_of[code]].margin_local * fx[ROOTS[root_of[code]].currency][j]
            for code, qty in book_qty.items()
        )
        peak_margin = max(peak_margin, margin)

    write_database(out / "halyard.sqlite", contract_rows, price_rows, days, fx, holding_rows)

    known = known_answers(
        seed,
        days,
        index_of,
        roots_out,
        prices,
        continuous,
        weights,
        book_qty,
        pnl,
        per_root_pnl,
        peak_margin,
        contracts_all,
        rolls_all,
        fx,
    )
    (out / "known_answers.json").write_text(json.dumps(known, indent=2, sort_keys=True) + "\n")
    return known


def roll_date(expiry: dt.date) -> dt.date:
    """Return the roll date: five weekdays before the expiry."""
    return shift_weekdays(expiry, ROLL_BDAYS)


def previous_weekday(day: dt.date) -> dt.date:
    """Return the weekday before ``day``."""
    return shift_weekdays(day, 1)


def write_database(
    path: Path,
    contract_rows: list[tuple[Any, ...]],
    price_rows: list[tuple[Any, ...]],
    days: list[dt.date],
    fx: dict[str, np.ndarray],
    holding_rows: list[tuple[Any, ...]],
) -> None:
    """Create the SQLite tables and fill them."""
    if path.exists():
        path.unlink()
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            """
            CREATE TABLE contracts (
                contract_code TEXT PRIMARY KEY, root TEXT NOT NULL, root_name TEXT NOT NULL,
                asset_class TEXT NOT NULL, currency TEXT NOT NULL, multiplier REAL NOT NULL,
                first_trade TEXT NOT NULL, expiry TEXT NOT NULL,
                initial_margin_local REAL NOT NULL, currency_code INTEGER NOT NULL);
            CREATE TABLE prices (
                contract_code TEXT NOT NULL, date TEXT NOT NULL, close REAL NOT NULL,
                volume INTEGER NOT NULL, PRIMARY KEY (contract_code, date));
            CREATE TABLE fx (
                currency TEXT NOT NULL, date TEXT NOT NULL, usd_per_unit REAL NOT NULL,
                PRIMARY KEY (currency, date));
            CREATE TABLE holdings (
                book TEXT NOT NULL, instrument TEXT NOT NULL, date TEXT NOT NULL,
                quantity REAL NOT NULL, PRIMARY KEY (book, instrument, date));
            """
        )
        connection.executemany("INSERT INTO contracts VALUES (?,?,?,?,?,?,?,?,?,?)", contract_rows)
        connection.executemany("INSERT INTO prices VALUES (?,?,?,?)", price_rows)
        connection.executemany(
            "INSERT INTO fx VALUES (?,?,?)",
            [
                (currency, day.isoformat(), float(fx[currency][j]))
                for currency in CURRENCIES
                for j, day in enumerate(days)
            ],
        )
        connection.executemany("INSERT INTO holdings VALUES (?,?,?,?)", holding_rows)
        connection.commit()
    finally:
        connection.close()


def known_answers(
    seed: int,
    days: list[dt.date],
    index_of: dict[dt.date, int],
    roots_out: list[dict[str, Any]],
    prices: dict[str, np.ndarray],
    continuous: dict[int, np.ndarray],
    weights: dict[int, np.ndarray],
    book_qty: dict[str, np.ndarray],
    pnl: float,
    per_root_pnl: dict[str, float],
    peak_margin: float,
    contracts_all: dict[int, list[Contract]],
    rolls_all: dict[int, list[dt.date]],
    fx: dict[str, np.ndarray],
) -> dict[str, Any]:
    """Return the planted truths and their conventions, as JSON-ready values."""
    j_asof = index_of[AS_OF]
    j_carry = index_of[CARRY_AS_OF]
    trend: dict[str, dict[str, float]] = {}
    vol_weight: dict[str, float] = {}
    last: dict[str, float] = {}
    rolls: dict[str, list[str]] = {}
    carry: dict[str, dict[str, Any]] = {}
    for i, root in enumerate(ROOTS):
        logs = np.log(continuous[i])
        signs = {
            f"lookback_{lb}": math.copysign(1.0, logs[j_asof] - logs[j_asof - lb])
            for lb in LOOKBACKS
        }
        trend[root.code] = {**signs, "combined": sum(signs.values()) / len(LOOKBACKS)}
        vol_weight[root.code] = float(weights[i][j_asof])
        last[root.code] = float(continuous[i][-1])
        rolls[root.code] = [r.isoformat() for r in rolls_all[i]]
        front, far = contracts_all[i][0], contracts_all[i][1]
        p_near = prices[front.code][j_carry]
        p_far = prices[far.code][j_carry]
        years = (far.expiry - front.expiry).days / 365.25
        carry[root.code] = {
            "near": front.code,
            "far": far.code,
            "annual": math.log(p_far / p_near) / years,
        }
    j_mar = index_of[dt.date(2026, 3, 2)]
    contract_price = {code: float(prices[code][j_mar]) for code in ("ES_H6", "ZN_H6")}
    return {
        "seed": seed,
        "window": {"start": days[0].isoformat(), "end": days[-1].isoformat(), "days": len(days)},
        "as_of": AS_OF.isoformat(),
        "carry_as_of": CARRY_AS_OF.isoformat(),
        "conventions": {
            "trend": "sign of the log return over each lookback, on the continuous price",
            "combined": "mean of the signs over lookbacks 21, 63 and 126 days",
            "vol_target": "combined x min(cap, target / annualised std of the last 60 log returns)",
            "carry": "ln(far / near) x 365.25 / days between expiries; contango positive",
            "pnl": "sum of quantity at t-1 x multiplier x (close t - close t-1) x USD fx at t",
            "margin": "sum of the absolute quantity x initial margin (local) x USD fx, peak",
        },
        "roots": roots_out,
        "rolls": rolls,
        "continuous_last": last,
        "trend": trend,
        "vol_target_weight": vol_weight,
        "carry": carry,
        "contract_close_2026_03_02": contract_price,
        "book_pnl_usd_total": pnl,
        "book_pnl_usd_by_root": per_root_pnl,
        "book_peak_margin_usd": peak_margin,
        "book_contracts_traded": len(book_qty),
    }


def main(argv: list[str] | None = None) -> None:
    """Build the estate from the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", nargs="?", default="halyard-estate", type=Path)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args(argv)
    known = build(args.out, args.seed)
    pnl = known["book_pnl_usd_total"]
    print(f"wrote {args.out / 'halyard.sqlite'} and known_answers.json; book P&L {pnl:.2f}")


if __name__ == "__main__":
    main()
