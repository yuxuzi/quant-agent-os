"""Ops quant at Chikura Japan Long/Short: turn closing prices with holiday gaps into returns on the
exchange calendar.

Quirks: Golden Week holidays (29 Apr, 3 May, 6 May 2024) are not sessions; one session is
missing from the vendor file; asset B's price is repeated for 6 sessions (a stale feed).
Every name and number is generated.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
from _harness import Outcome

from quant_toolbox import data as dat
from quant_toolbox import performance as perf

HOLIDAYS = {dt.date(2024, 4, 29), dt.date(2024, 5, 3), dt.date(2024, 5, 6)}
MISSING_INDEX = 25  # one session the vendor did not deliver
STALE_START = 39  # asset B's price is repeated from here for 6 more sessions


def _sessions(first: dt.date, last: dt.date) -> list[dt.date]:
    """Weekdays from ``first`` to ``last`` that are not Golden Week holidays."""
    out: list[dt.date] = []
    day = first
    while day <= last:
        if day.weekday() < 5 and day not in HOLIDAYS:
            out.append(day)
        day += dt.timedelta(days=1)
    return out


def run(out: Path) -> Outcome:
    """Check the calendar arithmetic, the gap report, the aligned returns, and the stale flag."""
    rng = np.random.default_rng(3)
    o = Outcome()
    sessions = _sessions(dt.date(2024, 4, 22), dt.date(2024, 6, 28))
    n = len(sessions)
    cal = dat.SessionCalendar.from_sessions(
        sessions, name="TSE (test)", first=sessions[0], last=sessions[-1]
    )

    a = np.round(100.0 * np.cumprod(1.0 + rng.normal(0.0004, 0.012, n)), 6)
    b = np.round(50.0 * np.cumprod(1.0 + rng.normal(0.0002, 0.010, n)), 6)
    b[STALE_START : STALE_START + 7] = b[STALE_START]
    path = out / "prices.csv"
    keep = [i for i in range(n) if i != MISSING_INDEX]
    lines = ["date,ASSET_A,ASSET_B"] + [
        f"{sessions[i].isoformat()},{a[i]:.6f},{b[i]:.6f}" for i in keep
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    o.files.append(path)

    table = dat.load_csv(path)
    missing, extra = dat.session_gaps(table, cal)
    o.close("gaps found (missing sessions)", float(len(missing)), 1.0)
    o.true(
        "the missing session is the one dropped", missing == [sessions[MISSING_INDEX]], str(missing)
    )
    o.close("extra (non-session) rows", float(len(extra)), 0.0)

    aligned = dat.align_to_calendar(table, cal)
    col_a = aligned.column("ASSET_A")
    o.true(
        "NaN on the missing session",
        bool(np.isnan(col_a[MISSING_INDEX])),
        repr(col_a[MISSING_INDEX]),
    )
    prev = dat.align_to_calendar(table, cal, fill="previous").column("ASSET_B")
    o.close("fill previous on the missing session", prev[MISSING_INDEX], b[MISSING_INDEX - 1])

    # Simple returns on the aligned prices: NaN bars stay NaN, every other bar is p_t / p_{t-1} - 1.
    rets = perf.simple_returns(col_a)
    want = col_a[1:] / col_a[:-1] - 1.0
    finite = np.isfinite(want)
    o.true(
        "returns NaN on the two bars touching the gap",
        bool(np.isnan(rets[MISSING_INDEX - 1]) and np.isnan(rets[MISSING_INDEX])),
    )
    o.close(
        "simple returns, finite bars summed",
        float(np.sum(rets[finite])),
        float(np.sum(want[finite])),
    )
    o.close("simple returns on an untouched bar", rets[29], col_a[30] / col_a[29] - 1.0)
    o.true("simple returns, bar count", len(rets) == n - 1, str(len(rets)))

    freq = dat.infer_frequency(sessions)
    o.true("frequency of the sessions is daily", "daily" in str(freq).lower(), str(freq))

    # Carried-forward check on the true prices (no gap), so only B's stale stretch can show.
    ra = a[1:] / a[:-1] - 1.0
    rb = b[1:] / b[:-1] - 1.0
    cf = dat.carried_forward({"ASSET_A": ra.tolist(), "ASSET_B": rb.tolist()}, dates=sessions[1:])
    flagged = {z.asset: z for z in cf.assets}
    o.true("B is flagged as carried forward", "ASSET_B" in flagged, str(sorted(flagged)))
    o.true("A is not flagged", "ASSET_A" not in flagged, str(sorted(flagged)))
    if "ASSET_B" in flagged:
        o.close("B stale run length", float(flagged["ASSET_B"].longest_run), 6.0)

    o.refuses(
        "a date not on the calendar",
        lambda: dat.align_to_calendar(
            dat.Table([dt.date(2024, 5, 3)], ["ASSET_A"], np.array([[1.0]])), cal
        ),
        (dat.TableError,),
        mentions="2024-05-03",
    )
    o.close(
        "a negative price is allowed (spreads and futures go below zero)",
        float(perf.simple_returns(np.array([10.0, -5.0, 8.0]))[0]),
        -1.5,
    )
    return o
