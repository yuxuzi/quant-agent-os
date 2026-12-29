"""Merrow Partners' datasets: the platform's `SqlDatasetStore` over the estate (decision 0032).

Each dataset is one declarative `SqlDataset`: an id and SQL over the six standard tables of
decision 0037. The only Python here is the generated list of per-pod datasets and the connection.
Pods are isolated by dataset id: ``w_pod_NN`` and ``r_pod_NN`` are each pod's own, and the access
file (facility/access.toml) names them one group per pod.

Dataset ids:

- ``px_ret``: stock returns, dates by instruments (prices, field ``ret``).
- ``factors``: the market and five sector factor returns, dates by factor (returns, basis factor).
- ``w_pod_NN``: a pod's start-of-day weights, dates by instruments; 0 for a name not held.
- ``r_pod_NN``: a pod's daily net return, dates by ``ret``.
- ``w_firm``: every pod's weights, dates by ``pod|instrument`` columns (central risk only).
- ``r_pods``: every pod's daily net return, dates by pod (central risk only).
- ``ref_security``: instruments by ``beta`` and ``sector_code`` (the ex-ante beta measure).
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.pool import NullPool

from quant_platform import SqlDatasetStore
from quant_toolbox.data import SqlDataset
from quant_toolbox.data.sql import connect

POD_IDS = tuple(f"pod_{i:02d}" for i in range(1, 9))
SECTOR_CODE = (
    "CASE sector WHEN 'Technology' THEN 1 WHEN 'Financials' THEN 2 WHEN 'Health Care' THEN 3 "
    "WHEN 'Energy' THEN 4 WHEN 'Industrials' THEN 5 END"
)


def declared() -> list[SqlDataset]:
    """Return every dataset the fund serves, as declarations."""
    items = [
        SqlDataset(
            "px_ret",
            "SELECT date, instrument, value FROM prices WHERE field = 'ret' AND source = 'pricing'",
            shape="long",
            index="date",
            column="instrument",
            value="value",
            source="estate",
        ),
        SqlDataset(
            "factors",
            "SELECT date, entity, value FROM returns WHERE basis = 'factor'",
            shape="long",
            index="date",
            column="entity",
            value="value",
            source="estate",
        ),
        SqlDataset(
            "w_firm",
            "SELECT date, book || '|' || instrument AS pod_name, weight FROM holdings",
            shape="long",
            index="date",
            column="pod_name",
            value="weight",
            fill=0.0,
            source="estate",
        ),
        SqlDataset(
            "r_pods",
            "SELECT date, entity, value FROM returns WHERE basis = 'net'",
            shape="long",
            index="date",
            column="entity",
            value="value",
            source="estate",
        ),
        SqlDataset(
            "ref_security",
            "SELECT s.instrument, m.value AS beta, " + SECTOR_CODE + " AS sector_code "
            "FROM securities s JOIN measures m ON m.entity = s.instrument "
            "AND m.measure = 'beta' AND m.as_of = s.valid_from "
            "WHERE s.valid_to IS NULL",
            shape="table",
            source="estate",
        ),
    ]
    for pod in POD_IDS:
        items.append(
            SqlDataset(
                f"w_{pod}",
                "SELECT date, instrument, weight FROM holdings WHERE book = :pod",
                params={"pod": pod},
                shape="long",
                index="date",
                column="instrument",
                value="weight",
                fill=0.0,
                source="estate",
            )
        )
        items.append(
            SqlDataset(
                f"r_{pod}",
                "SELECT date, 'ret' AS series, value FROM returns "
                "WHERE entity = :pod AND basis = 'net'",
                params={"pod": pod},
                shape="long",
                index="date",
                column="series",
                value="value",
                source="estate",
            )
        )
    return items


def build_store(path: Path) -> SqlDatasetStore:
    """Return the fund's datasets over the estate database at ``path``, read-only."""
    # NullPool: the SQLite stand-in opens and closes a connection per read, so no file handle
    # outlives a call (the pooled default keeps one open until garbage collection).
    engine = connect(f"sqlite:///{path}", read_only=True, poolclass=NullPool)
    return SqlDatasetStore({"estate": engine}, declared(), units="decimal")  # decimal returns
