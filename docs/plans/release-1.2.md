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
2. **The hub is generated.** `qaos app new agent-tool/firm-hub NAME` creates the whole hub (one package of
   core, strategies, and simulation, plus the server as the only other project, with the import rule as a test)
   in one command. Today it takes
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
| `agent-tool/firm-hub` (agent-tool 2.1.0): one package plus the server | App Factory | no |
| `examples/firm-tools` removed | examples, docs, tests | no |
| Fixes from the Oracle mock (BA-70+) | Quant Toolbox SQL | per finding |
| Parity diagnostics: `testing.assert_parity`, `parity_report`, `Tolerance`, `assert_same_events` | Quant Toolbox | no (additions) |
| The customer's path before the tag: `scripts/qualify_release.py` | release process | no |

BA-12 (a standard FX fixings table) stays designed in [the firm gaps](release-next-firm-gaps.md); it needs its own
decision record first.

## After the adoption review

An independent review of the first round's plan ([the review](adoption-1.1-brackwater-review.md), 2026-12-24) found
that the round's own test imported the checkout, so it never tested what a firm installs, and that parity results
said pass or fail without saying why. The owner moved two items into 1.2.0 that the 1.3 proposal had held:

- **The customer's path is checked before the tag.** `scripts/qualify_release.py` installs the release candidate in a
  clean home and uv cache, generates every built-in profile (the firm hub included) and the bundled library with
  `qaos app new --defaults`, runs each project's own checks untouched, checks that every pin names the release, and
  writes a manifest. A failure stops the release. It would have caught BA-01 (a released pack whose project failed
  its own checks).
- **Parity says where and why.** `quant_toolbox.testing.assert_parity` compares a rebuild with a reference stage by
  stage, with a tolerance per stage that has a relative part (BA-101), and names the first differing row and column,
  the largest gaps, the neighbouring rows, and any constant scale, sign, lag, or offset (BA-44). Trades compare as sets
  with `assert_same_events`.

The rest of the review is the firm's to act on, and is in the firm's adoption plan: gated rounds with stop conditions,
a signed-off timing and accounting contract, one run identity shared by the simulation and the server, independent
known answers beside the legacy oracle, and a findings format. Of the review's design gates, BA-40 shipped in 1.1.2,
and BA-58 and BA-30 ship here.

## Order

1. Quant Toolbox building blocks with BA-30, and the firm hub, in parallel; the Oracle mock in Brackwater's hub at
   the same time.
2. Brackwater's new families built on step 1 (from a qaos branch), with parity against a frozen legacy for the
   multi-speed trend, positioning tier 1, and one book of each hedged family.
3. BA-58, BA-59, the Oracle fixes, and the removal of `examples/firm-tools`.
4. Release PR (versions in lockstep, tool lock, packs, `full-ci`), the hub's pack check and `qualify_release.py` on
   the release commit, tag, mirrors, hub listing, clean install.
5. Brackwater upgrades to the tag: hub regenerated from `firm-hub` and its code moved in, firm code markers whose
   gaps closed are deleted, the tutorial checked end to end.
