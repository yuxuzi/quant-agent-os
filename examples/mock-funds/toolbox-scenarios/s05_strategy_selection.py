"""Research head at Eastleigh Systematic (picking 1 of 40 backtests): is the best Sharpe ratio real?

Quirks: the winning backtest has a negatively skewed return stream (four -3% shocks), and 40 trials
were run.
Every name and number is generated.
"""

from __future__ import annotations

import math
from pathlib import Path
from statistics import NormalDist

import numpy as np
from _harness import Outcome

from quant_toolbox import performance as perf

PPY = 252
TRIALS = 40
EULER = 0.5772156649015329
PHI = NormalDist()  # the standard normal, for the independent known answers


def _moments(r: np.ndarray) -> tuple[float, float, float, float]:
    """Per-bar Sharpe, population skew g3, population kurtosis g4, and n, numpy only."""
    d = r - r.mean()
    m2 = float(np.mean(d**2))
    g3 = float(np.mean(d**3)) / m2**1.5
    g4 = float(np.mean(d**4)) / m2**2
    return float(r.mean() / r.std(ddof=1)), g3, g4, float(r.size)


def _spread(sr: float, g3: float, g4: float) -> float:
    """The Bailey and Lopez de Prado term 1 - g3 SR + (g4 - 1) / 4 SR^2."""
    return 1.0 - g3 * sr + (g4 - 1.0) / 4.0 * sr * sr


def run(out: Path) -> Outcome:
    """Check the Sharpe inference against the published formulas, with numpy and math only."""
    rng = np.random.default_rng(5)
    o = Outcome()
    n = 1008
    shocks = rng.normal(0.0002, 0.01, (TRIALS, n))
    for k in range(TRIALS):  # four -3% shocks per trial: negative skew
        shocks[k, rng.choice(n, 4, replace=False)] -= 0.03
    annual = np.array([np.mean(x) / np.std(x, ddof=1) * math.sqrt(PPY) for x in shocks])
    best = int(np.argmax(annual))
    r = shocks[best]
    trial_var = float(np.var(annual, ddof=1))

    sr, g3, g4, _ = _moments(r)
    spread = _spread(sr, g3, g4)
    sr_ann = sr * math.sqrt(PPY)
    o.true("winner's skew is negative", g3 < 0.0, f"g3={g3:.4f}")

    # Toolbox skewness and kurtosis are bias-adjusted G1, G2; population g3, g4 feed the formulas.
    g1 = g3 * math.sqrt(n * (n - 1)) / (n - 2)
    g2 = (g4 - 3.0) * (n + 1) * (n - 1) / ((n - 2) * (n - 3)) + 6.0 * (n - 1) / ((n - 2) * (n - 3))
    o.close("skewness (G1)", perf.skewness(r), g1)
    o.close("excess_kurtosis (G2)", perf.excess_kurtosis(r), g2)

    o.close(
        "sharpe_standard_error",
        perf.sharpe_standard_error(r, PPY),
        math.sqrt(spread / (n - 1)) * math.sqrt(PPY),
    )
    psr = PHI.cdf((sr - 0.0) * math.sqrt(n - 1) / math.sqrt(spread))
    o.close("probabilistic_sharpe_ratio vs 0", perf.probabilistic_sharpe_ratio(r, PPY, 0.0), psr)
    bench = 0.5
    psr_b = PHI.cdf((sr - bench / math.sqrt(PPY)) * math.sqrt(n - 1) / math.sqrt(spread))
    o.close(
        "probabilistic_sharpe_ratio vs 0.5", perf.probabilistic_sharpe_ratio(r, PPY, bench), psr_b
    )

    e_max_ann = math.sqrt(trial_var) * (
        (1 - EULER) * PHI.inv_cdf(1 - 1 / TRIALS) + EULER * PHI.inv_cdf(1 - 1 / (TRIALS * math.e))
    )
    o.close(
        "expected_maximum_sharpe (annual)",
        perf.expected_maximum_sharpe(TRIALS, trial_var),
        e_max_ann,
    )
    threshold_bar = e_max_ann / math.sqrt(PPY)
    dsr = PHI.cdf((sr - threshold_bar) * math.sqrt(n - 1) / math.sqrt(spread))
    o.close("deflated_sharpe_ratio", perf.deflated_sharpe_ratio(r, PPY, TRIALS, trial_var), dsr)
    o.true(
        "the best Sharpe does not survive the deflation",
        dsr < 0.95,
        f"DSR={dsr:.4f}, annual SR={sr_ann:.3f}",
    )

    z95 = PHI.inv_cdf(0.95)
    mintrl = 1.0 + spread * (z95 / sr) ** 2
    o.close(
        "minimum_track_record (95%, vs 0)", perf.minimum_track_record(r, PPY, 0.0, 0.95), mintrl
    )
    o.true(
        "minimum track record NaN when benchmark above the Sharpe",
        math.isnan(perf.minimum_track_record(r, PPY, sr_ann + 1.0)),
    )
    o.true(
        "minimum track record fits inside the sample", mintrl < n, f"needs {mintrl:.0f} bars vs {n}"
    )

    o.refuses(
        "trials=0 in the expected maximum",
        lambda: perf.expected_maximum_sharpe(0, trial_var),
        (ValueError,),
        mentions="trials",
    )
    o.refuses(
        "trials=0 in the deflated Sharpe",
        lambda: perf.deflated_sharpe_ratio(r, PPY, 0, trial_var),
        (ValueError,),
        mentions="trials",
    )
    o.true(
        "a NaN Sharpe benchmark gives NaN, not 0",
        math.isnan(perf.probabilistic_sharpe_ratio(r, PPY, math.nan)),
    )
    return o
