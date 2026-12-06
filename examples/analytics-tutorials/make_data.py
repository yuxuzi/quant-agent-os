"""Write the Harwick Vale Capital data the Quant Analytics tutorials use.

Everything here is fictional and generated: the firm, its managers, its stocks, and every number.
The generator is deterministic and needs only numpy, so `uv run python make_data.py` writes the same
files every time; `tests/integration/test_analytics_tutorials.py` checks that the committed files
are what it writes.

    uv run python examples/analytics-tutorials/make_data.py [FOLDER]   # default: ./data beside it

The markets have the shape of 2018 to 2025, with stress where the real episodes were (February
2018, the fourth quarter of 2018, the COVID crash, the 2022 rate shock, March 2023, and the yen
carry unwind of August 2024), so the stress windows in `analyze_risk` have something to find.
"""

from __future__ import annotations

import csv
import datetime as dt
import sys
from pathlib import Path

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]

SEED = 20261206
DAYS_PER_YEAR = 252
START, END = "2018-01-02", "2025-11-29"

# Daily factor returns: annual drift and volatility in calm markets.
FACTORS = ("equity", "rates", "credit", "momentum")
DRIFT = {"equity": 0.21, "rates": 0.035, "credit": 0.04, "momentum": 0.035}
VOL = {"equity": 0.15, "rates": 0.055, "credit": 0.035, "momentum": 0.09}

# Each episode adds a total move to a factor (or an asset) over its window, spread evenly.
EPISODES: list[tuple[str, str, dict[str, float]]] = [
    ("2018-02-01", "2018-02-08", {"equity": -0.09, "momentum": -0.03}),
    ("2018-09-21", "2018-12-24", {"equity": -0.17, "credit": -0.03, "rates": 0.02}),
    ("2020-02-20", "2020-03-23", {"equity": -0.33, "credit": -0.09, "rates": 0.07}),
    ("2020-03-24", "2020-06-08", {"equity": 0.30, "credit": 0.07}),
    (
        "2022-01-03",
        "2022-06-16",
        {"equity": -0.20, "rates": -0.13, "credit": -0.05, "momentum": 0.12},
    ),
    ("2023-03-09", "2023-03-17", {"equity": -0.05, "rates": 0.03, "credit": -0.015}),
    ("2024-08-01", "2024-08-05", {"equity": -0.05, "momentum": -0.06, "japan": -0.13}),
]

# The book's sleeves: loadings on the factors and an annual specific volatility.
ASSETS: dict[str, tuple[dict[str, float], float]] = {
    "us_large": ({"equity": 1.0}, 0.04),
    "us_tech": ({"equity": 1.35, "momentum": 0.35}, 0.16),
    "europe": ({"equity": 0.9}, 0.09),
    "japan": ({"equity": 0.7}, 0.10),
    "em": ({"equity": 1.05}, 0.12),
    "treasuries": ({"rates": 1.0}, 0.01),
    "ig_credit": ({"rates": 0.6, "credit": 0.8}, 0.015),
    "hy_credit": ({"equity": 0.3, "credit": 1.5}, 0.03),
    "gold": ({"rates": 0.3}, 0.14),
    "trend": ({"equity": -0.1, "momentum": 1.0}, 0.06),
}
# Drift a sleeve earns beyond its factors, a year.
SLEEVE_DRIFT = {"gold": 0.07, "trend": 0.03, "em": -0.03, "us_tech": 0.03}
# Today's book: weights of capital, the way the risk system exports them (one row per sleeve).
WEIGHTS = {
    "us_large": 0.20,
    "us_tech": 0.16,
    "europe": 0.08,
    "japan": 0.06,
    "em": 0.05,
    "treasuries": 0.17,
    "ig_credit": 0.12,
    "hy_credit": 0.08,
    "gold": 0.04,
    "trend": 0.04,
}
FEE = 0.015  # management fee a year, taken daily from the flagship
ALPHA = 0.02  # the manager's selection inside the sleeves, a year
ALPHA_VOL = 0.02
BENCHMARK = {
    "us_large": 0.36,
    "europe": 0.12,
    "japan": 0.06,
    "em": 0.06,
    "treasuries": 0.28,
    "ig_credit": 0.12,
}

# The signal study: 50 stocks over five years.
STOCKS = 50
SIGNAL_START = "2021-01-04"


def business_days(start: str, end: str) -> list[dt.date]:
    """Weekdays from start to end, inclusive (the tutorials ignore exchange holidays)."""
    days = np.arange(np.datetime64(start), np.datetime64(end) + np.timedelta64(1, "D"))
    weekdays = days[np.is_busday(days)]
    return [d.astype(object) for d in weekdays]


def write(path: Path, header: list[str], rows: list[list[object]]) -> None:
    """Write a CSV with Unix line endings, so the files are the same on every OS."""
    with path.open("w", newline="", encoding="utf-8") as handle:
        out = csv.writer(handle, lineterminator="\n")
        out.writerow(header)
        out.writerows(rows)


def fmt(value: float) -> str:
    return f"{value:.6f}"


def markets(
    dates: list[dt.date], rng: np.random.Generator
) -> tuple[dict[str, FloatArray], dict[str, FloatArray]]:
    """Daily factor and asset returns with fat-tailed noise and the episodes added."""
    n = len(dates)
    shocks = {name: np.zeros(n) for name in (*FACTORS, *ASSETS)}
    for first, last, moves in EPISODES:
        inside = np.array(
            [dt.date.fromisoformat(first) <= d <= dt.date.fromisoformat(last) for d in dates]
        )
        for name, total in moves.items():
            shocks[name][inside] += (1 + total) ** (1 / inside.sum()) - 1
    # Calm-market volatility clusters: a slow regime multiplies the noise.
    regime = np.exp(
        np.convolve(rng.normal(0, 0.25, n), np.ones(40) / np.sqrt(40), mode="same") * 0.5
    )
    factors = {}
    for name in FACTORS:
        noise = rng.standard_t(8, n) * np.sqrt(6 / 8)  # unit variance, fat tails
        noise -= noise.mean()  # so the drift is the design's, not the seed's
        daily = VOL[name] / np.sqrt(DAYS_PER_YEAR)
        factors[name] = DRIFT[name] / DAYS_PER_YEAR + daily * regime * noise + shocks[name]
    assets = {}
    for name, (loadings, specific) in ASSETS.items():
        noise = rng.standard_t(8, n) * np.sqrt(6 / 8)
        idio = (noise - noise.mean()) * specific / np.sqrt(DAYS_PER_YEAR)
        own = SLEEVE_DRIFT.get(name, 0.0) / DAYS_PER_YEAR
        assets[name] = sum(b * factors[f] for f, b in loadings.items()) + own + idio + shocks[name]
    return factors, assets


def flagship_files(out: Path, rng: np.random.Generator) -> tuple[list[dt.date], FloatArray]:
    """flagship.csv, book_assets.csv, book_factors.csv, book_weights.csv; return the flagship."""
    dates = business_days(START, END)
    factors, assets = markets(dates, rng)
    zero = np.zeros(len(dates))
    book = sum((w * assets[a] for a, w in WEIGHTS.items()), zero)
    selection = ALPHA / DAYS_PER_YEAR + rng.normal(
        0, ALPHA_VOL / np.sqrt(DAYS_PER_YEAR), len(dates)
    )
    flagship = book + selection - FEE / DAYS_PER_YEAR
    benchmark = sum((w * assets[a] for a, w in BENCHMARK.items()), zero)
    iso = [d.isoformat() for d in dates]
    write(
        out / "flagship.csv",
        ["date", "flagship", "benchmark"],
        [[d, fmt(f), fmt(b)] for d, f, b in zip(iso, flagship, benchmark, strict=True)],
    )
    write(
        out / "book_assets.csv",
        ["date", *ASSETS],
        [[d, *(fmt(assets[a][i]) for a in ASSETS)] for i, d in enumerate(iso)],
    )
    write(
        out / "book_factors.csv",
        ["date", *FACTORS],
        [[d, *(fmt(factors[f][i]) for f in FACTORS)] for i, d in enumerate(iso)],
    )
    write(
        out / "book_weights.csv",
        ["sleeve", "weight"],
        [[a, f"{w:.2f}"] for a, w in WEIGHTS.items()],
    )
    return dates, flagship


def month_ends(dates: list[dt.date], daily: FloatArray) -> tuple[list[dt.date], FloatArray]:
    """Compound daily returns into calendar months, dated at each month's last weekday."""
    keys = [(d.year, d.month) for d in dates]
    ends, values = [], []
    start = 0
    for i in range(1, len(keys) + 1):
        if i == len(keys) or keys[i] != keys[start]:
            ends.append(dates[i - 1])
            values.append(np.prod(1 + daily[start:i]) - 1)
            start = i
    return ends, np.array(values)


def manager_files(
    out: Path, rng: np.random.Generator, dates: list[dt.date], flagship: FloatArray
) -> None:
    """Two managers' monthly returns, as they arrive, and the flagship's months to compare.

    Calder Systematic, a trend follower, sends ten years from its administrator's spreadsheet
    export: percent strings, a month restated in a second row, and a month marked n/a. Orrin
    Volatility Partners sells index options; its 30 months look smooth until August 2024.
    """
    ends, monthly = month_ends(dates, flagship)
    write(
        out / "flagship_monthly.csv",
        ["date", "flagship"],
        [[d.isoformat(), fmt(r)] for d, r in zip(ends, monthly, strict=True)],
    )
    # Calder: 2016 to 2025. Trend gains in long sell-offs (Q4 2018, 2022), gives back in rebounds.
    calder_ends = [dt.date(y, m, 1) for y in range(2016, 2026) for m in range(1, 13)][:119]
    calder_ends = [_last_weekday(d) for d in calder_ends]
    calder = rng.normal(0.006, 0.033, len(calder_ends))
    for i, d in enumerate(calder_ends):
        if (d.year, d.month) in {
            (2018, 10),
            (2018, 12),
            (2020, 3),
            (2022, 3),
            (2022, 5),
            (2022, 6),
        }:
            calder[i] += 0.035
        if (d.year, d.month) in {(2020, 4), (2020, 5), (2023, 1), (2024, 8)}:
            calder[i] -= 0.03
    rows: list[list[object]] = []
    for d, r in zip(calder_ends, calder, strict=True):
        cell = f"{100 * r:.2f}%"
        if (d.year, d.month) == (2019, 8):
            cell = "n/a"
        rows.append([d.isoformat(), cell])
        if (d.year, d.month) == (2021, 6):  # the administrator's restatement, filed as a second row
            rows.append([d.isoformat(), f"{100 * (r + 0.0042):.2f}%"])
    write(out / "calder_returns.csv", ["date", "calder"], rows)
    # Orrin: June 2023 to November 2025. Premium every month, and the August 2024 unwind.
    orrin_ends = [
        _last_weekday(dt.date(2023 + (5 + k) // 12, (5 + k) % 12 + 1, 1)) for k in range(30)
    ]
    orrin = 0.0135 + rng.normal(0, 0.0055, len(orrin_ends))
    for i, d in enumerate(orrin_ends):
        if (d.year, d.month) == (2024, 8):
            orrin[i] = -0.071
        if (d.year, d.month) == (2025, 4):
            orrin[i] = -0.024
    write(
        out / "orrin_returns.csv",
        ["date", "orrin"],
        [[d.isoformat(), fmt(r)] for d, r in zip(orrin_ends, orrin, strict=True)],
    )


def _last_weekday(first_of_month: dt.date) -> dt.date:
    """The last weekday of the month that starts on first_of_month."""
    nxt = dt.date(
        first_of_month.year + first_of_month.month // 12, first_of_month.month % 12 + 1, 1
    )
    day = nxt - dt.timedelta(days=1)
    while day.weekday() >= 5:
        day -= dt.timedelta(days=1)
    return day


def signal_files(out: Path, rng: np.random.Generator) -> None:
    """An analyst's daily revision score for 50 stocks, and the stocks' returns.

    The score has a slow part, which predicts the next month's returns, and a fast part, which is
    noise that changes every day. Traded daily, the noise churns the book and costs eat the edge.
    """
    dates = business_days(SIGNAL_START, END)
    n = len(dates)
    names = [f"HV{i:02d}" for i in range(1, STOCKS + 1)]
    slow = np.zeros((n, STOCKS))
    slow[0] = rng.normal(0, 1, STOCKS)
    for t in range(1, n):
        slow[t] = 0.985 * slow[t - 1] + np.sqrt(1 - 0.985**2) * rng.normal(0, 1, STOCKS)
    score = slow + 1.3 * rng.normal(0, 1, (n, STOCKS))
    market = 0.0003 + 0.012 * rng.standard_t(5, n) * np.sqrt(3 / 5)
    beta = rng.uniform(0.7, 1.3, STOCKS)
    edge = np.zeros((n, STOCKS))
    edge[1:] = 0.0003 * slow[:-1]  # the slow part, known at the close, pays over the next bars
    returns = market[:, None] * beta + edge + rng.normal(0, 0.017, (n, STOCKS))
    iso = [d.isoformat() for d in dates]
    write(
        out / "signal_scores.csv",
        ["date", *names],
        [[d, *(f"{v:.4f}" for v in score[i])] for i, d in enumerate(iso)],
    )
    write(
        out / "universe_returns.csv",
        ["date", *names],
        [[d, *(fmt(v) for v in returns[i])] for i, d in enumerate(iso)],
    )


def main(out: Path) -> None:
    """Write every file into out."""
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)
    dates, flagship = flagship_files(out, rng)
    manager_files(out, rng, dates, flagship)
    signal_files(out, rng)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "data")
