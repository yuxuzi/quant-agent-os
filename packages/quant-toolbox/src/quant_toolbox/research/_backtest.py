"""A backtest of signal-driven weights: lagged trades, a rebalance schedule, drift, and costs.

Timing convention: a signal is known at the close of bar t. With ``lag`` bars of delay, the
weights built from it are first held over bar t + 1 + lag. ``lag=0`` trades at the signal's
own close (the most optimistic choice); the default, `TRADE_LAG`, trades at the next close. A
signal study uses the same convention, so its IC describes what this backtest can earn.

Rebalancing: the book trades to its target weights every ``rebalance_every`` bars, counted from
the first close with a position to take. In between, holdings drift with prices, and every
rebalance trades the target minus the drifted holdings. Costs are charged on those trades. Or,
with ``rebalance_on``, the book also trades on the closes the mask marks, such as month ends;
`rebalance_dates` builds that mask.

Missing prices: an asset can only be traded at a close where it has a price, so a position is
carried through a gap and earns the move over the gap when prices resume. A position in an
asset whose prices stop for good earns ``delisting_return`` once and is then written off, at no
trading cost.

Costs: ``cost_bps`` is charged per unit of one-way turnover, on actual trades, either one rate
for every asset or one rate per asset. ``costs[t]`` is the charge over bar t as a fraction of the
book. `cost_drag` summarizes what costs take from a backtest.

Cash and financing: with ``cash_return``, the balance the book does not hold in its ``funded``
assets (one minus their weight) earns that return over each bar, and a negative balance also pays
``financing_spread``. Cash is part of ``gross`` and is reported on its own as ``cash``, so the book
drifts by the total return, cash included. Holding cost: with ``holding_bps``, each asset's
gross position is charged a rate per year, accrued per bar as ``1 / periods_per_year`` of it, and
reported as ``holding_costs``. So ``net = gross - costs - holding_costs``, and between trades the
book drifts by the net return: a position's weight after a bar is its value over the book's value
after that bar's costs. A cost is paid from cash, so a fully invested book holds a little more than
one (about the cost) after a costly bar, until it next rebalances.

Splits: `walk_forward_splits` gives rolling train and test ranges, and `purged_kfold_splits`
contiguous test folds with every other bar as training (López de Prado, 2018, ch. 7). ``purge``
drops the training bars just before a test range, whose labels (forward returns over several
bars) would overlap it; ``embargo`` drops the training bars just after a test fold, whose
features may still carry its information.
"""

from __future__ import annotations

import datetime as dt
import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, cast

import numpy as np
import numpy.typing as npt

from quant_toolbox._numeric import check_periods
from quant_toolbox._types import BoolArray, FloatArray
from quant_toolbox.data import as_calendar, default_calendar
from quant_toolbox.performance import bar_returns
from quant_toolbox.research._evaluation import DELISTING_RETURN, TRADE_LAG

IntArray = npt.NDArray[np.intp]
# The periods a calendar's period_ends takes: week, month, quarter, year.
_Period = Literal["W", "M", "Q", "Y"]
_PERIODS = ("W", "M", "Q", "Y")


@dataclass(frozen=True)
class BacktestResult:
    """Per-bar results of a backtest; ``held[t]`` is the book over bar t, as weights of its value
    at the start of the bar.

    ``gross`` includes ``cash``, the return the unfunded balance earns (zero unless
    `run_backtest` got ``cash_return``). ``costs`` are the trading costs and ``holding_costs`` the
    holding costs, both as fractions of the book; ``net = gross - costs - holding_costs``. Each
    cost is per bar, and a per-cost array is zero when that cost is off.
    """

    gross: FloatArray
    net: FloatArray
    turnover: FloatArray
    held: FloatArray
    forced_exits: FloatArray
    costs: FloatArray = field(default_factory=lambda: np.zeros(0))  # charged per bar, of the book
    cash: FloatArray = field(default_factory=lambda: np.zeros(0))  # cash return, in gross
    holding_costs: FloatArray = field(default_factory=lambda: np.zeros(0))  # per bar, of the book


@dataclass(frozen=True)
class CostDrag:
    """What trading costs take from a backtest, annualised.

    Returns are arithmetic means per bar times ``periods_per_year``; turnover is one-way.
    """

    gross_return: float
    net_return: float
    cost_drag: float  # gross minus net
    annual_turnover: float
    cost_per_turnover_bps: float  # the cost charged per unit of one-way turnover, on average
    break_even_bps: float  # the rate per unit of turnover at which mean net is 0, to first order


def run_backtest(
    prices: FloatArray,
    weights: FloatArray,
    *,
    cost_bps: float | FloatArray,
    lag: int = TRADE_LAG,
    rebalance_every: int = 1,
    delisting_return: float | FloatArray = DELISTING_RETURN,
    rebalance_on: BoolArray | None = None,
    cash_return: float | FloatArray | None = None,
    funded: BoolArray | None = None,
    financing_spread: float = 0.0,
    holding_bps: float | FloatArray | None = None,
    periods_per_year: int | None = None,
    closed: BoolArray | None = None,
    delisted: BoolArray | None = None,
    listed: BoolArray | None = None,
) -> BacktestResult:
    """Return per-bar gross and net returns, turnover, the weights held, and forced exits.

    ``cost_bps`` is charged per unit of one-way turnover (half the sum of absolute trades), on
    actual trades: one rate, or an array with one rate per asset. A fee per traded notional is
    twice this rate. A negative rate is a rebate, such as a maker rebate, and adds to the net
    return. ``delisting_return`` is likewise one return or one per asset, and ``delisted`` one
    flag per asset the firm declared delisted (see `quant_toolbox.performance.bar_returns`).
    ``listed`` is one flag per price row and asset; its first True-to-False transition books the
    delisting return even on the final row. It cannot be combined with ``delisted``.
    ``rebalance_on``, one flag per bar, marks the closes that also rebalance; it replaces
    ``rebalance_every``, which must then stay 1. The first close with a position always trades.

    ``cash_return`` is the return the unfunded balance earns per bar: one rate, or one per bar
    (row 0 is unused). The unfunded balance is one minus the weight of the ``funded`` assets (one
    boolean per asset; all assets when None), so a book of unfunded assets holds cash. A negative
    balance also pays ``financing_spread``, per bar, as its rate is added to ``cash_return``.
    These keywords are off by default, and passing ``funded`` or ``financing_spread`` without
    ``cash_return`` is an error.

    ``holding_bps`` is a holding cost per year on the gross position, one rate or one per asset:
    each bar charges ``|held| x holding_bps / 10_000 / periods_per_year``, so a year of bars
    charges the rate once over its gross notional. ``periods_per_year`` is the bars a year (252
    for daily bars, 52 for weekly, 12 for monthly) and is required with ``holding_bps``.

    ``closed``, one flag per row of ``prices``, marks the closes at which the market is closed:
    nothing trades at a closed close, and a trade that falls due there waits for the next open
    close, where the target then in force applies. A closed row's asset returns are declared zero,
    and a nonzero one is an error. Cash, financing, and holding costs accrue on a closed row as on
    any row. Without ``closed`` the results are those of a run with every close open.

    ``listed`` is one flag per price row and asset; its first True-to-False transition books the
    delisting return even on the final row. A finite reference price before first listing is
    allowed but is not tradable; a finite price after delisting is refused. ``listed`` and
    ``delisted`` cannot be combined.
    """
    if np.ndim(weights) != 2 or np.shape(prices) != np.shape(weights):
        raise ValueError(
            f"prices and weights need one row per bar and one column per asset each; got "
            f"shapes {np.shape(prices)} and {np.shape(weights)}."
        )
    missing = np.argwhere(~np.isfinite(weights))
    if missing.size:
        bar, asset = (int(at) for at in missing[0])
        raise ValueError(
            f"weights hold {len(missing)} missing or infinite values, the first at bar {bar}, "
            f"asset column {asset}: give 0 for no position."
        )
    if lag < 0:
        raise ValueError("lag must be zero or more bars.")
    if rebalance_every < 1:
        raise ValueError("rebalance_every must be at least one bar.")
    if rebalance_on is not None:
        if rebalance_every != 1:
            raise ValueError(
                "rebalance_on and rebalance_every both set the schedule: give one, or "
                "leave rebalance_every at 1 with rebalance_on."
            )
        if np.shape(rebalance_on) != (weights.shape[0],):
            raise ValueError(
                f"rebalance_on needs one flag per bar ({weights.shape[0]}), "
                f"got shape {np.shape(rebalance_on)}."
            )
    shut: BoolArray | None = None
    if closed is not None:
        shut = np.asarray(closed, dtype=bool)
        if shut.shape != (weights.shape[0],):
            raise ValueError(
                f"closed needs one flag per row of prices ({weights.shape[0]}), got shape "
                f"{shut.shape}."
            )
    listed_mask: BoolArray | None = None
    if listed is not None:
        listed_mask = np.asarray(listed, dtype=bool)
        if listed_mask.shape != weights.shape:
            raise ValueError(
                f"listed needs one flag per price row and asset {weights.shape}, "
                f"got shape {listed_mask.shape}."
            )
    rates = np.asarray(cost_bps, dtype=np.float64)
    if rates.ndim not in (0, 1) or (rates.ndim == 1 and rates.size != weights.shape[-1]):
        raise ValueError("cost_bps must be one rate, or one rate per asset (column of weights).")
    bad = np.flatnonzero(~np.isfinite(rates.ravel()))  # a negative rate is a rebate
    if bad.size:
        where = f" (asset column {int(bad[0])})" if rates.ndim == 1 else ""
        raise ValueError(f"cost_bps must be a finite number of basis points{where}.")
    bars, assets = int(weights.shape[0]), int(weights.shape[-1])
    cash_rates, funded_mask = _cash_terms(cash_return, funded, financing_spread, bars, assets)
    holding_per_bar = _holding_terms(holding_bps, periods_per_year, assets)
    asset_returns, exits = bar_returns(
        prices, delisting_return, delisted=delisted, listed=listed_mask
    )
    if shut is not None:
        asset_returns = zero_closed_returns(asset_returns, shut)
    priced = np.isfinite(prices)
    if listed_mask is not None:
        priced &= listed_mask
    gone = np.cumsum(exits, axis=0) > 0  # delisted on or before this bar
    held: FloatArray = np.zeros((bars, assets))
    gross: FloatArray = np.zeros(bars)
    traded: FloatArray = np.zeros(bars)
    charged: FloatArray = np.zeros(bars)  # per-asset rates: sum of |trade| * rate / 2, in bps
    cash: FloatArray = np.zeros(bars)
    holding: FloatArray = np.zeros(bars)
    drifted: FloatArray = np.zeros(assets)  # the book at the last close, before trading
    first: int | None = None
    waiting = False  # a trade fell due at a closed close and waits for the next open one
    for bar in range(1, bars):
        close = bar - 1  # trades for this bar happen at the previous close
        target = weights[close - lag] if close >= lag else np.zeros(assets)
        if first is None and np.any(target != 0.0):
            first = close
        if rebalance_on is None:
            due = first is not None and (close - first) % rebalance_every == 0
        else:
            due = first is not None and (close == first or bool(rebalance_on[close]))
        before = drifted * ~gone[close]  # a written-off position is simply gone
        if shut is not None:
            due = due or waiting
            waiting = due and bool(shut[close])
            due = due and not waiting
        held[bar] = np.where(due & priced[close], target, before)
        trades = np.abs(held[bar] - before)
        traded[bar] = float(trades.sum()) / 2.0
        if rates.ndim == 1:
            charged[bar] = float(trades @ rates) / 2.0
        gross[bar] = float(held[bar] @ asset_returns[bar])
        if cash_rates is not None:
            unfunded = 1.0 - float(held[bar][funded_mask].sum())
            rate = cash_rates[bar] + (financing_spread if unfunded < 0.0 else 0.0)
            cash[bar] = unfunded * rate
            gross[bar] += cash[bar]
        if holding_per_bar is not None:
            holding[bar] = float(np.abs(held[bar]) @ holding_per_bar)
        # The book ends the bar worth 1 + net (its costs paid), so each position's weight is its
        # value over that: held x (1 + r) / (1 + net). With no costs net is gross, unchanged.
        cost = (traded[bar] * float(rates) if rates.ndim == 0 else charged[bar]) / 10_000.0
        growth = 1.0 + gross[bar] - cost - holding[bar]
        if growth > 0.0:
            drifted = held[bar] * (1.0 + asset_returns[bar]) / growth
        else:  # the book lost everything
            drifted = np.zeros(assets)
    costs = traded * float(rates) / 10_000.0 if rates.ndim == 0 else charged / 10_000.0
    net = gross - costs - holding
    forced = (exits & (held != 0.0)).sum(axis=1).astype(np.float64)
    return BacktestResult(
        gross=gross,
        net=net,
        turnover=traded,
        held=held,
        forced_exits=forced,
        costs=costs,
        cash=cash,
        holding_costs=holding,
    )


def zero_closed_returns(
    returns: FloatArray, closed: BoolArray, *, first_row: int = 0
) -> FloatArray:
    """A copy of ``returns`` with the closed cells' NaN set to exactly 0; any other is refused.

    A closed bar's asset returns are declared zero, and a vendor delivers NaN on a holiday, so
    both are accepted and both are 0. ``closed`` is one flag per row (the whole market is closed)
    or one per cell (bars by assets). A nonzero return names its row (``first_row`` is the row
    number of ``returns[0]``) and asset. This is the one rule `run_backtest`, `walk_forward`, and
    `prices_from_returns` share.
    """
    values = np.array(returns, dtype=np.float64)
    shut = np.asarray(closed, dtype=bool)
    if shut.ndim == 1:
        shut = np.broadcast_to(shut[:, None], values.shape)
    bad = np.argwhere(shut & np.isfinite(values) & (values != 0.0))
    if bad.size:
        row, asset = int(bad[0][0]), int(bad[0][1])
        raise ValueError(
            f"row {row + first_row} is closed, so its asset returns are declared zero (or "
            f"missing), but asset column {asset} has a return of {values[row, asset]:g}: give "
            "the closed row's prices as the last close's."
        )
    values[shut & np.isnan(values)] = 0.0
    return values


def _cash_terms(
    cash_return: float | FloatArray | None,
    funded: BoolArray | None,
    financing_spread: float,
    bars: int,
    assets: int,
) -> tuple[FloatArray | None, BoolArray]:
    """Check the cash keywords; return the rate per bar and the funded mask, or None when off."""
    if cash_return is None:
        if funded is not None or financing_spread != 0.0:
            raise ValueError(
                "funded and financing_spread need cash_return, the rate the unfunded balance "
                "earns: give cash_return, or leave both out."
            )
        return None, np.ones(assets, dtype=bool)
    rates = np.asarray(cash_return, dtype=np.float64)
    if rates.ndim not in (0, 1) or (rates.ndim == 1 and rates.size != bars):
        raise ValueError(f"cash_return must be one rate, or one rate per bar ({bars}).")
    if not np.isfinite(rates).all() or not math.isfinite(financing_spread):
        raise ValueError("cash_return and financing_spread must be finite rates.")
    mask = np.ones(assets, dtype=bool) if funded is None else np.asarray(funded, dtype=bool)
    if mask.shape != (assets,):
        raise ValueError(f"funded needs one flag per asset ({assets}), got shape {mask.shape}.")
    return np.broadcast_to(rates, (bars,)).astype(np.float64), mask


def _holding_terms(
    holding_bps: float | FloatArray | None, periods_per_year: int | None, assets: int
) -> FloatArray | None:
    """Check the holding keywords; return the rate per asset per bar, or None when off."""
    if holding_bps is None:
        if periods_per_year is not None:
            raise ValueError("periods_per_year needs holding_bps: give both, or leave both out.")
        return None
    if periods_per_year is None:
        raise ValueError(
            "holding_bps is a rate per year: give periods_per_year, the bars a year "
            "(252 for daily bars, 52 for weekly, 12 for monthly)."
        )
    check_periods(periods_per_year)
    rates = np.asarray(holding_bps, dtype=np.float64)
    if rates.ndim not in (0, 1) or (rates.ndim == 1 and rates.size != assets):
        raise ValueError("holding_bps must be one rate, or one rate per asset (column of weights).")
    if not np.isfinite(rates).all():
        raise ValueError("holding_bps must be a finite number of basis points a year.")
    return np.broadcast_to(rates, (assets,)).astype(np.float64) / 10_000.0 / periods_per_year


def prices_from_returns(returns: FloatArray, closed: BoolArray | None = None) -> FloatArray:
    """A wealth index with one more row than ``returns``, for `run_backtest` and `has_history`.

    Row j + 1 is the close of bar j, row 0 the close before. Each column is priced from the close
    before its first finite return, and is NaN before it, so a late listing has no price until it
    lists; a missing return is a missing price, bridged by the last one when returns resume, and
    returns that stop make prices that stop. A column with no return is NaN throughout. Unlike
    `quant_toolbox.performance.wealth`, which carries wealth through a gap, nothing is priced that
    did not trade.

    ``closed`` marks the bars on which the market is closed, one flag per bar or one per bar and
    asset. A closed bar's return must be 0 or NaN (any other value is refused, as in
    `run_backtest`), and its price is the last close carried forward, so a NaN price then means
    "not listed" only. A closed bar before an asset's first finite return stays NaN. Without
    ``closed`` a missing return is a missing price, as before.
    """
    values = np.asarray(returns, dtype=np.float64)
    if values.ndim != 2:
        raise ValueError(
            f"returns need one row per bar and one column per asset; got {values.shape}."
        )
    if values.shape[0] == 0:  # no bar: the close before the first, which nothing has
        return np.full((1, values.shape[1]), np.nan)
    valid = np.isfinite(values)
    if closed is not None:
        shut = np.asarray(closed, dtype=bool)
        if shut.shape not in ((values.shape[0],), values.shape):
            raise ValueError(
                f"closed needs one flag per bar ({values.shape[0]}) or one per bar and asset "
                f"{values.shape}; got shape {shut.shape}."
            )
        values = zero_closed_returns(values, shut)  # refuses a return that is not 0 or NaN
        cells = np.broadcast_to(shut[:, None], values.shape) if shut.ndim == 1 else shut
        started = np.cumsum(valid, axis=0) > 0  # a finite return at or before this bar
        valid = valid | (cells & started)
    wealth = np.cumprod(1.0 + np.where(valid, values, 0.0), axis=0)
    prices: FloatArray = np.vstack([np.ones((1, values.shape[1])), wealth])
    prices[1:][~valid] = np.nan
    listed = valid.any(axis=0)
    first = np.argmax(valid, axis=0)
    for column in np.flatnonzero(listed):
        prices[: first[column], column] = np.nan
        prices[first[column], column] = (
            1.0 if first[column] == 0 else wealth[first[column] - 1, column]
        )
    prices[:, ~listed] = np.nan
    return prices


def cost_drag(result: BacktestResult, periods_per_year: int) -> CostDrag:
    """Gross and net annualised mean return, cost drag, turnover, and the break-even cost.

    Cost drag is gross minus net, so it includes holding costs when `run_backtest` charged them,
    and so does the cost per unit of turnover derived from it. The break-even cost is
    ``mean(gross) / mean(turnover)`` in basis points: the one rate per unit of one-way turnover
    that would take the mean net return to zero, to first order (costs are paid from the book, so
    a different rate moves the later trades a little). It and the cost per unit of turnover are NaN
    without turnover. Bar 0, before any trade, is included.
    """
    check_periods(periods_per_year)
    gross = float(np.mean(result.gross)) if result.gross.size else math.nan
    net = float(np.mean(result.net)) if result.net.size else math.nan
    turnover = float(np.mean(result.turnover)) if result.turnover.size else math.nan
    traded = turnover > 0.0
    return CostDrag(
        gross_return=gross * periods_per_year,
        net_return=net * periods_per_year,
        cost_drag=(gross - net) * periods_per_year,
        annual_turnover=turnover * periods_per_year,
        cost_per_turnover_bps=(gross - net) / turnover * 10_000.0 if traded else math.nan,
        break_even_bps=gross / turnover * 10_000.0 if traded else math.nan,
    )


def walk_forward_splits(
    n_bars: int,
    train: int,
    test: int,
    step: int | None = None,
    start: int = 0,
    *,
    purge: int = 0,
    embargo: int = 0,
) -> list[tuple[range, range]]:
    """Rolling ``(train, test)`` bar ranges from bar ``start``; each test follows its train.

    ``purge`` drops the last bars of each training range, so labels that span several bars do
    not reach into the test. ``embargo`` matters only when training data follows a test, as in
    `purged_kfold_splits`; here it is accepted, checked, and has no effect.
    """
    if train <= 0 or test <= 0:
        raise ValueError("train and test must be positive numbers of bars.")
    if purge < 0 or embargo < 0:
        raise ValueError("purge and embargo must be zero or more bars.")
    if purge >= train:
        raise ValueError(f"purge ({purge}) must be shorter than the training range ({train}).")
    splits = []
    while start + train + test <= n_bars:
        splits.append(
            (range(start, start + train - purge), range(start + train, start + train + test))
        )
        start += step or test
    return splits


def purged_kfold_splits(
    n_bars: int, folds: int, *, purge: int = 0, embargo: int = 0
) -> list[tuple[IntArray, range]]:
    """K contiguous test folds, each trained on every other bar less a purge and an embargo.

    Returns ``(train, test)`` per fold: ``train`` is a sorted array of bar indices and ``test``
    a range. The first ``n_bars % folds`` folds are one bar longer. ``purge`` bars before each
    test fold and ``embargo`` bars after it are left out of its training set (López de Prado,
    2018, ch. 7). Training data after the test is still later data: use these splits to score
    a model, never to report what a strategy would have earned.
    """
    if folds < 2 or folds > n_bars:
        raise ValueError(f"folds must be from 2 to the number of bars ({n_bars}); got {folds}.")
    if purge < 0 or embargo < 0:
        raise ValueError("purge and embargo must be zero or more bars.")
    sizes = np.full(folds, n_bars // folds)
    sizes[: n_bars % folds] += 1
    bounds = np.concatenate(([0], np.cumsum(sizes)))
    bars = np.arange(n_bars)
    splits = []
    for first, end in itertools.pairwise(bounds):
        keep = (bars < first - purge) | (bars >= end + embargo)
        train: IntArray = bars[keep]
        if not train.size:
            raise ValueError(
                f"The fold of bars {first} to {end - 1} has no training bars left after a purge of "
                f"{purge} and an embargo of {embargo}; use more bars or a shorter purge or embargo."
            )
        splits.append((train, range(int(first), int(end))))
    return splits


def rebalance_dates(
    dates: Sequence[dt.date], frequency: str = "M", calendar: object = None
) -> BoolArray:
    """One flag per date, True on the last of ``dates`` in each week, month, quarter, or year.

    ``frequency`` is ``W`` (weeks from Monday), ``M``, ``Q``, or ``Y``. The dates are taken as the
    sessions the data has, so a month whose last session is a holiday, or monthly data stamped on
    calendar month ends, still gets its flag on the last date it has. The last date is flagged
    only when its period is over: when it is that period's last session on ``calendar``
    (anything `as_calendar` reads, or None for `default_calendar`). ``dates`` may be dates, ISO
    strings, or numpy datetimes, strictly increasing. The flags are the ``rebalance_on`` mask of
    `run_backtest`.
    """
    if frequency not in _PERIODS:
        raise ValueError(f"frequency must be one of W, M, Q, Y; got {frequency!r}.")
    days = np.asarray(dates, dtype="datetime64[D]").ravel()
    if days.size == 0:
        return np.zeros(0, dtype=bool)
    if np.any(days[1:] <= days[:-1]):
        raise ValueError("dates must be strictly increasing, one per bar.")
    if frequency == "W":  # 1970-01-01 was a Thursday
        keys = (days.astype("int64") + 3) // 7
    else:
        months = days.astype("datetime64[M]").astype("int64")
        keys = months // {"M": 1, "Q": 3, "Y": 12}[frequency]
    flags: BoolArray = np.append(keys[1:] != keys[:-1], False)
    last: dt.date = days[-1].item()
    chosen = default_calendar() if calendar is None else as_calendar(calendar)
    # The period is over when its last session is on or before the last date, which need not be
    # a session itself (monthly data stamped on a Sunday month end).
    # A calendar known only from inside the period is read from its first day.
    start = max(_period_start(last, frequency), chosen.first)
    flags[-1] = bool(chosen.period_ends(start, last, cast(_Period, frequency)))
    return flags


def _period_start(day: dt.date, frequency: str) -> dt.date:
    """The first calendar day of the week (from Monday), month, quarter, or year holding ``day``."""
    if frequency == "W":
        return day - dt.timedelta(days=day.weekday())
    if frequency == "M":
        return day.replace(day=1)
    if frequency == "Q":
        return day.replace(month=day.month - (day.month - 1) % 3, day=1)
    return day.replace(month=1, day=1)
