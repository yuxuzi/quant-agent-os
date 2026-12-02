"""How a metric is shown: as a percentage, a ratio, or a count, by its name."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

PERCENT = frozenset(
    {
        "annualized_return",
        "annualized_volatility",
        "max_drawdown",
        "value_at_risk",
        "expected_shortfall",
        "hit_rate",
        "alpha",
        "active_return",
        "tracking_error",
        "volatility",
        "gross_annualized_return",
        "average_turnover",
        "annual_turnover",
        "positive_rank_ic_share",
        "best",
        "worst",
        "average_gain",
        "average_loss",
        "positive_share",
        "parametric_var",
        "parametric_expected_shortfall",
        "probabilistic_sharpe_ratio",
        "deflated_sharpe_ratio",
    }
)
COUNT = frozenset({"bars", "forced_exits", "delistings", "folds", "out_of_sample_bars"})
METRIC_KINDS: dict[str, str] = {name: "percent" for name in PERCENT} | {
    name: "count" for name in COUNT
}


def metric_kind(name: str, kinds: Mapping[str, str] | None = None) -> str:
    """``percent``, ``count``, or ``ratio`` (anything not named), for a metric's name."""
    return {**METRIC_KINDS, **(kinds or {})}.get(name, "ratio")


def format_metric(
    name: str, value: Any, *, ratio_digits: int = 4, kinds: Mapping[str, str] | None = None
) -> str:
    """Show a metric: percentages with two decimals, counts whole, ratios with ``ratio_digits``.

    None and NaN are ``n/a``, and text is shown as it is.
    """
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    if isinstance(value, bool) or not isinstance(value, int | float):
        return str(value)
    kind = metric_kind(name, kinds)
    if kind == "count":
        return f"{value:.0f}"
    if kind == "percent":
        return f"{value:.2%}"
    return f"{value:.{ratio_digits}f}"


ACRONYMS = {
    "var": "VaR",
    "cvar": "CVaR",
    "psr": "PSR",
    "dsr": "DSR",
    "ic": "IC",
    "ir": "IR",
    "mtd": "MTD",
    "qtd": "QTD",
    "ytd": "YTD",
    "itd": "ITD",
    "cagr": "CAGR",
}
FREQUENCY_NAMES = {252: "daily", 52: "weekly", 12: "monthly", 4: "quarterly", 1: "annual"}
PERIOD_NAMES = {252: "day", 52: "week", 12: "month", 4: "quarter", 1: "year"}


def label(name: str) -> str:
    """A metric's name as words: ``sharpe_ratio`` is ``Sharpe ratio``, and an acronym keeps its
    capitals: ``parametric_var`` is ``Parametric VaR``, ``mtd`` is ``MTD``. ``beta`` is a word."""
    words = [ACRONYMS.get(word, word) for word in name.replace("_", " ").lower().split()]
    if words:
        words[0] = words[0][:1].upper() + words[0][1:]
    return " ".join(words)


def frequency_name(periods_per_year: int) -> str:
    """``daily``, ``weekly``, ``monthly``, ``quarterly``, or ``annual``; else the count."""
    return FREQUENCY_NAMES.get(periods_per_year, f"{periods_per_year} a year")


def period_name(periods_per_year: int) -> str:
    """The word for one period: ``day``, ``week``, ``month``, ``quarter``, or ``year``."""
    return PERIOD_NAMES.get(periods_per_year, "period")
