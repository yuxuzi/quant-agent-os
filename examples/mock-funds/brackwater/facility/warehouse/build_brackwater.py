"""Build Brackwater Multi-Asset's estate: the vendor files its legacy model reads, then the model's
own reference run (the outputs the firm has approved), all fictional and deterministic.

Layout under ``out``:
  data/instruments.csv   one row per instrument: id, kind, asset class, currency, funded
  data/prices.csv        long: date, instrument, field, source, value (local currency closes)
  data/fx.csv            long: date, currency, usd_per_unit
  data/cash_rates.csv    long: date, currency, rate (annual, simple)
  config/portfolios.toml the sleeves, the nested total, fees, and the trend expression
  reference/*.csv        the legacy model's approved run (see brackwater_msp.run_model)
  known_answers.json     the figures the tests check

Usage: python build_brackwater.py OUT [SEED]
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

DEFAULT_SEED = 20261221
START = dt.date(2025, 1, 6)
DAYS = 520
CURRENCIES = ("USD", "EUR", "GBP", "JPY", "AUD")
BASE_RATES = {"USD": 0.045, "EUR": 0.025, "GBP": 0.040, "JPY": 0.003, "AUD": 0.042}
SPOT = {"EUR": 1.08, "GBP": 1.27, "JPY": 0.0067, "AUD": 0.66}
FX_VOL = {"EUR": 0.07, "GBP": 0.08, "JPY": 0.10, "AUD": 0.11}

# id, kind, asset class, currency, funded, start level, annual vol
INSTRUMENTS: tuple[tuple[str, str, str, str, bool, float, float], ...] = (
    ("EUR_FWD", "fx_forward", "fx", "EUR", False, 100.0, 0.0),
    ("GBP_FWD", "fx_forward", "fx", "GBP", False, 100.0, 0.0),
    ("JPY_FWD", "fx_forward", "fx", "JPY", False, 100.0, 0.0),
    ("AUD_FWD", "fx_forward", "fx", "AUD", False, 100.0, 0.0),
    ("CL", "future", "commodity", "USD", False, 72.0, 0.32),
    ("GC", "future", "commodity", "USD", False, 2050.0, 0.15),
    ("HG", "future", "commodity", "USD", False, 3.9, 0.24),
    ("ZC", "future", "commodity", "USD", False, 450.0, 0.22),
    ("NG", "future", "commodity", "USD", False, 2.8, 0.55),
    ("SI", "future", "commodity", "USD", False, 23.0, 0.27),
    ("SPX", "index", "equity", "USD", True, 4800.0, 0.16),
    ("SX5E", "index", "equity", "EUR", True, 4500.0, 0.18),
    ("UKX", "index", "equity", "GBP", True, 7700.0, 0.14),
    ("NKY", "index", "equity", "JPY", True, 33000.0, 0.20),
)
# Days a market has no close; the legacy model carries the last close forward (its fill rule).
HOLIDAYS = {
    "USD": (
        dt.date(2025, 7, 4),
        dt.date(2025, 11, 27),
        dt.date(2025, 12, 25),
        dt.date(2026, 1, 19),
    ),
    "EUR": (dt.date(2025, 4, 18), dt.date(2025, 12, 26)),
    "GBP": (dt.date(2025, 5, 5), dt.date(2025, 8, 25)),
    "JPY": (dt.date(2025, 5, 5), dt.date(2025, 11, 3)),
}
TREND_TILT = {"CL": 0.30, "GC": 0.20, "HG": -0.15, "ZC": -0.20, "NG": 0.0, "SI": 0.25}

PORTFOLIOS = """\
# Brackwater's model configuration (fictional). The legacy model reads it as written.

[run]
base_currency = "USD"
nav = 250_000_000.0
financing_spread = 0.005  # over the USD cash rate, on a negative cash balance

[fees.turnover_bps]  # per unit of traded notional, as a fraction of NAV
fx = 1.0
commodity = 3.0
equity = 2.0

[fees.positioning_bps_per_year]  # on gross notional held, accrued daily over 252 days
fx = 0.0
commodity = 25.0
equity = 10.0

[covariance]
halflife_days = 63
blend_weekly_sample = 0.5  # the rest is the daily EWMA
shrink_to_constant_correlation = 0.3

[sleeve.fx_carry]
universe = ["EUR_FWD", "GBP_FWD", "JPY_FWD", "AUD_FWD"]
strategy = "carry"
risk_target = 0.06
gross_cap = 3.0
rebalance = "weekly"
lag = 1

[sleeve.cmdty_trend]
universe = ["CL", "GC", "HG", "ZC", "NG", "SI"]
strategy = "expression"
expression = "np.sign(mom_21) + np.sign(mom_63) + np.sign(mom_126)"
warmup = 126
risk_target = 0.08
gross_cap = 4.0
rebalance = "tracking_error"
tracking_error_band = 0.01
lag = 1

[sleeve.eq_rp]
universe = ["SPX", "SX5E", "UKX", "NKY"]
strategy = "inverse_vol"
rebalance = "monthly"
lag = 1

[total]
children = { fx_carry = 0.4, cmdty_trend = 0.4, eq_rp = 0.2 }
rebalance = "monthly"
"""


def weekdays(start: dt.date, count: int) -> list[dt.date]:
    """``count`` weekdays from ``start``."""
    days: list[dt.date] = []
    day = start
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += dt.timedelta(days=1)
    return days


def build(out: Path, seed: int = DEFAULT_SEED, scenario: str | None = None) -> dict[str, object]:
    """Write the estate under ``out`` and return the known answers.

    ``scenario`` names one of `brackwater_scenarios.SCENARIOS`; it changes the generated market
    before the files are written, so the legacy model's answers are the changed market's.
    """
    rng = np.random.default_rng(seed)
    dates = weekdays(START, DAYS)
    n = len(dates)
    data = out / "data"
    config = out / "config"
    data.mkdir(parents=True, exist_ok=True)
    config.mkdir(parents=True, exist_ok=True)

    rates = {
        ccy: np.clip(base + np.cumsum(rng.normal(0.0, 0.0004, n)), 0.0, None)
        for ccy, base in BASE_RATES.items()
    }
    usd_per_unit = {
        ccy: spot * np.exp(np.cumsum(rng.normal(0.0, FX_VOL[ccy] / np.sqrt(252), n)))
        for ccy, spot in SPOT.items()
    }
    market = rng.normal(0.0, 0.009, n)
    closes: dict[str, np.ndarray] = {}
    for ident, kind, _, ccy, _, level, vol in INSTRUMENTS:
        if kind == "fx_forward":  # a carry index: the forward's roll-down at the rate differential
            accrual = (rates[ccy] - rates["USD"]) / 252.0
            closes[ident] = level * np.cumprod(1.0 + np.concatenate([[0.0], accrual[:-1]]))
            continue
        daily = vol / np.sqrt(252)
        tilt = TREND_TILT.get(ident, 0.06) / 252.0
        noise = rng.normal(0.0, daily, n)
        if kind == "index":
            noise = 0.6 * noise + 0.8 * market * (daily / 0.009) * 0.6
        steps = tilt + noise
        steps[0] = 0.0
        closes[ident] = level * np.exp(np.cumsum(steps))

    if scenario is not None:
        from brackwater_scenarios import SCENARIOS, Market

        changed = Market(dates, closes, usd_per_unit, rates)
        SCENARIOS[scenario].apply(changed)
        dates, closes, usd_per_unit, rates = (
            changed.dates,
            changed.closes,
            changed.usd_per_unit,
            changed.rates,
        )
        n = len(dates)

    with (data / "instruments.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["instrument", "kind", "asset_class", "currency", "funded"])
        for ident, kind, asset_class, ccy, funded, _, _ in INSTRUMENTS:
            writer.writerow([ident, kind, asset_class, ccy, int(funded)])
    missing = 0
    with (data / "prices.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "instrument", "field", "source", "value"])
        for row, day in enumerate(dates):
            for ident, _, _, ccy, _, _, _ in INSTRUMENTS:
                if day in HOLIDAYS.get(ccy, ()):
                    missing += 1
                    continue  # no close published; the legacy model fills it
                writer.writerow(
                    [day.isoformat(), ident, "close", "vendor_a", repr(float(closes[ident][row]))]
                )
    with (data / "fx.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "currency", "usd_per_unit"])
        for row, day in enumerate(dates):
            for ccy in SPOT:
                writer.writerow([day.isoformat(), ccy, repr(float(usd_per_unit[ccy][row]))])
    with (data / "cash_rates.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "currency", "rate"])
        for row, day in enumerate(dates):
            for ccy in CURRENCIES:
                writer.writerow([day.isoformat(), ccy, repr(float(rates[ccy][row]))])
    (config / "portfolios.toml").write_text(PORTFOLIOS)

    # the firm's legacy model, run on the files just written
    from brackwater_msp import run_model  # type: ignore[import-not-found]

    answers: dict[str, object] = {
        "seed": seed,
        "scenario": scenario,
        "dates": n,
        "first_date": dates[0].isoformat(),
        "last_date": dates[-1].isoformat(),
        "missing_closes": missing,
        **run_model(out),
    }
    (out / "known_answers.json").write_text(json.dumps(answers, indent=2, sort_keys=True))
    return answers


def main(argv: list[str]) -> int:
    """Build the estate at ``argv[0]`` with an optional seed."""
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    build(Path(argv[0]), int(argv[1]) if len(argv) > 1 else DEFAULT_SEED)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "legacy"))
    raise SystemExit(main(sys.argv[1:]))
