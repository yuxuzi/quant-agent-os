# Release 1.2.0: the first customer's other strategies

Status: built and released on 2026-12-24 (opened by the owner the same day, with full authority to merge, tag, and
publish); the round's report is [round 2](../../examples/mock-funds/brackwater/adoption/round-2.md). A minor release: it
adds and fixes, and removes nothing a firm imports ([decision 0035](../decisions/0035-what-1.0-promises.md)).

## Where it comes from

Brackwater (fictional; its round is in [the adoption findings](../../examples/mock-funds/brackwater/adoption/README.md))
holds three more families of strategy than the multi-asset book it moved in 1.1: a multi-speed trend book with
its macro, carry, and spread sleeves; a commodity trend driven by published positioning, in tiers; and hedged
equity books (protective puts, collars, paired accounts), which are replayed, not traded. The owner's decisions for
this round:

1. **No firm tools folder.** A firm's code lives in its own hub repository, not beside qaos. The example a firm
   copied (`examples/firm-tools`) is removed; what it showed moves to the generated hub and to test fixtures.
2. **The hub is generated.** `qaos app new agent-tool/firm-hub NAME` creates the whole hub (a uv workspace of
   core, strategies, simulation, and server, with the import rule as tests) in one command. Today it takes
   seven commands and hand edits (Brackwater's adoption log).
3. **Data comes from the firm's database.** Brackwater's market data is in Oracle. The round mocks it with an
   Oracle-shaped SQLite file read through Quant Toolbox's SQL connection, so only the URL changes for the real
   database. Gaps it finds are fixed here (findings BA-70 onwards).
4. **Common maths goes to Quant Toolbox,** so a firm writes only its rules: exponentially weighted crossovers
   scaled by their analytic standard error, a bounded trend response, weighted z-scores, a stochastic of
   positioning, hysteresis and hold-state machines, drift, inverse-volatility weights, volatility targeting,
   ex-ante volatility and historical VaR caps (per group too), and option payoffs for replaying hedges.

## Contents

| Item | Where | Changes results |
| --- | --- | --- |
| `quant_toolbox.signals` and the new risk functions | Quant Toolbox | no (additions) |
| BA-30: builders that receive more than prices (`BuilderInput`, `series=`) | Quant Strategies | no |
| BA-58: `Store.check` and `walk_forward(..., store=)` | Quant Strategies | no unless used |
| BA-59: `qaos keys list` and `qaos keys revoke` | Core | no |
| `agent-tool/firm-hub` (agent-tool 2.1.0) | App Factory | no |
| `examples/firm-tools` removed | examples, docs, tests | no |
| Fixes from the Oracle mock (BA-70+) | Quant Toolbox SQL | per finding |

BA-12 (a standard FX fixings table) stays designed in [the firm gaps](release-next-firm-gaps.md); it needs its own
decision record first.

## Order

1. Quant Toolbox building blocks with BA-30, and the firm hub, in parallel; the Oracle mock in Brackwater's hub at
   the same time.
2. Brackwater's new families built on step 1 (from a qaos branch), with parity against a frozen legacy for the
   multi-speed trend, positioning tier 1, and one book of each hedged family.
3. BA-58, BA-59, the Oracle fixes, and the removal of `examples/firm-tools`.
4. Release PR (versions in lockstep, tool lock, packs, `full-ci`), tag, mirrors, hub listing, clean install.
5. Brackwater upgrades to the tag: hub regenerated from `firm-hub` and its code moved in, firm code markers whose
   gaps closed are deleted, the tutorial checked end to end.
