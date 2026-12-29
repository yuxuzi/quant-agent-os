"""A firm's strategy store as a served FirmApp: its list, its weights, and its backtests.

`strategy_store` serves a `Store` through three tools: `list_strategies`,
`strategy_weights`, and `strategy_backtest`. A strategy is named by a string, and an unknown name is
refused with the names the store holds, so the three tools have the same schemas for every store.
The app is an ordinary `FirmApp`: a firm may `expose` more on it, and it joins a server like any
other app. Results are research, not orders: each carries its spec hash, its conventions, and any
warnings.

The firm owns its `Store` (its strategies and their builders). Serving it is the behaviour, so a fix
reaches the firm through an upgrade. The two tools that read a returns table need pandas, which
loads when the app is built.
"""

from quant_agent_os.registration import FirmApp, Returns
from quant_strategies._protocol import StrategyResult
from quant_strategies._store import Store, StrategyListing, WeightsSummary

DEFAULT_INSTRUCTIONS = (
    "The firm's strategy store. Report results as computed; they are research, not orders. "
    "Each result states its convention, spec hash, and warnings."
)


def strategy_store(
    store: "Store", *, name: str = "strategies", instructions: str | None = None
) -> FirmApp:
    """A `FirmApp` named ``name`` that serves ``store``'s list, its weights, and its backtests.

    The tools are `list_strategies`, `strategy_weights` (target weights of a strategy at the last
    bar of a returns table), and `strategy_backtest` (a walk-forward run over the table). The
    backtest returns a `StrategyResult`, so the platform notes its series for a study the user
    registered, as it does for any strategy backtest. ``instructions`` replaces the default
    instructions for clients. Raises `TypeError` for anything that is not a `Store`.
    """
    if not isinstance(store, Store):
        raise TypeError(
            f"strategy_store serves a Store of this product; got {type(store).__name__}."
        )
    import pandas as pd

    def list_strategies() -> list[StrategyListing]:
        """The store's strategies. Pass one of these names as ``strategy`` to the other tools."""
        return store.listing()

    def strategy_weights(strategy: str, returns: pd.DataFrame) -> WeightsSummary:
        """Target weights of ``strategy`` at the last bar of ``returns``, within its limits.

        ``strategy`` is one of the names `list_strategies` returns; any other name is refused. A
        rule that breaks its limits or the protocol on these returns is refused with the reason.
        """
        return store.weights(strategy, returns)

    def strategy_backtest(
        strategy: str,
        returns: pd.DataFrame,
        cost_bps: float = 5.0,
        rebalance: str = "M",
    ) -> StrategyResult:
        """Walk ``strategy`` forward over ``returns``: totals, turnover, and spec hash, no series.

        ``strategy`` is one of the names `list_strategies` returns. ``rebalance`` is D, W, M, or Q,
        the period whose last bar's close is the rebalance. Refused for any other name or code, and
        for a rule that breaks its limits or the protocol on these returns, with the reason. The
        platform returns a summary, keeps the series in its run records, and adds ``study``,
        ``start``, and ``end``, so a call can count as a trial of a study the user registered.
        """
        return store.run(strategy, returns, cost_bps=cost_bps, rebalance=rebalance)

    app = FirmApp(name, instructions=DEFAULT_INSTRUCTIONS if instructions is None else instructions)
    app.expose(list_strategies, convention="The store's strategies, as its code states them")
    app.expose(
        strategy_weights,
        returns=Returns,
        convention="Target weights from the named strategy at the last bar",
    )
    app.expose(
        strategy_backtest,
        returns=Returns,
        convention=(
            "Walk-forward, one-bar trade lag, linear costs, rebalanced on the period's last bar"
        ),
    )
    return app
