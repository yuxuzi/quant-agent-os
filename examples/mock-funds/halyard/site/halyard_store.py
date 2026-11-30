"""Halyard Systematic Macro's datasets, read from its SQLite database through the platform's
`SqlDatasetStore` (decision 0032).

Most datasets are declared SQL (`SqlDataset`): contract prices, FX, reference data, and the book's
holdings. Two are *derived*, because no SQL states them: the back-adjusted continuous price of each
root, which needs the roll calendar, and each contract's FX, which needs its currency. The derived
builders are the fund's own logic, and they are the only Python here that is not plumbing.

Dataset ids: ``px_contract`` (date by contract), ``fx_daily`` (date by currency), ``fx_contract``
(date by contract, derived), ``cont_px`` (date by root, derived), ``holdings_qty`` (date by
contract: the book's quantity, zero where not held), and ``ref_contract`` (contract by
multiplier, initial margin, currency code, and expiry as YYYYMMDD).
"""

from __future__ import annotations

import datetime as dt
import math
import os
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any

from sqlalchemy.pool import NullPool

from quant_platform import SqlDatasetStore
from quant_toolbox.data import Rows, SqlDataset
from quant_toolbox.data.sql import connect

if TYPE_CHECKING:
    from quant_agent_os.data import DatasetStore

SOURCE = "halyard"
BOOK = "HAL-MAC"
ROLL_BDAYS = 5
URL_VARIABLE = "HALYARD_SQL_URL"  # sqlite:///<path to halyard.sqlite>
Fetch = Callable[[str, str, Mapping[str, object] | None], Rows]

DATASETS: tuple[SqlDataset, ...] = (
    SqlDataset(
        id="px_contract",
        sql="SELECT date, contract_code, close FROM prices",
        shape="long",
        index="date",
        column="contract_code",
        value="close",
        source=SOURCE,
        description="Daily close of each contract in its currency; NaN outside its listing.",
    ),
    SqlDataset(
        id="fx_daily",
        sql="SELECT date, currency, usd_per_unit FROM fx",
        shape="long",
        index="date",
        column="currency",
        value="usd_per_unit",
        source=SOURCE,
        description="USD per unit of each currency, daily.",
    ),
    SqlDataset(
        id="holdings_qty",
        sql="SELECT date, instrument, quantity FROM holdings WHERE book = :book",
        params={"book": BOOK},
        shape="long",
        index="date",
        column="instrument",
        value="quantity",
        fill=0.0,
        source=SOURCE,
        description="The macro book's signed contract quantity, zero where it holds nothing.",
    ),
    SqlDataset(
        id="ref_contract",
        sql=(
            "SELECT contract_code, multiplier, initial_margin_local, currency_code, "
            "CAST(REPLACE(expiry, '-', '') AS INTEGER) AS expiry_yyyymmdd FROM contracts"
        ),
        shape="table",
        index="contract_code",
        source=SOURCE,
        description="One row per contract: multiplier, initial margin in local currency, "
        "currency code (1-based, alphabetical), and expiry as YYYYMMDD.",
    ),
)

STAMP = "SELECT COUNT(*) FROM prices"


def _contracts(fetch: Fetch) -> list[tuple[str, str, dt.date, str]]:
    rows = fetch(SOURCE, "SELECT contract_code, root, expiry, currency FROM contracts", None)
    codes = rows.column("contract_code")
    roots = rows.column("root")
    expiries = rows.column("expiry")
    currencies = rows.column("currency")
    return [
        (str(codes[i]), str(roots[i]), dt.date.fromisoformat(str(expiries[i])), str(currencies[i]))
        for i in range(len(codes))
    ]


def _prices(fetch: Fetch) -> dict[tuple[str, str], float]:
    rows = fetch(SOURCE, "SELECT contract_code, date, close FROM prices", None)
    codes = rows.column("contract_code")
    days = rows.column("date")
    closes = rows.column("close")
    return {(str(codes[i]), str(days[i])): float(closes[i]) for i in range(len(codes))}  # type: ignore[arg-type]


def roll_date(expiry: dt.date) -> dt.date:
    """Return the calendar roll date: ``ROLL_BDAYS`` weekdays before the expiry."""
    day, left = expiry, ROLL_BDAYS
    while left:
        day -= dt.timedelta(days=1)
        if day.weekday() < 5:
            left -= 1
    return day


def _previous_weekday(day: dt.date) -> dt.date:
    day -= dt.timedelta(days=1)
    while day.weekday() >= 5:
        day -= dt.timedelta(days=1)
    return day


def _days(prices: Mapping[tuple[str, str], float]) -> list[str]:
    return sorted({day for _, day in prices})


def continuous(fetch: Fetch) -> Rows:
    """Back-adjusted continuous price per root (the roll rule of `roll_date`).

    On each day the root holds its earliest contract whose roll date is later than the day. At
    each roll date, every earlier day is multiplied by (next contract / held contract) on the
    weekday before the roll, so the series has no gap and its returns are the held contract's.
    """
    contracts = _contracts(fetch)
    prices = _prices(fetch)
    days = _days(prices)
    roots = sorted({root for _, root, _, _ in contracts})
    by_root: dict[str, list[tuple[str, dt.date]]] = {}
    for code, root, expiry, _ in contracts:
        by_root.setdefault(root, []).append((code, expiry))
    rows: list[tuple[object, ...]] = []
    series: dict[str, list[float]] = {}
    for root in roots:
        chain = sorted(by_root[root], key=lambda item: item[1])
        rolls = [roll_date(expiry) for _, expiry in chain[:-1]]
        values: list[float] = []
        for day_text in days:
            day = dt.date.fromisoformat(day_text)
            held = next((k for k, roll in enumerate(rolls) if day < roll), len(rolls))
            raw = prices.get((chain[held][0], day_text), math.nan)
            factor = 1.0
            for k, roll in enumerate(rolls):
                if roll > day:
                    prev = _previous_weekday(roll).isoformat()
                    near = prices.get((chain[k][0], prev), math.nan)
                    far = prices.get((chain[k + 1][0], prev), math.nan)
                    factor *= far / near
            values.append(raw * factor)
        series[root] = values
    for i, day_text in enumerate(days):
        cells = tuple(None if math.isnan(series[root][i]) else series[root][i] for root in roots)
        rows.append((day_text, *cells))
    return Rows(columns=("date", *roots), rows=tuple(rows))


def _number(cell: object) -> float:
    return float(str(cell))


def returns_continuous(fetch: Fetch) -> Rows:
    """Daily log returns of the continuous price, one column per root."""
    cont = continuous(fetch)
    rows: list[tuple[object, ...]] = []
    for i, row in enumerate(cont.rows):
        cells: list[object] = [row[0]]
        for c in range(1, len(cont.columns)):
            now, before = row[c], cont.rows[i - 1][c] if i else None
            cells.append(
                None if now is None or before is None else math.log(_number(now) / _number(before))
            )
        rows.append(tuple(cells))
    return Rows(columns=cont.columns, rows=tuple(rows))


def momentum_63(fetch: Fetch) -> Rows:
    """The 63-row log return of the continuous price, one column per root (a trend signal)."""
    cont = continuous(fetch)
    rows: list[tuple[object, ...]] = []
    for i, row in enumerate(cont.rows):
        cells: list[object] = [row[0]]
        for c in range(1, len(cont.columns)):
            now = row[c]
            then = cont.rows[i - 63][c] if i >= 63 else None
            cells.append(
                None if now is None or then is None else math.log(_number(now) / _number(then))
            )
        rows.append(tuple(cells))
    return Rows(columns=cont.columns, rows=tuple(rows))


def fx_contract(fetch: Fetch) -> Rows:
    """USD per unit of each contract's currency, one column per contract, on each day."""
    contracts = _contracts(fetch)
    fx = fetch(SOURCE, "SELECT date, currency, usd_per_unit FROM fx", None)
    table: dict[tuple[str, str], float] = {}
    days_list = fx.column("date")
    currency_list = fx.column("currency")
    rate_list = fx.column("usd_per_unit")
    for i in range(len(days_list)):
        rate = rate_list[i]
        table[(str(currency_list[i]), str(days_list[i]))] = float(str(rate))
    days = sorted({str(d) for d in days_list})
    codes = sorted(code for code, _, _, _ in contracts)
    currency_of = {code: currency for code, _, _, currency in contracts}
    rows = [(day, *(table[(currency_of[code], day)] for code in codes)) for day in days]
    return Rows(columns=("date", *codes), rows=tuple(rows))


def build_store(
    url: str | None = None, *, clock: Callable[[], float] | None = None
) -> DatasetStore:
    """Return the fund's `SqlDatasetStore`; the database URL comes from ``HALYARD_SQL_URL``."""
    # NullPool: the SQLite stand-in opens and closes a connection per read, so no file handle
    # outlives a call (the pooled default keeps one open until garbage collection).
    engine = connect(url or os.environ[URL_VARIABLE], poolclass=NullPool)
    kwargs: dict[str, Any] = {}
    if clock is not None:
        kwargs["clock"] = clock
    return SqlDatasetStore(
        {SOURCE: engine},
        DATASETS,
        derived={
            "cont_px": continuous,
            "ret_cont": returns_continuous,
            "mom_63": momentum_63,
            "fx_contract": fx_contract,
        },
        stamps={SOURCE: STAMP},
        **kwargs,
    )
