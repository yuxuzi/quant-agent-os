# The next release: what Brackwater's simulation says qaos should do (proposal)

Status: proposed on 2026-12-25, after 1.2.0. The owner sets the scope. Each item is built and merged on its own.

## Where it comes from

Brackwater (fictional) has run two adoption rounds on qaos:
[the 1.1 round](../../examples/mock-funds/brackwater/adoption/README.md) moved a multi-asset model, and
[round 2](../../examples/mock-funds/brackwater/adoption/round-2.md) moved Oracle data and three more strategy families.
Together the rounds hold 102 findings. 1.1.2 and 1.2.0 closed the generic ones that each needed one function. Every
gap left open needs a design, because firms keep rebuilding it themselves. This plan ranks those gaps by what each one
costs the firm, measured in Brackwater's hub (`quant-hub`) on 2026-12-25:

| Firm code today | Lines | Findings |
| --- | --- | --- |
| The portfolio simulation (`qh-sim`: spec, leaves, parents, outputs) | 1,383 | BA-34, 41, 42, 43, 50, 57, 118 |
| Parity tests, written once per family | 1,031 | BA-44, 101 |
| Contract plumbing (`contract_arguments` plus four contract test files) | 244 | BA-82, 85, 92, 95, 96, 112 |
| `# firm code` markers for delisted and missing returns | 13 sites | BA-33, 21 |
| `# firm code` markers for serving reference data | 7 sites | BA-56 |

The plan's measure of success is the same as 1.2.0's: Brackwater's code moves onto each item, and the round counts the
lines it deletes.

## 1. A portfolio of strategies (the largest gap)

**Problem.** qaos walks one strategy forward, but every firm runs a portfolio of them. Brackwater's simulation is
1,383 lines. It holds sleeves at policy weights, nests parents, and rebalances on a schedule, with cash, financing,
costs, lag, and a fixing that differ per leaf. It derives the trade list, books a trade at the last close, and keeps
each leaf's latest target. The trend family could not join it at all (BA-118), because the simulation is built around
one market of closes and FX fixings.

**Proposal.** `quant_strategies.Portfolio`: a tree declared as data, with leaves (a store strategy, its returns table,
lag, rebalance, costs, cash) and parents (children at policy weights, a rebalance code). It is run by
`run_portfolio(tree, inputs, store=STORE)`. Each leaf goes through `walk_forward(store=)`, so served settings equal
simulated ones. The result holds per-leaf and look-through books, the trade list with the book before each trade
(BA-41), trades at the last close (BA-42), and the latest target at every decision (BA-50). Each leaf takes its own
returns table (BA-34, BA-57), so FX, commodities, and trend sleeves on different calendars combine at the parent's
calendar. It needs a decision record first: the tree format, the parents' calendar, and what look-through means for
nested cash.

**Size.** Large. Results change only for firms that adopt it. Parity target: Brackwater's multi-asset NAV against its
legacy, as qh-sim matches it today, and the trend portfolio that BA-118 could not run.

## 2. A contract that fits real strategies

**Problem.** Four contract test files and a 31-line helper exist only to make the protocol's contract accept real
strategies. A 1,008-bar warm-up cannot be checked on the default 300-row walk (BA-85). A strategy whose inputs come from
the store's series is skipped by `strategies check` (BA-96). Its edge check is skipped (BA-112). And
`prices_from_returns` makes a holiday look like a delisting, so the delisting check fails on holidays (BA-92, BA-95).
That made two families write their own masks, after one of them held a delisted tracker at 0.6 (BA-82).

**Proposal.**

- The contract sizes its random walk from the strategy's declared warm-up, plus a margin.
- `Store.contract(name)` runs `assert_strategy_contract` with the store's own series, so a command-line check covers
  every strategy.
- The edge check runs on random walks with the series resampled from themselves, instead of being skipped.
- `History.tradable` (an asset is priced at this bar) separates "market closed" from "delisted". The contract checks the
  delisting rule against it, not against NaN prices.
- The contract measures the first bar with a weight and refuses a declared `warmup` that disagrees. The round found one
  off by a bar.

**Size.** Medium. These are additions. A strategy that passes today still passes, unless its declared warm-up was
wrong.

## 3. Parity as a tool, not a test file per family

**Shipped in 1.2.0** (moved by the owner on 2026-12-24, after the adoption review): `quant_toolbox.testing.assert_parity`,
`parity_report`, `Tolerance`, and `assert_same_events`, as proposed below. What is left for 1.3 is moving Brackwater's
1,031 lines of parity tests onto it and counting what is deleted.

**Problem.** Every family wrote the same parity tests, 1,031 lines in all: compare signal, target, applied weights,
and P&L in that order, with the same missing cells and one tolerance. Both rounds found the same two traps. An absolute
tolerance cannot hold on dollar values near 1e8 (BA-101). And `qf.compare` reports that 84% of cells differ without
saying why: no scale, sign, lag, or offset (BA-44).

**Proposal.** `quant_toolbox.testing.assert_parity(stages, reference, rtol=..., atol=...)`. Stages are named panels in
order. It stops at the first stage that differs and names its first differing row, column, and the two values. It also
reports what the difference looks like: a constant scale, a lag of k rows, a sign flip, an offset, or none of these.
The same diagnosis goes into `qf.compare`'s report.

**Size.** Small to medium, numpy only. This changes no results.

## 4. The standard data model, from what Oracle and the vendors deliver

**Problem.** The mapping (decision 0037) cannot join a vendor's id to the firm's instrument id (BA-10). `prices` has no
`as_of`, so a revised close loses its vintage (BA-11). There is no FX fixings table (BA-12, already designed in
[the firm gaps](release-next-firm-gaps.md)). `securities` has no multiplier, funded flag, name, or vendor ids (BA-18).
A served dataset holds numbers only, so an instrument's class and currency are read from firm code (BA-56, 7 sites).
And nothing compares two vendors' coverage day by day (BA-14).

**Proposal.** One amendment to decision 0037:

- a lookup part in the mapping (a key column joined to a reference table);
- optional `as_of` on `prices`, kept as vintages;
- the `fx` table;
- the four `securities` columns;
- text reference datasets served by id;
- a `coverage` quality rule across sources.

**Size.** Medium, and a contract decision. It is additive: existing mappings and tables keep working.

## 5. SQL for testing and for Oracle

**Problem.** 1.2.0 added session statements and declared datasets. Three gaps remain that every firm testing against
SQLite meets:

- A date column needs a driver option to come back as a date (BA-70).
- That option floods each test run with warnings (101,142 in one run, BA-71).
- A date bind compares wrongly on SQLite, and on Oracle it depends on the session's date format (BA-73).

Separately, a dataset's calendar can only be SQL (BA-75).

**Proposal.**

- `fetch_rows(..., dates=[...])` reads the named columns as dates, whether the driver gives text or datetimes.
- A date bind is sent as the driver's date type.
- A `SqlDataset` calendar may be a `SessionCalendar`.

The warehouse tests then need no driver options and raise no warnings.

**Size.** Small. Additive.

## 6. A hub that upgrades in one place

**Partly shipped in 1.2.0:** the owner moved `firm-hub` to one package plus the server as its only member, pinned once
at the root, with plain `uv sync` installing everything. What is left for 1.3 is `qaos app new` inside a hub offering
to join the workspace and drop its own pin.

**Problem.** Each member still pins qaos itself, so an upgrade edits a pin in every `pyproject.toml`, and the pins must
agree (BA-60; in Brackwater, 10 lines across 7 files). Projects added later with `qaos app new` are not members until
they are hand-edited in.

**Proposal.** `firm-hub` pins qaos once, at the hub root, and the members inherit the workspace's sources. `qaos app
new` run inside a hub offers to add the new project to the workspace's members and to drop its own pin. A test renders
a hub, adds a data-quality project to it, and upgrades the pin in one line.

**Size.** Small to medium. Pack changes: agent-tool minor, the other packs patch.

## 7. Smaller items

| Finding | Proposal | Size |
| --- | --- | --- |
| BA-81 | `inverse_vol_weights(..., missing="zero" or "nan")`, so the rows before a volatility exists can stay unknown | small |
| BA-108 | `OptionLeg` carries the contract's strike scale, and `option_payoff` refuses a strike far outside the spot's units | small |
| BA-22 | `link_carino` links one leaf's share of a total, beside the full set | small |
| BA-52 | the performance report chooses its books from a list | small |
| BA-115 | a trade-aware optimiser (holdings, costs per market, risk target). It needs a solver choice (numpy only, or an extra), so it is a decision record before any code | large |
| From the release itself | a contract test that no file under `src/quant_app_factory/packs/` is ignored by git: a `.env.*` rule silently dropped a template file, and CI failed | small |

## Order and versions

| Release | Items | Why |
| --- | --- | --- |
| 1.2.1 (patch) | 5, BA-81, BA-108, the packs test | fixes and toolbox additions, which decision 0035 lets a patch make |
| 1.3.0 (minor) | 2, the rest of 6, then 1 | parity shipped in 1.2.0 and checks items 1 and 2; the hub before the portfolio, so Brackwater adopts the portfolio inside the hub's package |
| later | 4 (after its decision record), BA-115 | contract decisions |

Each item lands with known-answer tests, the API locks, a changelog entry, and Brackwater's code moved onto it, with
the lines deleted counted in the round's log.
