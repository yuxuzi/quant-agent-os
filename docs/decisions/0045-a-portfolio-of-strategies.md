# 0045: A portfolio of strategies: its accounting, its calendar, and where it lives

- Status: accepted by the owner on 2026-12-25, as gate G1 of [the 1.3 plan](../plans/release-1.3.md). Builds on [0026](0026-quant-toolbox.md), [0035](0035-what-1.0-promises.md),
  [0043](0043-a-strategy-protocol.md), and [0044](0044-what-a-firm-owns.md)
- Date: 2026-12-25

## Context

qaos walks one strategy forward (`walk_forward`, decision 0043). Every firm runs several, nested. Brackwater's
simulation is 1,390 lines (`qh/sim` in its hub). It already uses a clear model:

- **A leaf** is one store strategy walked with `walk_forward(store=)` on its returns, with cash, financing, holding
  costs, a lag, and a rebalance schedule. Its P&L by source (price, FX, cash, financing, holding, trading) adds up to
  its net return every session, and the firm checks that.
- **A parent** is `run_backtest` over its children's NAV returns, with the policy weights as the target on its
  rebalance dates, lag 0, and no cost. Its look-through is its children's books weighted by what it holds of each.

The firm wrote three things around this model that every firm would write again: the tree and its specification;
the trade list, with the drifted book before each trade (BA-41) and a trade at the last close (BA-42); and the latest
target at each decision (BA-50). The model has four gaps:

- every leaf shares one calendar of closes;
- nothing says what happens on a bar where a leaf's market is closed;
- a parent holds no cash;
- "the book", "the target", and "the trade" are mixed in one record.

## Decision

### 1. Weights, units, and the accounting identity

**A child's NAV is a unit price.** Each node, leaf or parent, has a NAV that starts at 1 and moves only by its own
return: `NAV[t] = NAV[t-1] * (1 + R[t])`. A parent's capital flows into or out of a child buy or sell units of the
child. They never change the child's return or its weights.

**A parent's weights are weights of NAV.** `v[k]` is the share of the parent's NAV held in child `k`. Exposure is
the leaves' business: a leaf's weights are fractions of the leaf's NAV, and a leaf at gross 2 is held by its parent
at its NAV weight.

**The identity, for every node and every session `t`.** The book `w` (a leaf's) or `v` (a parent's) is the one set at
close `t-1`:

```text
leaf:    R[t] = sum_i w[i] * r[i,t]                    price (and FX, from the leaf's fixing)
              + max(b, 0) * c[t] + min(b, 0) * (c[t] + s)    cash and financing, b = 1 - sum of funded w
              - sum_i |w[i]| * h[i]                    holding costs
              - fee of the trade at close t-1          trading costs
parent:  R[t] = sum_k v[k] * R_k[t]
              + max(b, 0) * c[t] + min(b, 0) * (c[t] + s)    b = 1 - sum_k v[k]
              - fee of the parent's rebalance at close t-1
```

Each term is a P&L source, and the sources add up to `R[t]` to 1e-12. The run checks this, as Brackwater's does. A
weight drifts by its own return: `w[i] <- w[i] * (1 + r[i,t]) / (1 + R[t])`, and the same for `v`.

**Cash lives at every level.** A parent whose policy weights add up to less than 1 holds the rest in cash at its own
rate. Above 1, it finances the rest at its rate plus its spread, as a leaf does. Brackwater's parents add up to 1, so
for them this term is zero.

**Costs.**
- A leaf pays for its own trades, as `walk_forward` charges them.
- A parent's rebalance pays its own rate (`cost_bps`, default 0) on its turnover across children. Brackwater's legacy
  charges nothing for a parent rebalance, and its parity holds with the default.
- A rebalance does not make a leaf trade: its flow buys or sells the leaf's units at that close.

**Lag.** A leaf's lag is between its decision and its trade, as in `walk_forward`. A parent trades at the close of its
rebalance date: lag 0, as Brackwater's parents do. A parent's rebalance never moves a leaf's decision or its trade,
because it changes only units.

### 2. Calendars and closed bars

**First slice: one calendar.** Every leaf's inputs are on the parent's calendar. A bar on which a leaf's market is
closed is marked closed in that leaf's input (`History.tradable`, gate G2), with a declared price return of zero for
its assets. The zero is the assets' price return, not the leaf's:

- the leaf's cash, financing, and holding costs accrue once per session of the calendar, closed sessions included;
- its NAV moves by them on a closed bar;
- a trade due at a closed close waits for the leaf's next open close;
- a parent's rebalance due at a close where any child it would change is closed waits for the next close where
  every such child is open. The run records the wait as an event.

**Second slice: a calendar per leaf.** A leaf runs on its own market's calendar. The parent's calendar is the union
of its children's. A child's NAV is carried unchanged into the sessions where its market has no bar, except for its
cash, which accrues by the convention above. The second slice's record adds the fixing convention for each leaf (BA-34,
BA-57). In 1.3.0 a leaf's fixings come from the firm through `BuilderInput`, not from a standard `fx` table (gate G3).

### 3. Four results, kept apart

BA-41, 42, and 50 show that these differ in timing. They are separate types, never one table:

| Result | What it is | Timing |
| --- | --- | --- |
| Targets | each leaf's decision (`walk_forward`'s decisions) and each parent's policy | at the decision's close |
| Books | the weights held over each session: each leaf's, each parent's `v`, and the look-through to instruments | over session `t`, set at close `t-1` |
| Valuation | each node's NAV, return, and P&L by source | per session; the identity holds |
| Events | each trade or rebalance: node, close, book before (drifted), book after, fee; and each wait | at the close it happens |

A trade at the last close is an event. It sets no session's book, and its fee is charged in no session (BA-42).

### 4. Where it lives

A portfolio is not a strategy in decision 0043's sense, which is one rule from history to weights. It allocates
capital and keeps accounts. So it splits along decision 0044's line:

- **The mechanics, in Quant Toolbox** (`quant_toolbox.research`, beside `run_backtest`, numpy only): composing
  nodes from their returns, P&L by source, books, and events, given each leaf's arrays; the identity check; the
  look-through; the events. They take arrays, not strategies, so a firm without a store can use them.
- **The binding, in Quant Strategies:** `run_portfolio(tree, inputs, store=)` walks each leaf through the store
  (`walk_forward(store=)`, so served settings are the simulated ones) and hands the arrays to the mechanics. The tree
  is data: leaves and parents, as Brackwater's `msp.toml` is.

Each leaf binds:
- its store strategy and parameters, by the store's candidate identity;
- its inputs, through `BuilderInput` and `series=` (BA-30, 1.2.0);
- its calendar and, in the second slice, its fixing;
- a fingerprint of the arrays it ran on.

The run's record carries all of them.

### 5. The worked example (the first slice's known answer)

Two levels. A parent P holds leaf L at a policy weight of 0.75 and cash for the rest, and rebalances at closes 0, 2,
and 4. Leaf L holds one asset X:
- it decides 0.8 at close 0 and 0.5 at close 3, with lag 1;
- it pays a trading fee of 10 bp of traded notional (`cost_bps=20` in `run_backtest`'s terms, which charge `cost_bps` on half the traded notional; corrected on
  2026-12-25 when the first slice reproduced the example), charged in the
  session after the trade;
- its holding cost is 0.5 bp of `|w|` per session.

Cash earns 1 bp per session at both levels. X's price returns are 0, +1%, 0, +2%, and −1% in sessions 0 to 4, and
X's market is closed at close 2 (a declared zero). P starts with 1,000,000.

Events:

| Close | Event | Before | After | Fee |
| --- | --- | --- | --- | --- |
| 0 | P rebalances | 0 | 0.75 | 0 |
| 1 | L trades (decided at 0, lag 1) | 0 | 0.8 | 0.0008, charged in session 2 |
| 2 | P's rebalance waits: L is closed | | | |
| 3 | P rebalances (from close 2) | 0.7527733117 | 0.75 | 0 |
| 4 | L trades (decided at 3, lag 1), the last close | 0.8022411319 | 0.5 | 0.0003022411, in no session |
| 4 | P rebalances, the last close | 0.7484609776 | 0.75 | 0 |

L's sessions, as fractions of L's NAV:

| Session | Price | Cash | Holding | Trading | R |
| --- | --- | --- | --- | --- | --- |
| 1 | 0 | 0.0001 | 0 | 0 | 0.0001 |
| 2 (closed) | 0 | 0.00002 | −0.00004 | −0.0008 | −0.00082 |
| 3 | 0.0160131308 | 0.0000199343 | −0.0000400328 | 0 | 0.0159930323 |
| 4 | −0.0080381424 | 0.0000196186 | −0.0000401907 | 0 | −0.0080587146 |

In session 2, X's market is closed, so its price return is zero. L's NAV still falls by its cash, holding cost, and
the fee of close 1's trade.

P, in currency, at each close after any rebalance:

| Close | In L | Cash | NAV |
| --- | --- | --- | --- |
| 0 | 750,000.00 | 250,000.00 | 1,000,000.00 |
| 1 | 750,075.00 | 250,025.00 | 1,000,100.00 |
| 2 | 749,459.94 | 250,050.00 | 999,509.94 |
| 3, before | 761,446.08 | 250,075.01 | 1,011,521.08 |
| 3, after | 758,640.81 | 252,880.27 | 1,011,521.08 |
| 4, before | 752,527.14 | 252,905.56 | 1,005,432.70 |
| 4, after | 754,074.53 | 251,358.18 | 1,005,432.70 |

Session 2, by hand: L's holding is 750,075 × (1 − 0.00082) = 749,459.94, P's cash is 250,025 × 1.0001 = 250,050.00,
and so P's return is −0.00059. The first slice must reproduce every number here to the cent, and every source to
1e-10.

## What the first slice does not do

- It has no leaf on another calendar, and no fixing convention (the second slice adds both).
- It does not read a standard `fx` table (gate G3 and item 4).
- It has no optimiser (BA-115).
- It has no intraday execution. Trades happen at closes.
- It does not settle a closed child below a closed grandchild. The first slice treats a parent as closed for its own
  parent only when every child it holds is closed. Whether a flow into a parent that has one closed child must wait
  is the second slice's question.

## Consequences

- Brackwater's `qh/sim` becomes a tree file, a call to `run_portfolio`, and its own report columns. The first slice
  is measured against this example. The second slice is 1.3.0's release gate: Brackwater's multi-asset NAV against its
  legacy model, and the trend portfolio that BA-118 could not run. If it is not ready, item 1 waits whole.
- Quant Toolbox gains public names in `research`, so a minor release, with its API lock and changelog. Quant
  Strategies gains `run_portfolio` and the tree types.
- A firm that holds no store can still compose prepared returns with the toolbox's mechanics.

## Alternatives considered

- **Everything in Quant Strategies.** This mixes accounting into the protocol's product, and leaves a firm without a
  store with nothing. Rejected.
- **A new package.** Another pin and another API lock, for code that is backtest arithmetic. Rejected while the
  mechanics are numpy only.
- **A parent's weights as exposure.** This makes a parent's book depend on its leaves' leverage, and a rebalance
  would then change the leaves' trades. Rejected: NAV weights and units keep levels independent.
- **A closed bar as a missing return.** This is what BA-92 and BA-95 broke on: a missing value reads as a delisting.
  Rejected for a declared closed bar.
