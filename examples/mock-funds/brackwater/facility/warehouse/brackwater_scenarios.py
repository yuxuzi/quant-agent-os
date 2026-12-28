"""Brackwater's market scenarios: what a book of futures, indices, and FX lives through.

Each scenario changes the generated market (closes, FX, cash rates, and the dates) before the
vendor files are written, so the legacy model and the rebuild both run on the changed market and
every parity check holds or fails on it. This is the fund's side and imports nothing of the
platform.

====================  ============================================================================
``gfc_drawdown``      Indices lose half and commodities 40% over six months, halfway through (2008)
``flash_crash``       Every future and index loses 10% on one day and gains 9% the next (2010)
``vol_spike``         Futures and indices move four times as much over the last 15% (2020)
``fx_depeg``          AUD falls 30% against the dollar in one day and stays there (CHF, 2015)
``negative_rates``    EUR and JPY cash rates are -0.5% throughout (2015 to 2021)
``rate_shock``        USD cash rates rise 3 points in one step, halfway through (2022)
``market_halt``       The Nikkei's close does not move for ten days (an exchange shut)
``commodity_collapse`` Natural gas loses 90% over a month and stays there
``negative_price``    Crude settles below zero for one day (April 2020): a return cannot be taken
``short_history``     Only the last 130 days (six months of a newly launched model)
====================  ============================================================================
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

Series = dict[str, np.ndarray]
SHORT_DAYS = 130
INDICES = ("SPX", "SX5E", "UKX", "NKY")
FUTURES = ("CL", "GC", "HG", "ZC", "NG", "SI")


@dataclass
class Market:
    """The generated market a scenario changes: dates, closes by id, FX and rates by currency."""

    dates: list[dt.date]
    closes: Series
    usd_per_unit: Series
    rates: Series


def _path(values: np.ndarray, start: int, steps: np.ndarray) -> np.ndarray:
    """``values`` with each daily log return from ``start`` moved by ``steps``, compounded on."""
    out = values.copy()
    log = np.log(out)
    moves = np.diff(log, prepend=log[0])
    moves[start : start + steps.size] += steps
    return np.asarray(out[0] * np.exp(np.cumsum(moves)), dtype=float)


def _gfc(m: Market) -> None:
    n, days = len(m.dates), 126
    for ident in INDICES:
        m.closes[ident] = _path(m.closes[ident], n // 2, np.full(days, np.log(0.5) / days))
    for ident in FUTURES:
        m.closes[ident] = _path(m.closes[ident], n // 2, np.full(days, np.log(0.6) / days))


def _flash_crash(m: Market) -> None:
    at = len(m.dates) * 3 // 5
    for ident in (*INDICES, *FUTURES):
        m.closes[ident] = _path(m.closes[ident], at, np.log(np.array([0.90, 1.09])))


def _vol_spike(m: Market) -> None:
    n = len(m.dates)
    start = n - n * 15 // 100
    for ident in (*INDICES, *FUTURES):
        log = np.log(m.closes[ident])
        moves = np.diff(log[start - 1 :])
        m.closes[ident] = _path(m.closes[ident], start, 3.0 * moves)


def _fx_depeg(m: Market) -> None:
    at = len(m.dates) // 2
    m.usd_per_unit["AUD"] = m.usd_per_unit["AUD"].copy()
    m.usd_per_unit["AUD"][at:] *= 0.70


def _negative_rates(m: Market) -> None:
    for ccy in ("EUR", "JPY"):
        m.rates[ccy] = np.full_like(m.rates[ccy], -0.005)


def _rate_shock(m: Market) -> None:
    m.rates["USD"] = m.rates["USD"].copy()
    m.rates["USD"][len(m.dates) // 2 :] += 0.03


def _market_halt(m: Market) -> None:
    at = len(m.dates) // 2
    m.closes["NKY"] = m.closes["NKY"].copy()
    m.closes["NKY"][at : at + 10] = m.closes["NKY"][at - 1]
    m.closes["NKY"][at + 10 :] *= m.closes["NKY"][at - 1] / m.closes["NKY"][at + 10]


def _commodity_collapse(m: Market) -> None:
    m.closes["NG"] = _path(m.closes["NG"], len(m.dates) // 2, np.full(21, np.log(0.1) / 21))


def _negative_price(m: Market) -> None:
    m.closes["CL"] = m.closes["CL"].copy()
    m.closes["CL"][len(m.dates) * 2 // 3] = -37.63


def _short_history(m: Market) -> None:
    m.dates = m.dates[-SHORT_DAYS:]
    for series in (m.closes, m.usd_per_unit, m.rates):
        for key in series:
            series[key] = series[key][-SHORT_DAYS:]


@dataclass(frozen=True)
class Scenario:
    """One scenario: its name, the event it stands for, and how it changes the market."""

    name: str
    story: str
    apply: Callable[[Market], None]


SCENARIOS: dict[str, Scenario] = {
    item.name: item
    for item in (
        Scenario("gfc_drawdown", "indices -50%, commodities -40% over six months", _gfc),
        Scenario("flash_crash", "-10% then +9% in futures and indices", _flash_crash),
        Scenario("vol_spike", "four times the moves over the last 15%", _vol_spike),
        Scenario("fx_depeg", "AUD -30% in a day", _fx_depeg),
        Scenario("negative_rates", "EUR and JPY cash at -0.5%", _negative_rates),
        Scenario("rate_shock", "USD cash +3 points in one step", _rate_shock),
        Scenario("market_halt", "the Nikkei frozen ten days", _market_halt),
        Scenario("commodity_collapse", "natural gas -90% in a month", _commodity_collapse),
        Scenario("negative_price", "crude settles at -37.63", _negative_price),
        Scenario("short_history", "the last 130 days only", _short_history),
    )
}
