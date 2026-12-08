"""Controller at Vexford Private Credit: quality checks and two vintages of NAV with restatements.

Quirks: a restated quarter (a NAV written twice with different as-of dates); a stale price (six
identical closes); a 40% jump in one price; a weight sum of 1.07 on one date. Every name and
number is generated.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
from _harness import Outcome

from quant_toolbox.quality import (
    CHECKS,
    Finding,
    QualityConfig,
    QualityError,
    QualityReport,
    Subject,
    check_restatements,
    run_checks,
)
from quant_toolbox.quality import check_model as quality_check_model

DAYS = 80
ASSETS = ["ASSET_A", "ASSET_B", "ASSET_C"]
START = dt.date(2024, 1, 2)


def _business_days(count: int) -> list[dt.date]:
    days: list[dt.date] = []
    day = START
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += dt.timedelta(days=1)
    return days


def _prices(rng: np.random.Generator, dates: list[dt.date]) -> np.ndarray:
    """Random-walk prices with one stale run in ASSET_B and one 40% jump in ASSET_C."""
    returns = rng.normal(0.0, 0.01, (len(dates), len(ASSETS)))
    prices = 100.0 * np.cumprod(1.0 + returns, axis=0)
    prices[30:36, 1] = prices[29, 1]  # six identical closes: a stale feed
    prices[50:, 2] *= 1.40  # a 40% jump in one day, then it carries on
    return prices


def _check_ids(report: QualityReport) -> dict[str, list[Finding]]:
    grouped: dict[str, list[Finding]] = {}
    for finding in report.findings:
        grouped.setdefault(finding.check, []).append(finding)
    return grouped


def run(out: Path) -> Outcome:
    """Run the built-in checks on prices and weights, then the restatement check on NAV vintages."""
    rng = np.random.default_rng(22)
    o = Outcome()
    dates = _business_days(DAYS)
    prices = _prices(rng, dates)

    subject = Subject("vexford_prices", dates, ASSETS, prices, kind="prices")
    report = run_checks(subject, checks=["stale_values", "price_jumps", "nonpositive_prices"])
    found = _check_ids(report)
    stale = found.get("stale_values", [])
    jumps = found.get("price_jumps", [])
    o.close("one stale run found", len(stale), 1)
    o.true(
        "stale run names ASSET_B",
        any(f.column == "ASSET_B" for f in stale),
        str([f.column for f in stale]),
    )
    o.close("one price jump found", len(jumps), 1)
    o.true(
        "jump names ASSET_C",
        any(f.column == "ASSET_C" for f in jumps),
        str([f.column for f in jumps]),
    )
    o.true(
        "jump on the planted day",
        any(dates[50] in f.dates for f in jumps),
        str([f.dates for f in jumps]),
    )
    o.true("no price is non-positive", not found.get("nonpositive_prices"))

    weights = rng.dirichlet(np.ones(len(ASSETS)), DAYS)
    weights[40] = weights[40] * 1.07 / weights[40].sum()
    wsubject = Subject("vexford_book", dates, ASSETS, weights, kind="weights", target_sum=1.0)
    wreport = run_checks(wsubject, checks=["weights_sum"])
    sums = [f for f in wreport.findings if f.check == "weights_sum"]
    o.close("one weight-sum finding", len(sums), 1)
    o.true(
        "weight-sum finding on the planted day",
        bool(sums) and dates[40] in sums[0].dates,
        str([f.dates for f in sums]),
    )

    full = run_checks(subject)
    o.true(
        "default run checks every built-in", len(full.checked) + len(full.skipped) == len(CHECKS)
    )

    vintages = [
        {
            "entity": "FUND_A",
            "date": dt.date(2024, 3, 31),
            "as_of": dt.date(2024, 4, 5),
            "value": 100.0,
        },
        {
            "entity": "FUND_A",
            "date": dt.date(2024, 6, 30),
            "as_of": dt.date(2024, 7, 5),
            "value": 100.0,
        },
        {
            "entity": "FUND_A",
            "date": dt.date(2024, 6, 30),
            "as_of": dt.date(2024, 9, 10),
            "value": 98.0,
        },
        {
            "entity": "FUND_B",
            "date": dt.date(2024, 6, 30),
            "as_of": dt.date(2024, 7, 5),
            "value": 50.0,
        },
        {
            "entity": "FUND_B",
            "date": dt.date(2024, 6, 30),
            "as_of": dt.date(2024, 9, 10),
            "value": 50.0 + 1e-12,
        },
    ]
    restated = check_restatements(
        vintages, key=("entity", "date"), value="value", name="vexford_nav"
    )
    o.close("one restatement found", len(restated.findings), 1)
    hit = restated.findings[0] if restated.findings else None
    o.true(
        "restatement is FUND_A 2024-06-30",
        hit is not None and hit.column == "FUND_A" and hit.dates == (dt.date(2024, 6, 30),),
        str(hit),
    )
    o.true(
        "restatement names 100 -> 98",
        hit is not None and "from 100" in hit.message and "to 98" in hit.message,
        hit.message if hit else "none",
    )

    schema = quality_check_model(
        "returns", {"entity": ["A"], "date": ["2024-01-01"], "value": [1.0]}
    )
    o.true(
        "check_model names the missing as_of",
        any("as_of" in f.message for f in schema.findings),
        str([f.message for f in schema.findings]),
    )

    o.refuses(
        "unknown check id",
        lambda: run_checks(subject, checks=["no_such_check"]),
        (QualityError,),
        mentions="no_such_check",
    )
    o.refuses(
        "unknown severity override",
        lambda: run_checks(subject, checks=["stale_values"], severity={"not_run": None}),  # type: ignore[dict-item]
        (QualityError, ValueError, KeyError),
        mentions="not_run",
    )
    o.true("stale run is longer than stale_run", QualityConfig().stale_run < 6)
    return o
