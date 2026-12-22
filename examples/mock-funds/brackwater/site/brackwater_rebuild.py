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

from quant_toolbox.data import Table, align_to_calendar
from quant_toolbox.data.model import validate
from quant_toolbox.research import BacktestResult, rebalance_dates, run_backtest
from quant_toolbox.risk import ewma_covariance
from quant_toolbox.strategies import History, Limits, Strategy, StrategyResult, walk_forward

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


def fill_columns(values: FloatArray) -> FloatArray:
    """Carry each column's last close over its own holidays.

    firm code: `align_to_calendar(fill="previous")` fills only a date missing from every column;
    one market's holiday on a date other markets trade stays NaN.
    """
    filled = values.copy()
    for t in range(1, filled.shape[0]):
        gap = np.isnan(filled[t])
        filled[t, gap] = filled[t - 1, gap]
    return filled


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
    aligned = align_to_calendar(Table(days, ids, raw), fill="previous")
    local = fill_columns(aligned.values)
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


# firm code: the toolbox has sample (inside volatility_contributions) and EWMA covariance, but no
# blend of estimators and no shrinkage target, so both are written here.
def shrink_to_constant_correlation(covariance: FloatArray, intensity: float) -> FloatArray:
    """Shrink toward the matrix with the same variances and the mean off-diagonal correlation."""
    vol = np.sqrt(np.diag(covariance))
    correlation = covariance / np.outer(vol, vol)
    n = len(vol)
    mean = (correlation.sum() - n) / (n * (n - 1))
    target = mean * np.outer(vol, vol)
    np.fill_diagonal(target, vol**2)
    shrunk: FloatArray = (1.0 - intensity) * covariance + intensity * target
    return shrunk


def weekly_levels(levels: FloatArray, dates: list[dt.date]) -> FloatArray:
    """The levels on the last date of each week, as `rebalance_dates` flags them."""
    flags = rebalance_dates(dates, "W")
    picked: FloatArray = levels[flags]
    return picked


def blended_covariance(estate: Estate, usd: FloatArray) -> FloatArray:
    """The model's covariance: weekly sample (x 52) blended with daily EWMA (x 252), shrunk."""
    spec = estate.config["covariance"]
    levels = np.cumprod(1.0 + usd, axis=0)
    weekly = weekly_levels(levels, estate.dates)
    weekly_returns = weekly[1:] / weekly[:-1] - 1.0
    sample = np.cov(weekly_returns, rowvar=False, ddof=1) * 52
    ewma = ewma_covariance(usd[1:], 252, halflife=spec["halflife_days"])
    a = spec["blend_weekly_sample"]
    return shrink_to_constant_correlation(
        a * sample + (1.0 - a) * ewma, spec["shrink_to_constant_correlation"]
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


def trend_rule(history: History, risk_target: float, gross_cap: float) -> FloatArray:
    """sign(mom 21) + sign(mom 63) + sign(mom 126) on local log prices, over 3 x vol, scaled."""
    logpx = np.log(np.asarray(history.extra["local_price"]))
    signal = sum(np.sign(logpx[-1] - logpx[-1 - k]) for k in (21, 63, 126))
    covariance = _sleeve_covariance(history)
    raw = np.asarray(signal) / 3.0 / np.sqrt(np.diag(covariance))
    return _scale_to_risk(raw, covariance, risk_target, gross_cap)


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
            params={"risk_target": trend["risk_target"], "gross_cap": trend["gross_cap"]},
            limits=Limits(long_only=False, gross=trend["gross_cap"]),
            convention="mean sign of 21/63/126-day momentum over volatility, scaled to target",
            warmup=trend["warmup"],  # one more than the legacy model's: see finding on row 0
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
    with_cash: bool = False,
    cost_bps: float | None = None,
) -> StrategyResult:
    """`walk_forward` on the sleeve's USD returns, with the legacy schedule and lag.

    ``with_cash`` adds the USD cash return as one more column held at one minus the funded weight,
    the nearest the weights backtest comes to the legacy model's cash line.
    """
    spec = estate.config["sleeve"][sleeve]
    cols = [estate.ids.index(i) for i in spec["universe"]]
    strategy = strategies(estate.config)[sleeve]
    bars = usd[1:, cols]
    diff = np.column_stack([estate.rates[estate.currency[j]] - estate.rates["USD"] for j in cols])[
        1:
    ]
    extra: dict[str, Any] = {"rate_diff": diff, "local_price": estate.local[1:, cols]}
    assets = list(spec["universe"])
    if with_cash:  # firm code: cash as an asset the rule must remember to hold
        funded = estate.funded[cols]
        cash = (estate.rates["USD"][:-1] / 252.0)[:, None]
        bars = np.hstack([bars, cash])
        assets.append("USD_CASH")
        inner = strategy.rule

        def with_cash_rule(history: History, **params: Any) -> FloatArray:
            cut = History(
                returns=np.asarray(history.returns)[:, :-1],
                prices=np.asarray(history.prices)[:, :-1],
                assets=history.assets[:-1],
                held=np.asarray(history.held)[:-1],
                dates=history.dates,
                extra=history.extra,
            )
            weights = inner(cut, **params)
            return np.append(weights, 1.0 - float(weights[funded].sum()))

        strategy = Strategy(
            name=strategy.name,
            version=strategy.version,
            rule=with_cash_rule,
            params=dict(strategy.params),
            limits=Limits(long_only=False),  # the cash column breaks the gross limit
            convention=strategy.convention,
            warmup=strategy.warmup,
            cost_bps=strategy.cost_bps,
        )
    return walk_forward(
        strategy,
        bars,
        dates=estate.dates[1:],
        assets=assets,
        rebalance=decision_flags(estate, sleeve),
        cost_bps=cost_bps,
        lag=int(spec.get("lag", 1)),
        extra=extra,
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
    level: FloatArray = np.cumprod(1.0 + (result.net if net else result.gross))
    return level


def overlay(estate: Estate, sleeve: str, result: StrategyResult) -> dict[str, FloatArray]:
    """The legacy lines a weights backtest leaves out, computed from what it held and traded.

    firm code: cash on the unfunded balance (with the financing spread when it is negative), the
    positioning fee on gross notional, and the turnover fee per unit of traded notional, per asset
    class (``walk_forward`` takes one rate, charged per unit of one-way turnover).
    """
    spec = estate.config["sleeve"][sleeve]
    cols = [estate.ids.index(i) for i in spec["universe"]]
    fees = estate.config["fees"]
    classes = [estate.asset_class[j] for j in cols]
    turnover_rate = np.array([fees["turnover_bps"][c] for c in classes]) / 1e4
    positioning = np.array([fees["positioning_bps_per_year"][c] for c in classes]) / 1e4 / 252
    held = result.backtest.held  # one row per price row; row b is the book over bar b
    funded = estate.funded[cols]
    cash_weight = 1.0 - held[:, funded].sum(axis=1)
    rate = np.r_[0.0, estate.rates["USD"][:-1]]
    rate = rate + np.where(cash_weight < 0, estate.config["run"]["financing_spread"], 0.0)
    cash = np.where(np.arange(len(rate)) > 0, cash_weight * rate / 252, 0.0)
    trades = np.abs(np.diff(held, axis=0, prepend=held[:1]))
    # the trade into row b happened at the close before it, from the drifted book
    drifted = np.zeros_like(held)
    usd = returns(estate)["usd"][:, cols]
    for b in range(1, held.shape[0]):
        growth = 1.0 + result.backtest.gross[b - 1] if b > 1 else 1.0
        drifted[b] = held[b - 1] * (1.0 + usd[b - 1]) / growth if b > 1 else 0.0
    trades = np.abs(held - drifted)
    trades[result.backtest.turnover == 0.0] = 0.0
    return {
        "cash": cash,
        "positioning_fee": -(np.abs(held) @ positioning),
        "turnover_fee": -(trades @ turnover_rate),
    }


def composite_nav(estate: Estate, sleeve: str, result: StrategyResult) -> FloatArray:
    """The sleeve's NAV: the backtest's gross return plus the overlay's lines."""
    lines = overlay(estate, sleeve, result)
    total = result.backtest.gross + sum(lines.values())
    level: FloatArray = np.cumprod(1.0 + total)
    return level
