"""Quant Strategies: a firm's store of strategies, with the behaviour every store shares.

A `Store` holds a firm's strategies by name, with the builders of any prepared data they read. Its
`weights`, `run`, and `backtest` are the behaviour a firm's command line and served tools share: an
unknown name and a bad rebalance code are refused with the valid ones, missing returns are warned
about, and the results are summarised. The rules and the walk-forward runner are Quant Toolbox's
(`quant_toolbox.strategies`); `strategy_store` serves a store as a `FirmApp` (`list_strategies`,
`strategy_weights`, and `strategy_backtest`), and `read_returns` reads a returns file.

A firm's project imports `Store` and `strategy_store` from here; the strategies themselves are the
firm's. Decision 0044 draws that line.
"""

from quant_strategies._store import (
    REBALANCE_CODES,
    BacktestSummary,
    RebalanceCodeError,
    Store,
    StrategyListing,
    UnknownStrategyError,
    WeightsSummary,
    read_returns,
)
from quant_strategies.strategy_store import strategy_store

__all__ = [
    "REBALANCE_CODES",
    "BacktestSummary",
    "RebalanceCodeError",
    "Store",
    "StrategyListing",
    "UnknownStrategyError",
    "WeightsSummary",
    "read_returns",
    "strategy_store",
]
