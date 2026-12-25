# 0046: What a strategy may trade, and what its contract proves

- Status: accepted by the owner on 2026-12-25, as gate G2 of [the 1.3 plan](../plans/release-1.3.md), after two
  reviews. Builds on [0043](0043-a-strategy-protocol.md) and
  [0045](0045-a-portfolio-of-strategies.md)
- Date: 2026-12-25

## Context

A strategy's rule sees `History` (decision 0043): returns, prices, the book held, and the drifted book. It cannot
tell a market that is closed today from an instrument that is gone. `prices_from_returns` leaves a price NaN on a
holiday, as on a delisting. So a rule that zeroes a missing price zeroes its book on every holiday (BA-92), and the
contract's delisting check failed on a holiday row (BA-95). One family then held a delisted tracker at 0.6, because
its own mask was wrong (BA-82).

The contract (`assert_strategy_contract`) has the opposite problem: it claims more than it checks.
- It runs every strategy on a 300-row random walk, which a 1,008-bar warm-up cannot be checked on (BA-85).
- It skips strategies whose inputs come from the store's series (BA-96).
- It skips its edge check for them (BA-112).
- One failure message says "breaks the protocol" whether the problem is a look-ahead or a limit.

Decision 0045 adds a closed bar to execution: `run_backtest(closed=)` and `walk_forward(closed=)`, with a declared zero
return, while cash accrues and trades wait. This decision gives the rule the same knowledge, and fixes what the
contract claims.

## Decision

### 1. Closed, listed, and tradable

Two facts, declared by the firm and never inferred from a missing value:

- **`closed`** (bars × assets, bool): the asset cannot trade at this bar's close, but it still exists. This covers
  its market's holiday, a trading halt, and a suspension. Row `t` is what is known at bar `t`'s close: a market that
  did not open, or is halted at its close, is known by then. `History.closed` holds rows up to and including `t`, and
  never a later one. A holiday may be known ahead and a halt may not, so the platform shows neither ahead of time. A
  firm that wants announced holidays ahead builds them as its own `extra` panel, under the contract's look-ahead
  check like any panel. A suspension the firm learns only after bar `t`'s close is declared from the first bar at
  whose close it was known. Before that bar, execution treats the asset as tradable, as the firm then believed.
- **`listed`** (bars × assets, bool): the instrument exists. It is listed from its first bar to its last. A
  delisting is known at the first bar after the last one, never earlier, so `History.listed` at bar `t` reflects
  only what is known at `t`. A bar where `listed` is False has a NaN return, as today.

`History` gains `closed` and `listed` (rows up to and including `t`) and one property, `tradable = listed & ~closed`.
`walk_forward(..., closed=None, listed=None)` takes them. There are two modes, and nothing in between:

- **Neither mask passed: today's behaviour, bit for bit.** NaN is read as it is today.
- **Either mask passed: explicit mode.** The mask not passed defaults to the strict reading, never to an inference
  from NaN:
  - `listed` not passed means every asset is listed at every bar;
  - `closed` not passed means no bar is closed.

  In explicit mode, a NaN return on a bar that is listed and not closed is refused, with the bar and asset named and
  the two ways to declare it. So a missing value never silently means "closed" or "gone".

**A closed bar's return.** It must be exactly 0 or NaN (vendors often deliver NaN on a holiday). `walk_forward`,
`run_backtest`, and `prices_from_returns` all apply the same rule, through one shared function: both values
normalise to exactly 0, and any other value is refused with the bar and asset named.

**Prices.** `prices_from_returns(returns, closed=None)` carries a closed bar's price forward, after the same
normalisation. Its NaN then means
"not listed" only, which fixes BA-92 at its source.

**The delisting rule.** From the first decision at which `listed` is False for an asset, the rule's weight for it
must be 0. On a closed bar the rule may keep its weight, because that bar's trade waits (decision 0045).
The generated walk's check starts one bar after the first unlisted bar, where the contract before 1.3.0 started it, so
a rule that signals one bar late (`signal_lag` 1) still passes (BA-121); a rule that ignores `listed` is refused.

### 2. The contract has three levels, and claims only what each one proves

Each failure names its level and the property, for example
`level 1 (mechanics), look-ahead: the weights decided at bar 412 changed when bar 413's close changed`.

**Level 1, mechanics, on generated data.** This level checks:
- structure (one finite weight per asset where the rule decides);
- determinism, look-ahead, costs only cost, and the limits;
- the warm-up: the first bar with a weight must equal the declared `warmup`, and a disagreement is refused (the round
  found one off by a bar);
- the delisting rule against `listed`, and that a closed bar is held through, not exited.

The generated walk is `warmup + 252` rows (BA-85), with declared closed bars and one delisting.

The edge check's statistic is the mean of the per-walk mean returns of 40 independent walks (one seed each) over its
standard error, so a persistent book's serial dependence lies inside each walk's mean and needs no autocorrelation
term. It refuses at 3 standard errors only if a second 40 walks agree (BA-122, 200 batches each on noise: a trend rule 1 crossing 3 in a single batch and 0 confirmed, a mean-reverting rule 1 and
0, a series-driven rule on the walk's series 0 and 0, and on block-resampled series 0 and 0).
The edge check runs on random walks at zero cost. Its finding is mechanical: "on noise, this rule makes no money".
It is never reported as evidence of an edge. When a strategy reads named series, level 1 resamples them from
themselves, by blocks, to keep some serial dependence. The message says the resampled series break cross-asset
links, calendars, and missing-value patterns. It is a check that the rule does not mine noise, not a verdict on the
rule (BA-112).

**Level 2, the declared inputs.** `Store.contract(name)` runs level 1's look-ahead, determinism, limits, and warm-up
checks on the exact series and panels the store declares for the strategy. So `qaos strategies check` covers every
strategy, BA-96's included. If a declared input cannot be built (a warehouse that does not answer, BA-85), the check
reports "level 2 not run: input X unavailable" and exits with a distinct code. It is never a pass and never a silent
skip.

**Level 3, economics, the firm's own.** Known-answer tests in the firm's repository, which no generated data can
replace. The contract's documentation says so.

**What a pass proves, by path.**

| Path | Establishes |
| --- | --- |
| `Store.contract(name)` and `qaos strategies check` | levels 1 and 2: mechanics on generated data, and the checks on the inputs the store declares |
| `assert_strategy_contract(...)` called directly | level 1 only: there is no store, so the prices or builder given are the caller's choice, not declared inputs |
| either | never level 3 |

Each path's docstring, its pass message, and its failure messages say which levels it established, and no more.

### 3. Compatibility

These are additions for a minor release: `History.closed`, `History.listed`, `History.tradable`, the two keywords on
`walk_forward`, `closed=` on `prices_from_returns`, and `Store.contract`. A strategy that passes the contract today
still passes, unless its declared warm-up is wrong, which the new check refuses by design. The changelog names that
one consequence.

## Consequences

- Brackwater deletes its delisting masks (BA-82, BA-92), its four contract files' plumbing and `contract_arguments`
  (BA-85, BA-96), and its edge-skip workaround (BA-112). The round counts the lines.
- The portfolio's leaves (decision 0045) pass their `closed` mask to the rule and to execution as one array. In
  0045's first slice a leaf's market is closed as a whole, so its per-session flag is `closed` for all its assets.
  A mask per asset (one market closed inside a multi-market leaf) comes with the second slice. A leaf in the first
  slice passes levels 1 and 2.
- A firm's data adapter declares `closed` from its calendar and `listed` from its reference data. It never derives
  either from a missing price.

## Alternatives considered

- **One mask, `tradable`, only.** A rule could not tell a holiday from a delisting, which is the bug. Rejected.
- **Infer a holiday from other assets being priced** (Brackwater's own mask). It fails on a single-asset strategy, and
  on a day when every market is closed. Rejected for the platform; a firm may keep it.
- **Keep the edge check skipped for named series.** The skip hid a real check. Resampling by blocks, with a message
  that says what it cannot prove, is more honest. Kept.
