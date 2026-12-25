# Quant Strategies

**Quant Strategies** (`quant_strategies`, from 1.1.0) is where a firm's strategies meet the platform: the
strategy protocol they are written to, the store that lists them, and the app that serves them to an AI client
([decisions 0043](../decisions/0043-a-strategy-protocol.md) and [0044](../decisions/0044-what-a-firm-owns.md)).
The strategies themselves are the firm's, in its own project; this product is the behaviour around them, so a
fix to it reaches every store with an upgrade.

- **The protocol.** A `Strategy` is a rule from the `History` up to a bar to target weights, with its name,
  version, parameters, warmup, `Limits`, and convention. `walk_forward` runs it at each rebalance with the
  look-ahead cut off by construction, and a limit breach is refused by bar, asset, and limit, never clipped.
  `target_weights` gives the weights a rule says today. A rule may return None to keep the drifted book
  (`History.drifted`), as a tracking-error band does; costs may be one rate or one per asset; and `walk_forward`
  passes cash, financing, and holding costs through to the backtest. An error inside a rule comes back as a
  `StrategyError` naming the strategy and the bar. `quant_strategies.examples` has equal weight, inverse
  volatility, and momentum, with known answers, and `quant_strategies.testing.assert_strategy_contract` runs
  every bias check on a strategy in one call. The backtest underneath is Quant Toolbox's `run_backtest`.
- **The store.** `Store(strategies, builders=...)` is the firm's explicit list: an unknown name is refused with
  the names it holds, and `weights`, `run`, and `backtest` give today's weights, a walk-forward run, and its
  totals, with warnings for a coarse rebalance calendar and for missing returns (passed as NaN, never as zero).
  `read_returns` reads a returns file and refuses a repeated column.
  A builder may take a `BuilderInput` (the prices, dates, assets, and the store's named `series`, such
  as a cash rate, aligned to the price rows) instead of the prices alone; a rule reads a series through
  `history.series`, cut at its bar. The contract moves the series after each cut as it moves the prices,
  so a look-ahead through a series is refused. With a series the contract skips its random-walk edge check,
  because a firm's series cannot be matched to random prices.
  `Store.check(strategy)` refuses a strategy the store holds under its name with another version or other
  parameters (`UnregisteredStrategyError`, naming each difference), and `walk_forward(..., store=STORE)` runs
  that check first, so a firm's own simulation cannot run settings the served store does not (BA-58).
- **The served app.** `strategy_store(store)` returns a `FirmApp` with `list_strategies`, `strategy_weights`,
  and `strategy_backtest`. The strategy is named by a string, so the tools' schemas are the same for every
  firm, and the `quant-strategy` skill names them. A backtest is noted for the ledger, so a study counts it as
  one of its trials, and the client gets a summary, never the series.

A firm starts a store with `qaos app new quant-strategies/strategy-store`. Its `store.py` lists the firm's
strategies, and its `server.py` is three lines:

```python
from quant_strategies import strategy_store

from .store import STORE

app = strategy_store(STORE)
```

The firm's server lists that `app` beside its others ([firm-server](quant-app-factory.md)). Results are
research, not orders: `target_weights` proposes, and the firm's own systems trade.

## A portfolio of strategies (1.3.0)

A portfolio allocates capital and keeps accounts, so it is not a strategy
([decision 0045](../decisions/0045-a-portfolio-of-strategies.md)). Its mechanics are in Quant Toolbox
(`account_leaf`, `account_parent`); this package binds them to a store. A tree is data
(`PortfolioTree.from_mapping`, as a TOML file reads): leaves, each a store strategy with its inputs as
`walk_forward` takes them, and parents that hold children at weights of their NAV. `run_portfolio(tree, store)`
walks each leaf with `walk_forward(store=)`, so the served settings are the simulated ones, then composes the
parents. The `PortfolioRun` maps each node name to its `NodeAccount` (targets, books, valuation, and events,
kept apart) and records, per leaf, the store's candidate identity of the strategy and a fingerprint of its
inputs. `walk_forward(closed=)` marks the bars whose market is closed: a trade due there waits for the next open
close.

The worked example of decision 0045 section 5 is the known answer: its events, each leaf source per session, and the
parent's holdings in currency are reproduced in `packages/quant-toolbox/tests/test_toolbox_portfolio.py`.

The first slice does not do: a leaf on another calendar or a fixing convention (the second slice), a standard `fx`
table, an optimiser, intraday execution, or `History.tradable`.

**Before 1.1.0** the protocol was in Quant Toolbox. `quant_toolbox.strategies` and
`quant_toolbox.testing.assert_strategy_contract` remain as a frozen, deprecated copy so a 1.0.9 project runs
unchanged, and a `Store` takes a deprecated `Strategy` with a warning. Both are removed in 2.0; move the
imports to `quant_strategies`.

A store depends on `quant-agent-os`, which is source-available
([decision 0019](../decisions/0019-business-source-license.md)); before 1.1.0 a store that was not served
needed Quant Toolbox alone, which is MIT.
