"""Ostley's datasets, read from its Azure SQL database as the platform's `SqlDatasetStore`.

Each dataset is one `SqlDataset` (decision 0032): its SQL and its shape. There is no Python here
beyond the connection: the fund's data is in its tables, and the store pivots long rows wide.

Azure SQL is the real database; ``OSTLEY_SQL_URL=sqlite:///<file>`` is the offline stand-in the
generator writes. The connection is read-only on the platform's side (best effort, decision 0032).
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from sqlalchemy.engine import Engine

from quant_platform.sql_store import SqlDatasetStore
from quant_toolbox.data import SqlDataset
from quant_toolbox.data.sql import connect

CURVE = "printf('%dy', tenor_years)"
DATASETS: tuple[SqlDataset, ...] = (
    SqlDataset(
        id="curve_nominal",
        sql=f"SELECT curve_date, {CURVE} AS tenor, zero_rate FROM curve_point "
        "WHERE curve='nominal'",
        index="curve_date",
        column="tenor",
        value="zero_rate",
        description="Nominal zero rates, dates by tenor (continuously compounded).",
    ),
    SqlDataset(
        id="curve_real",
        sql=f"SELECT curve_date, {CURVE} AS tenor, zero_rate FROM curve_point WHERE curve='real'",
        index="curve_date",
        column="tenor",
        value="zero_rate",
        description="Real zero rates, dates by tenor.",
    ),
    SqlDataset(
        id="liability_cf",
        sql="SELECT payment_date, leg, amount_gbp_m FROM liability_cashflow",
        index="payment_date",
        column="leg",
        value="amount_gbp_m",
        description="Scheme payments, dated by payment: fixed and linked (real) amounts.",
    ),
    SqlDataset(
        id="gilt_cf",
        sql="SELECT payment_date, instrument, amount_gbp_m FROM gilt_cashflow",
        index="payment_date",
        column="instrument",
        value="amount_gbp_m",
        fill=0.0,
        description="Gilt cash flows, dated by payment, one column per gilt; 0 when none is due.",
    ),
    SqlDataset(
        id="gilt_positions",
        shape="table",
        sql="SELECT instrument, linked, face_gbp_m, coupon FROM gilt",
        description="Gilt holdings by instrument; linked is 1 for an index-linked gilt.",
    ),
    SqlDataset(
        id="swap_positions",
        shape="table",
        sql="SELECT swap_id, notional_gbp_m AS notional, fixed_rate, maturity_years FROM swap",
        description="Receiver swaps by id: notional, fixed rate, and maturity in years.",
    ),
    SqlDataset(
        id="growth_returns",
        sql="SELECT month_end, portfolio, monthly_return FROM growth_return",
        index="month_end",
        column="portfolio",
        value="monthly_return",
        description="Growth portfolio monthly returns, dates by portfolio.",
    ),
    SqlDataset(
        id="valuations_latest",
        sql=(
            "SELECT v.valuation_date, v.measure, v.value_gbp_m FROM valuation v "
            "WHERE v.as_of = (SELECT MAX(w.as_of) FROM valuation w "
            "WHERE w.valuation_date = v.valuation_date AND w.measure = v.measure)"
        ),
        index="valuation_date",
        column="measure",
        value="value_gbp_m",
        description="Quarterly valuations, the latest vintage of each (restated figures included).",
    ),
    SqlDataset(
        id="valuations_first",
        sql=(
            "SELECT v.valuation_date, v.measure, v.value_gbp_m FROM valuation v "
            "WHERE v.as_of = (SELECT MIN(w.as_of) FROM valuation w "
            "WHERE w.valuation_date = v.valuation_date AND w.measure = v.measure)"
        ),
        index="valuation_date",
        column="measure",
        value="value_gbp_m",
        description="Quarterly valuations, the first vintage of each (before any restatement).",
    ),
    SqlDataset(
        id="collateral",
        shape="table",
        sql="SELECT account, cash_gbp_m AS cash FROM collateral",
        description="Cash collateral held under the CSA, by account.",
    ),
)


def connect_source(environ: Mapping[str, str] | None = None) -> Engine:
    """Return the fund's database engine from ``OSTLEY_SQL_URL`` (Azure SQL, or SQLite offline)."""
    url = (os.environ if environ is None else environ).get("OSTLEY_SQL_URL", "")
    if not url.startswith("sqlite:///") and not url.startswith("mssql+pyodbc://"):
        raise ValueError(f"Set OSTLEY_SQL_URL to sqlite:///<file> or mssql+pyodbc://, not {url!r}.")
    return connect(url)


def build_store(engine: Engine) -> SqlDatasetStore:
    """Return Ostley's datasets over ``engine``; nothing is read until a dataset is."""
    return SqlDatasetStore({"warehouse": engine}, DATASETS, units="decimal")  # decimal returns
