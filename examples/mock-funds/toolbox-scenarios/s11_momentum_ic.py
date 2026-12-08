"""Quant researcher at Kelmscott Quant: is 12-1 momentum predictive? IC, IC decay, HAC t-stat.

Quirks: a planted link (the signal at bar s predicts the return of bar s + 2, about IC 0.05), 30
names that enter late (NaN prices before listing), a sector grouping, and a size and beta exposure
with 5 missing betas. Every name and number is generated.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from _harness import Outcome
from numpy.typing import NDArray

from quant_toolbox.research import (
    MIN_PAIRS,
    demean_by_group,
    forward_returns,
    hac_t_stat,
    ic_decay,
    ic_summary,
    information_coefficient,
    momentum,
    neutralize,
    newey_west_lags,
    winsorize,
    zscore,
)

FloatArray = NDArray[np.float64]
BARS, NAMES, LATE, SIGMA, PLANT = 160, 300, 30, 0.05, 0.05


def np_zscore(x: FloatArray) -> FloatArray:
    """Each row minus its mean over finite values, over its standard deviation (ddof 0)."""
    out = np.full(x.shape, np.nan)
    for t, row in enumerate(x):
        ok = np.isfinite(row)
        if ok.any():
            out[t, ok] = (row[ok] - row[ok].mean()) / row[ok].std()
    return out


def make_panel(rng: np.random.Generator) -> FloatArray:
    """Monthly prices: the signal at bar s sets the return of bar s + 2.

    Returns the prices, with the late listings applied.
    """
    eps = rng.normal(0.0, SIGMA, (BARS, NAMES))
    prices = np.ones((BARS, NAMES))
    for b in range(1, BARS):
        ret = eps[b].copy()
        s = b - 2
        if s >= 12:
            mom = prices[s - 1] / prices[s - 12] - 1.0
            ret += PLANT * SIGMA * np_zscore(mom[None, :])[0]
        prices[b] = prices[b - 1] * (1.0 + ret)
    late = rng.choice(NAMES, LATE, replace=False)
    for name in late:
        prices[: int(rng.integers(20, 100)), name] = np.nan
    return prices


def np_momentum(p: FloatArray) -> FloatArray:
    """Bar t: price at bar t - 1 over price at bar t - 12, minus one."""
    out = np.full(p.shape, np.nan)
    out[12:] = p[11:-1] / p[:-12] - 1.0
    return out


def np_forward(p: FloatArray, horizon: int = 1) -> FloatArray:
    """Bar s: return from bar s + 1 to bar s + 1 + horizon, one bar after the signal."""
    out = np.full(p.shape, np.nan)
    out[: BARS - 1 - horizon] = p[1 + horizon :] / p[1 : BARS - horizon] - 1.0
    return out


def np_ic(sig: FloatArray, fwd: FloatArray) -> FloatArray:
    """Spearman correlation per bar over the names valid in both (no ties in these data)."""
    out = np.full(sig.shape[0], np.nan)
    for t in range(sig.shape[0]):
        ok = np.isfinite(sig[t]) & np.isfinite(fwd[t])
        if ok.sum() >= MIN_PAIRS:
            a = np.argsort(np.argsort(sig[t][ok])).astype(float)
            b = np.argsort(np.argsort(fwd[t][ok])).astype(float)
            out[t] = np.corrcoef(a, b)[0, 1]
    return out


def np_nw_t(x: FloatArray, lags: int) -> float:
    """Newey-West t-statistic of the mean, Bartlett weights, population variance."""
    x = x[np.isfinite(x)]
    d = x - x.mean()
    v = float(d @ d) / x.size
    for lag in range(1, lags + 1):
        v += 2.0 * (1.0 - lag / (lags + 1.0)) * float(d[lag:] @ d[:-lag]) / x.size
    return float(x.mean() / math.sqrt(v / x.size))


def same_array(o: Outcome, name: str, got: FloatArray, want: FloatArray) -> None:
    """NaN in the same places, and the same values elsewhere to 1e-12."""
    o.true(f"{name}: NaN in the same bars", np.array_equal(np.isnan(got), np.isnan(want)))
    both = np.isfinite(got) & np.isfinite(want)
    o.close(f"{name}: max abs error", float(np.max(np.abs(got[both] - want[both]))), 0.0)


def run(out: Path) -> Outcome:
    """12-1 momentum IC, decay, and HAC t-stat against numpy, with the transforms checked."""
    rng = np.random.default_rng(11)  # seed = scenario number
    o = Outcome()
    prices = make_panel(rng)
    groups = [f"sector-{g}" for g in rng.integers(0, 6, NAMES)]
    size = rng.normal(size=NAMES)
    beta = rng.normal(1.0, 0.3, NAMES)
    beta[rng.choice(NAMES, 5, replace=False)] = np.nan  # five missing betas
    exposures = np.column_stack([size, beta])

    mom_np = np_momentum(prices)
    fwd_np = np_forward(prices)
    raw = momentum(prices, 12, 1)
    same_array(o, "momentum 12-1", raw, mom_np)

    z_np = np_zscore(mom_np)
    same_array(o, "zscore", zscore(mom_np), z_np)

    w_np = np.clip(
        z_np,
        np.nanquantile(z_np, 0.01, axis=1, keepdims=True),
        np.nanquantile(z_np, 0.99, axis=1, keepdims=True),
    )
    same_array(o, "winsorize 1%/99%", winsorize(z_np, 0.01, 0.99), w_np)

    grouped = np.full(z_np.shape, np.nan)
    for t in range(BARS):
        for g in set(groups):
            idx = [i for i, label in enumerate(groups) if label == g]
            row = z_np[t, idx]
            grouped[t, idx] = row - np.nanmean(row) if np.isfinite(row).any() else np.nan
    same_array(o, "demean_by_group", demean_by_group(z_np, groups), grouped)

    neut_np = np.full(z_np.shape, np.nan)
    for t in range(BARS):
        ok = np.isfinite(z_np[t]) & np.isfinite(exposures).all(axis=1)
        design = np.column_stack([np.ones(ok.sum()), exposures[ok]])
        coef, *_ = np.linalg.lstsq(design, z_np[t, ok], rcond=None)
        neut_np[t, ok] = z_np[t, ok] - design @ coef
    same_array(o, "neutralize on size and beta", neutralize(z_np, exposures), neut_np)

    ic_np = np_ic(mom_np, fwd_np)
    same_array(o, "rank IC per bar", information_coefficient(mom_np, fwd_np, rank=True), ic_np)
    pearson = information_coefficient(mom_np, fwd_np)
    o.true(
        "Pearson IC is finite on every bar with a forward return",
        bool(np.isfinite(pearson[12:-2]).all()),
    )

    summary = ic_summary(mom_np, prices)
    finite = ic_np[np.isfinite(ic_np)]
    o.close("mean rank IC", summary["mean_rank_ic"], float(finite.mean()))
    o.close("positive rank IC share", summary["positive_rank_ic_share"], float((finite > 0).mean()))
    o.close("rank IC std (ddof 1)", summary["rank_ic_std"], float(finite.std(ddof=1)))
    o.close("rank IC IR", summary["rank_ic_ir"], float(finite.mean() / finite.std(ddof=1)))
    o.true(
        "planted IC of about 0.05 is recovered",
        abs(float(finite.mean()) - PLANT) < 0.03,
        f"mean rank IC {finite.mean():.4f}",
    )

    lags1 = newey_west_lags(finite.size)
    o.close(
        "newey_west_lags(n)", float(lags1), float(math.floor(4 * (finite.size / 100) ** (2 / 9)))
    )
    # The lag count is the larger of the Newey-West default and horizon - 1 (docstring: "covers").
    rule = math.floor(4 * (finite.size / 100) ** (2 / 9))
    o.close("hac_t_stat, horizon 1 (default lags)", hac_t_stat(ic_np, 1), np_nw_t(ic_np, rule))
    o.close("hac_t_stat, horizon 8 (lags = 7 > default)", hac_t_stat(ic_np, 8), np_nw_t(ic_np, 7))

    decay = ic_decay(mom_np, prices, max_horizon=3)
    for h in (1, 2, 3):
        want = float(np.nanmean(np_ic(mom_np, np_forward(prices, h))))
        o.close(f"IC decay mean at horizon {h}", decay["mean_rank_ic"][h - 1], want)

    o.refuses(
        "a trade lag of -1", lambda: forward_returns(prices, lag=-1), (ValueError,), mentions="lag"
    )
    o.true(
        "fewer than MIN_PAIRS names: NaN on every bar (documented)",
        bool(np.all(np.isnan(information_coefficient(mom_np[:, :2], fwd_np[:, :2], rank=True)))),
    )
    o.finding(
        "hac_t_stat lags are max(Newey-West default, horizon - 1), not horizon - 1: horizon 1 and "
        "horizon 3 both give 7.8669 (default lags 4), against 9.4572 with no lags; the docstring "
        "only that the lag count 'covers' the overlap"
    )
    return o
