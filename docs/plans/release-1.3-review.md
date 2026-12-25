# Review: proposed 1.3 release plan

Review date: 2026-12-25  
Reviewed source: [PR #273](https://github.com/yuxuzi/quant-agent-os/pull/273), `docs/plans/release-1.3.md` at PR head `bc924a7` and its surrounding design decisions.  
Scope: design, dependency order, API/compatibility, and acceptance criteria. This is a local review report; it does not post a GitHub review or change the proposal.

## Summary

The proposal is usefully evidence-driven: it ranks work by Brackwater workaround cost, recognizes that the
largest gaps need designs, and avoids trying to put the optimizer in the platform. 1.2.0's release makes the
proposal timely. The main weakness is that it moves from line counts to broad APIs before stating the invariants
those APIs must preserve. The portfolio proposal in particular is not yet ready to implement: it combines
strategy lookup, market inputs, calendar synchronization, allocation, cash/financing, execution timing, trade
records, and look-through in a single new surface. The plan itself acknowledges unresolved tree/calendar/cash
semantics, but does not make their decision record a blocking prerequisite in its release order.

Recommendation: keep the ranked work, but split item 1 into a contract/design decision and a minimal vertical
slice. Make data/input and execution semantics dependencies of that slice, and treat parity diagnosis as a
candidate explanation rather than an automatically inferred cause.

## Findings

### High — Portfolio semantics are explicitly unresolved, but implementation is still placed in 1.3

Item 1 proposes `quant_strategies.Portfolio` and `run_portfolio(tree, inputs, store=STORE)`, while saying a
decision record is needed for tree format, parent calendar, and look-through of nested cash. These choices
determine results; they are not API polish. The plan also needs explicit answers for: whether parent weights
are NAV weights or exposure weights; how child NAV/returns are sampled on parent rebalance dates; how stale
leaf values are handled on holidays; where cash and financing live in a nested tree; whether costs are charged
at leaf or parent level; and how a leaf's lag interacts with a parent rebalance.

The proposed result shape (per-leaf and look-through books, pre-trade books, last-close trades, latest targets)
also mixes state, events, and policy targets. BA-41/42/50 show these outputs have distinct timing and meaning.
Putting them all in the first `Portfolio` result without defining those meanings risks recreating the current
1,383-line firm simulation behind a different API.

**Recommendation:** make a decision record a hard gate before API work. Specify a one-period accounting
identity and a two-level nested example with one asynchronous holiday, cash at both levels, one lagged leaf,
and a final-bar rebalance. Define result types separately for policy targets, applied books, valuation/P&L,
and executed trade events. Then implement one leaf plus one parent; add heterogeneous calendars only when
the first slice has explicit alignment semantics.

### High — Product placement and scope of `quant_strategies.Portfolio` need a boundary decision

Decision 0043 defines a strategy as one rule from history to target weights; decision 0044 places that protocol
and the store in Quant Strategies. A portfolio tree is not obviously the same abstraction: it is a simulation
and capital-allocation engine with rebalancing and accounting. The proposed function would be a new large
product capability, not just composition of stored strategies. The plan should explain why it belongs in
Quant Strategies rather than Quant Toolbox's research/backtest layer or a separate package, and which layer
owns portfolio policy versus simulation mechanics.

There is also an implicit dependency on multi-panel strategy inputs. A leaf is said to carry its own returns
table, but the Brackwater trend family could not join the current simulation because it depends on additional
market/fixing inputs. Item 1 does not define how those inputs are built, fingerprinted, or passed through the
store. Item 2's contract proposal and the previously designed BA-30 `BuilderInput` address related needs, while
item 4's standard FX table is deferred. That order can ship a portfolio API whose most important Brackwater
case still needs firm-side input plumbing.

**Recommendation:** decide and document the ownership boundary and minimum input contract first. Require each
leaf to bind a registered spec, parameters, aligned panels, calendar/fixing convention, and data fingerprint.
State whether BA-30 and BA-12 are prerequisites, or explicitly limit the first portfolio release to already
prepared returns and defer the “different inputs per family” claim.

### High — The 1.3 dependency order does not match the unresolved prerequisites

The order table puts the hub (#6) before the portfolio (#1), which is sensible for Brackwater adoption, but
does not show a blocking design step or the input/data work needed by #1. The contract work (#2) is ordered
before #1, yet item 1's portfolio execution contract and item 2's per-strategy contract are not tied together.
Item 4 is put “later” despite portfolio inputs and the Brackwater run depending on FX fixing identity and
vintage. The text should distinguish “not required because firms can supply prepared returns” from “required
for the promised multi-asset use case.”

**Recommendation:** express dependencies as a graph and mark the first-release capability boundary. Suggested
order: (a) portfolio and input semantics decision; (b) 1.2.1 bounded fixes; (c) store/contract input identity;
(d) hub membership ergonomics; (e) one-sleeve/one-parent portfolio slice and parity; (f) broader calendars,
FX vintages, and data-model changes only if the slice shows they are required. If a different order is desired,
the plan should explain the evidence that justifies it.

### High — `assert_parity` should not claim to identify a cause from shape alone

The parity proposal says it stops at the first differing stage and reports whether the difference looks like a
scale, lag, sign flip, offset, or none, then feeds the same diagnosis into `qf.compare`. These are useful
heuristics but not verified causes: correlated input streams, compound transformations, and mixed defects can
look like a single scale/lag/offset. A user could mistake a descriptive pattern for an explanation. Also one
`rtol`/`atol` pair for every stage does not directly address the stated finding that dollar-valued stages need
different tolerances from weights or returns.

**Recommendation:** have the report use “candidate pattern” language and include the evidence/score and
ambiguity, never assert a cause. Allow per-stage/per-column tolerance and alignment policies, and compare
event sets separately. Keep a core numerical assertion/report helper in `quant_toolbox.testing`; only surface
diagnostic candidates in `qf.compare` if a separate design shows that quality-frame users need them and their
false-positive behavior has been measured. “First failing stage” should be an option or a concise summary,
not a reason to hide later mismatches.

### Medium — Contract-generated random walks are not enough to prove real strategy validity

Item 2's proposed contract makes the random walk longer than `warmup`, uses store series, and resamples those
series for edge checks. `History.tradable` is promising for separating a holiday from delisting, but it needs
an explicit source and point-in-time rule. Synthetic resampling can destroy serial dependence, cross-asset
relationships, calendar structure, and missingness patterns that strategies rely on. A contract can check
mechanical invariants and look-ahead, but should not imply economic correctness based on synthetic edge
checks alone.

**Recommendation:** split the contract into (1) structural/deterministic/limits/look-ahead checks, (2) tests
against the exact declared store input series, and (3) firm-owned known-answer/economic tests. Define the
meaning of `tradable` (market open, instrument active, or both), including holidays, IPO/listing, suspension,
and delisting. Keep failure messages tied to the property actually established.

### Medium — Data-model “additive” compatibility is not established for vintage prices

Item 4 says optional `as_of` on `prices` is additive and existing tables/mappings keep working. But retaining
multiple revisions changes row identity and uniqueness: the current table's natural key cannot simply accept
two vintages without defining a new key and query policy. Consumers need to know whether they get latest
available, latest overall, or a point-in-time vintage. FX similarly needs fixing identity, quote direction,
source precedence, publication time/time zone, and the as-of selection rule. Adding fields alone does not
settle those semantics.

**Recommendation:** make the amendment to decision 0037 specify natural keys, vintage selection, effective
time vs publication time, and mapping behavior for old and revised data. Include point-in-time and correction
known-answer cases and a migration story for stores and `MappedDatasetStore`. Consider separating vendor
identity/reference data from `securities` attributes so vendor aliases can be one-to-many and time-varying.

### Medium — The hub auto-join needs explicit opt-in and noninteractive behavior

Item 6 says `qaos app new` run inside a hub “offers” to join the workspace and drop the generated project's pin.
This can touch workspace membership, dependency sources, and lock behavior; the plan does not say how a
noninteractive invocation behaves, whether it is idempotent, or how it preserves local uv sources/settings.
Automatic pin removal also changes the stated generated-project pinning model and should be tested against a
standalone project and a hub with mixed members.

**Recommendation:** keep joining opt-in, show a preview/diff, and require an explicit flag in noninteractive
mode. Test repeated runs, existing member names, unrelated workspace configuration, interrupted writes, and
`uv sync --all-packages`/plain `uv sync` as appropriate. Preserve a standalone mode with its own pin.

### Medium — The 1.2.1 list mixes bug fixes, API additions, and release-process hygiene

Decision 0035 permits a Quant Toolbox patch to add names, but the plan should be precise about what each item
does. BA-81 adds a `missing` mode and changes output semantics for early rows; BA-108 changes `OptionLeg` and
payoff behavior; BA-22 adds a Carino operation. Those may be valid additive toolbox changes, but they are not
all “fixes” in the ordinary sense. The pack ignored-file test is a release-process regression guard, not a
user-facing feature. Grouping them in one patch is acceptable only if the changelog and API lock classify the
changes and their compatibility consequences accurately.

**Recommendation:** label each patch item as behavior correction, new API, or release guard; record result
changes and defaults. Confirm none changes a locked public signature incompatibly or silently changes
existing calculations. Keep the ignored-file check in the release tooling/tests section, separate from
customer-visible toolbox additions.

### Low — Success is measured only by lines deleted

Line count is a useful proxy for repeated implementation cost, but the top-level measure of success can
reward deleting code even if a firm workaround remains in a different layer or the new abstraction is harder
to understand. It also does not capture correctness, dependency cost, or whether a capability works for a
second strategy family.

**Recommendation:** keep workaround lines, but add measures: parity and event agreement, number of manual
steps, input surfaces supported, clean generated-workspace setup time, and whether one non-Brackwater fixture
can use the API without Brackwater-specific adapters. Avoid requiring a second mock fund if the capability
can be tested with a small independent fixture.

## Suggested edits to the plan before owner scope approval

1. Add a **design gates** section: portfolio accounting/calendar semantics; contract input/tradability model;
   data vintage/key semantics. Mark each as required before implementation or explicitly out of scope.
2. Narrow the first portfolio milestone to one strategy leaf + one parent, with exact hand-computed outcomes
   for fees/cash/lag, and state what it does not yet support.
3. Move portfolio simulation ownership into a decision record before choosing `quant_strategies.Portfolio`.
4. Specify per-stage tolerances and event matching for parity; phrase diagnosis as candidate patterns with
   evidence, not root causes.
5. Add explicit app-new opt-in/noninteractive semantics and workspace preservation tests.
6. Replace the single line-deletion success metric with a small evidence bundle: removed firm code, parity,
   event-set match, clean workspace/upgrade result, and at least one generic input fixture.

## Release 1.2 context

The proposal correctly notes that parity helpers and the flat hub/pin work moved into 1.2.0. The supplied
release notes add relevant follow-ups (BA-74 partial, looser sub-unit parity tolerance, long-name generated
lint, and unbuilt server image). These should be triaged explicitly: keep only the true parity defect in the
parity item, put long-name generation in the pack/test work, and either add the server image build as a
deployment acceptance check or explicitly defer it. BA-74 needs a named closure criterion rather than being
absorbed into the larger 1.3 scope.


## Follow-up after the revision (2026-12-25)

The revision addressed most of the above. Two issues remained, and one request:

1. **1.2.1 conflicted with the API lock.** Decision 0035 lets a Quant Toolbox patch add names, but `fetch_rows(dates=)`,
   `inverse_vol_weights(missing=)`, `OptionLeg`'s strike scale, and `pivot_long(line=)` change locked signatures.
   Move them to 1.3, use new names, or amend the decision.
2. **G1's example and the first slice conflicted.** The example asked for a holiday on which only one leaf's market
   is closed, while the first slice supported no leaf on another calendar. Say whether the example uses one prepared
   calendar with an explicit closed value, or the first slice supports asynchronous calendars.
3. **Make the second slice a release gate**, not an acceptance target that depends on evidence being in.

The plan now moves every signature change to 1.3.0 and keeps 1.2.1 to corrections and guards. It runs the first
slice on one shared calendar with closed bars marked, and makes the second slice 1.3.0's gate: item 1 ships whole or
waits.

## Second follow-up (2026-12-25)

The reviewer recommends keeping 1.2.1 small and decision 0035 unchanged, and supports the scope direction. One detail
for G1: say whether the closed bar's zero return applies to the closed market's assets or to the whole leaf NAV,
since cash accrual, financing, and holding costs can still move NAV. The plan now says the zero is the assets' price
return only; the leaf's NAV keeps accruing by a convention G1 chooses, and the worked example accrues one of each over
the closed bar.
