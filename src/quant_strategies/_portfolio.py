"""A portfolio as data, and its run: leaves are store strategies, parents hold children.

Decision 0045 draws the line: the mechanics (P&L by source, books, events) are
`quant_toolbox.research.account_leaf` and `account_parent`, which take arrays. This module binds
them to a store: each leaf is walked forward with `walk_forward(store=)`, so the served settings are
the simulated ones, and its arrays go to the mechanics. A leaf may run on its own dates and a
parent takes the union; a leaf may carry the firm's local and fx returns for the P&L split.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from quant_strategies._protocol import walk_forward
from quant_strategies._store import Store
from quant_toolbox._types import BoolArray, FloatArray
from quant_toolbox.research import DELISTING_RETURN, NodeAccount, account_leaf, account_parent
from quant_toolbox.research._backtest import zero_closed_returns

__all__ = [
    "PortfolioLeaf",
    "PortfolioLeafRecord",
    "PortfolioParent",
    "PortfolioRun",
    "PortfolioTree",
    "run_portfolio",
]

_LEAF_KEYS = {
    "strategy", "returns", "assets", "dates", "lag", "rebalance", "cost_bps", "extra", "series",
    "cash_return", "funded", "financing_spread", "holding_bps", "periods_per_year", "closed",
    "listed", "local_returns", "fx_returns", "fixing", "delisting_return",
}  # fmt: skip
_PARENT_KEYS = {"children", "rebalance_on", "cash_return", "financing_spread", "cost_bps"}


@dataclass(frozen=True, eq=False)
class PortfolioLeaf:
    """One store strategy and the inputs `walk_forward` takes for it.

    ``returns`` has one row per bar; ``rebalance`` one flag per bar. ``closed`` is one flag per
    bar or one per bar and asset, as `walk_forward` takes it; the leaf is closed to its parent on
    a bar only when every asset is. ``cost_bps`` None means the strategy's own. ``lag`` is the
    bars between a decision and its trade.
    ``dates`` are the leaf's own sessions (its market's), so a parent can take the union of its
    children's. ``local_returns`` and ``fx_returns`` (the shape of ``returns``, both or neither)
    are the firm's fixing: ``returns`` are USD, ``(1 + local) * (1 + fx) - 1``, and the account
    splits price from fx. ``fixing`` names the firm's fixing (such as "WMR 4pm London") and
    is required with ``fx_returns``. ``listed`` (bars by assets) tells the rule which instruments
    exist, as `walk_forward`'s does (`History.listed`), so it can stay flat in one that is not
    listed. With ``listed``, an unlisted bar's return may be NaN, as `walk_forward` takes it: a
    position held into a delisting then earns ``delisting_return`` once and is written off at no
    cost (default -30%; 0.0 for an expiring future), so the leaf runs as `Store.walk` runs it.
    A leaf that gives neither ``extra`` nor ``series`` gets the store's: its builder's panels and
    its series, as `Store.walk` does.
    """

    name: str
    strategy: str
    returns: Any
    assets: tuple[str, ...] | None = None
    dates: tuple[Any, ...] | None = None
    lag: int = 1
    rebalance: Any = None
    cost_bps: Any = None
    extra: Mapping[str, Any] | None = None
    series: Mapping[str, Any] | None = None
    cash_return: Any = None
    funded: Any = None
    financing_spread: float = 0.0
    holding_bps: Any = None
    periods_per_year: int | None = None
    closed: Any = None
    listed: Any = None
    local_returns: Any = None
    fx_returns: Any = None
    fixing: str | None = None
    delisting_return: Any = DELISTING_RETURN


@dataclass(frozen=True, eq=False)
class PortfolioParent:
    """Children held at ``children`` weights of this parent's NAV, rebalanced on flagged bars.

    ``rebalance_on`` has one flag per bar; the parent also allocates at the first close.
    """

    name: str
    children: Mapping[str, float]
    rebalance_on: Any
    cash_return: Any = None
    financing_spread: float = 0.0
    cost_bps: float = 0.0


@dataclass(frozen=True, eq=False)
class PortfolioTree:
    """A portfolio's leaves and parents, validated: one root, no cycles, every child defined."""

    leaves: tuple[PortfolioLeaf, ...]
    parents: tuple[PortfolioParent, ...]
    root: str

    def __post_init__(self) -> None:
        nodes: list[PortfolioLeaf | PortfolioParent] = [*self.leaves, *self.parents]
        names = [node.name for node in nodes]
        if len(set(names)) != len(names):
            raise ValueError(f"node names in a tree must be unique; got {names}.")
        defined = set(names)
        used: dict[str, str] = {}
        for parent in self.parents:
            if not parent.children:
                raise ValueError(f"parent {parent.name!r} has no children.")
            for child in parent.children:
                if child not in defined:
                    raise ValueError(
                        f"parent {parent.name!r} holds {child!r}, which the tree does not define "
                        f"(it defines {', '.join(sorted(defined))})."
                    )
                if child in used:
                    raise ValueError(
                        f"{child!r} is held by both {used[child]!r} and {parent.name!r}: a node "
                        "has one parent."
                    )
                used[child] = parent.name
        roots = sorted(defined - set(used))
        if roots != [self.root]:
            raise ValueError(
                f"a tree has one root, {self.root!r}; the nodes no parent holds are {roots}"
                " (a cycle leaves no root)."
            )
        self.order()  # refuses a cycle

    def order(self) -> list[str]:
        """Node names, children before their parents."""
        children = {parent.name: tuple(parent.children) for parent in self.parents}
        done: list[str] = []
        visiting: set[str] = set()

        def visit(node: str) -> None:
            if node in done:
                return
            if node in visiting:
                raise ValueError(f"the tree has a cycle through {node!r}.")
            visiting.add(node)
            for child in children.get(node, ()):
                visit(child)
            visiting.discard(node)
            done.append(node)

        visit(self.root)
        nodes: list[PortfolioLeaf | PortfolioParent] = [*self.leaves, *self.parents]
        unreached = {node.name for node in nodes} - set(done)
        if unreached:
            raise ValueError(f"nodes {sorted(unreached)} are not under the root {self.root!r}.")
        return done

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any], store: Store | None = None) -> PortfolioTree:
        """Build a tree from plain data, as a TOML file reads: ``leaves`` and ``parents`` tables.

        Each leaf is a table with ``strategy`` and ``returns`` and the other `PortfolioLeaf`
        fields; each parent a table with ``children`` (name to weight) and ``rebalance_on``.
        ``root`` names the root and may be left out when one node is held by no one. Unknown keys
        are refused. With a ``store``, a leaf whose strategy it does not hold is refused too.
        """
        unknown = sorted(set(mapping) - {"root", "leaves", "parents"})
        if unknown:
            raise ValueError(f"unknown keys {unknown} in the tree: use root, leaves, and parents.")
        leaves = []
        for name, table in dict(mapping.get("leaves", {})).items():
            extra_keys = sorted(set(table) - _LEAF_KEYS)
            if extra_keys or "strategy" not in table or "returns" not in table:
                raise ValueError(
                    f"leaf {name!r} needs strategy and returns, and takes only "
                    f"{sorted(_LEAF_KEYS)}; unknown keys: {extra_keys}."
                )
            fields = dict(table)
            if fields.get("assets") is not None:
                fields["assets"] = tuple(str(asset) for asset in fields["assets"])
            if fields.get("dates") is not None:
                fields["dates"] = tuple(fields["dates"])
            leaves.append(PortfolioLeaf(name=str(name), **fields))
        parents = []
        for name, table in dict(mapping.get("parents", {})).items():
            extra_keys = sorted(set(table) - _PARENT_KEYS)
            if extra_keys or "children" not in table or "rebalance_on" not in table:
                raise ValueError(
                    f"parent {name!r} needs children and rebalance_on, and takes only "
                    f"{sorted(_PARENT_KEYS)}; unknown keys: {extra_keys}."
                )
            fields = dict(table)
            fields["children"] = {str(k): float(v) for k, v in dict(fields["children"]).items()}
            parents.append(PortfolioParent(name=str(name), **fields))
        held = {child for parent in parents for child in parent.children}
        every = [*(leaf.name for leaf in leaves), *(parent.name for parent in parents)]
        root = mapping.get("root")
        if root is None:
            free = [name for name in every if name not in held]
            if len(free) != 1:
                raise ValueError(f"name the root: the nodes no parent holds are {free}.")
            root = free[0]
        tree = cls(tuple(leaves), tuple(parents), str(root))
        if store is not None:
            for leaf in tree.leaves:
                store.find(leaf.strategy)
        return tree


@dataclass(frozen=True)
class PortfolioLeafRecord:
    """What a leaf ran: its strategy's identity in the store, and a fingerprint of inputs.

    ``warnings`` are the leaf's `walk_forward` warnings (a rule that never traded, for example),
    so a portfolio run never hides them.
    """

    strategy: str
    version: str
    spec_hash: str
    fingerprint: str
    fixing: str | None = None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, eq=False)
class PortfolioRun:
    """A run: each node's account by name, the root's name, and what each leaf ran."""

    root: str
    accounts: Mapping[str, NodeAccount]
    leaves: Mapping[str, PortfolioLeafRecord] = field(default_factory=dict)

    @property
    def account(self) -> NodeAccount:
        """The root's account."""
        return self.accounts[self.root]


def _fingerprint(arrays: Mapping[str, Any]) -> str:
    digest = hashlib.sha256()
    for key in sorted(arrays):
        value = arrays[key]
        if value is None:
            continue
        array = np.ascontiguousarray(np.asarray(value))
        digest.update(f"{key}|{array.dtype}|{array.shape}|".encode())
        digest.update(array.tobytes())
    return digest.hexdigest()


def _inputs(leaf: PortfolioLeaf) -> dict[str, Any]:
    arrays: dict[str, Any] = {
        "returns": leaf.returns,
        "rebalance": leaf.rebalance,
        "closed": leaf.closed,
        "listed": leaf.listed,
        "cash_return": leaf.cash_return,
        "funded": leaf.funded,
        "cost_bps": leaf.cost_bps,
        "holding_bps": leaf.holding_bps,
        "local_returns": leaf.local_returns,
        "fx_returns": leaf.fx_returns,
        "fixing": None if leaf.fixing is None else np.array(leaf.fixing),
    }
    for group, panels in (("extra", leaf.extra), ("series", leaf.series)):
        for key, panel in (panels or {}).items():
            arrays[f"{group}:{key}"] = panel
    return arrays


def _run_leaf(leaf: PortfolioLeaf, store: Store) -> tuple[NodeAccount, tuple[str, ...]]:
    strategy = store.find(leaf.strategy)
    extra, series = leaf.extra, leaf.series
    if extra is None and series is None:  # the store's own inputs, as Store.walk gives them
        extra, series = store._inputs_for(strategy, leaf.returns, leaf.dates, leaf.assets)
    result = walk_forward(
        strategy,
        leaf.returns,
        dates=leaf.dates,
        assets=leaf.assets,
        rebalance=leaf.rebalance,
        cost_bps=leaf.cost_bps,
        lag=leaf.lag,
        extra=extra,
        series=series,
        cash_return=leaf.cash_return,
        funded=leaf.funded,
        financing_spread=leaf.financing_spread,
        holding_bps=leaf.holding_bps,
        periods_per_year=leaf.periods_per_year,
        store=store,
        closed=leaf.closed,
        listed=leaf.listed,
        delisting_return=leaf.delisting_return,
    )
    values = np.array(leaf.returns, dtype=np.float64)
    columns = values.shape[1]
    shut: BoolArray | None = None
    if leaf.closed is not None:
        flags = np.asarray(leaf.closed, dtype=bool)
        values = zero_closed_returns(values, flags, first_row=1)
        # The leaf is closed to its parent only when every asset is, as walk_forward trades.
        shut = np.r_[False, flags if flags.ndim == 1 else flags.all(axis=1)]
    if leaf.listed is not None:  # an unlisted bar's NaN, as the backtest booked it
        listed = np.asarray(leaf.listed, dtype=bool)
        gone = ~listed & np.isnan(values)
        exit_bar = gone & np.vstack([np.zeros((1, columns), dtype=bool), listed[:-1]])
        rates = np.broadcast_to(np.asarray(leaf.delisting_return, dtype=np.float64), (columns,))
        values[gone] = 0.0
        values[exit_bar] = np.broadcast_to(rates, values.shape)[exit_bar]
    rows: FloatArray = np.vstack([np.zeros((1, columns)), values])
    local: FloatArray | None = None
    fixing: FloatArray | None = None
    if leaf.fx_returns is not None and not leaf.fixing:
        raise ValueError(
            f"leaf {leaf.name!r} gives fx_returns but no fixing: name the fixing they came from "
            '(for example fixing = "WMR 4pm London"), so the split by FX says which it is.'
        )
    if leaf.local_returns is not None and leaf.fx_returns is not None:
        pieces = []
        for given in (leaf.local_returns, leaf.fx_returns):
            piece = np.array(given, dtype=np.float64)
            if leaf.closed is not None:
                piece = zero_closed_returns(piece, np.asarray(leaf.closed, dtype=bool), first_row=1)
            pieces.append(np.vstack([np.zeros((1, columns)), piece]))
        local, fixing = pieces
    elif leaf.local_returns is not None or leaf.fx_returns is not None:
        raise ValueError(f"leaf {leaf.name!r}: give local_returns and fx_returns together.")
    names = leaf.assets if leaf.assets is not None else tuple(f"asset{i}" for i in range(columns))
    cash: Any = leaf.cash_return
    if cash is not None and np.ndim(cash) == 1:
        cash = np.r_[0.0, np.asarray(cash, dtype=np.float64)]
    account = account_leaf(
        leaf.name,
        result.backtest,
        rows,
        assets=[str(name) for name in names],
        decisions={bar + 1: weights for bar, weights in result.decisions.items()},
        lag=result.lag,
        cost_bps=result.cost_bps,
        closed=shut,
        cash_return=cash,
        funded=leaf.funded,
        financing_spread=leaf.financing_spread,
        holding_bps=leaf.holding_bps,
        periods_per_year=leaf.periods_per_year,
        dates=leaf.dates,
        local_returns=local,
        fx_returns=fixing,
    )
    return account, tuple(result.warnings)


def run_portfolio(tree: PortfolioTree, store: Store) -> PortfolioRun:
    """Run each leaf through ``walk_forward(store=)`` and the toolbox's mechanics, then each parent.

    A leaf whose strategy ``store`` does not hold is refused naming the strategies it holds. The
    run records, per leaf, the store's candidate identity (name, version, spec hash) and a
    fingerprint (SHA-256 of its input arrays' bytes and shapes).
    """
    for leaf in tree.leaves:
        store.find(leaf.strategy)
    leaves = {leaf.name: leaf for leaf in tree.leaves}
    parents = {parent.name: parent for parent in tree.parents}
    accounts: dict[str, NodeAccount] = {}
    records: dict[str, PortfolioLeafRecord] = {}
    for name in tree.order():
        if name in leaves:
            leaf = leaves[name]
            accounts[name], warned = _run_leaf(leaf, store)
            held = store.find(leaf.strategy)
            records[name] = PortfolioLeafRecord(
                held.name,
                held.version,
                held.spec_hash,
                _fingerprint(_inputs(leaf)),
                leaf.fixing,
                warned,
            )
        else:
            parent = parents[name]
            flags = np.r_[False, np.asarray(parent.rebalance_on, dtype=bool)]
            cash: Any = parent.cash_return
            if cash is not None and np.ndim(cash) == 1:
                cash = np.r_[0.0, np.asarray(cash, dtype=np.float64)]
            accounts[name] = account_parent(
                name,
                [accounts[child] for child in parent.children],
                parent.children,
                rebalance_on=flags,
                cash_return=cash,
                financing_spread=parent.financing_spread,
                cost_bps=parent.cost_bps,
            )
    return PortfolioRun(root=tree.root, accounts=accounts, leaves=records)
