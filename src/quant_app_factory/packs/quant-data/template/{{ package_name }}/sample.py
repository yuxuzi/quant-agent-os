"""Synthetic prices with planted problems, from a fixed seed, so the project's tests and demo agree.

The planted problems, in data/sample/prices.csv: BBB is blank on one day (missing), CCC is 0 on
another (a vendor's blank written as zero), DDD is ten times its price on a third day (an outlier),
and one row is repeated exactly (a cleaning fix removes it). ``planted=False`` gives the same prices
with none of them: the clean sample, which the tests use for the exit code 0 case. A broken sample
(``broken_rows``) has the same figures under a first column of text, which no date reading accepts.
"""

from __future__ import annotations

import csv
import datetime as dt
import random
from pathlib import Path

SEED = 20261213
ASSETS = ("AAA", "BBB", "CCC", "DDD")
DAYS = 80
MISSING_DAY = (2, "BBB")
ZERO_DAY = (30, "CCC")
OUTLIER_DAY = (45, "DDD")
REPEATED_DAY = 60
SAMPLE = Path("data") / "sample" / "prices.csv"


def sample_rows(seed: int = SEED, *, planted: bool = True) -> list[list[str]]:
    """Return the sample as CSV rows: a header, then one row per business day."""
    generator = random.Random(seed)
    prices = {asset: 100.0 for asset in ASSETS}
    rows: list[list[str]] = [["date", *ASSETS]]
    day = dt.date(2026, 1, 5)
    for index in range(DAYS):
        while day.weekday() >= 5:
            day += dt.timedelta(days=1)
        cells = []
        for asset in ASSETS:
            prices[asset] *= 1 + generator.gauss(0.0, 0.01)
            value = round(prices[asset], 2)
            if not planted:
                cells.append(f"{value:.2f}")
            elif (index, asset) == MISSING_DAY:
                cells.append("")
            elif (index, asset) == ZERO_DAY:
                cells.append("0.00")
            elif (index, asset) == OUTLIER_DAY:
                cells.append(f"{value * 10:.2f}")
            else:
                cells.append(f"{value:.2f}")
        row = [day.isoformat(), *cells]
        rows.append(row)
        if planted and index == REPEATED_DAY:
            rows.append(list(row))
        day += dt.timedelta(days=1)
    return rows


def broken_rows(seed: int = SEED) -> list[list[str]]:
    """The sample with its first column as text (tickers, not dates), which no reading takes."""
    rows = sample_rows(seed)
    rows[0][0] = "security"
    for number, row in enumerate(rows[1:], start=1):
        row[0] = f"SEC{number:03d}"
    return rows


def write_rows(rows: list[list[str]], path: Path) -> Path:
    """Write ``rows`` as CSV to ``path``, creating its folder; the same bytes for the same rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        csv.writer(handle, lineterminator="\n").writerows(rows)
    return path


PAIR_OURS = Path("data") / "sample" / "pair_ours.csv"
PAIR_VENDOR = Path("data") / "sample" / "pair_vendor.csv"
VENDOR_IDS = {asset: f"{asset} US Equity" for asset in ASSETS}  # the vendor's own names
SCALE_ASSET = "AAA"  # the vendor reports it in cents: a scale of 100
LAG_ASSET = "BBB"  # the vendor's close on each day is the firm's close the day before: a lag of 1
# Real breaks in the vendor's DDD: five days on which its price differs by a different amount.
REAL_BREAKS = ((10, 1.031), (25, 0.958), (40, 1.047), (55, 0.972), (70, 1.025))


def pair_rows(seed: int = SEED) -> tuple[list[list[str]], list[list[str]]]:
    """The firm's prices and a vendor's file of the same days, with planted differences.

    The vendor has a scale (AAA in cents), a lag of one day (BBB), five real breaks (DDD), and one
    trailing day of its own (its BBB print for the day after the last), so the lag is whole on
    every date the firm has. Its ids are the vendor's names, ``VENDOR_IDS``.
    """
    ours = sample_rows(seed, planted=False)
    body = ours[1:]
    column = {asset: position for position, asset in enumerate(ASSETS, start=1)}
    breaks = {index: factor for index, factor in REAL_BREAKS}
    vendor: list[list[str]] = [["date", *(VENDOR_IDS[asset] for asset in ASSETS)]]
    for index, row in enumerate(body):
        cells = {asset: row[column[asset]] for asset in ASSETS}
        scaled = f"{float(cells[SCALE_ASSET]) * 100:.2f}"
        lagged = body[index - 1][column[LAG_ASSET]] if index else cells[LAG_ASSET]
        broken = cells["DDD"]
        if index in breaks:
            broken = f"{round(float(cells['DDD']) * breaks[index], 2):.2f}"
        vendor.append(
            [
                row[0],
                scaled,
                lagged,
                cells["CCC"],
                broken,
            ]
        )
    last = dt.date.fromisoformat(body[-1][0])
    following = last + dt.timedelta(days=1)
    while following.weekday() >= 5:
        following += dt.timedelta(days=1)
    vendor.append([following.isoformat(), "", body[-1][column[LAG_ASSET]], "", ""])
    return ours, vendor


def write_pair_sample(folder: Path = Path("data") / "sample") -> list[Path]:
    """Write the pair's two files to ``folder`` from the seed; the same bytes every time."""
    ours, vendor = pair_rows()
    return [
        write_rows(ours, folder / PAIR_OURS.name),
        write_rows(vendor, folder / PAIR_VENDOR.name),
    ]


def write_sample(path: Path = SAMPLE) -> Path:
    """Write the sample to ``path`` (rebuilt from the seed; the same bytes every time)."""
    return write_rows(sample_rows(), path)
