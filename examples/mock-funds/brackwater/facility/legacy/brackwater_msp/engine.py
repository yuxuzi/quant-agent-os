"""The daily engine. Weights are of NAV, in USD exposure. For bar t, the book held from close t-1:

  price  = w . local return            fx = w . (fx return + local x fx return)
  cash   = (1 - funded weight) x USD rate(t-1) / 252, plus the spread when the balance is negative
  positioning fee = - |w| . fee per year / 252
  turnover fee    = - |trade| . bps, for the trade at close t-1

Targets decided at close t trade at close t + lag. A tracking-error sleeve trades only when the
ex-ante tracking error of its drifted book against the target exceeds the band.
"""

import numpy as np

from .returns import week_ends
from .strategies import sleeve_covariance

WARMUP = 63


def _month_ends(dates):
    return [i for i in range(len(dates) - 1) if dates[i].month != dates[i + 1].month]


def _decision_closes(spec, dates):
    mode = spec["rebalance"]
    warm = spec.get("warmup", WARMUP)
    if mode == "weekly":
        closes = week_ends(dates)
    elif mode == "monthly":
        closes = _month_ends(dates)
    else:
        closes = range(len(dates))
    return {c for c in closes if c >= warm}


def run_sleeve(name, spec, d, r, target_fn):
    ids = d["ids"]
    cols = [ids.index(i) for i in spec["universe"]]
    cfg = d["cfg"]
    cls = [d["cls"][j] for j in cols]
    turn = np.array([cfg["fees"]["turnover_bps"][c] for c in cls]) / 1e4
    pos = np.array([cfg["fees"]["positioning_bps_per_year"][c] for c in cls]) / 1e4 / 252
    funded = d["funded"][cols]
    usd_rate = d["rates"]["USD"]
    spread = cfg["run"]["financing_spread"]
    lag = spec.get("lag", 1)
    band = spec.get("tracking_error_band")
    bars, n = len(d["dates"]), len(cols)
    decide = _decision_closes(spec, d["dates"])
    local, fxr, usd = r["local"][:, cols], r["fx"][:, cols], r["usd"][:, cols]

    nav = np.ones(bars)
    held = np.zeros((bars, n))
    pnl = {k: np.zeros(bars) for k in ("price", "fx", "cash", "positioning_fee", "turnover_fee")}
    w = np.zeros(n)
    fee_due = 0.0
    pending = {}
    target = np.zeros(n)
    rebalances = 0
    for t in range(bars):
        if t:
            held[t] = w
            pnl["price"][t] = w @ local[t]
            pnl["fx"][t] = w @ (fxr[t] + local[t] * fxr[t])
            cash = 1.0 - w[funded].sum()
            rate = usd_rate[t - 1] + (spread if cash < 0 else 0.0)
            pnl["cash"][t] = cash * rate / 252
            pnl["positioning_fee"][t] = -np.abs(w) @ pos
            pnl["turnover_fee"][t] = -fee_due
            total = sum(p[t] for p in pnl.values())
            nav[t] = nav[t - 1] * (1 + total)
            w = w * (1 + usd[t]) / (1 + total)
            fee_due = 0.0
        if t in decide:
            cov = sleeve_covariance(t, cols, r)
            pending[t + lag] = (target_fn(t, cols, spec, d, r, cov), cov)
        if t in pending:
            target, cov = pending.pop(t)
            trade = True
            if band is not None and rebalances:
                diff = w - target
                trade = float(np.sqrt(max(diff @ cov @ diff, 0.0))) > band
            if trade:
                fee_due = np.abs(target - w) @ turn
                w = target.copy()
                rebalances += 1
    return {
        "universe": spec["universe"],
        "cols": cols,
        "nav": nav,
        "held": held,
        "pnl": pnl,
        "rebalances": rebalances,
        "book_now": w,
        "target_now": target,
    }


def nest(sleeves, spec, dates):
    """The total: fixed policy weights in each sleeve's NAV, rebalanced at month ends, lag 0."""
    names = list(spec["children"])
    policy = np.array([spec["children"][k] for k in names])
    rets = np.column_stack(
        [np.r_[0.0, sleeves[k]["nav"][1:] / sleeves[k]["nav"][:-1] - 1] for k in names]
    )
    ends = set(_month_ends(dates))
    bars = len(dates)
    nav = np.ones(bars)
    v = policy.copy()
    for t in range(1, bars):
        total = v @ rets[t]
        nav[t] = nav[t - 1] * (1 + total)
        v = v * (1 + rets[t]) / (1 + total)
        if t in ends:
            v = policy.copy()
    n_ids = max(c for s in sleeves.values() for c in s["cols"]) + 1
    look, tgt = np.zeros(n_ids), np.zeros(n_ids)
    for k, vk, pk in zip(names, v, policy, strict=True):
        look[sleeves[k]["cols"]] += vk * sleeves[k]["book_now"]
        tgt[sleeves[k]["cols"]] += pk * sleeves[k]["target_now"]
    return {
        "nav": nav,
        "parent_weights": dict(zip(names, v, strict=True)),
        "look_through": look,
        "target_look_through": tgt,
    }
