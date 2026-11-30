"""Merrow Partners' pod and firm tools: plain Python and pandas, no platform imports.

`merrow_server.py` registers these as they are. Each takes weights and returns as pandas objects
(the platform passes them by dataset reference) and states its convention in `expose`.

Conventions shared by every tool:
- Weights are start-of-day positions as fractions of the pod's NAV; cash is not a column, so a
  pod's gross is the sum of absolute weights and its net is the sum of weights.
- Returns are daily net returns of the pod. The market factor is the same day's market return.
- A date is an ISO date that is a row of the weights dataset; a day with no row is refused.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

ANNUAL = 250
GROSS_MAX, GROSS_WARN = 2.0, 1.8
NET_MAX, NET_WARN = 0.30, 0.25
BETA_MAX, BETA_WARN = 0.5, 0.4
STOP, STOP_WARN = -0.05, -0.04
WINDOW = 60


class ToolInputError(ValueError):
    """Raised when a request cannot be answered, with what to change."""


def _row(frame: pd.DataFrame, as_of: str, name: str) -> pd.Series:
    stamp = pd.Timestamp(as_of)
    if stamp not in frame.index:
        raise ToolInputError(
            f"{as_of} is not a row of {name} (it runs {frame.index[0].date()} to "
            f"{frame.index[-1].date()}); pass a trading day in that range."
        )
    row = frame.loc[stamp].fillna(0.0)
    assert isinstance(row, pd.Series)
    return row


def _status(value: float, warn: float, breach: float, *, below: bool = False) -> str:
    """Return pass, warn, or breach for ``value`` against thresholds; ``below`` for drawdowns."""
    if below:
        return "breach" if value <= breach else "warn" if value <= warn else "pass"
    return "breach" if value > breach else "warn" if value > warn else "pass"


def _slope(y: np.ndarray, x: np.ndarray) -> float:
    """Ordinary least squares slope of ``y`` on ``x`` (with an intercept)."""
    var = float(np.var(x))
    return float(np.cov(y, x, ddof=0)[0, 1] / var) if var > 0 else float("nan")


class LimitCheck(BaseModel):
    """One pod's limits on one day, each with its value and status."""

    as_of: str
    pod_gross: float
    pod_net: float
    beta_ex_ante: float = Field(description="Sum of weight times each name's beta")
    beta_realised: float = Field(description="OLS slope of pod returns on market, trailing window")
    drawdown: float = Field(description="Pod wealth below its running peak, from the first return")
    status: dict[str, str]
    limits: dict[str, float]
    breaches: list[str]


def limit_check(
    portfolio: pd.DataFrame,
    names_beta: pd.Series,
    returns: pd.Series,
    market: pd.Series,
    as_of: str,
) -> LimitCheck:
    """Check one pod's gross, net, beta, and drawdown limits on ``as_of``.

    Gross is the sum of absolute weights; net is the sum of weights; the ex-ante beta weights each
    name's beta. The realised beta is the OLS slope of the pod's returns on the market over the
    trailing 60 days to ``as_of``. The drawdown is the pod's wealth below its running peak on
    ``as_of``, counting from its first return. Each limit is breach beyond its maximum, warn
    beyond its warning level, and pass otherwise; a drawdown breaches at or below -5%.

    Args:
        portfolio: The pod's weights, dates by instruments.
        names_beta: Each instrument's beta (ref_security.beta).
        returns: The pod's daily net returns, dates.
        market: The market factor's daily returns, dates.
        as_of: The check day, such as 2026-07-15.
    """
    weights = _row(portfolio, as_of, "portfolio")
    gross = float(weights.abs().sum())
    net = float(weights.sum())
    beta_names = names_beta.reindex(weights.index).fillna(0.0)
    ex_ante = float((weights * beta_names).sum())
    stamp = pd.Timestamp(as_of)
    window = returns.loc[returns.index <= stamp].tail(WINDOW)
    market_window = market.reindex(window.index)
    realised = _slope(window.to_numpy(), market_window.to_numpy())
    wealth = (1.0 + returns.loc[returns.index <= stamp]).cumprod()
    drawdown = float(wealth.iloc[-1] / max(1.0, float(wealth.max())) - 1.0)
    status = {
        "gross": _status(gross, GROSS_WARN, GROSS_MAX),
        "net": _status(abs(net), NET_WARN, NET_MAX),
        "beta": _status(abs(ex_ante), BETA_WARN, BETA_MAX),
        "drawdown": _status(drawdown, STOP_WARN, STOP, below=True),
    }
    return LimitCheck(
        as_of=as_of,
        pod_gross=gross,
        pod_net=net,
        beta_ex_ante=ex_ante,
        beta_realised=realised,
        drawdown=drawdown,
        status=status,
        limits={
            "gross_max": GROSS_MAX,
            "net_max": NET_MAX,
            "beta_max": BETA_MAX,
            "drawdown_stop": STOP,
        },
        breaches=sorted(name for name, state in status.items() if state == "breach"),
    )


class FirmExposure(BaseModel):
    """Every pod's exposures and the firm's, with overlapping names netted across pods."""

    as_of: str
    pods: dict[str, dict[str, float]]
    firm_gross_netted: float
    firm_gross_sum_of_pods: float
    netting_offset: float = Field(description="Sum of pod gross less firm gross netted by name")
    firm_net: float
    firm_beta_ex_ante: float


def firm_exposure(
    weights: pd.DataFrame,
    names_beta: pd.Series,
    as_of: str,
) -> FirmExposure:
    """Aggregate every pod's weights on ``as_of`` into firm exposure, netting shared names.

    The weights dataset has one column per ``pod|instrument``. Firm gross is the sum of absolute
    net positions per instrument across pods, so a name one pod buys and another sells nets out;
    the sum of pods' own gross is shown beside it, and their difference is the netting offset.
    Firm net and firm beta are sums over every pod, which netting does not change.

    Args:
        weights: Every pod's start-of-day weights, dates by ``pod|instrument`` columns.
        names_beta: Each instrument's beta (ref_security.beta).
        as_of: The day to aggregate, such as 2026-07-15.
    """
    row = _row(weights, as_of, "weights")
    per_pod: dict[str, pd.Series] = {}
    for column, value in row.items():
        pod, _, name = str(column).partition("|")
        if not name:
            raise ToolInputError(f"Column '{column}' is not pod|instrument; check the dataset.")
        per_pod.setdefault(pod, pd.Series(dtype=float))
        per_pod[pod].loc[name] = value
    netted = pd.Series(0.0, index=sorted({n for s in per_pod.values() for n in s.index}))
    summary: dict[str, dict[str, float]] = {}
    for pod in sorted(per_pod):
        held = per_pod[pod]
        netted = netted.add(held, fill_value=0.0)
        summary[pod] = {
            "gross": float(held.abs().sum()),
            "net": float(held.sum()),
            "beta_ex_ante": float((held * names_beta.reindex(held.index).fillna(0.0)).sum()),
        }
    gross_sum = sum(s["gross"] for s in summary.values())
    gross_netted = float(netted.abs().sum())
    return FirmExposure(
        as_of=as_of,
        pods=summary,
        firm_gross_netted=gross_netted,
        firm_gross_sum_of_pods=gross_sum,
        netting_offset=gross_sum - gross_netted,
        firm_net=float(netted.sum()),
        firm_beta_ex_ante=float((netted * names_beta.reindex(netted.index).fillna(0.0)).sum()),
    )


class Allocation(BaseModel):
    """Capital shares by trailing Sharpe ratio."""

    as_of: str
    window_days: int
    sharpe: dict[str, float]
    share: dict[str, float]
    note: str = ""


def allocate(returns: pd.DataFrame, as_of: str) -> Allocation:
    """Share capital across pods in proportion to each pod's positive trailing Sharpe ratio.

    The Sharpe ratio is the mean daily return over the sample standard deviation (n-1) of the
    trailing 60 daily returns to ``as_of``, times the square root of 250, with a zero risk-free
    rate. A pod with a Sharpe ratio at or below zero gets no capital. When no pod is positive, every
    share is zero and the note says so: nothing is allocated rather than split at random.

    Args:
        returns: Every pod's daily net returns, dates by pods.
        as_of: The last day of the trailing window, such as 2026-07-15.
    """
    _row(returns, as_of, "returns")
    stamp = pd.Timestamp(as_of)
    window = returns.loc[returns.index <= stamp].tail(WINDOW).fillna(0.0)
    sharpe = window.mean() / window.std(ddof=1) * np.sqrt(ANNUAL)
    positive = sharpe.clip(lower=0.0)
    total = float(positive.sum())
    share = positive / total if total > 0 else positive * 0.0
    note = "" if total > 0 else "No pod has a positive trailing Sharpe ratio; nothing is allocated."
    return Allocation(
        as_of=as_of,
        window_days=len(window),
        sharpe={str(k): float(v) for k, v in sharpe.items()},
        share={str(k): float(v) for k, v in share.items()},
        note=note,
    )


class StopReport(BaseModel):
    """Where a pod stands against its drawdown stop."""

    as_of: str
    drawdown: float
    peak_date: str = Field(description="Day of the running peak, or start before any gain")
    status: str
    first_breach_date: str | None = Field(description="First day at or below the stop, if any")
    first_warning_date: str | None = Field(description="First day at or below the warning level")


def drawdown_stop(returns: pd.Series, stop: float = STOP, warn: float = STOP_WARN) -> StopReport:
    """Monitor a pod's drawdown from its running peak against its stop.

    Wealth starts at 1 before the first return, so a loss on the first day counts. The drawdown on
    a day is wealth over its running peak (at least 1), less one. A day at or below ``stop`` is a
    breach, and the first such day is reported; a day at or below ``warn`` is a warning. The status
    is for the last day.

    Args:
        returns: The pod's daily net returns, dates.
        stop: The drawdown that breaches, a negative fraction; -0.05 by default.
        warn: The drawdown that warns, between the stop and zero; -0.04 by default.
    """
    if returns.empty:
        raise ToolInputError("The pod has no returns to monitor.")
    wealth = (1.0 + returns.fillna(0.0)).cumprod()
    peak = wealth.cummax().clip(lower=1.0)
    drawdown = wealth / peak - 1.0
    last = drawdown.index[-1]
    peak_day = wealth.loc[:last].idxmax() if float(wealth.loc[:last].max()) > 1.0 else None
    breach = drawdown[drawdown <= stop]
    warning = drawdown[drawdown <= warn]
    status = _status(float(drawdown.iloc[-1]), warn, stop, below=True)
    return StopReport(
        as_of=last.date().isoformat(),
        drawdown=float(drawdown.iloc[-1]),
        peak_date=peak_day.date().isoformat() if peak_day is not None else "start",
        status=status,
        first_breach_date=breach.index[0].date().isoformat() if len(breach) else None,
        first_warning_date=warning.index[0].date().isoformat() if len(warning) else None,
    )
