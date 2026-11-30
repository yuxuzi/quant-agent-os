"""Build Merrow Partners' fictional estate: a SQLite database (the PostgreSQL stand-in) and the
known answers the tests check. Deterministic: a fixed seed, stdlib and numpy only.

Usage: python build_merrow.py <out_dir>

The database holds the six standard tables of decision 0037 (securities, prices, returns, holdings,
measures, reference). Holdings are start-of-day positions as fractions of pod NAV; a pod's return on
a day is its positions' weighted sum of that day's stock returns (no cash, no costs).
"""

from __future__ import annotations

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

import numpy as np

SEED = 20261130
NAMES = 400
DAYS = 250
START = "2026-01-02"
POSITIONS = 60
PODS = 8
SECTORS = ("Technology", "Financials", "Health Care", "Energy", "Industrials")
SHOCK_SECTOR = 3  # Energy
SHOCK_DAYS = slice(149, 175)  # a 26-day sector slump that pod 7 is long into
SHOCK_PER_DAY = -0.02
SHOCK_POD = 6  # pod_07, zero-based
AS_OF = 199  # the check day, zero-based
WINDOW = 60  # trailing window for beta and Sharpe
STOP = -0.05
ANNUAL = 250
DDL = """
CREATE TABLE securities (instrument TEXT NOT NULL, valid_from TEXT NOT NULL, valid_to TEXT,
    ticker TEXT, asset_class TEXT, currency TEXT, sector TEXT,
    PRIMARY KEY (instrument, valid_from));
CREATE TABLE prices (instrument TEXT NOT NULL, date TEXT NOT NULL, field TEXT NOT NULL,
    source TEXT NOT NULL, value REAL NOT NULL, PRIMARY KEY (instrument, date, field, source));
CREATE TABLE returns (entity TEXT NOT NULL, date TEXT NOT NULL, as_of TEXT NOT NULL,
    value REAL NOT NULL, frequency TEXT, basis TEXT, currency TEXT,
    PRIMARY KEY (entity, date, as_of));
CREATE TABLE holdings (book TEXT NOT NULL, instrument TEXT NOT NULL, date TEXT NOT NULL,
    quantity REAL NOT NULL, market_value REAL, weight REAL,
    PRIMARY KEY (book, instrument, date));
CREATE TABLE measures (entity TEXT NOT NULL, date TEXT NOT NULL, measure TEXT NOT NULL,
    model TEXT NOT NULL, as_of TEXT NOT NULL, value REAL NOT NULL,
    PRIMARY KEY (entity, date, measure, model, as_of));
CREATE TABLE reference (kind TEXT NOT NULL, name TEXT NOT NULL, date TEXT NOT NULL, value REAL,
    PRIMARY KEY (kind, name, date));
"""


def pod_name(index: int) -> str:
    """Return the book id of pod ``index`` (zero-based): pod_01 to pod_08."""
    return f"pod_{index + 1:02d}"


def _dates() -> list[str]:
    days = np.busday_offset(np.datetime64(START), np.arange(DAYS), roll="forward")
    return [str(day) for day in np.datetime_as_string(days, unit="D")]


def _simulate(rng: np.random.Generator) -> dict[str, Any]:
    """Return the market, sector, and stock returns, with the planted sector slump."""
    names = [f"MRW{i + 1:03d}" for i in range(NAMES)]
    sector_of = rng.permutation(np.arange(NAMES) % len(SECTORS))
    beta = rng.uniform(0.6, 1.4, NAMES)
    idio = rng.uniform(0.012, 0.025, NAMES)
    market = rng.normal(0.0003, 0.009, DAYS)
    sectors = rng.normal(0.0, 0.005, (len(SECTORS), DAYS))
    sectors[SHOCK_SECTOR, SHOCK_DAYS] += SHOCK_PER_DAY
    noise = rng.normal(0.0, 1.0, (DAYS, NAMES)) * idio
    stock = beta * market[:, None] + sectors[sector_of, :].T + noise
    return {
        "names": names,
        "sector_of": sector_of,
        "beta": beta,
        "market": market,
        "sectors": sectors,
        "stock": stock,
    }


def _books(rng: np.random.Generator, sector_of: np.ndarray) -> list[dict[str, Any]]:
    """Return each pod's targets and its start-of-day weights, one row per day, as dense arrays."""
    books = []
    for pod in range(PODS):
        if pod == SHOCK_POD:
            # Long the energy names, short a random set: this pod loses in the slump.
            energy = np.flatnonzero(sector_of == SHOCK_SECTOR)
            longs = rng.choice(energy, 40, replace=False)
            rest = np.setdiff1d(np.arange(NAMES), longs)
            shorts = rng.choice(rest, POSITIONS - 40, replace=False)
            gross, net = 1.6, 0.35
        else:
            picks = rng.choice(NAMES, POSITIONS, replace=False)
            half = POSITIONS // 2
            longs, shorts = picks[:half], picks[half:]
            gross = float(rng.uniform(1.4, 1.9))
            net = float(rng.uniform(-0.1, 0.25))
        held = np.concatenate([longs, shorts])
        legs = np.concatenate([np.ones(len(longs)), -np.ones(len(shorts))])
        base = rng.uniform(0.5, 1.5, len(held))
        target = np.where(legs > 0, base / base[legs > 0].sum() * (gross + net) / 2, 0.0)
        target = np.where(legs < 0, -base / base[legs < 0].sum() * (gross - net) / 2, target)
        weights = np.zeros((DAYS, NAMES))
        current = np.zeros(NAMES)
        current[held] = target
        for day in range(DAYS):
            if day:
                drift = rng.normal(0.0, 0.002, len(held))
                moved = np.zeros(NAMES)
                moved[held] = np.where(legs > 0, np.maximum(current[held] + drift, 0.0), 0.0)
                moved[held] += np.where(legs < 0, np.minimum(current[held] + drift, 0.0), 0.0)
                longs_sum = moved[held][legs > 0].sum()
                shorts_sum = -moved[held][legs < 0].sum()
                moved[held] = np.where(
                    legs > 0, moved[held] * (gross + net) / 2 / longs_sum, moved[held]
                )
                moved[held] = np.where(
                    legs < 0, moved[held] * (gross - net) / 2 / shorts_sum, moved[held]
                )
                current = moved
            weights[day] = current
        books.append({"gross": gross, "net": net, "weights": weights})
    return books


def _sharpe(returns: np.ndarray) -> float:
    """Annualised mean over sample standard deviation (n-1), zero risk-free rate."""
    return float(returns.mean() / returns.std(ddof=1) * np.sqrt(ANNUAL))


def _known(sim: dict[str, Any], books: list[dict[str, Any]], dates: list[str]) -> dict[str, Any]:
    """Compute the planted truths with plain numpy, not with the tools."""
    stock, market = sim["stock"], sim["market"]
    pod_returns = np.array([(b["weights"] * stock).sum(axis=1) for b in books])
    day = AS_OF
    shock = books[SHOCK_POD]["weights"][day]
    window = slice(day - WINDOW + 1, day + 1)
    slope = np.cov(pod_returns[SHOCK_POD, window], market[window], ddof=0)
    wealth = np.cumprod(1.0 + pod_returns[SHOCK_POD])
    peak = np.maximum.accumulate(np.r_[1.0, wealth])[1:]
    current_dd = wealth / peak - 1.0
    breach = np.flatnonzero(current_dd <= STOP)
    sharpes = np.array([_sharpe(pod_returns[p, window]) for p in range(PODS)])
    positive = np.maximum(sharpes, 0.0)
    allocation = positive / positive.sum()
    net_firm = books[0]["weights"][day].copy()
    for b in books[1:]:
        net_firm += b["weights"][day]
    gross_each = sum(np.abs(b["weights"][day]).sum() for b in books)
    gross_netted = np.abs(
        np.sum([b["weights"][day] for b in books], axis=0)
    ).sum()  # names netted across pods
    return {
        "as_of": dates[day],
        "window_days": WINDOW,
        "pod_07": {
            "gross": float(np.abs(shock).sum()),
            "net": float(shock.sum()),
            "ex_ante_beta": float((shock * sim["beta"]).sum()),
            "realised_beta": float(slope[0, 1] / slope[1, 1]),
            "drawdown": float(current_dd[day]),
            "stop_breach_index": int(breach[0]) if breach.size else -1,
            "stop_breach_date": dates[int(breach[0])] if breach.size else None,
        },
        "allocation": {f"pod_{i + 1:02d}": float(w) for i, w in enumerate(allocation)},
        "sharpe": {f"pod_{i + 1:02d}": float(s) for i, s in enumerate(sharpes)},
        "firm": {
            "gross_sum_of_pods": float(gross_each),
            "gross_netted": float(gross_netted),
            "netting_offset": float(gross_each - gross_netted),
            "net": float(net_firm.sum()),
        },
    }


def build(out: Path) -> dict[str, Any]:
    """Write ``estate.sqlite`` and ``known_answers.json`` under ``out``; return the answers."""
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)
    dates = _dates()
    sim = _simulate(rng)
    books = _books(rng, sim["sector_of"])
    pod_returns = np.array([(b["weights"] * sim["stock"]).sum(axis=1) for b in books])
    path = out / "estate.sqlite"
    path.unlink(missing_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.executescript(DDL)
        db.executemany(
            "INSERT INTO securities VALUES (?, ?, NULL, ?, 'equity', 'USD', ?)",
            [
                (name, START, name, SECTORS[int(s)])
                for name, s in zip(sim["names"], sim["sector_of"], strict=True)
            ],
        )
        db.executemany(
            "INSERT INTO measures VALUES (?, ?, 'beta', 'generator', ?, ?)",
            [(n, START, START, float(b)) for n, b in zip(sim["names"], sim["beta"], strict=True)],
        )
        db.executemany(
            "INSERT INTO prices VALUES (?, ?, 'ret', 'pricing', ?)",
            [
                (name, dates[t], float(sim["stock"][t, i]))
                for i, name in enumerate(sim["names"])
                for t in range(DAYS)
            ],
        )
        factor_names = ["MKT", *[f"SEC_{s.upper().replace(' ', '_')}" for s in SECTORS]]
        factor_values = np.vstack([sim["market"], sim["sectors"]])
        db.executemany(
            "INSERT INTO returns VALUES (?, ?, ?, ?, 'D', 'factor', 'USD')",
            [
                (name, dates[t], dates[t], float(factor_values[f, t]))
                for f, name in enumerate(factor_names)
                for t in range(DAYS)
            ],
        )
        for p, book in enumerate(books):
            db.executemany(
                "INSERT INTO returns VALUES (?, ?, ?, ?, 'D', 'net', 'USD')",
                [(pod_name(p), dates[t], dates[t], float(pod_returns[p, t])) for t in range(DAYS)],
            )
            rows = []
            for t in range(DAYS):
                for i in np.flatnonzero(book["weights"][t]):
                    w = float(book["weights"][t, i])
                    rows.append((pod_name(p), sim["names"][i], dates[t], w * 1e6, None, w))
            db.executemany("INSERT INTO holdings VALUES (?, ?, ?, ?, ?, ?)", rows)
        db.executemany(
            "INSERT INTO reference VALUES ('calendar', 'XNYS-fictional', ?, NULL)",
            [(d,) for d in dates],
        )
        db.execute("CREATE INDEX holdings_by_date ON holdings (book, date)")
        db.execute("CREATE INDEX prices_by_field ON prices (field, source, date)")
        db.commit()
    answers = _known(sim, books, dates)
    (out / "known_answers.json").write_text(json.dumps(answers, indent=2) + "\n")
    return answers


if __name__ == "__main__":
    build(Path(sys.argv[1]))
    print(f"wrote {Path(sys.argv[1]) / 'estate.sqlite'}")
