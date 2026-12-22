"""Attribution: P&L by source linked over the period (Carino), covariance risk contributions of the
look-through book, and the FX sleeve's expected carry."""

import numpy as np


def _k(r):
    return np.where(np.abs(r) < 1e-12, 1.0, np.log1p(r) / np.where(r == 0, 1, r))


def carino_linked(sleeve):
    pnl = sleeve["pnl"]
    daily = sum(pnl.values())
    total = sleeve["nav"][-1] / sleeve["nav"][0] - 1
    k_total = np.log1p(total) / total
    kt = _k(daily)
    return {src: float((kt * v).sum() / k_total) for src, v in pnl.items()}


def risk_contributions(weights, cov, ids):
    vol = float(np.sqrt(weights @ cov @ weights))
    marginal = cov @ weights / vol
    return {
        "volatility": vol,
        "percent": {i: float(weights[j] * marginal[j] / vol) for j, i in enumerate(ids)},
    }


def expected_carry(book, d):
    t = len(d["dates"]) - 1
    ccys = [d["ccy"][d["ids"].index(i)] for i in d["cfg"]["sleeve"]["fx_carry"]["universe"]]
    diff = np.array([d["rates"][c][t] - d["rates"]["USD"][t] for c in ccys])
    return float(book @ diff)
