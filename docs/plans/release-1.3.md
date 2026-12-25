# The next release: what Brackwater's simulation says qaos should do (proposal)

Status: proposed on 2026-12-25, after 1.2.0, revised the same day over two rounds of [review](release-1.3-review.md), and
its scope accepted: 1.2.1 fixes and guards only, decision 0035 unchanged, the second portfolio slice gating 1.3.0.
Each item is built and merged on its own.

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
| Parity tests, written once per family | 1,031 (997 after 1.2.0) | BA-44, 101 |
| Contract plumbing (`contract_arguments` plus four contract test files) | 244 | BA-82, 85, 92, 95, 96, 112 |
| `# firm code` markers for delisted and missing returns | 13 sites | BA-33, 21 |
| `# firm code` markers for serving reference data | 7 sites | BA-56 |

## How an item counts as done

Deleted lines measure repeated work, but they reward moving a workaround somewhere else. So each item is done when
its evidence holds together:

- the firm code it replaces is deleted, and the round counts the lines;
- parity with the legacy model and, where trades exist, the same event set (`assert_same_events`) still hold;
- the manual steps it removes are counted (a command run, a file edited by hand);
- a clean generated workspace sets up and upgrades with it, timed;
- one small fixture that is not Brackwater's uses it without adapters. No second mock fund is needed.

## Design gates

The review found that three items propose APIs whose meaning is not yet decided. A decision record is a hard gate:
no code for the item merges before the owner accepts its record.

| Gate | Decides | Gates |
| --- | --- | --- |
| G1, the portfolio | the accounting identity, calendars, cash, costs, lag, result types, and where the code lives; accepted as [decision 0045](../decisions/0045-a-portfolio-of-strategies.md) | item 1 |
| G2, the contract's inputs | what `tradable` means and what each contract check establishes; accepted as [decision 0046](../decisions/0046-what-a-strategy-may-trade-and-what-its-contract-proves.md) | item 2 |
| G3, vintages and keys | natural keys, vintage selection, publication time, and the migration of stores and mappings | item 4 |

## 1. A portfolio of strategies (the largest gap)

**Problem.** qaos walks one strategy forward, but every firm runs a portfolio of them. Brackwater's simulation is
1,383 lines. It holds sleeves at policy weights, nests parents, and rebalances on a schedule, with cash, financing,
costs, lag, and a fixing that differ per leaf. It derives the trade list, books a trade at the last close, and keeps
each leaf's latest target. The trend family could not join it at all (BA-118), because the simulation is built around
one market of closes and FX fixings.

**Gate G1 decides, with a worked example.** The record states a one-period accounting identity (a parent's NAV from
its children's NAVs, cash, financing, and costs), and works one example by hand: two levels, cash at both, one leaf
lagged by a bar, one bar on which the leaf's market is closed, and a rebalance on the final bar. The closed bar is on
the parent's calendar: the prepared returns share one calendar, and the leaf's input marks that bar closed for its
assets. The zero is the closed assets' price return, by declaration, not by a missing value. It is not the leaf's: the
leaf's NAV still moves by its cash accrual, financing, and holding costs, and the example has one of each accruing
over the closed bar. Leaves whose markets have different calendars are the second
slice's. It answers:

- whether a parent's weights are weights of NAV or of exposure;
- how a child's NAV is sampled on the parent's rebalance dates, and what happens on a bar the leaf's market is closed:
  its assets are held at their last price and do not trade, its cash, financing, and holding costs accrue by its
  accrual convention (per bar or per calendar day, which G1 chooses), and a rebalance due that bar either waits or
  trades only the open leaves;
- where cash and financing live in a nested tree, and whether costs are charged at the leaf or the parent;
- how a leaf's lag meets its parent's rebalance;
- four result types, kept apart because BA-41, 42, and 50 show they have different timing: policy targets, applied
  books, valuation and P&L, and executed trade events;
- **where it lives.** Decision 0043 makes a strategy one rule from history to weights, and decision 0044 puts that
  protocol and the store in Quant Strategies. A portfolio is capital allocation and accounting, not a strategy.
  The record chooses between Quant Strategies, Quant Toolbox's backtest layer, and a new package, and which layer owns
  the policy (weights, schedule) and which the mechanics (accounting, trades).
- **what each leaf binds:** its store strategy and parameters, its inputs through 1.2.0's `BuilderInput` and
  `series=` (BA-30, shipped), its calendar and fixing convention, and the fingerprint of its data.

**The first slice.** One leaf and one parent, on prepared returns on one shared calendar with closed bars marked,
matched to the worked example's hand-computed cash, costs, lag, and closed bar to the cent. Its scope says what it does
not do yet: leaves on different calendars, and FX fixings. Those are the second slice's, once the first shows how
they must align.

**The second slice is the release gate.** It runs leaves on their own calendars, with fixings, and must reproduce
Brackwater's multi-asset NAV against its legacy as qh-sim does today, and run the trend portfolio BA-118 could not.
1.3.0 is not tagged until it passes. If it cannot be ready, 1.3.0 ships without item 1 rather than with the first
slice alone, and the portfolio moves to the next minor release whole.

**Is BA-12 (the FX table) required?** Not for the first slice, which takes prepared returns. The second slice needs
fixings. In 1.3.0 they are the firm's own, passed as a leaf input through `BuilderInput`, because item 4's `fx` table
waits for G3. When item 4 ships, a leaf may read the table instead.

**Size.** Large. Results change only for firms that adopt it. Parity targets: the first slice against the worked
example; the second against Brackwater's multi-asset NAV as qh-sim matches it today, and then the trend portfolio that
BA-118 could not run.

## 2. A contract that fits real strategies

**Problem.** Four contract test files and a 31-line helper exist only to make the protocol's contract accept real
strategies. A 1,008-bar warm-up cannot be checked on the default 300-row walk (BA-85). A strategy whose inputs come from
the store's series is skipped by `strategies check` (BA-96). Its edge check is skipped (BA-112). And
`prices_from_returns` makes a holiday look like a delisting, so the delisting check fails on holidays (BA-92, BA-95).
That made two families write their own masks, after one of them held a delisted tracker at 0.6 (BA-82).

**Gate G2 decides** what `History.tradable` means: market open, instrument listed and not suspended, or both. Its
source and point-in-time rule must be stated, with cases for a holiday, a listing, a suspension, and a delisting.

**Proposal.** The contract becomes three named levels. Each failure message names the property its level
establishes, and none claims more.

1. **Mechanics,** on random walks: structure, determinism, limits, look-ahead, and a declared `warmup` that agrees with
   the first bar with a weight (the round found one off by a bar). The walk is sized from the declared warm-up plus a
   margin. The delisting rule is checked against `tradable`, not against NaN prices.
2. **The declared inputs:** `Store.contract(name)` runs the checks on the exact series the store declares, so the
   command-line check covers every strategy, BA-96's included.
3. **Economics, owned by the firm:** known-answer tests in the firm's own code. Resampling a series from itself breaks
   serial dependence, cross-asset links, calendars, and missing-value patterns, so a resampled edge check is reported
   as mechanical evidence only, never as proof of an edge (BA-112).

**Size.** Medium. These are additions. A strategy that passes today still passes, unless its declared warm-up was
wrong.

## 3. Parity as a tool, not a test file per family

**Shipped in 1.2.0** (moved by the owner on 2026-12-24, after the adoption review), in `quant_toolbox.quality` and
re-exported from `quant_toolbox.testing`: `assert_parity`, `parity_report`, `Tolerance`, and `assert_same_events`. The
review's points are mostly met already:

- a `Tolerance` per stage (BA-101: dollar stages need a different one from weights);
- events compared as a separate set;
- the report lists every stage, marks those downstream of the first failure, and does not hide them;
- the text says what a difference "looks like", with the share of the column's cells it explains.

**Left for 1.2.1 and 1.3.**

- The documentation and the report's text call a diagnosis a *candidate pattern* with its evidence, never a cause. When
  two patterns fit (a scale and an offset, say), it says so. No new name goes into `qf.compare`'s report until a design
  measures false positives there.
- Brackwater's parity tests move on fully, and the round counts what is deleted.
- The hedged family's stage tolerance in quant-hub (`rtol=1e-12, atol=1e-12`) is slightly looser below 1 than its old
  absolute bound. That is the firm's choice of tolerance, not a qaos defect. quant-hub restores the old bound for that
  stage in its next round.

## 4. The standard data model, from what Oracle and the vendors deliver

**Problem.** The mapping (decision 0037) cannot join a vendor's id to the firm's instrument id (BA-10). `prices` has no
`as_of`, so a revised close loses its vintage (BA-11). There is no FX fixings table (BA-12, already designed in
[the firm gaps](release-next-firm-gaps.md)). `securities` has no multiplier, funded flag, name, or vendor ids (BA-18).
A served dataset holds numbers only, so an instrument's class and currency are read from firm code (BA-56, 7 sites).
And nothing compares two vendors' coverage day by day (BA-14).

**Gate G3 decides** what "additive" means here. Keeping a second vintage changes a row's identity, so adding a column
alone is not enough. The amendment to decision 0037 states:

- each table's natural key with vintages;
- which vintage a reader gets by default (latest available at a time, latest overall, or a named point in time);
- effective time against publication time, with its time zone;
- for `fx`: the fixing's identity, quote direction, source precedence, and publication time;
- how old and revised data map, and the migration of existing stores and `MappedDatasetStore`;
- vendor identity as its own reference table, so one instrument can carry several vendor ids that change over time,
  instead of extra columns on `securities`.

Known-answer cases include a point-in-time read and a correction.

**Proposal, after G3.**

- a lookup part in the mapping (a key column joined to a reference table);
- vintaged `prices`;
- the `fx` table;
- `securities`' multiplier, funded flag, and name;
- text reference datasets served by id;
- a `coverage` quality rule across sources.

**Size.** Medium, and a contract decision.

## 5. SQL for testing and for Oracle

**Problem.** 1.2.0 added session statements and declared datasets. Three gaps remain that every firm testing against
SQLite meets:

- A date column needs a driver option to come back as a date (BA-70).
- That option floods each test run with warnings (101,142 in one run, BA-71).
- A date bind compares wrongly on SQLite, and on Oracle it depends on the session's date format (BA-73).

Separately, a dataset's calendar can only be SQL (BA-75).

**Proposal.**

- A date bind is sent as the driver's date type (BA-73). A correction, in 1.2.1: no signature changes, and a query
  that compared wrongly now compares rightly.
- `fetch_rows(..., dates=[...])` reads the named columns as dates, whether the driver gives text or datetimes (BA-70,
  BA-71). A new keyword on a locked function, so 1.3.0.
- A `SqlDataset` calendar may be a `SessionCalendar` (BA-75). A wider type on a locked name, so 1.3.0.

The warehouse tests then need no driver options and raise no warnings.

**Size.** Small.

## 6. A hub that upgrades in one place

**Partly shipped in 1.2.0:** the owner moved `firm-hub` to one package plus the server as its only member, pinned once
at the root, with plain `uv sync` installing everything. What is left is a project added later.

**Problem.** A project made with `qaos app new` inside a hub carries its own pin and is not a member until it is
hand-edited in. Its pin must then agree with the hub's (BA-60).

**Proposal.** Joining a hub is opt-in:

- `qaos app new` run inside a hub shows the change it would make: the member added, and the project's own pin and
  sources removed. It asks before writing.
- Without a terminal, it joins only with `--join-hub`, and never asks.
- Without joining, the project stays standalone with its own pin, as today.
- Joining preserves the workspace's other settings and members. Running it twice changes nothing, and a member name
  already taken is refused.

Tests: a hub joined by a data-quality project and then upgraded in one line, with both plain `uv sync` and
`uv sync --all-packages`; a repeat run; a taken name; a hub whose workspace has unrelated settings; a write
interrupted half-way; and a standalone project.

**Size.** Small to medium. Pack changes: agent-tool minor, the other packs patch.

## 7. Smaller items

Each item is labelled for the changelog and the API lock. A *correction* changes a wrong result and no signature; an
*addition* adds a name, a keyword, or a field, and leaves defaults and existing results alone; a *guard* is a release
or test check that users never see.

Decision 0035 says a patch "only fixes", and a Quant Toolbox patch "may add names". A new keyword or field on a locked
name is neither, so every addition below changes a locked signature and goes into 1.3.0, a minor release. The plan
keeps the decision as it is.

| Finding | Proposal | Kind | Size |
| --- | --- | --- | --- |
| BA-81 | `inverse_vol_weights(..., missing="zero" or "nan")`, so the rows before a volatility exists can stay unknown; the default stays `"zero"`, today's result | addition | small |
| BA-108 | `OptionLeg` carries the contract's strike scale (default 1, today's payoff), and `option_payoff` refuses a strike far outside the spot's units | addition, plus a refusal of input that gives a wrong payoff today; both change `OptionLeg`'s locked fields, so 1.3.0 | small |
| BA-22 | a leaf's share of a total linked beside the full set: a keyword on `link_carino`, or a new name (the new name could go in a patch; the plan keeps it with the rest in 1.3.0) | addition | small |
| BA-52 | the performance report chooses its books from a list (a quant-apps pack change, minor) | addition | small |
| BA-74 | closed when quant-hub's reader drops its own `LINE_NO` check because `pivot_long`'s refusal names the vendor file's line (a proposed `line=` keyword, so 1.3.0), or closed as firm-specific with the reason recorded | addition | small |
| BA-115 | a trade-aware optimiser (holdings, costs per market, risk target). It needs a solver choice (numpy only, or an extra), so it is a decision record before any code | addition | large |

From 1.2.0's release, kept apart from the customer-facing items:

| Item | Proposal | Kind |
| --- | --- | --- |
| A file under `src/quant_app_factory/packs/` ignored by git | a contract test that none is: a `.env.*` rule silently dropped a template file, and CI failed | guard |
| Long project names | a generated project with a long name fails its own lint (line length, and `firm-server`'s 32-character package name). The packs wrap or shorten what they generate, and the factory tests render one name at the limit | correction, in the packs |
| The server image | quant-hub's upgrade did not build `server/Dockerfile`. The factory's firm-hub test builds the image when Docker is present (as `deploy/smoke-test.sh` does), and the Brackwater round builds it | guard |

## 8. The census's expected outcomes (release quality)

**Problem.** An external reviewer ran 25 seeds over 120 funds (the first 119 census funds and Brackwater, recorded in
[the adoption review](adoption-1.1-brackwater-review.md)). Brackwater's USD returns matched its legacy model on every
seed. The census made 13,600 calls with 1,372 refusals and 1,511 figures above 1e-9 relative. The counts barely move
between seeds, so they are systematic, but nothing machine-readable says which are planted habits the platform must
refuse, which are known limitations, and which are defects. The dispositions live in prose, and the exact-answer
tests leave habit funds out.

**Proposal.**
- `examples/mock-funds/census/expected.toml` gives every fund and call an expected status and, for each refusal or
  difference, a disposition (refused by design, known limitation, expected convention difference, or defect) with
  its citation.
- `census_eval.py` runs any seeds over all 125 funds. It fails on an unclassified outcome, summarises by root cause
  first, and writes a run manifest (seeds, funds, commit, versions, input hashes, verdict per call).

**Gate.** 1.3.0 is not tagged while the manifest lists a defect.



Dependencies, not a queue. An arrow means "needs".

```text
1.2.1:  BA-73's date bind,  parity wording,  the three items from 1.2.0's release
G1 ──► 1, first slice ──► 1, second slice (calendars, fixings) ──► BA-118's trend portfolio
G2 ──► 2 ────────────────┘ (the slice's leaves pass the contract's first two levels)
6 ───► 1's Brackwater adoption (it happens inside the hub's package)
G3 ──► 4 ──► 1's second slice, only if G1 chooses the fx table over fixings as a leaf input
BA-115: a decision record, later
```

| Release | Items | Why |
| --- | --- | --- |
| 1.2.1 (patch) | the first line above | corrections and guards only, with no signature change, as decision 0035 lets a patch make |
| 1.3.0 (minor) | G1, G2; then 2, 5's other two, 6, item 7 but BA-115, and item 1's two slices | the gate: the second slice reproduces Brackwater's multi-asset NAV and runs BA-118's trend portfolio, or item 1 waits whole |
| later | G3 and 4, BA-115 | contract decisions |

Item 8 runs beside the others, and its defects are fixed before the tag.

Each item lands with known-answer tests, the API locks, a changelog entry, and the evidence above.
