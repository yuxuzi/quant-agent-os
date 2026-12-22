"""Brackwater's model rebuilt on Quant Toolbox 1.1, step by step, in its rebuild plan's order:
data contracts, then returns and covariance, then a deterministic sleeve backtest, then strategies,
the nested total, and attribution. Each step returns what the tests compare with the legacy
model's approved reference run.

What the toolbox does not offer is written here, marked ``# firm code:``, so the lines it takes
are countable. No platform import: this is the firm's own code (decision 0044).
"""

from __future__ import annotations

import csv
import datetime as dt
import math
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from quant_strategies import History, Limits, Strategy, StrategyResult, walk_forward
from quant_toolbox.data import Table, align_to_calendar
from quant_toolbox.data.model import validate
from quant_toolbox.research import BacktestResult, rebalance_dates, run_backtest
from quant_toolbox.risk import (
    blend_covariance,
    ewma_covariance,
    sample_covariance,
    shrink_covariance,
)

FloatArray = np.ndarray[Any, np.dtype[np.float64]]
LEGACY_WARMUP = 63


@dataclass(frozen=True)
class Estate:
    """The vendor files as aligned arrays: one row per weekday, one column per instrument."""

    dates: list[dt.date]
    ids: list[str]
    currency: list[str]
    asset_class: list[str]
    funded: np.ndarray[Any, np.dtype[np.bool_]]
    local: FloatArray  # local-currency closes, filled forward
    usd_per_unit: dict[str, FloatArray]
    rates: dict[str, FloatArray]
    config: dict[str, Any]
    price_rows: list[dict[str, str]]


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def load_estate(root: Path) -> Estate:
    """Read the files, and align prices to the weekday calendar, carrying the last close forward."""
    instruments = _rows(root / "data" / "instruments.csv")
    ids = [row["instrument"] for row in instruments]
    price_rows = _rows(root / "data" / "prices.csv")
    by_date: dict[dt.date, dict[str, float]] = {}
    for row in price_rows:
        by_date.setdefault(dt.date.fromisoformat(row["date"]), {})[row["instrument"]] = float(
            row["value"]
        )
    days = sorted(by_date)
    raw = np.array([[by_date[day].get(i, np.nan) for i in ids] for day in days])
    aligned = align_to_calendar(Table(days, ids, raw), fill="each")
    local = aligned.values
    fx: dict[str, dict[dt.date, float]] = {}
    for row in _rows(root / "data" / "fx.csv"):
        fx.setdefault(row["currency"], {})[dt.date.fromisoformat(row["date"])] = float(
            row["usd_per_unit"]
        )
    dates = sorted(next(iter(fx.values())))
    if aligned.dates != dates:  # firm code: a price table shorter than the FX dates
        raise ValueError(f"prices cover {aligned.dates[0]}..{aligned.dates[-1]}, not the FX dates")
    rates: dict[str, dict[dt.date, float]] = {}
    for row in _rows(root / "data" / "cash_rates.csv"):
        rates.setdefault(row["currency"], {})[dt.date.fromisoformat(row["date"])] = float(
            row["rate"]
        )
    usd_per_unit = {c: np.array([v[d] for d in dates]) for c, v in fx.items()}
    usd_per_unit["USD"] = np.ones(len(dates))
    return Estate(
        dates=dates,
        ids=ids,
        currency=[row["currency"] for row in instruments],
        asset_class=[row["asset_class"] for row in instruments],
        funded=np.array([row["funded"] == "1" for row in instruments]),
        local=local,
        usd_per_unit=usd_per_unit,
        rates={c: np.array([v[d] for d in dates]) for c, v in rates.items()},
        config=tomllib.loads((root / "config" / "portfolios.toml").read_text()),
        price_rows=price_rows,
    )


def contract_problems(estate: Estate) -> dict[str, list[str]]:
    """Map the vendor files into the standard tables and return each table's problems."""
    prices = {
        key: [row[key] for row in estate.price_rows]
        for key in ("instrument", "date", "field", "source")
    }
    prices_value = [float(row["value"]) for row in estate.price_rows]
    securities: dict[str, list[Any]] = {
        "instrument": estate.ids,
        "valid_from": [estate.dates[0].isoformat()] * len(estate.ids),
        "asset_class": estate.asset_class,
        "currency": estate.currency,
        "funded": [str(bool(f)) for f in estate.funded],  # no such column in the standard table
    }
    # firm code: FX has no table of its own; each rate goes in `prices` as an instrument.
    fx_rows = [
        (f"{c}USD", day.isoformat(), float(values[t]))
        for c, values in estate.usd_per_unit.items()
        if c != "USD"
        for t, day in enumerate(estate.dates)
    ]
    fx: dict[str, list[Any]] = {
        "instrument": [r[0] for r in fx_rows],
        "date": [r[1] for r in fx_rows],
        "field": ["usd_per_unit"] * len(fx_rows),
        "source": ["vendor_a"] * len(fx_rows),
        "value": [r[2] for r in fx_rows],
    }
    return {
        "prices": validate("prices", {**prices, "value": prices_value}),
        "securities": validate("securities", securities),
        "fx_as_prices": validate("prices", fx),
    }


def returns(estate: Estate) -> dict[str, FloatArray]:
    """Per-bar local, FX, and USD returns; row 0 is the first date and holds zeros."""
    local = np.vstack([np.zeros(len(estate.ids)), estate.local[1:] / estate.local[:-1] - 1.0])
    fx_levels = np.column_stack([estate.usd_per_unit[c] for c in estate.currency])
    fx = np.vstack([np.zeros(len(estate.ids)), fx_levels[1:] / fx_levels[:-1] - 1.0])
    return {"local": local, "fx": fx, "usd": (1.0 + local) * (1.0 + fx) - 1.0}


def weekly_levels(levels: FloatArray, dates: list[dt.date]) -> FloatArray:
    """The levels on the last date of each week, as `rebalance_dates` flags them."""
    flags = rebalance_dates(dates, "W")
    picked: FloatArray = levels[flags]
    return picked


def blended_covariance(estate: Estate, usd: FloatArray) -> FloatArray:
    """The model's covariance: weekly sample (x 52) blended with daily EWMA (x 252), shrunk."""
    spec = estate.config["covariance"]
    levels = np.asarray(np.cumprod(1.0 + usd, axis=0), dtype=np.float64)
    weekly = weekly_levels(levels, estate.dates)
    weekly_returns = weekly[1:] / weekly[:-1] - 1.0
    sample = sample_covariance(weekly_returns, 52)
    ewma = ewma_covariance(usd[1:], 252, halflife=spec["halflife_days"])
    a = spec["blend_weekly_sample"]
    blended = blend_covariance([sample, ewma], [a, 1.0 - a])
    return shrink_covariance(
        blended, "constant_correlation", intensity=spec["shrink_to_constant_correlation"]
    )


# Strategies, registered explicitly: the trend sleeve's configured expression is this function.
def _scale_to_risk(
    raw: FloatArray, covariance: FloatArray, target: float, cap: float
) -> FloatArray:
    vol = math.sqrt(max(float(raw @ covariance @ raw), 0.0))
    if vol == 0.0:
        return raw * 0.0
    weights = raw * target / vol
    gross = float(np.abs(weights).sum())
    scaled: FloatArray = weights * cap / gross if gross > cap else weights
    return scaled


def _sleeve_covariance(history: History) -> FloatArray:
    return ewma_covariance(np.asarray(history.returns), 252, halflife=63)


def carry_rule(history: History, risk_target: float, gross_cap: float) -> FloatArray:
    """Long the high-rate currencies, short the low, scaled to the risk target."""
    diff = np.asarray(history.extra["rate_diff"])[-1]
    raw = diff - diff.mean()
    raw = raw / np.abs(raw).sum()
    return _scale_to_risk(raw, _sleeve_covariance(history), risk_target, gross_cap)


def trend_rule(
    history: History, risk_target: float, gross_cap: float, band: float | None = None
) -> FloatArray | None:
    """sign(mom 21) + sign(mom 63) + sign(mom 126) on local log prices, over 3 x vol, scaled.

    The legacy model decides a target at one close and trades it at the next, only when the
    drifted book's tracking error against the target exceeds the band. This rule is called at the
    trade close (lag 0). Its target is the one the legacy model decides at the close before, from
    the prices and returns up to that close, and the band is checked here on `History.drifted`.
    None keeps the drifted book.
    """
    logpx = np.log(np.asarray(history.extra["local_price"]))  # dates up to the close before
    returns = np.asarray(history.returns)[:-1]  # the returns up to that same close
    signal = sum(np.sign(logpx[-1] - logpx[-1 - k]) for k in (21, 63, 126))
    covariance = ewma_covariance(returns, 252, halflife=63)
    raw = np.asarray(signal) / 3.0 / np.sqrt(np.diag(covariance))
    target = _scale_to_risk(raw, covariance, risk_target, gross_cap)
    if band is not None and history.held.any():  # the first trade is always made
        assert history.drifted is not None  # History fills it with zeros when not given
        diff = history.drifted - target
        if float(np.sqrt(max(float(diff @ covariance @ diff), 0.0))) <= band:
            return None
    return target


def inverse_vol_rule(history: History) -> FloatArray:
    """Weights in proportion to 1 / EWMA volatility, summing to one."""
    inverse = 1.0 / np.sqrt(np.diag(_sleeve_covariance(history)))
    weights: FloatArray = inverse / inverse.sum()
    return weights


def strategies(config: Mapping[str, Any]) -> dict[str, Strategy]:
    """The sleeves' strategies, named and versioned; nothing is evaluated from configuration."""
    fx, trend = config["sleeve"]["fx_carry"], config["sleeve"]["cmdty_trend"]
    return {
        "fx_carry": Strategy(
            name="fx_carry",
            version="1",
            rule=carry_rule,
            params={"risk_target": fx["risk_target"], "gross_cap": fx["gross_cap"]},
            limits=Limits(long_only=False, gross=fx["gross_cap"]),
            convention="rate differential, demeaned, scaled to the risk target on a 63-day EWMA",
            warmup=LEGACY_WARMUP - 1,
            cost_bps=config["fees"]["turnover_bps"]["fx"],
        ),
        "cmdty_trend": Strategy(
            name="cmdty_trend",
            version="1",
            rule=trend_rule,
            params={
                "risk_target": trend["risk_target"],
                "gross_cap": trend["gross_cap"],
                "band": trend.get("tracking_error_band"),
            },
            limits=Limits(long_only=False, gross=trend["gross_cap"]),
            convention="mean sign of 21/63/126-day momentum over volatility, scaled to target",
            warmup=trend["warmup"],  # the legacy first decision close; see trend_rule
            cost_bps=config["fees"]["turnover_bps"]["commodity"],
        ),
        "eq_rp": Strategy(
            name="eq_rp",
            version="1",
            rule=inverse_vol_rule,
            params={},
            limits=Limits(long_only=True, gross=1.0 + 1e-9),
            convention="inverse 63-day EWMA volatility, fully invested",
            warmup=LEGACY_WARMUP - 1,
            cost_bps=config["fees"]["turnover_bps"]["equity"],
        ),
    }


def decision_flags(estate: Estate, sleeve: str) -> np.ndarray[Any, np.dtype[np.bool_]]:
    """One flag per returns bar (dates[1:]): the legacy model's decision closes, shifted one row."""
    mode = estate.config["sleeve"][sleeve]["rebalance"]
    if mode == "tracking_error":
        return np.ones(len(estate.dates) - 1, dtype=bool)
    flags = rebalance_dates(estate.dates, "W" if mode == "weekly" else "M")
    return flags[1:]


def run_sleeve(
    estate: Estate,
    sleeve: str,
    usd: FloatArray,
    *,
    cost_bps: float | FloatArray | None = None,
    financed: bool = True,
) -> StrategyResult:
    """`walk_forward` on the sleeve's USD returns, with the legacy schedule, cash, and fees.

    The turnover cost is per unit of traded notional in the legacy model, so the default rate is
    twice the one-way rate per asset. ``financed=False`` leaves out cash, financing, and holding.
    A tracking-error sleeve runs at lag 0: its rule decides at the trade close (see `trend_rule`).
    """
    spec = estate.config["sleeve"][sleeve]
    cols = [estate.ids.index(i) for i in spec["universe"]]
    fees = estate.config["fees"]
    classes = [estate.asset_class[j] for j in cols]
    strategy = strategies(estate.config)[sleeve]
    if cost_bps is None:
        cost_bps = 2.0 * np.array([fees["turnover_bps"][c] for c in classes])
    bars = usd[1:, cols]
    diff = np.column_stack([estate.rates[estate.currency[j]] - estate.rates["USD"] for j in cols])[
        1:
    ]
    # local_price is the close before each bar: a tracking-error rule needs the prices of its own
    # decision close, which is the close the bar starts from.
    extra: dict[str, Any] = {"rate_diff": diff, "local_price": estate.local[:-1, cols]}
    keywords: dict[str, Any] = {}
    if financed:
        keywords = {
            "cash_return": estate.rates["USD"][:-1] / 252.0,
            "funded": estate.funded[cols],
            "financing_spread": estate.config["run"]["financing_spread"] / 252.0,
            "holding_bps": np.array([fees["positioning_bps_per_year"][c] for c in classes]),
            "periods_per_year": 252,
        }
    tracking = spec["rebalance"] == "tracking_error"
    return walk_forward(
        strategy,
        bars,
        dates=estate.dates[1:],
        assets=list(spec["universe"]),
        rebalance=decision_flags(estate, sleeve),
        cost_bps=cost_bps,
        lag=0 if tracking else int(spec.get("lag", 1)),
        extra=extra,
        **keywords,
    )


def nest_sleeves(navs: Mapping[str, FloatArray], estate: Estate) -> BacktestResult:
    """The total as a backtest over the sleeves' NAVs: policy weights, month ends, lag 0."""
    policy = estate.config["total"]["children"]
    names = list(policy)
    levels = np.column_stack([navs[k] for k in names])
    weights = np.tile([policy[k] for k in names], (levels.shape[0], 1))
    flags = rebalance_dates(estate.dates, "M")
    return run_backtest(levels, weights, cost_bps=0.0, lag=0, rebalance_on=flags)


def nav(result: BacktestResult, *, net: bool = True) -> FloatArray:
    """NAV from a backtest's per-bar returns, starting at 1."""
    level: FloatArray = np.asarray(
        np.cumprod(1.0 + (result.net if net else result.gross)), dtype=np.float64
    )
    return level
