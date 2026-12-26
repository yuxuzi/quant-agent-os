"""A portfolio of books: each node's targets, books, valuation, and events, kept apart.

Decision 0045 in the quant-agent-os repository specifies this module. A node is a leaf (one
strategy's `BacktestResult`) or a parent (children held at policy weights of its NAV). Every node
has a NAV that starts at 1 and moves by its own return, so a parent's flows buy or sell units of a
child and never change the child's return or weights.

For every node and session ``t`` (row 0 is the start, with a return of 0) the identity holds::

    R[t] = price + cash + financing + holding + trading        (each a P&L source, as a fraction
                                                                of the node's NAV)

and the run raises if the sources do not add up to the return to 1e-12. A node's results are four
separate things, as decision 0045 section 3 says: ``targets`` (decisions, at their close),
``books`` (the weights held over each session), ``valuation`` (NAV, return, and sources per
session), and ``events`` (each trade, rebalance, or wait, at its close).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

import numpy as np

from quant_toolbox._types import BoolArray, FloatArray
from quant_toolbox.research._backtest import BacktestResult

_TOLERANCE = 1e-12


@dataclass(frozen=True, eq=False)
class PortfolioEvent:
    """One trade, rebalance, or wait of a node, at the close it happens.

    ``kind`` is ``"trade"`` (a leaf's), ``"rebalance"`` (a parent's), or ``"wait"`` (a parent's
    rebalance that a closed child held back). ``before`` is the book after drift and ``after`` the
    book traded to, as weights of the node's NAV over the node's members (empty for a wait).
    ``fee`` is the cost as a fraction of the node's NAV, charged in session ``in_session``: None
    for a trade at the last close, which no session pays (and for a wait).
    """

    kind: str
    node: str
    close: int
    before: FloatArray
    after: FloatArray
    fee: float
    in_session: int | None


@dataclass(frozen=True, eq=False)
class NodeBooks:
    """The weights a node held over each session, set at the close before it.

    ``weights`` has one row per session and one column per member (a leaf's assets, a parent's
    children); ``look`` is the look-through to the instruments (one column per name in the node's
    ``assets``); ``closed`` marks the sessions whose close is closed, as the node's account says.
    Row 0 is the start, with nothing held.
    """

    weights: FloatArray
    look: FloatArray
    closed: BoolArray


@dataclass(frozen=True, eq=False)
class NodeValuation:
    """A node's NAV, return, and P&L by source, one entry per session (row 0 is the start).

    ``nav[0]`` is 1 and ``nav[t] = nav[t-1] * (1 + returns[t])``. ``sources`` maps a source name
    (price, cash, financing, holding, trading) to its return contribution, and they add up to
    ``returns`` to 1e-12.
    """

    nav: FloatArray
    returns: FloatArray
    sources: Mapping[str, FloatArray]


@dataclass(frozen=True, eq=False)
class NodeAccount:
    """One node's four results, kept apart (decision 0045, section 3).

    ``members`` names the columns of ``targets`` and ``books.weights``: a leaf's assets, or a
    parent's children. ``assets`` names the instruments of the look-through. ``targets`` maps the
    close of each decision to its weights: a leaf's decisions, or a parent's policy at each
    scheduled rebalance.

    ``dates`` (None when the node has none) names the sessions after the start, one per row after
    row 0, sorted and unique. ``carried`` maps a child's name to the rows of this parent's
    calendar where the child had no session and its NAV was carried (second slice). ``cash_rate``,
    ``balance``, and ``financing_spread`` are the node's cash convention (the rate per row, the
    unfunded balance per row, and the spread): a parent on a wider calendar carries a child's cash
    with them.
    """

    name: str
    members: tuple[str, ...]
    assets: tuple[str, ...]
    targets: Mapping[int, FloatArray]
    books: NodeBooks
    valuation: NodeValuation
    events: tuple[PortfolioEvent, ...] = field(default_factory=tuple)
    dates: tuple[Any, ...] | None = None
    carried: Mapping[str, tuple[int, ...]] = field(default_factory=dict)
    cash_rate: FloatArray | None = None
    balance: FloatArray | None = None
    financing_spread: float = 0.0


def _sources_sum(sources: Mapping[str, FloatArray], returns: FloatArray, name: str) -> None:
    total = np.zeros_like(returns)
    for values in sources.values():
        total = total + values
    gap = float(np.max(np.abs(total - returns))) if returns.size else 0.0
    if gap > _TOLERANCE:
        raise ValueError(
            f"node {name!r}: the P&L sources add up to the return only to {gap:.3g} (limit "
            f"{_TOLERANCE:g}): the accounting identity does not hold."
        )


def _rate_path(rate: float | FloatArray | None, rows: int, label: str) -> FloatArray:
    """One rate per row (row 0 unused) from one rate, one per row, or None for zero."""
    if rate is None:
        return np.zeros(rows)
    values = np.asarray(rate, dtype=np.float64)
    if values.ndim not in (0, 1) or (values.ndim == 1 and values.size != rows):
        raise ValueError(f"{label} must be one rate, or one rate per row ({rows}).")
    if not np.isfinite(values).all():
        raise ValueError(f"{label} must be finite rates.")
    path: FloatArray = np.broadcast_to(values, (rows,)).astype(np.float64).copy()
    return path


def _nav(returns: FloatArray) -> FloatArray:
    nav: FloatArray = np.asarray(np.cumprod(1.0 + returns), dtype=np.float64)
    return nav


def account_leaf(
    name: str,
    backtest: BacktestResult,
    returns: FloatArray,
    *,
    assets: Sequence[str],
    decisions: Mapping[int, FloatArray],
    lag: int,
    cost_bps: float | FloatArray,
    closed: BoolArray | None = None,
    cash_return: float | FloatArray | None = None,
    funded: BoolArray | None = None,
    financing_spread: float = 0.0,
    holding_bps: float | FloatArray | None = None,
    periods_per_year: int | None = None,
    dates: Sequence[Any] | None = None,
    local_returns: FloatArray | None = None,
    fx_returns: FloatArray | None = None,
) -> NodeAccount:
    """A leaf's account from its `BacktestResult`: P&L by source, books, and events.

    ``returns`` are the assets' returns per row of the backtest (row 0 is the start and unused),
    and must be finite. ``decisions`` maps the close (a row of the backtest) of each decision to
    its weights; ``lag`` is the bars between a decision and its trade. The keywords are those
    given to `run_backtest`: the cash and holding terms are checked against the backtest's own.
    The price source is gross return less cash; trading and holding are the backtest's costs.
    Events are the backtest's trades (the book before is the drifted book); the trade at the last
    close, which the backtest has no row for, is derived from the decision that made it and is
    charged in no session. Raises ValueError if the sources do not add up to the net return.

    ``dates`` are the leaf's own sessions (one per row after row 0, sorted and unique), for a
    parent whose children are on different calendars. ``local_returns`` and ``fx_returns`` (the
    shape of ``returns``, both or neither) split the price source: USD return is
    ``(1 + local) * (1 + fx) - 1``, checked to 1e-12, and the ``fx`` source is
    ``held * (fx + local * fx)`` with ``price`` the rest.
    """
    held = np.asarray(backtest.held, dtype=np.float64)
    rows, columns = held.shape
    names = tuple(str(asset) for asset in assets)
    if len(names) != columns:
        raise ValueError(f"node {name!r}: {len(names)} asset names for {columns} columns.")
    values = np.asarray(returns, dtype=np.float64)
    if values.shape != (rows, columns):
        raise ValueError(
            f"node {name!r}: returns need one row per backtest row and one column per asset "
            f"({rows} x {columns}); got {values.shape}."
        )
    if not np.isfinite(values).all():
        bar, asset = (int(at) for at in np.argwhere(~np.isfinite(values))[0])
        raise ValueError(
            f"node {name!r}: a missing return at row {bar}, asset {names[asset]!r}: a portfolio "
            "account needs finite returns."
        )
    shut = np.zeros(rows, dtype=bool) if closed is None else np.asarray(closed, dtype=bool)
    if shut.shape != (rows,):
        raise ValueError(f"node {name!r}: closed needs one flag per row ({rows}).")
    own_dates = _check_dates(name, dates, rows)
    fx_part: FloatArray | None = None
    if (local_returns is None) != (fx_returns is None):
        raise ValueError(f"node {name!r}: give local_returns and fx_returns together, or neither.")
    local: FloatArray | None = None
    if local_returns is not None and fx_returns is not None:
        local = np.asarray(local_returns, dtype=np.float64)
        fixing = np.asarray(fx_returns, dtype=np.float64)
        if local.shape != values.shape or fixing.shape != values.shape:
            raise ValueError(
                f"node {name!r}: local_returns and fx_returns need the shape of returns "
                f"{values.shape}; got {local.shape} and {fixing.shape}."
            )
        if not (np.isfinite(local).all() and np.isfinite(fixing).all()):
            raise ValueError(f"node {name!r}: local_returns and fx_returns must be finite.")
        gap = float(np.max(np.abs((1.0 + local) * (1.0 + fixing) - 1.0 - values)))
        if gap > _TOLERANCE:
            raise ValueError(
                f"node {name!r}: (1 + local) * (1 + fx) - 1 differs from the USD returns by "
                f"{gap:.3g} (limit {_TOLERANCE:g}): give the fixing the returns were made with."
            )
        fx_part = np.sum(held * (fixing + local * fixing), axis=1)
        fx_part[0] = 0.0
    mask = np.ones(columns, dtype=bool) if funded is None else np.asarray(funded, dtype=bool)
    # Cash and financing (0045): b is the unfunded balance; cash is max(b, 0) * c and financing
    # is min(b, 0) * (c + spread), so a borrowed balance's base rate is financing, not cash.
    balance = 1.0 - held[:, mask].sum(axis=1)
    rate = _rate_path(cash_return, rows, "cash_return")
    cash = np.maximum(balance, 0.0) * rate if cash_return is not None else np.zeros(rows)
    financing = np.minimum(balance, 0.0) * (rate + financing_spread)
    if cash_return is None:
        financing = np.zeros(rows)
    cash[0] = financing[0] = 0.0
    if backtest.cash.size and float(np.max(np.abs(cash + financing - backtest.cash))) > _TOLERANCE:
        raise ValueError(
            f"node {name!r}: the cash and financing given do not reproduce the backtest's cash "
            "return: give account_leaf the keywords the backtest ran with."
        )
    holding = -(backtest.holding_costs if backtest.holding_costs.size else np.zeros(rows))
    if holding_bps is not None and periods_per_year is not None:
        per_bar = np.broadcast_to(np.asarray(holding_bps, dtype=np.float64), (columns,))
        expected = np.abs(held) @ (per_bar / 10_000.0 / periods_per_year)
        if float(np.max(np.abs(-holding - expected))) > _TOLERANCE:
            raise ValueError(
                f"node {name!r}: the holding_bps given do not reproduce the backtest's holding "
                "costs: give account_leaf the keywords the backtest ran with."
            )
    trading = -(backtest.costs if backtest.costs.size else np.zeros(rows))
    price = backtest.gross - (backtest.cash if backtest.cash.size else np.zeros(rows))
    sources = {
        "price": price,
        "cash": cash,
        "financing": financing,
        "holding": holding,
        "trading": trading,
    }
    if fx_part is not None:
        sources = {
            "price": price - fx_part,
            "fx": fx_part,
            **{k: v for k, v in sources.items() if k != "price"},
        }
    net = np.asarray(backtest.net, dtype=np.float64)
    _sources_sum(sources, net, name)
    growth = 1.0 + net
    safe = np.where(growth > 0.0, growth, 1.0)
    drifted = np.where((growth > 0.0)[:, None], held * (1.0 + values) / safe[:, None], 0.0)
    drifted[0] = 0.0
    events: list[PortfolioEvent] = []
    for close in range(rows - 1):  # the trade at close c is held over row c + 1
        if backtest.turnover[close + 1] > 0.0:
            events.append(
                PortfolioEvent(
                    "trade",
                    name,
                    close,
                    drifted[close].copy(),
                    held[close + 1].copy(),
                    float(backtest.costs[close + 1]),
                    close + 1,
                )
            )
    last = rows - 1
    landing: dict[int, FloatArray] = {}
    for decided in sorted(decisions):
        close = decided + lag
        while close < rows and shut[close]:
            close += 1
        if close == last:
            landing[close] = np.asarray(decisions[decided], dtype=np.float64)
    if last in landing and last >= 1:
        target = landing[last]
        trades = np.abs(target - drifted[last])
        if trades.any():
            rates = np.broadcast_to(np.asarray(cost_bps, dtype=np.float64), (columns,))
            fee = float(trades @ rates) / 2.0 / 10_000.0
            events.append(
                PortfolioEvent("trade", name, last, drifted[last].copy(), target.copy(), fee, None)
            )
    kept = {int(close): np.asarray(w, dtype=np.float64).copy() for close, w in decisions.items()}
    return NodeAccount(
        name=name,
        members=names,
        assets=names,
        targets=kept,
        books=NodeBooks(weights=held.copy(), look=held.copy(), closed=shut.copy()),
        valuation=NodeValuation(nav=_nav(net), returns=net.copy(), sources=sources),
        events=tuple(events),
        dates=own_dates,
        cash_rate=rate.copy() if cash_return is not None else None,
        balance=balance.copy(),
        financing_spread=financing_spread if cash_return is not None else 0.0,
    )


def _date_key(value: Any) -> Any:
    try:
        return np.datetime64(value, "ns")
    except (ValueError, TypeError):
        return value


def _check_dates(name: str, dates: Sequence[Any] | None, rows: int) -> tuple[Any, ...] | None:
    if dates is None:
        return None
    keys = tuple(_date_key(value) for value in dates)
    if len(keys) != rows - 1:
        raise ValueError(
            f"node {name!r}: dates need one value per session after the start ({rows - 1}); "
            f"got {len(keys)}."
        )
    for before, after in pairwise(keys):
        if not after > before:
            raise ValueError(
                f"node {name!r}: dates must be sorted and unique; {after!r} follows {before!r}."
            )
    return keys


def _align(child: NodeAccount, union: Sequence[Any]) -> tuple[NodeAccount, tuple[int, ...]]:
    """The child's account on the union calendar: its NAV carried where its market has no session.

    A carried session has price return 0 (and no holding cost or trade): only the child's cash
    accrues, on its last book's balance at its last own rate. Its book is its last book and it
    counts as closed. Returns the aligned account and the carried rows.
    """
    assert child.dates is not None
    rows = len(union) + 1
    own = {key: at + 1 for at, key in enumerate(child.dates)}
    source = np.array([0] + [own.get(key, -1) for key in union])
    carried = tuple(int(at) for at in np.flatnonzero(source < 0))
    weights = np.zeros((rows, child.books.weights.shape[1]))
    look = np.zeros((rows, child.books.look.shape[1]))
    shut = np.zeros(rows, dtype=bool)
    returns = np.zeros(rows)
    sources = {key: np.zeros(rows) for key in child.valuation.sources}
    rate = np.zeros(rows)
    balance = np.ones(rows)
    last = 0  # the child's last own row
    first_rate = 0.0
    if child.cash_rate is not None and child.cash_rate.size > 1:
        first_rate = float(child.cash_rate[1])
    for at in range(rows):
        if source[at] >= 0:
            last = int(source[at])
            weights[at], look[at], shut[at] = (
                child.books.weights[last],
                child.books.look[last],
                child.books.closed[last],
            )
            returns[at] = child.valuation.returns[last]
            for key, values in child.valuation.sources.items():
                sources[key][at] = values[last]
            if child.balance is not None:
                balance[at] = child.balance[last]
            if child.cash_rate is not None:
                rate[at] = child.cash_rate[last]
            continue
        weights[at], look[at], shut[at] = weights[at - 1], look[at - 1], True
        balance[at] = child.balance[last] if child.balance is not None else 1.0
        if child.cash_rate is not None:
            rate[at] = child.cash_rate[last] if last >= 1 else first_rate
            cash = max(balance[at], 0.0) * rate[at]
            financing = min(balance[at], 0.0) * (rate[at] + child.financing_spread)
            sources["cash"][at] = cash
            sources["financing"][at] = financing
            returns[at] = cash + financing
    aligned = NodeAccount(
        name=child.name,
        members=child.members,
        assets=child.assets,
        targets={},
        books=NodeBooks(weights=weights, look=look, closed=shut),
        valuation=NodeValuation(nav=_nav(returns), returns=returns, sources=sources),
        dates=tuple(union),
    )
    _sources_sum(sources, returns, child.name)
    return aligned, carried


def account_parent(
    name: str,
    children: Sequence[NodeAccount],
    policy: Mapping[str, float],
    *,
    rebalance_on: BoolArray,
    cash_return: float | FloatArray | None = None,
    financing_spread: float = 0.0,
    cost_bps: float = 0.0,
) -> NodeAccount:
    """A parent's account: its children held at ``policy`` weights of its NAV.

    The policy maps child names to weights of the parent's NAV, rebalanced to at close 0 and at
    each close ``rebalance_on`` marks. A policy summing below 1 holds the rest in cash at
    ``cash_return``; above 1 it finances the rest at that rate plus ``financing_spread``.
    ``cost_bps`` is a rate per unit of one-way turnover across children, charged in the session
    after the rebalance (in no session at the last close). A rebalance due at a close where a
    child it would change is closed waits, and is recorded as a "wait" event, for the next close
    where every such child is open. Children whose ``dates`` differ are put on the union of their
    calendars (the second slice): a child's NAV is carried on a session where its market has none,
    its cash alone accruing, and a rebalance that would change it waits (``carried`` records the
    rows). A parent is closed on a session when every child it holds is.
    The sources are its children's weighted by the book, plus its own cash, financing, and fee;
    they add up to its return to 1e-12.
    """
    if not children:
        raise ValueError(f"node {name!r}: a parent needs at least one child.")
    kids = [child.name for child in children]
    if len(set(kids)) != len(kids):
        raise ValueError(f"node {name!r}: its children's names must be unique; got {kids}.")
    unknown = sorted(set(policy) - set(kids))
    if unknown:
        raise ValueError(
            f"node {name!r}: the policy names {unknown}, which are not its children "
            f"({', '.join(kids)})."
        )
    target = np.array([float(policy.get(kid, 0.0)) for kid in kids])
    if not np.isfinite(target).all() or (target < 0.0).any():
        raise ValueError(
            f"node {name!r}: policy weights must be finite and not negative (a short child is "
            "the child's own strategy); got " + str(dict(policy)) + "."
        )
    given = [child.dates is not None for child in children]
    union: tuple[Any, ...] | None = None
    carried: dict[str, tuple[int, ...]] = {}
    if any(given) and not all(given):
        raise ValueError(
            f"node {name!r}: some children have dates and some do not "
            f"({[c.name for c in children if c.dates is None]}): give every child its dates, "
            "or none."
        )
    if all(given):
        calendars = [child.dates for child in children if child.dates is not None]
        union = tuple(sorted(set().union(*calendars)))
        if any(calendar != union for calendar in calendars):
            aligned = []
            for child in children:
                moved, rows_carried = _align(child, union)
                aligned.append(moved)
                if rows_carried:
                    carried[child.name] = rows_carried
            children = aligned
        else:
            union = calendars[0]
    rows = {child.valuation.nav.size for child in children}
    if len(rows) != 1:
        raise ValueError(
            f"node {name!r}: its children have different numbers of sessions "
            f"({sorted(rows)}): give their dates, or put them on one calendar."
        )
    count = rows.pop()
    child_returns = np.vstack([child.valuation.returns for child in children])  # K x T
    if not np.isfinite(child_returns).all():
        raise ValueError(f"node {name!r}: a child's return is NaN or infinite.")
    child_closed = np.vstack([child.books.closed for child in children])
    scheduled = np.asarray(rebalance_on, dtype=bool)
    if scheduled.shape != (count,):
        raise ValueError(
            f"node {name!r}: rebalance_on needs one flag per session ({count}), got "
            f"{scheduled.shape}."
        )
    rate = _rate_path(cash_return, count, "cash_return")
    size = len(kids)
    book = np.zeros(size)
    weights = np.zeros((count, size))
    returns = np.zeros(count)
    cash = np.zeros(count)
    financing = np.zeros(count)
    fees = np.zeros(count)
    events: list[PortfolioEvent] = []
    pending = False
    fee_due = 0.0
    holds = target > 0.0
    for close in range(count):
        if close > 0:
            weights[close] = book
            balance = 1.0 - float(book.sum())
            cash[close] = max(balance, 0.0) * rate[close]
            financing[close] = min(balance, 0.0) * (rate[close] + financing_spread)
            fees[close] = -fee_due
            returns[close] = (
                float(book @ child_returns[:, close]) + cash[close] + financing[close] + fees[close]
            )
            growth = 1.0 + returns[close]
            book = book * (1.0 + child_returns[:, close]) / growth if growth > 0.0 else book * 0.0
            fee_due = 0.0
        if not (scheduled[close] or close == 0 or pending):
            continue
        changes = book != target
        if not changes.any():
            pending = False
            continue
        if bool((changes & child_closed[:, close]).any()):
            pending = True
            events.append(PortfolioEvent("wait", name, close, np.zeros(0), np.zeros(0), 0.0, None))
            continue
        pending = False
        fee = float(np.abs(target - book).sum()) / 2.0 * cost_bps / 10_000.0
        last = close == count - 1
        events.append(
            PortfolioEvent(
                "rebalance",
                name,
                close,
                book.copy(),
                target.copy(),
                fee,
                None if last else close + 1,
            )
        )
        book = target.copy()
        fee_due = 0.0 if last else fee
    sources: dict[str, FloatArray] = {}
    for column, child in enumerate(children):
        for source, values in child.valuation.sources.items():
            sources[source] = sources.get(source, np.zeros(count)) + weights[:, column] * values
    for source, values in (("cash", cash), ("financing", financing), ("trading", fees)):
        sources[source] = sources.get(source, np.zeros(count)) + values
    _sources_sum(sources, returns, name)
    instruments: list[str] = []
    for child in children:
        instruments.extend(asset for asset in child.assets if asset not in instruments)
    look = np.zeros((count, len(instruments)))
    for column, child in enumerate(children):
        where = [instruments.index(asset) for asset in child.assets]
        look[:, where] += weights[:, column : column + 1] * child.books.look
    closed_now = (child_closed[holds].all(axis=0)) if holds.any() else np.zeros(count, dtype=bool)
    scheduled_closes = [c for c in range(count) if scheduled[c] or c == 0]
    return NodeAccount(
        name=name,
        members=tuple(kids),
        assets=tuple(instruments),
        targets={c: target.copy() for c in scheduled_closes},
        books=NodeBooks(weights=weights, look=look, closed=np.asarray(closed_now, dtype=bool)),
        valuation=NodeValuation(nav=_nav(returns), returns=returns, sources=sources),
        events=tuple(events),
        dates=union,
        carried=carried,
        cash_rate=rate.copy() if cash_return is not None else None,
        balance=1.0 - weights.sum(axis=1),
        financing_spread=financing_spread if cash_return is not None else 0.0,
    )
