# 0043: A strategy protocol, and one meaning of "strategy"

- Status: accepted on 2026-12-18 with 1.1 step 5c; proposed on 2026-12-15, from the owner's request of 2026-12-14 for a protocol a firm's strategies
  follow; builds on [0020](0020-a-firms-own-server.md), [0024](0024-registering-a-firms-functions.md),
  [0026](0026-quant-toolbox.md), and [0041](0041-a-harness-without-a-server-loop.md)
- Date: 2026-12-15
- Amended by: [0044](0044-what-a-firm-owns.md): from 1.1.0 the protocol and the examples live in Quant
  Strategies (`quant_strategies`); `quant_toolbox.strategies` is a deprecated copy, removed in 2.0

## Context

Before 1.0.9, "strategy" meant five things in qaos, each with its own shape:

| Where | What "strategy" meant | Its identity |
| --- | --- | --- |
| Quant Research (`qaos strategy`, `research_report`) | a cited specification drafted from papers | none |
| The served `run_backtest` | a signal turned into quantile weights by the tool | none |
| A study (1.1, on main) | a *candidate*: one `run_backtest` call's arguments | `spec_hash(tool, arguments)` |
| `quant_toolbox.testing.Strategy` | any function from prices to returns per bar | none |
| The `strategy-backtest` profile | "bring your own portfolio rule" in a generated project | none |

1.0.9 adds a sixth, `quant_toolbox.strategies.Strategy`, whose `spec_hash` hashes name, version, and params.
Left alone, a firm's strategy and a study's candidate would be hashed two ways, and the 1.0.9 plan's promise
that "1.1 can count it as a trial" would need a mapping between them.

## Decision

**A strategy is code: a rule from the history up to a bar to target weights, with a name, a version, its
parameters, its limits, and its convention.** `quant_toolbox.strategies.Strategy` is that shape. Everything
else that used to be called a strategy is named for what it is:

| Term | Means | Lives in |
| --- | --- | --- |
| **specification** | the cited text a hypothesis starts from, with open questions; never code, never run | Quant Research |
| **strategy** | the code above | Quant Toolbox (the protocol and three examples); a firm's project (its own) |
| **store** | a firm's explicit list of its strategies, tested and served | the `quant-strategies` pack |
| **candidate** | one strategy at one set of parameters, as a study counts it | the run store |
| **study** | a contract over candidates, with a gate and a one-use holdout | the platform (1.1) |

`quant_toolbox.testing.Strategy` keeps its name and meaning (prices in, returns out), because it is public
since 1.0; a `strategies.Strategy` satisfies it. Docs call it "a returns function" where the two could be
confused.

**One identity.** A candidate's identity is the SHA-256 of the canonical JSON (sorted keys, no whitespace)
of `{"name", "version", "params"}`, the same bytes for every route:

- a firm's strategy: its `Strategy.spec_hash`;
- the served `run_backtest`, which is the built-in strategy "signal to quantile weights": name the tool,
  version the tool's major version, params its arguments less those that are not the candidate (the data
  window, costs, the study tag), as `NOT_THE_CANDIDATE` lists them.

So a study counts a firm's `minimum_variance` and a served signal backtest the same way, and a strategy's
hash in a store's results is the hash a study reports.

**One look-ahead rule, two routes, both by structure.** A rule never receives a later bar: `History` holds
read-only copies of the bars up to the one it is called on, so `.base` of any of its arrays is never the
run, and the trade lags the decision by at least one bar. A study adds the window: a tagged call reads
only the in-sample dates. Prepared data a rule reads through `extra` (a signal panel built from the prices)
is the one route a firm can still get wrong, so the contract takes its builder,
`testing.assert_strategy_contract(strategy, extra=builder)`, and rebuilds it from every price panel it
uses. The contract test catches what structure cannot: a rule or builder that reads a close its own trade
uses, non-determinism (checked on the weights first), a warmup too short, and a loss to costs (the edge
check runs at zero cost).

**Limits are refused, not clipped.** A breach names the bar, the asset, and the limit, as per-caller access
fails closed ([decision 0021](0021-per-caller-access.md)). A rule that wants clipping calls `cap_weights`
itself.

**A firm's strategies reach a study through the ledger, not a new tool.** The ledger already counts a call
that notes a per-bar series (gross return and turnover by date). When a tool a firm registers with
`FirmApp.expose` returns a `StrategyResult`, the platform notes its series and its `spec_hash` for the
ledger and returns the client a summary, never the series, so data stays by reference. This is a 1.1 change
to `FirmApp`; until then a store's results carry the `spec_hash` and nothing counts them.

**Quant Toolbox gains no optimiser.** The protocol and the examples that need no solver (equal weight,
inverse volatility, momentum) are in Quant Toolbox; minimum variance and risk parity, with scipy, are in the
firm's generated project.

## Consequences

- Quant Toolbox has a `strategies` subpackage (layer 4) and one more check in `testing`. Numpy alone still.
- `StrategyResult` carries the bar dates and the cost rate of its run, so the ledger can rebuild a
  candidate's net returns at any cost from it (1.0.9, before its API lock).
- The study's `spec_hash` changes form from `{"tool", "arguments"}` to `{"name", "version", "params"}`.
  Studies are unreleased (1.1), so no stored study changes meaning; the hash function moves to one place
  that both the strategy and the study use.
- The `strategy-backtest` profile's "own portfolio rule" becomes a `Strategy`, run with `walk_forward`
  (1.1, step 6), so a generated backtest and a store agree on what a strategy is.
- The `quant-strategy` skill goes from a specification to a strategy in the store to a study, in that
  order, and says which is which.
- Nothing here places orders. `target_weights` proposes; a firm's own systems trade.

## Not chosen

- **An optimiser in Quant Toolbox.** It reverses the toolbox's "not planned" list and needs scipy or a
  hand-written solver; a firm's optimiser is its own code.
- **A served `run_strategy` tool taking strategy code.** Code from a client would run on the server; the
  store is a list in the firm's code ([decision 0020](0020-a-firms-own-server.md)).
- **Marking a firm's tool as a backtest with a flag.** The return type already says it, and a flag could
  disagree with what the function returns.
- **Renaming `testing.Strategy`.** A 1.0 public name; the cost of a break is higher than the confusion,
  which the docs address.
