"""Halyard Systematic Macro's own tools: plain Python and pandas, no platform imports.

`halyard_server.py` registers these as they are. Each takes prices, positions, and reference data
as pandas objects (the platform passes them by dataset reference) and states its convention.

Conventions shared by every tool:
- Prices are daily closes. A continuous price is back-adjusted (the store builds it); a contract
  price is the contract's own close in its currency. A missing price is NaN, never zero.
- A date is an ISO date that is a row of the price dataset; a day with no row is refused.
- Returns are log returns. A year has 252 trading days, except where a tool states 365.25 days.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from quant_toolbox.research import volatility_scale

LOOKBACKS = (21, 63, 126)
TRADING_DAYS = 252
CALENDAR_DAYS_PER_YEAR = 365.25


class ToolInputError(ValueError):
    """Raised when a request cannot be answered, with what to change."""


class TrendSignal(BaseModel):
    """Time-series momentum of each root on one day."""

    as_of: str
    signals: dict[str, dict[str, float]] = Field(
        description="Per root: the sign (+1 or -1) of each lookback's log return, and the mean"
    )
    lookbacks_days: list[int]


class VolTargetWeights(BaseModel):
    """Volatility-targeted notional weight of each root on one day, unlevered per root."""

    as_of: str
    target_vol: float
    weights: dict[str, float] = Field(description="Signal times min(cap, target / volatility)")
    annual_vol: dict[str, float] = Field(description="Sample std of the trailing log returns")


class CarryBasis(BaseModel):
    """Annualised basis between the two nearest listed contracts of each root."""

    as_of: str
    carry: dict[str, dict[str, object]] = Field(
        description="Per root: the near and far contract codes, and the annual carry"
    )


class BookPnl(BaseModel):
    """Profit and loss of a book in USD, and its peak initial margin."""

    days: int
    pnl_usd_total: float
    pnl_usd_by_root: dict[str, float]
    peak_margin_usd: float
    financing: str = "not modelled: no cash or financing rate is in the inputs"


def _position(frame: pd.DataFrame, as_of: str) -> int:
    stamp = pd.Timestamp(as_of)
    if stamp not in frame.index:
        where = frame.index.searchsorted(stamp)
        nearest = frame.index[max(where - 1, 0) : where + 1]
        listed = ", ".join(d.date().isoformat() for d in nearest)
        raise ToolInputError(
            f"{as_of} is not a row of the dataset (it runs {frame.index[0].date()} to "
            f"{frame.index[-1].date()}); the nearest dates are {listed}."
        )
    return int(frame.index.get_loc(stamp))


def _root(code: str) -> str:
    return code.split("_", 1)[0]


def _roots(frame: pd.DataFrame) -> list[str]:
    return sorted({str(c) for c in frame.columns})


def trend_signal(prices: pd.DataFrame, as_of: str) -> TrendSignal:
    """Time-series momentum: the sign of each lookback's log return on ``as_of``, and their mean.

    Convention: sign(ln(P_t / P_{t-L})) for L in 21, 63 and 126 rows, on the back-adjusted
    continuous price; the mean of the three signs lies in [-1, 1]. A root without enough history
    for a lookback is refused for that lookback, with the first date it can answer.
    """
    j = _position(prices, as_of)
    out: dict[str, dict[str, float]] = {}
    for root in _roots(prices):
        series = prices[root].astype(float)
        signs: dict[str, float] = {}
        for lookback in LOOKBACKS:
            if j - lookback < 0:
                first = prices.index[lookback].date().isoformat()
                raise ToolInputError(
                    f"{root} needs {lookback} rows before {as_of}; answer from {first}."
                )
            change = math.log(float(series.iloc[j]) / float(series.iloc[j - lookback]))
            signs[f"lookback_{lookback}"] = 1.0 if change > 0 else -1.0
        signs["combined"] = sum(signs.values()) / len(LOOKBACKS)
        out[root] = signs
    return TrendSignal(as_of=as_of, signals=out, lookbacks_days=list(LOOKBACKS))


def vol_target_weights(
    prices: pd.DataFrame, as_of: str, target_vol: float = 0.10, cap: float = 2.0, window: int = 60
) -> VolTargetWeights:
    """Volatility-targeted weights: trend combined signal times min(cap, target / vol).

    Convention: vol is the sample standard deviation (n - 1) of the last ``window`` daily log
    returns, times sqrt(252); each root is sized alone (no correlation, so no portfolio vol), and
    the weight is a fraction of the book's notional before the book's own capital is applied.
    ``target_vol`` must lie in (0, 1] and ``cap`` in (0, 5].
    """
    if not 0 < target_vol <= 1 or not 0 < cap <= 5:
        raise ToolInputError("target_vol must be in (0, 1] and cap in (0, 5].")
    trend = trend_signal(prices, as_of)
    j = _position(prices, as_of)
    if j < window:
        raise ToolInputError(f"{window} returns end on {as_of}; it has {j}; choose a later date.")
    roots = _roots(prices)
    # returns[i] is the log return into price row i + 1, so the window of ``window`` returns
    # ending on row j is returns[j - window : j], and its last entry is at i = j - 1.
    returns = np.diff(np.log(prices[roots].astype(float).to_numpy()), axis=0)
    sized = volatility_scale(returns, target_vol, TRADING_DAYS, window, cap=cap)[j - 1]
    # The toolbox returns the scale only, so the vol is read back from target / (uncapped scale).
    unclipped = volatility_scale(returns, target_vol, TRADING_DAYS, window, cap=math.inf)[j - 1]
    for k, root in enumerate(roots):
        if not math.isfinite(float(unclipped[k])):
            raise ToolInputError(
                f"{root} has no volatility over the {window} returns ending {as_of} (a flat or "
                "missing price); choose a later date or leave the root out."
            )
    weights = {r: trend.signals[r]["combined"] * float(sized[k]) for k, r in enumerate(roots)}
    vols = {r: target_vol / float(unclipped[k]) for k, r in enumerate(roots)}
    return VolTargetWeights(as_of=as_of, target_vol=target_vol, weights=weights, annual_vol=vols)


def contract_carry(prices: pd.DataFrame, expiry: pd.Series, as_of: str) -> CarryBasis:
    """Annualised carry from the two nearest listed contracts of each root on ``as_of``.

    ``expiry`` maps each contract code to its expiry as an integer YYYYMMDD. Convention: carry =
    ln(P_far / P_near) x 365.25 / (calendar days between the two expiries); positive is contango.
    A root with one listed contract on the date has no carry and is reported with a null.
    """
    _position(prices, as_of)
    row = prices.loc[pd.Timestamp(as_of)]
    out: dict[str, dict[str, object]] = {}
    for root in sorted({_root(str(c)) for c in prices.columns}):
        listed = [
            str(code)
            for code in prices.columns
            if _root(str(code)) == root and not math.isnan(float(row[code]))
        ]
        listed.sort(key=lambda code: int(expiry[code]))
        if len(listed) < 2:
            out[root] = {"near": listed[0] if listed else None, "far": None, "annual": None}
            continue
        near, far = listed[0], listed[1]
        days = _days(int(expiry[far])) - _days(int(expiry[near]))
        annual = math.log(float(row[far]) / float(row[near])) * CALENDAR_DAYS_PER_YEAR / days
        out[root] = {"near": near, "far": far, "annual": annual}
    return CarryBasis(as_of=as_of, carry=out)


def _days(yyyymmdd: int) -> int:
    stamp = pd.Timestamp(str(yyyymmdd))
    return int(stamp.value // (86_400 * 10**9))


def book_pnl_usd(
    prices: pd.DataFrame,
    quantities: pd.DataFrame,
    multiplier: pd.Series,
    fx: pd.DataFrame,
    initial_margin_local: pd.Series,
) -> BookPnl:
    """Profit and loss in USD of a book's contract quantities, and its peak initial margin.

    ``fx`` holds, for each contract column, USD per unit of that contract's currency (the store's
    ``fx_contract`` dataset).

    Convention: P&L on day t = sum over contracts of quantity at close t-1 x multiplier x (close t
    - close t-1, in the contract's currency) x USD per unit of that currency on day t. Quantities
    are signed contracts; a contract not held is 0. Margin on day t = sum of |quantity| x initial
    margin (local) x USD fx on t; the peak is over all days. Financing is not modelled. A held
    contract with no price on a day is refused, not treated as flat.
    """
    if not prices.index.equals(fx.index):
        raise ToolInputError("prices and fx must have the same dates.")
    qty = quantities.reindex(index=prices.index, columns=prices.columns).fillna(0.0).astype(float)
    px = prices.astype(float)
    fx_c = fx.reindex(index=prices.index, columns=prices.columns).astype(float)
    mult = multiplier.reindex(prices.columns).astype(float)
    margin = initial_margin_local.reindex(prices.columns).astype(float)
    held_prev = qty.shift(1).fillna(0.0)
    change = px.diff()
    bad = (held_prev != 0) & change.isna()
    if bool(bad.to_numpy().any()):
        day, code = next((d, c) for d in bad.index for c in bad.columns if bool(bad.at[d, c]))
        raise ToolInputError(f"{code} is held into {day.date()} but has no price that day.")
    pnl = (held_prev * change * fx_c).fillna(0.0) * mult
    total = float(pnl.to_numpy().sum())
    by_root = pnl.sum(axis=0).groupby([_root(str(c)) for c in pnl.columns]).sum()
    peak = float((qty.abs() * margin * fx_c).fillna(0.0).sum(axis=1).max())
    pnl_by_root = {str(k): float(v) for k, v in by_root.items()}
    return BookPnl(
        days=len(prices.index),
        pnl_usd_total=total,
        pnl_usd_by_root=pnl_by_root,
        peak_margin_usd=peak,
    )
