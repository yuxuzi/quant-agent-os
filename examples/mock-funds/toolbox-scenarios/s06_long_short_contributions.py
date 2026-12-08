"""Risk manager at Fenwick Market Neutral (50 names, long/short): who drives portfolio volatility?

Quirks: 50 long/short names on 500 daily bars with three planted factors; one name (N07) has 10
missing days, which the toolbox turns into a NaN volatility without a word; a constant cash column
with zero return; a net weight of 10% in cash. Every name and number is generated.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from _harness import Outcome

from quant_toolbox.risk import (
    correlation_summary,
    euler_contributions,
    exposures,
    risk_shares,
    volatility_contributions,
)

N = 50
T = 500
PERIODS = 252
CASH_WEIGHT = 0.10


def _num(value: float | None) -> float:
    return math.nan if value is None else value


def run(out: Path) -> Outcome:
    """Euler contributions, risk shares, exposures, and correlations for a 50-name book."""
    rng = np.random.default_rng(6)
    o = Outcome()
    names = [f"N{i:02d}" for i in range(N)]
    factors = rng.normal(0.0, 0.01, (T, 3))
    loadings = rng.normal(0.0, 1.0, (N, 3))
    returns = factors @ loadings.T + rng.normal(0.0, 0.01, (T, N))
    returns[100:110, 7] = np.nan  # N07 has 10 missing days
    weights = rng.normal(0.0, 0.03, N)
    weights -= weights.mean()  # market neutral across the names
    # Hand-made clean matrix: drop every bar with a missing name, then add the cash column.
    keep = np.isfinite(returns).all(axis=1)
    clean = np.hstack([returns[keep], np.zeros((int(keep.sum()), 1))])
    labels = [*names, "CASH"]
    w = np.r_[weights, CASH_WEIGHT]
    weight_map = {name: float(value) for name, value in zip(labels, w, strict=True)}
    series_map = {name: clean[:, i].tolist() for i, name in enumerate(labels)}

    cov = np.cov(clean, rowvar=False, ddof=1) * PERIODS
    vol = float(np.sqrt(w @ cov @ w))
    percent = w * (cov @ w) / vol**2

    book = volatility_contributions(weight_map, series_map, PERIODS)
    o.close("portfolio volatility sqrt(w'Sw)", book.volatility, vol)
    o.close(
        "component sum equals volatility",
        sum(_num(c.component) for c in book.contributions.values()),
        vol,
    )
    o.close(
        "percent contributions sum to one",
        sum(_num(c.percent) for c in book.contributions.values()),
        1.0,
    )
    got_percent = np.array([_num(book.contributions[name].percent) for name in labels])
    o.close(
        "every percent contribution", float(np.max(np.abs(got_percent - percent))), 0.0, abs_=1e-12
    )
    vols = np.sqrt(np.diag(cov))
    o.close(
        "diversification ratio",
        float(book.diversification_ratio or math.nan),
        float(np.abs(w) @ vols / vol),
    )
    o.close("cash has zero volatility", book.contributions["CASH"].volatility, 0.0, abs_=1e-12)

    euler = euler_contributions(labels, w, cov)
    o.close("euler_contributions volatility", euler.volatility, vol)
    shares = risk_shares(w, clean)
    raw_cov = np.cov(clean, rowvar=False, ddof=1)
    want_shares = w * (raw_cov @ w) / (w @ raw_cov @ w)
    o.close(
        "risk shares equal w(Cw)/w'Cw", float(np.max(np.abs(shares - want_shares))), 0.0, abs_=1e-12
    )
    o.close("risk shares sum to one", float(shares.sum()), 1.0)

    expo = exposures(w)
    o.close("gross exposure", expo.gross, float(np.abs(w).sum()))
    o.close("net exposure", expo.net, float(w.sum()))
    o.close("long minus short equals gross", expo.long - expo.short, expo.gross)

    corr_names = [names[0], names[7], names[12], names[30], names[41]]
    corr = correlation_summary({name: returns[:, labels.index(name)] for name in corr_names})
    want_corr = np.corrcoef(clean[:, [labels.index(name) for name in corr_names]], rowvar=False)
    o.close(
        "correlation matrix by numpy",
        float(np.max(np.abs(corr.matrix - want_corr))),
        0.0,
        abs_=1e-10,
    )
    o.close("observations after dropping bars", float(corr.observations), float(keep.sum()))

    o.refuses(
        "weights not matching assets",
        lambda: volatility_contributions({"GHOST": 0.5}, {"N00": series_map["N00"]}, PERIODS),
        (ValueError,),
        mentions="No returns for",
    )
    o.refuses(
        "an empty book",
        lambda: volatility_contributions({}, {}, PERIODS),
        (ValueError,),
        mentions="at least one weight",
    )

    raw_weights = {name: weight_map[name] for name in labels}
    raw_series = {name: returns[:, i].tolist() for i, name in enumerate(names)}
    raw_series["CASH"] = [0.0] * T
    raw = volatility_contributions(raw_weights, raw_series, PERIODS)
    o.finding(
        "volatility_contributions with N07's 10 NaN returns gives volatility "
        f"{raw.volatility!r} and raises nothing; no docstring says missing returns are refused "
        "or dropped"
    )
    raw_shares = risk_shares(weights, returns)
    o.finding(
        "risk_shares with the same NaN returns silently counts them as 0 and gives shares summing "
        f"to {raw_shares.sum():.6f} (N07 share {raw_shares[7]:.4f}), where "
        "volatility_contributions gives NaN"
    )
    o.finding(
        "exposures of an empty array returns "
        f"{exposures(np.array([])).gross!r} gross and raises nothing (a book with no positions)"
    )
    o.finding(
        "no toolbox helper drops bars with a missing name; the listwise drop and cash column took "
        "4 hand-written lines, and the weight/series dict building 4 more"
    )
    return o
