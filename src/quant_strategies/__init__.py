"""Quant Strategies: a firm's strategy store, the strategy protocol, and what they share.

A `Store` holds a firm's strategies by name, with the builders of any prepared data they read. Its
`weights`, `run`, and `backtest` are the behaviour a firm's command line and served tools share: an
unknown name and a bad rebalance code are refused with the valid ones, missing returns are warned
about, and the results are summarised. `strategy_store` serves a store as a `FirmApp`
(`list_strategies`, `strategy_weights`, and `strategy_backtest`), and `read_returns` reads a returns
file.

The strategy protocol (`Strategy`, `History`, `Limits`, `walk_forward`, `target_weights`) and its
examples (`quant_strategies.examples`) are here too, and `quant_strategies.testing` holds
`assert_strategy_contract`. A firm's project imports them from here; the strategies themselves
are the firm's. Decision 0044 draws that line.
"""

from quant_strategies._contract import ContractResult, InputUnavailableError
from quant_strategies._portfolio import (
    PortfolioLeaf,
    PortfolioLeafRecord,
    PortfolioParent,
    PortfolioRun,
    PortfolioTree,
    run_portfolio,
)
from quant_strategies._protocol import (
    BuilderInput,
    History,
    LimitError,
    Limits,
    Strategy,
    StrategyError,
    StrategyResult,
    target_weights,
    walk_forward,
)
from quant_strategies._store import (
    REBALANCE_CODES,
    BacktestSummary,
    RebalanceCodeError,
    Store,
    StrategyListing,
    UnknownStrategyError,
    UnregisteredStrategyError,
    WeightsSummary,
    read_returns,
)
from quant_strategies.strategy_store import strategy_store

__all__ = [
    "REBALANCE_CODES",
    "BacktestSummary",
    "BuilderInput",
    "ContractResult",
    "History",
    "InputUnavailableError",
    "LimitError",
    "Limits",
    "PortfolioLeaf",
    "PortfolioLeafRecord",
    "PortfolioParent",
    "PortfolioRun",
    "PortfolioTree",
    "RebalanceCodeError",
    "Store",
    "Strategy",
    "StrategyError",
    "StrategyListing",
    "StrategyResult",
    "UnknownStrategyError",
    "UnregisteredStrategyError",
    "WeightsSummary",
    "read_returns",
    "run_portfolio",
    "strategy_store",
    "target_weights",
    "walk_forward",
]
