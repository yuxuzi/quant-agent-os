"""Covariance: a blend of a weekly sample estimate and a daily EWMA, shrunk toward constant
correlation. Everything annualised."""

import numpy as np

from .returns import WEEKLY, weekly_returns


def sample(returns, periods):
    return np.cov(returns, rowvar=False, ddof=1) * periods


def ewma(returns, periods, halflife):
    decay = 0.5 ** (1.0 / halflife)
    w = decay ** np.arange(returns.shape[0] - 1, -1, -1)
    w /= w.sum()
    return (returns * w[:, None]).T @ returns * periods


def shrink_constant_correlation(cov, intensity):
    vol = np.sqrt(np.diag(cov))
    corr = cov / np.outer(vol, vol)
    n = len(vol)
    mean = (corr.sum() - n) / (n * (n - 1))
    target = mean * np.outer(vol, vol)
    np.fill_diagonal(target, vol**2)
    return (1 - intensity) * cov + intensity * target


def blended(daily_usd, dates, cfg, end=None):
    """The model's covariance from the returns up to ``end`` (inclusive; all by default)."""
    end = daily_usd.shape[0] - 1 if end is None else end
    daily = daily_usd[1 : end + 1]
    levels = np.cumprod(1 + daily_usd[: end + 1], axis=0)
    weekly = weekly_returns(levels, dates[: end + 1])
    a = cfg["blend_weekly_sample"]
    cov = a * sample(weekly, WEEKLY) + (1 - a) * ewma(daily, 252, cfg["halflife_days"])
    return shrink_constant_correlation(cov, cfg["shrink_to_constant_correlation"])
