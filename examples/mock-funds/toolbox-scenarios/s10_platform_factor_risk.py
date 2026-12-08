"""Allocator at Jessop Pod Platform (6 pods): factor and style exposures, sectors, liquidity.

Quirks: six pods hold overlapping names, two of them in opposite directions in A, and one pod has a
NaN weight in B; asset H has no average daily volume (ADV); asset G's ADV is negative in a bad
vendor file; the fund's returns have 3 missing bars. Every name and number is generated.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from _harness import Outcome

from quant_toolbox.risk import (
    LIQUIDITY_BUCKETS,
    factor_exposures,
    factor_risk,
    group_exposures,
    liquidity,
    net_books,
    style_regression,
)

ASSETS = list("ABCDEFGH")
FACTORS = ["MKT", "SIZE", "VAL"]
T = 750
PERIODS = 252


def _ols_with_intercept(y: np.ndarray, x: np.ndarray) -> np.ndarray:
    design = np.column_stack([np.ones(len(x)), x])
    coefficients, *_ = np.linalg.lstsq(design, y, rcond=None)
    return np.asarray(coefficients)


def run(out: Path) -> Outcome:
    """Factor and style exposures, factor risk, sector groups, liquidity, and netted pods."""
    del out  # no files are written
    rng = np.random.default_rng(10)
    o = Outcome()
    factor_r = rng.normal(0.0002, 0.008, (T, 3)) * np.array([1.0, 0.5, 0.6])
    loadings = rng.normal(0.0, 1.0, (len(ASSETS), 3))
    asset_r = factor_r @ loadings.T + rng.normal(0.0, 0.006, (T, len(ASSETS)))
    weights = {
        "A": 0.30,
        "B": -0.10,
        "C": 0.25,
        "D": 0.05,
        "E": -0.20,
        "F": 0.15,
        "G": 0.10,
        "H": -0.05,
    }
    w = np.array([weights[a] for a in ASSETS])
    f_map = {f: factor_r[:, k] for k, f in enumerate(FACTORS)}
    a_map = {a: asset_r[:, i] for i, a in enumerate(ASSETS)}

    ols = np.column_stack(
        [_ols_with_intercept(asset_r[:, i], factor_r)[1:] for i in range(len(ASSETS))]
    )
    want_exposure = ols @ w
    got = factor_exposures(weights, a_map, f_map)
    for k, f in enumerate(FACTORS):
        o.close(f"portfolio exposure to {f} by OLS", got.exposures[f], float(want_exposure[k]))
    o.close("asset beta of D to MKT", got.asset_exposures["D"]["MKT"], float(ols[0, 3]))
    o.true("factors are not collinear", not got.collinear)
    port = asset_r @ w
    resid = port - np.column_stack([np.ones(T), factor_r]) @ _ols_with_intercept(port, factor_r)
    r2 = 1.0 - float(resid @ resid) / float(np.sum((port - port.mean()) ** 2))
    o.close("R squared by hand", got.r_squared or math.nan, r2)
    fcov = np.cov(factor_r, rowvar=False, ddof=1)
    var = float(np.var(port, ddof=1))
    shares = want_exposure * (fcov @ want_exposure) / var
    o.close(
        "factor variance shares by hand",
        float(np.max(np.abs(np.array([(got.variance_shares or {})[f] for f in FACTORS]) - shares))),
        0.0,
        abs_=1e-12,
    )
    o.close(
        "factor shares plus specific share sum to one",
        sum((got.variance_shares or {}).values()) + (got.specific_share or math.nan),
        1.0,
    )

    cov = {
        f: {g: float(PERIODS * fcov[i, j]) for j, g in enumerate(FACTORS)}
        for i, f in enumerate(FACTORS)
    }
    specific = {a: float(0.02 + 0.01 * rng.random()) for a in ASSETS}
    model = {
        a: {f: float(loadings[i, k]) for k, f in enumerate(FACTORS)} for i, a in enumerate(ASSETS)
    }
    risk = factor_risk(weights, model, cov, specific)
    big_b = loadings
    f_ann = fcov * PERIODS
    d_ann = np.diag([specific[a] for a in ASSETS])
    sigma = big_b @ f_ann @ big_b.T + d_ann
    want_vol = math.sqrt(float(w @ sigma @ w))
    o.close("factor model volatility sqrt(w'(BFB'+D)w)", risk.volatility, want_vol)
    comp = w * (sigma @ w) / want_vol
    o.close(
        "factor model contributions by hand",
        float(np.max(np.abs(np.array([(risk.contributions or {})[a] for a in ASSETS]) - comp))),
        0.0,
        abs_=1e-12,
    )
    o.close(
        "contributions sum to volatility",
        sum(risk.contributions.values()) if risk.contributions else math.nan,
        want_vol,
    )
    o.close(
        "factor plus specific shares sum to one",
        sum((risk.factor_shares or {}).values()) + (risk.specific_share or math.nan),
        1.0,
    )

    fund = 0.0002 + 1.1 * factor_r[:, 0] + 0.3 * factor_r[:, 1] + rng.normal(0.0, 0.004, T)
    fund[[10, 300, 600]] = np.nan
    style = style_regression(fund, {"MKT": factor_r[:, 0], "SIZE": factor_r[:, 1]}, PERIODS)
    keep = np.isfinite(fund)
    y = fund[keep]
    x = np.column_stack([np.ones(int(keep.sum())), factor_r[keep, 0], factor_r[keep, 1]])
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    o.close("style alpha, annualised", style.alpha, float(beta[0]) * PERIODS)
    o.close("style MKT beta", style.betas["MKT"], float(beta[1]))
    o.close("style observations drop the NaN bars", float(style.observations), float(keep.sum()))
    lags = math.floor(4 * (len(y) / 100) ** (2 / 9))
    e = y - x @ beta
    xtx_inv = np.linalg.inv(x.T @ x)
    meat = (x * e[:, None]).T @ (x * e[:, None])
    for lag in range(1, lags + 1):
        g = (x[lag:] * e[lag:, None]).T @ (x[:-lag] * e[:-lag, None])
        meat += (1 - lag / (lags + 1)) * (g + g.T)
    se_alpha = math.sqrt((xtx_inv @ meat @ xtx_inv)[0, 0])
    o.close("style alpha HAC t-stat by hand", style.alpha_t_stat, float(beta[0]) / se_alpha)
    o.refuses(
        "factor returns shorter than asset returns",
        lambda: style_regression(fund, {"MKT": factor_r[:-5, 0]}, PERIODS),
        (ValueError,),
        mentions="one value per bar",
    )

    sectors = {"A": "Tech", "B": "Tech", "C": "Energy", "D": "Energy", "E": "Banks", "F": "Banks"}
    groups = group_exposures(ASSETS, w, sectors)
    o.close("Tech net", groups["Tech"][0], w[0] + w[1])
    o.close("Tech gross", groups["Tech"][1], abs(w[0]) + abs(w[1]))
    o.true(
        "Ungrouped holds G and H",
        math.isclose(groups["Ungrouped"][1], abs(w[6]) + abs(w[7]), rel_tol=1e-12),
    )

    nav = 1.0e9
    positions = {a: weights[a] * nav for a in ASSETS}
    adv = {a: 4.0e7 + 1.0e7 * i for i, a in enumerate(ASSETS) if a != "H"}
    liq = liquidity(positions, adv)
    gross = sum(abs(v) for v in positions.values())
    o.close("days to liquidate A", liq.days["A"], abs(positions["A"]) / (0.20 * adv["A"]))
    o.true("H is listed as having no ADV", liq.no_adv == ["H"], str(liq.no_adv))
    for horizon in LIQUIDITY_BUCKETS:
        want = sum(min(abs(positions[a]), horizon * 0.20 * adv[a]) for a in adv) / gross
        o.close(f"share sold within {horizon} days", liq.within[horizon], want)
    o.close("buckets sum to one", sum(liq.buckets.values()), 1.0)
    o.close("no-ADV bucket is H's share", liq.buckets["no ADV"], abs(positions["H"]) / gross)

    bad_adv = dict(adv, G=-5.0e6)
    neg = liquidity(positions, bad_adv)
    o.true("negative ADV is listed as no ADV, as documented", "G" in neg.no_adv, str(neg.no_adv))

    pods = {
        "P1": {"A": 0.04, "B": 0.10, "H": -0.02},
        "P2": {"A": -0.03, "C": 0.05, "B": float("nan")},
        "P3": {"D": 0.07, "E": -0.04},
        "P4": {"F": 0.06, "G": 0.02},
        "P5": {"G": -0.01, "H": 0.03},
        "P6": {"C": -0.02, "E": 0.05},
    }
    netted = net_books(pods)
    summed = {
        a: sum(p.get(a, 0.0) for p in pods.values() if math.isfinite(p.get(a, 0.0)))
        for a in sorted({k for p in pods.values() for k in p})
    }
    o.close("netted weight of A", netted.weights["A"], summed["A"])
    o.true(
        "netted weights equal the sum of pods",
        all(math.isclose(netted.weights[a], summed[a], abs_tol=1e-15) for a in summed),
    )
    gross_books = sum(abs(v) for p in pods.values() for v in p.values() if math.isfinite(v))
    o.close(
        "gross of books minus netted gross is the offset", netted.offset, gross_books - netted.gross
    )
    o.close("net does not change with netting", netted.net, sum(summed.values()))
    o.finding(
        "liquidity counts a negative ADV (G's -5,000,000 in a bad vendor file) in the 'no ADV' "
        f"bucket with no warning: {neg.buckets['no ADV']:.4f} of gross; a data error is not refused"
    )
    return o


def _short_factor_error(a_map: dict[str, np.ndarray], f_map: dict[str, np.ndarray]) -> str:
    assets = {k: v.tolist() for k, v in a_map.items()}
    short = {k: v[:-3].tolist() for k, v in f_map.items()}
    try:
        factor_exposures({"A": 1.0}, assets, short)
    except Exception as exc:
        return f"{type(exc).__name__}: {str(exc)[:120]}"
    return "no error"
