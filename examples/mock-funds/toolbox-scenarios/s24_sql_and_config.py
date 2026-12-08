"""Engineer at Yatton Analytics (SQLite warehouse): read long rows, pivot wide, round-trip config.

Quirks: NULL closes; a duplicated (date, asset) row, the later correction. Every name and number is
generated.
"""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import numpy as np
from _harness import Outcome

from quant_toolbox import data
from quant_toolbox.data import sql

DATES = ["2024-03-04", "2024-03-05", "2024-03-06", "2024-03-07", "2024-03-08"]
ASSETS = ["ASSET_A", "ASSET_B", "ASSET_C"]


@dataclass(frozen=True)
class WarehouseConfig:
    """A flat config, as a TOML file holds it."""

    lookback: int = 20
    threshold: float = 0.5
    label: str = 'eod "close"'
    assets: tuple[str, ...] = ("ASSET_A", "ASSET_B")


def _build(path: Path, rng: np.random.Generator) -> dict[tuple[str, str], list[float | None]]:
    """A warehouse with one row per (date, asset), a NULL close, and one corrected duplicate."""
    closes: dict[tuple[str, str], list[float | None]] = {}
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE prices (date TEXT, asset TEXT, close REAL)")
    for day in DATES[:4]:  # 2024-03-08 has no rows: a holiday the calendar still lists
        for asset in ASSETS:
            value: float | None = round(float(rng.uniform(50, 150)), 4)
            if day == DATES[2] and asset == "ASSET_C":
                value = None  # a NULL close
            con.execute("INSERT INTO prices VALUES (?, ?, ?)", (day, asset, value))
            closes.setdefault((day, asset), []).append(value)
    # the corrected ASSET_B close for day 2, written after the original
    con.execute("INSERT INTO prices VALUES (?, ?, ?)", (DATES[1], "ASSET_B", 99.5))
    closes[(DATES[1], "ASSET_B")].append(99.5)
    con.execute("CREATE TABLE days (date TEXT)")
    con.executemany("INSERT INTO days VALUES (?)", [(d,) for d in DATES])
    con.commit()
    con.close()
    return closes


def run(out: Path) -> Outcome:
    """Read, pivot, and shape warehouse rows; round-trip a TOML config; refuse bad input."""
    rng = np.random.default_rng(24)
    o = Outcome()
    db = out / "warehouse.db"
    closes = _build(db, rng)
    engine = sql.connect(f"sqlite:///{db}")

    rows = sql.fetch_rows(engine, "SELECT date, asset, close FROM prices ORDER BY rowid")
    o.true(
        "column names are lower case", rows.columns == ("date", "asset", "close"), str(rows.columns)
    )
    o.close("rows fetched", float(len(rows.rows)), float(sum(len(v) for v in closes.values())))

    o.refuses(
        "duplicate pair without a rule",
        lambda: sql.pivot_long(rows, "date", "asset", "close"),
        (sql.SqlError,),
        mentions="more than one row",
    )

    wide = sql.pivot_long(rows, "date", "asset", "close", duplicates="last")
    o.true(
        "wide columns are index then names", wide.columns == ("date", *ASSETS), str(wide.columns)
    )
    hand: dict[str, list[float]] = {}
    for day in DATES:
        hand[day] = []
        for asset in ASSETS:
            last = closes.get((day, asset), [None])[-1]
            hand[day].append(math.nan if last is None else float(last))
    for at, day in enumerate(DATES[:4]):  # without a calendar, 2024-03-08 has no row
        cells: list[Any] = list(wide.rows[at][1:])
        got = [math.nan if g is None else float(g) for g in cells]
        o.true(
            f"wide row {day} equals hand pivot",
            np.allclose(np.array(got), np.array(hand[day]), rtol=1e-12, equal_nan=True),
            str(got),
        )
    o.true(
        "null close stays NaN (pivot_long docs)",
        math.isnan(float(cast(float, wide.rows[2][3]))),
        str(wide.rows[2]),
    )

    filled = sql.pivot_long(
        rows, "date", "asset", "close", duplicates="last", index_values=DATES, fill=0.0
    )
    o.close("index_values keeps the empty day", float(len(filled.rows)), float(len(DATES)))

    calendar = sql.fetch_rows(engine, "SELECT date FROM days ORDER BY date")
    dataset = sql.SqlDataset(
        id="closes",
        sql="SELECT date, asset, close FROM prices ORDER BY rowid",
        shape="long",
        index="date",
        column="asset",
        value="close",
        duplicates="last",
        calendar="SELECT date FROM days ORDER BY date",
        description="Closes by asset",
    )
    shaped = sql.shape_rows(dataset, rows, calendar)
    o.close("shape_rows keeps the calendar", float(len(shaped.rows)), float(len(DATES)))
    o.true("shape_rows columns", shaped.columns == wide.columns, str(shaped.columns))
    text = sql.rows_to_csv(shaped)
    o.close(
        "csv has a header and a row per day",
        float(len(text.strip().splitlines())),
        float(len(DATES) + 1),
    )
    o.true("csv writes NaN for a NULL close", "NaN" in text, text.splitlines()[3])

    o.refuses(
        "bound parameter missing",
        lambda: sql.fetch_rows(engine, "SELECT date FROM prices WHERE date >= :start"),
        (Exception,),
        mentions="start",
    )
    o.refuses(
        "read-only engine refuses a write",
        lambda: sql.fetch_rows(engine, "INSERT INTO prices VALUES ('2024-03-09', 'ASSET_A', 1.0)"),
        (Exception,),
        mentions="readonly",
    )
    o.true("calendar rows read", len(calendar.rows) == len(DATES))

    cfg = WarehouseConfig()
    toml = data.dump_config(cfg, header="Warehouse settings")
    path = out / "warehouse.toml"
    path.write_text(toml, encoding="utf-8")
    back = data.load_config(path, WarehouseConfig)
    o.true("config round-trips unchanged", back == cfg, str(back))
    o.close("config threshold", back.threshold, 0.5)
    o.true(
        "read_toml sees the label",
        data.read_toml(path)["label"] == cfg.label,
        str(data.read_toml(path)),
    )

    extra = out / "unknown.toml"
    extra.write_text("lookback = 5\nlookbak = 9\n", encoding="utf-8")
    o.refuses(
        "unknown config key",
        lambda: data.load_config(extra, WarehouseConfig),
        (data.ConfigError,),
        mentions="lookbak",
    )
    engine.dispose()
    return o
