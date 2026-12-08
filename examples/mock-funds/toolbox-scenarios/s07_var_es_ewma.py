"""Risk at Garroway Macro (daily, fat tails): historical and parametric VaR/ES, ES, EWMA.

Quirks: 1,500 daily Student-t(4) returns for three assets; the book's worst day is a planted 6-sigma
loss; the toolbox takes a `cutoff` (5% tail), not a confidence level, so a 95% user may pass 0.95.
Every name and number is generated.
"""

from __future__ import annotations

from pathlib import Path
from statistics import NormalDist

import numpy as np
from _harness import Outcome

from quant_toolbox import performance
from quant_toolbox.risk import (
    EWMA_DECAY,
    ewma_covariance,
    expected_shortfall,
    expected_shortfall_contributions,
    value_at_risk,
)

T = 1500
PERIODS = 252
NORMAL = NormalDist()


def _historical_var(x: np.ndarray, cutoff: float) -> float:
    """The cutoff percentile with linear interpolation between order statistics (numpy only)."""
    ordered = np.sort(x)
    position = (len(ordered) - 1) * cutoff
    low = int(np.floor(position))
    high = min(low + 1, len(ordered) - 1)
    return float(ordered[low] + (position - low) * (ordered[high] - ordered[low]))


def _moments(x: np.ndarray) -> tuple[float, float]:
    """Bias-adjusted sample skewness (G1) and excess kurtosis (G2), by their formulas."""
    n = len(x)
    d = x - x.mean()
    m2 = float(np.mean(d**2))
    g1 = float(np.mean(d**3)) / m2**1.5
    g2 = float(np.mean(d**4)) / m2**2 - 3.0
    skew = float(np.sqrt(n * (n - 1)) / (n - 2) * g1)
    kurt = float(((n + 1) * g2 + 6.0) * (n - 1) / ((n - 2) * (n - 3)))
    return skew, kurt


def _ewma(returns: np.ndarray, decay: float) -> np.ndarray:
    """Normalised EWMA covariance by recursion on running sums (numpy only), annualised."""
    numerator = np.zeros((returns.shape[1], returns.shape[1]))
    denominator = 0.0
    for row in returns:
        numerator = decay * numerator + np.outer(row, row)
        denominator = decay * denominator + 1.0
    return numerator / denominator * PERIODS


def run(out: Path) -> Outcome:
    """Historical and parametric VaR and ES, ES contributions, and EWMA covariance."""
    rng = np.random.default_rng(7)
    o = Outcome()
    t_draws = rng.standard_t(4, size=(T, 3)) / np.sqrt(2.0)  # variance 1 for df 4
    returns = t_draws * np.array([0.010, 0.007, 0.012]) + 0.0002
    weights = np.array([0.5, 0.3, 0.4])
    worst_bar = 700
    returns[worst_bar] = np.array(
        [-0.06, -0.042, -0.072]
    )  # a planted loss, several sigma for the book
    book = returns @ weights

    for cutoff, label in ((0.05, "95%"), (0.01, "99%")):
        want_var = _historical_var(book, cutoff)
        tail = book[book <= want_var]
        o.close(f"historical VaR {label}", value_at_risk(book, cutoff), want_var)
        o.close(f"performance VaR {label}", performance.value_at_risk(book, cutoff), want_var)
        o.close(f"historical ES {label}", expected_shortfall(book, cutoff), float(tail.mean()))
        o.close(
            f"performance ES {label}",
            performance.expected_shortfall(book, cutoff),
            float(tail.mean()),
        )

        contrib = expected_shortfall_contributions(weights, returns, cutoff)
        want_contrib = (returns[book <= want_var] * weights).mean(axis=0)
        o.close(
            f"ES contributions {label} by asset",
            float(np.max(np.abs(contrib - want_contrib))),
            0.0,
            abs_=1e-12,
        )
        o.close(f"ES contributions {label} sum to ES", float(contrib.sum()), float(tail.mean()))

    sd = float(np.std(book, ddof=1))
    mean = float(np.mean(book))
    skew, kurt = _moments(book)
    z_day = (book[worst_bar] - mean) / sd
    o.true(
        "the planted day is the book's worst bar", int(np.argmin(book)) == worst_bar, str(worst_bar)
    )
    o.true("the planted day is a loss of at least 5 sigma", z_day <= -5.0, f"z = {z_day:.2f}")
    o.true(
        "book skew and kurtosis are fat-tailed",
        kurt > 0.0 and skew < 0.0,
        f"skew {skew:.3f} kurt {kurt:.3f}",
    )
    for cutoff in (0.05, 0.01):
        z = NORMAL.inv_cdf(cutoff)
        gaussian_var = mean + z * sd
        o.close(
            f"parametric gaussian VaR {cutoff}",
            performance.parametric_var(book, cutoff),
            gaussian_var,
        )
        o.close(
            f"parametric gaussian ES {cutoff}",
            performance.parametric_expected_shortfall(book, cutoff),
            mean - sd * NORMAL.pdf(z) / cutoff,
        )
        zc = (
            z
            + (z**2 - 1) * skew / 6
            + (z**3 - 3 * z) * kurt / 24
            - (2 * z**3 - 5 * z) * skew**2 / 36
        )
        o.close(
            f"parametric Cornish-Fisher VaR {cutoff}",
            performance.parametric_var(book, cutoff, method="cornish_fisher"),
            mean + zc * sd,
        )
    o.true(
        "VAR_METHODS names both methods", performance.VAR_METHODS == ("gaussian", "cornish_fisher")
    )
    o.true(
        "Cornish-Fisher is deeper than Gaussian at 1% with fat tails",
        performance.parametric_var(book, 0.01, method="cornish_fisher")
        < performance.parametric_var(book, 0.01),
    )

    decay = EWMA_DECAY
    want_cov = _ewma(returns, decay)
    o.close(
        "EWMA covariance by recursion",
        float(np.max(np.abs(ewma_covariance(returns, PERIODS) - want_cov))),
        0.0,
        abs_=1e-12,
    )
    half = 0.5 ** (1.0 / 20)
    o.close(
        "EWMA with halflife 20 bars",
        float(
            np.max(np.abs(ewma_covariance(returns, PERIODS, halflife=20) - _ewma(returns, half)))
        ),
        0.0,
        abs_=1e-12,
    )

    o.refuses("confidence 1.5", lambda: value_at_risk(book, 1.5), (ValueError,), mentions="cutoff")
    o.true(
        "a 95% confidence passed as cutoff gives the upper tail (kept: a valid quantile)",
        value_at_risk(book, 0.95) > 0.0,
    )
    o.refuses(
        "an unknown method",
        lambda: performance.parametric_var(book, method="student"),
        (ValueError,),
        mentions="Unknown method",
    )
    o.refuses(
        "decay outside (0, 1)",
        lambda: ewma_covariance(returns, PERIODS, decay=1.5),
        (ValueError,),
        mentions="decay",
    )

    o.finding(
        f"value_at_risk(book, 0.95) returns {value_at_risk(book, 0.95):.6f}, a positive number, "
        "with no warning: a 95% confidence passed as cutoff is the 95th percentile, not a VaR"
    )
    o.refuses(
        "halflife and decay together",
        lambda: ewma_covariance(returns, PERIODS, halflife=20, decay=0.5),
        (ValueError,),
        mentions="not both",
    )
    o.finding(
        "the 95%/99% historical quantile rule (linear interpolation) is not stated in "
        "value_at_risk's "
        "docstring; it is only in the expected-shortfall contributions module"
    )
    return o
