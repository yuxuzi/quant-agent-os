"""Junior at Dunsford Credit (weekly returns typed in percent): check a hand-made weekly file before
analysis.

Quirks: the returns are weekly, typed in percent (1.6 means 1.6%, not 160%), and there are only
20 of them.
Every name and number is generated.
"""

from __future__ import annotations

import datetime as dt
import math
from pathlib import Path
from typing import Any

import numpy as np
from _harness import Outcome

from quant_toolbox import data as dat
from quant_toolbox import performance as perf

PPY = 52


def _fridays(first: dt.date, count: int) -> list[dt.date]:
    """Return ``count`` consecutive Fridays from ``first``, a Friday."""
    return [first + dt.timedelta(weeks=i) for i in range(count)]


def _normal_quantile(p: float) -> float:
    """The standard normal quantile of ``p``, by bisection on math.erf (no scipy)."""
    lo, hi = -10.0, 10.0
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if 0.5 * (1.0 + math.erf(mid / math.sqrt(2.0))) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def run(out: Path) -> Outcome:
    """Check the percent scale, the short sample, the frequency, and the notes against numpy."""
    rng = np.random.default_rng(4)
    o = Outcome()
    dates = _fridays(dt.date(2025, 1, 3), 20)
    pct = np.round(rng.normal(0.15, 1.6, 20), 4)  # weekly returns in percent
    frac = pct / 100.0

    warn = dat.percent_like("DUNSFORD_CREDIT", pct.tolist(), periods_per_year=PPY)
    o.true(
        "percent returns are flagged", len(warn) == 1 and "DUNSFORD_CREDIT" in warn[0], str(warn)
    )
    o.true(
        "decimal returns are not flagged",
        dat.percent_like("DUNSFORD_CREDIT", frac.tolist(), periods_per_year=PPY) == [],
    )
    want_thr = min(0.2, _normal_quantile(0.75) * 2.0 / math.sqrt(PPY))
    # The toolbox uses the rounded quantile 0.6745 where this uses the exact one (a 1.5e-5 relative
    # difference): the docstring says "about 0.187", so the loosened tolerance is documented.
    o.close("percent_threshold weekly", dat.percent_threshold(PPY), want_thr, rel=1e-4)
    o.close("percent_threshold without a frequency", dat.percent_threshold(), 0.2)

    o.true(
        "short sample not flagged at the default minimum of 12", dat.short_sample("FUND", 20) == []
    )
    short = dat.short_sample("DUNSFORD_CREDIT", 20, 52)
    o.true("short sample flagged against one year of weeks", len(short) == 1, str(short))

    o.true("period_noun for 52 a year", dat.period_noun(PPY) == "weekly", dat.period_noun(PPY))
    o.true("period_noun for 4 a year", dat.period_noun(4) == "quarterly", dat.period_noun(4))
    o.true("period_noun for 3 a year", dat.period_noun(3) == "4-month", dat.period_noun(3))

    freq = dat.check_frequency(dates, PPY)
    o.close("check_frequency accepts weekly Fridays", float(freq.periods_per_year), float(PPY))
    o.refuses(
        "check_frequency with monthly count on weekly dates",
        lambda: dat.check_frequency(dates, 12),
        (dat.TableError,),
        mentions="52",
    )

    table = dat.Table(dates, ["DUNSFORD_CREDIT"], pct.reshape(-1, 1))
    notes = dat.return_notes(table)
    o.finding(
        "return_notes on 20 weekly returns typed in percent (e.g. 1.6 = 1.6%): notes="
        f"{notes!r}; it reports 'moves beyond 50%' but never says the returns look like "
        "percentages "
        "(percent_like does)"
    )

    bad = perf.analyze(dates, pct, PPY)
    good = perf.analyze(dates, frac, PPY)
    growth = float(np.prod(1.0 + frac))
    want_ann = growth ** (PPY / 20) - 1.0
    o.close("annualized_return after dividing by 100", good.metrics["annualized_return"], want_ann)
    o.close(
        "annualized_volatility after dividing by 100",
        good.metrics["annualized_volatility"],
        float(np.std(frac, ddof=1) * math.sqrt(PPY)),
    )
    o.true(
        "analyze on percent returns is off by about 100x",
        abs(bad.metrics["annualized_volatility"]) > 10.0,
        f"{bad.metrics['annualized_volatility']!r}",
    )
    o.true(
        "analyze warns that the percent series looks like percentages",
        any("percentages" in s for s in bad.notes),
        " | ".join(bad.notes) or "(no notes)",
    )

    fortnightly: Any = "fortnightly"  # a name where a count belongs
    o.finding(
        "short_sample uses a default minimum of 12 bars whatever the frequency: 20 weekly returns "
        f"(about 5 months) give short_sample('FUND', 20)={dat.short_sample('FUND', 20)!r}, silently"
    )
    o.refuses(
        "an unknown frequency string",
        lambda: dat.check_frequency(dates, fortnightly),
        (TypeError,),
        mentions="periods_per_year",
    )
    return o
