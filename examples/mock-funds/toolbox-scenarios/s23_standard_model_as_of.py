"""Data architect at Wetherby Fund Services: validate standard tables, as-of view, pivot wide.

Quirks: a restated value with a later vintage; a series that ends three months early (stale).
Every name and number is generated.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import numpy as np
from _harness import Outcome

from quant_toolbox import data
from quant_toolbox.data import model


def _returns_rows(rng: np.random.Generator) -> list[dict[str, Any]]:
    """Month-end returns for two funds, FUND_A restated for one month, FUND_B early."""
    rows: list[dict[str, Any]] = []
    months = [dt.date(2024, m, 28) for m in range(1, 10)]
    for month in months:
        rows.append(
            {
                "entity": "FUND_A",
                "date": month,
                "as_of": month + dt.timedelta(days=4),
                "value": round(float(rng.normal(0.01, 0.02)), 6),
            }
        )
    restated = months[5]  # the June figure, restated three weeks later
    original = next(r for r in rows if r["entity"] == "FUND_A" and r["date"] == restated)
    rows.append(
        {
            "entity": "FUND_A",
            "date": restated,
            "as_of": dt.date(2024, 9, 10),
            "value": float(original["value"]) - 0.02,
        }
    )
    for month in months[:6]:  # FUND_B stops at June: three months early
        rows.append(
            {
                "entity": "FUND_B",
                "date": month,
                "as_of": month + dt.timedelta(days=4),
                "value": round(float(rng.normal(0.005, 0.01)), 6),
            }
        )
    return rows


def run(out: Path) -> Outcome:
    """Validate, as-of, and pivot standard tables; spot the series that have gone stale."""
    rng = np.random.default_rng(23)
    o = Outcome()
    rows = _returns_rows(rng)
    columns = {name: [r[name] for r in rows] for name in ("entity", "date", "as_of", "value")}

    problems = model.validate("returns", columns)
    o.true("valid returns table has no problems", problems == [], str(problems[:2]))

    short = {k: v for k, v in columns.items() if k != "as_of"}
    missing = model.validate("returns", short)
    o.true("missing as_of is named", any("as_of" in p for p in missing), str(missing))

    uneven = dict(columns, value=columns["value"][:-1])
    unequal = model.validate("returns", uneven)
    o.true(
        "unequal lengths are named",
        any("different lengths" in p for p in unequal),
        str(unequal[:1]),
    )

    repeat = {k: [*v, v[0]] for k, v in columns.items()}
    repeat["as_of"][-1] = repeat["as_of"][0]
    keyed = model.validate("returns", repeat)
    o.true("repeated key is named", any("repeats the key" in p for p in keyed), str(keyed[:1]))

    o.refuses(
        "unknown table", lambda: model.validate("nope", columns), (ValueError,), mentions="nope"
    )

    as_of_early = model.as_of(rows, dt.date(2024, 8, 1), key=("entity", "date"))
    june = next(
        r for r in as_of_early if r["entity"] == "FUND_A" and r["date"] == dt.date(2024, 6, 28)
    )
    original = next(
        r for r in rows if r["entity"] == "FUND_A" and r["date"] == dt.date(2024, 6, 28)
    )
    o.close(
        "as_of before restatement keeps the first vintage",
        float(june["value"]),
        float(original["value"]),
    )

    late = model.as_of(rows, dt.date(2024, 10, 1), key=("entity", "date"))
    june_late = next(
        r for r in late if r["entity"] == "FUND_A" and r["date"] == dt.date(2024, 6, 28)
    )
    o.close(
        "as_of after restatement takes the restated value",
        float(june_late["value"]),
        float(original["value"]) - 0.02,
        rel=1e-9,
    )

    vintage = model.as_of(rows, dt.date(2024, 10, 1), dt.date(2024, 9, 10), key=("entity", "date"))
    o.true(
        "exact vintage leaves out groups without one",
        all(r["entity"] == "FUND_A" for r in vintage),
        str(sorted({r["entity"] for r in vintage})),
    )

    latest = model.as_of(rows, dt.date(2024, 12, 31), key=("entity", "date"))
    wide_columns = {k: [r[k] for r in latest] for k in ("entity", "date", "value")}
    wide = model.to_wide(wide_columns)
    a_col = wide.columns.index("FUND_A")
    b_col = wide.columns.index("FUND_B")
    hand_a = {r["date"]: float(r["value"]) for r in rows if r["entity"] == "FUND_A"}
    hand_a[dt.date(2024, 6, 28)] = float(
        next(r for r in rows if r["entity"] == "FUND_A" and r["as_of"] == dt.date(2024, 9, 10))[
            "value"
        ]
    )
    o.close("wide FUND_A has 9 months", float(len(wide.dates)), 9.0)
    o.close("wide FUND_A first value", float(wide.values[0, a_col]), hand_a[dt.date(2024, 1, 28)])
    o.close("wide FUND_A restated June", float(wide.values[5, a_col]), hand_a[dt.date(2024, 6, 28)])
    o.true(
        "wide FUND_B missing its last three months",
        bool(np.isnan(wide.values[6:, b_col]).all()),
        str(wide.values[6:, b_col]),
    )

    o.refuses(
        "pivot with two values for one date and name",
        lambda: model.to_wide(
            {"entity": ["A", "A"], "date": ["2024-01-01", "2024-01-01"], "value": [1.0, 2.0]}
        ),
        (data.TableError,),
        mentions="overwrite",
    )
    o.refuses(
        "pivot filter matches nothing",
        lambda: model.to_wide(
            {"entity": ["A"], "date": ["2024-01-01"], "value": [1.0]}, where={"entity": "Z"}
        ),
        (data.TableError,),
        mentions="No rows",
    )

    flags = data.carried_forward(
        {"FLAT": [0.0] * 6, "LIVE": [0.01, -0.02, 0.005, 0.0, 0.01, 0.002]}
    )
    o.true(
        "carried_forward flags the zero-run asset",
        [z.asset for z in flags.assets] == ["FLAT"],
        str(flags.assets)[:120],
    )
    o.close("FLAT longest zero run", float(flags.assets[0].longest_run), 6.0)

    monthly = data.infer_frequency([dt.date(2024, m, 28) for m in range(1, 10)])
    behind = data.periods_behind(dt.date(2024, 6, 28), dt.date(2024, 9, 30), monthly)
    o.close("FUND_B three months behind, in monthly periods", behind, 94 / (365.25 / 12), rel=1e-9)
    o.true("FUND_B is stale beyond STALE_PERIODS", behind > data.STALE_PERIODS, f"{behind:.3f}")
    fresh = data.periods_behind(dt.date(2024, 9, 27), dt.date(2024, 9, 30), monthly)
    o.true("a series current this month is not stale", fresh <= data.STALE_PERIODS, f"{fresh:.3f}")
    return o
