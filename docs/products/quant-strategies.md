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
  so a look-ahead through a series is refused. The edge check on random walks resamples the series by blocks
  (see the contract below).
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

## Closed, listed, and tradable (1.3.0)

Two facts a firm declares and the platform never infers from a missing value
([decision 0046](../decisions/0046-what-a-strategy-may-trade-and-what-its-contract-proves.md)):

- **`closed`** (bars by assets, bool): the asset cannot trade at this bar's close but exists, as on its market's
  holiday or a halt. **`listed`**: the instrument exists. A delisting shows at the first bar after the last listed
  one, and a bar that is not listed has a NaN return.
- A rule sees them as `History.closed` and `History.listed`, rows up to and including its bar and never a later
  one, and `History.tradable` is `listed & ~closed`. A holiday known ahead is the firm's own `extra` panel, under
  the look-ahead check like any panel.
- `walk_forward(..., closed=, listed=)` takes them. **Neither passed is today's behaviour, bit for bit.** Either
  passed is explicit mode: the other defaults strict (listed everywhere, closed nowhere), and a NaN return on a bar
  that is listed and open is refused, naming the bar and asset and the two ways to declare it. A closed bar's
  return must be 0 or NaN (both are 0; any other value is refused), the same rule `run_backtest` and
  `prices_from_returns(returns, closed=)` apply, and the price is carried forward, so a NaN price means not listed
  only (BA-92). Nothing trades at a bar closed for every asset, and a trade due there waits; a bar closed for some
  assets only declares their returns zero and shows the rule their flags, and a trade per asset waits in a later
  release.
- A rule holds an asset at 0 from the first decision at which `listed` is False. On a closed bar it may keep its
  weight.

## The contract: three levels, and what a pass proves

`assert_strategy_contract` claims only what it checks. Each failure starts
`level N (name), property:`, for example `level 1 (mechanics), look-ahead: ...`.

- **Level 1, mechanics, on generated data.** A walk of `warmup + 252` rows with declared closed bars and one
  delisting: structure (one finite weight per asset where the rule decides), determinism, look-ahead, costs only
  cost, the limits, the warm-up (the first bar with a nonzero weight must equal the declared `warmup`, and a
  disagreement is refused), the delisting rule against `listed`, and a closed bar held through, not exited
  (compared with the same walk where the closed bars are not declared). The edge check runs on random walks at
  zero cost, and what it says is "on noise, this rule makes no money". It is never evidence of an edge. With
  named series it resamples them by blocks of 21 bars, which breaks the links between series and prices, between
  assets, and the calendar and missing-value patterns: it checks that the rule does not mine noise, and is not a
  verdict on the rule.
- **Level 2, the declared inputs.** `Store.contract(name)` runs level 1's look-ahead, determinism, limits, and
  warm-up checks on the exact series the store declares for the strategy, so a strategy that reads series is
  checked on them. A series may be a function of no arguments that builds the panel; one that raises is
  `InputUnavailableError` ("level 2 not run: input X unavailable"), never a pass and never a silent skip. The
  pack's `strategies check` exits 3 for it, 1 for a failure, and 0 otherwise.
- **Level 3, economics, is the firm's own.** Known-answer tests in the firm's repository, which no generated data
  can replace.

| Path | Establishes |
| --- | --- |
| `Store.contract(name)` and `strategies check` | levels 1 and 2: mechanics on generated data, and the checks on the inputs the store declares (a strategy with no declared series has only level 1, and says so) |
| `assert_strategy_contract(...)` called directly | level 1 only: there is no store, so the prices or builder given are the caller's choice, not declared inputs |
| either | never level 3 |

A pass returns a `ContractResult` whose `levels` and `message` say the same. A strategy that passed the old
contract still passes unless its declared warm-up is wrong, which the warm-up check refuses by design.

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

**The second slice (1.3.0)** adds a calendar per leaf, P&L by source with FX, and assets that are not instruments:

- A leaf may carry its market's own `dates`. A parent runs on the union of its children's dates. On a session where a
  child has none, the child's NAV is carried: its price return is 0, and only its cash accrues, on its last book's
  balance at its own last rate (no holding cost, no trade). Its look-through is its last book, it counts as closed
  for the parent's rebalance, and a rebalance that would change it waits (a "wait" event) for the next session
  where every such child has one. The parent's `rebalance_on` and `cash_return` are per session of the union, and
  its account records the carried sessions per child (`carried`). Children on one calendar give the first slice's
  numbers bit for bit.
- A leaf may carry `local_returns` and `fx_returns`, the firm's own fixing (in 1.3.0 a fixing comes from the firm, not
  a standard `fx` table). A leaf with `fx_returns` must name its `fixing` (such as "WMR 4pm London"); the run's record for the leaf carries it and its fingerprint includes it. `returns` are USD, `(1 + local) * (1 + fx) - 1`, checked to 1e-12. The `price` source then
  splits into `price` (held times local) and `fx` (held times `fx + local * fx`), and the sources still add up.
- A leaf with no `cash_return` holds no cash income. Its assets may be any names, such as pairs or spreads; a parent's
  look-through is the union of its children's names.

The second worked example is a hand-computed known answer in exact fractions, reproduced in
`packages/quant-toolbox/tests/test_toolbox_portfolio_calendars.py`: leaf A (held 0.6, cash 2 bp) has sessions 1, 2, 3,
and 5 of the parent's five, and leaf B (held 0.9, cash 1 bp) has 1, 3, 4, and 5. The parent holds A at 0.5, B at 0.4,
and the rest in cash at 3 bp, and rebalances at closes 0, 2, and 5. Its returns by session are -0.000526,
-0.005965401561, 0.011758776851, 0.003674, and -0.000241163724. Close 2 waits, because B has no session, and the
rebalance happens at close 3 (from 0.4989651861 and 0.4014619900); the last, at close 5, is from 0.4998646127 and
0.4004176047. From 1,000,000, the parent's NAV is 999,474.00, 993,511.74, 1,005,194.22, 1,008,887.30, and
1,008,643.9956 at closes 1 to 5, and after the rebalance at close 5 it holds 504,322.00 in A, 403,457.60 in B, and
100,864.40 in cash.

The second slice still has no standard `fx` table, no optimiser, and no intraday execution.

**Before 1.1.0** the protocol was in Quant Toolbox. `quant_toolbox.strategies` and
`quant_toolbox.testing.assert_strategy_contract` remain as a frozen, deprecated copy so a 1.0.9 project runs
unchanged, and a `Store` takes a deprecated `Strategy` with a warning. Both are removed in 2.0; move the
imports to `quant_strategies`.

A store depends on `quant-agent-os`, which is source-available
([decision 0019](../decisions/0019-business-source-license.md)); before 1.1.0 a store that was not served
needed Quant Toolbox alone, which is MIT.
