# Brackwater adoption plan review

Review date: 2026-12-24  
Scope: [adoption-1.1-brackwater.md](adoption-1.1-brackwater.md), the in-repository Brackwater mock, and the checked-in adoption-round findings.  
Test worktrees: temporary `/tmp/qaos-brackwater-review` at `a772083` and `/tmp/qaos-brackwater-v110` at `v1.1.0` (`6164d0f`).

## Executive assessment

The plan has a strong customer-ownership premise, sensible safety boundary, and parity-first intent. The
execution design is not yet a controlled adoption experiment: it asks one round to grow an oracle, validate
release installation, compare hub generation, build a multi-project firm platform, and prove serving, while
its phases and exit criteria leave important contracts underspecified. The checked-in adoption record is
valuable evidence that the round surfaced real issues, but also shows that critical semantics were settled
inside firm workarounds (timing, fees, final-close trades, data builders, strategy identity) rather than
being forced into explicit design gates early. The next plan should separate product qualification from
firm-model reconstruction, turn accounting/timing/data identity into written contracts before coding, and
make findings reproducible with small, orthogonal probes and versioned artifacts.

## Test rounds

I ran the existing Brackwater test in isolated worktrees; no implementation files were changed.

| Round | Revision | Command | Result |
| --- | --- | --- | --- |
| Released baseline | `v1.1.0` / `6164d0f` | `uv run pytest tests/mock_funds/test_brackwater.py -q -o addopts='' --no-header` | 24 passed in 0.91s |
| Current checkout, repeat 1 | `a772083` | same command | 24 passed in 0.70s |
| Current checkout, repeat 2 | `a772083` | same command | 24 passed in 0.60s |
| Current checkout, repeat 3 | `a772083` | same command | 24 passed in 0.65s |

These are reproducibility runs of the same deterministic suite, not independent model/adoption rounds. They
confirm the old in-repository test remains green on both the release tag and current checkout; they do not
validate the customer workflow described by the plan. That distinction matters: the test imports the
checkout's `quant_*` packages and local Brackwater modules directly, while the plan's central rule is to
install a released tag and generate projects from released/bundled packs.

## Findings

### High: the main acceptance test does not exercise the plan's main claim

`tests/mock_funds/test_brackwater.py` puts `facility` and `site` on `sys.path`, imports the local rebuild, and
uses the workspace's toolbox and strategy packages. Its green result therefore says the repository mock is
internally consistent, not that a clean customer install of `v1.1.0` can create and run the promised workspace.
The plan describes that stronger experiment but does not provide a checked-in, repeatable harness for it.

**Improve:** make the external install/generate step a distinct smoke harness with a clean uv cache/home,
record exact package and pack revisions, preserve generated output manifests, and run generated-project checks
from the generated workspace. Keep direct-import unit tests as fast component tests, explicitly labeled as
such. Add a second pack-source comparison only for pack(s) whose user-facing behavior differs; compare
normalized project contents rather than raw files if metadata is expected to vary.

### High: accounting and timing semantics are not a phase-0 contract

The plan lists cash, funding, lag, tracking-error bands, and fees, but “legacy model is the oracle” is not
enough to disambiguate when trades occur, which book is drifted, whether fees reduce drift, how final-bar
trades are represented, or whether bands evaluate at decision or execution time. The adoption findings later
record BA-32/43 (decision-vs-trade-close gate), BA-40 (fee-aware drift), BA-42 (final-close trade events), and
BA-50 (latest target vs last executed book). Those are interface semantics, not merely edge-case test data.

**Improve:** before implementing the oracle, approve a concise event/accounting specification: signal timestamp,
decision timestamp, execution timestamp, lag convention, pre/post-trade holdings, gross/net return, each fee's
base and accrual point, cash/financing treatment, and final-close policy. For each, include one hand-calculated
bar-level example. Make these invariant tests independent of the full legacy run.

### High: strategy identity and data authority are underspecified

The plan says a strategy is versioned and reviewed, and that a strategy store serves it. It does not say how
parameters, market inputs, fixing selection, and generated `StrategySpec` identity stay aligned across a
portfolio run and a served query. Adoption finding BA-58 is especially important: a simulation override caused
the served target to answer for a different strategy than the portfolio traded. BA-30/34 also show that
builders reading delivery files outside their declared price input make the result's data provenance unclear.

**Improve:** define an immutable run request that binds strategy id/version/spec hash, parameters, a named
market snapshot, fixing convention, calendar, and input fingerprints. Strategy execution and serving should
consume the same resolved specification/context. Refuse mismatched overrides rather than silently run a
different strategy. Require builders to derive all needed panels from the declared market context, not hidden
delivery paths. Test the served answer against the run's actual holdings, not just schema validity.

### High: the plan combines too many experiment variables and has weak stop/go gates

The proposed ~1,500-line legacy oracle, seven projects, two pack acquisition routes, multi-currency data,
strategies, nested simulation, reports, server, Excel, and tutorial make a single round expensive and hard to
attribute. The phase exits mostly say “passes” or “under a minute”; they do not state what to do when a pack is
broken, a vendor shape cannot be represented, parity differs, or the model specification itself is disputed.
Phase 0 is labeled as user step 4 and phase 2 also maps to step 4, while the initial user steps are said to be
five; that makes traceability confusing.

**Improve:** split into gated rounds: (A) released install + generated project qualification; (B) data mapping
and quality; (C) strategy/portfolio semantics and parity; (D) read-only serving/reporting. Each round has a
budget, owner, evidence bundle, and stop condition. Defer Excel/trading worksheet implementation to a separate
firm workflow validation unless those outputs test a qaos boundary. Replace the phase-to-user-step numbering
with explicit objectives and dependencies.

### Medium: the oracle and fixtures can share the same defect

The warehouse generator writes vendor data and calls `brackwater_msp.run_model` to produce its reference
outputs and `known_answers.json`. The component tests compare the rebuild against that model. This is useful
for regression parity, but a defect in the generator, legacy model, or its configuration can be reproduced by
both expected and actual paths. The seed/config hash proves identity, not correctness or independence.

**Improve:** retain the end-to-end legacy oracle, but pin a small set of independently calculated known answers
(cash accrual, FX conversion, fee, one rebalance, one covariance element, one linked attribution example).
Store a manifest with generator revision, config hash, input hashes, oracle revision, and output hashes. Add
at least one clean and one intentionally dirty dataset fixture; assert each defect is caught by the intended
quality rule and not merely by a downstream parity failure.

### Medium: parity tolerances and compare output are not sufficiently diagnostic

The plan requires a stated tolerance, but not per-output tolerances or a rule for comparing event-like outputs
such as holdings, trades, or attribution. The existing Brackwater test itself has different tolerances, from
exact equality through `1e-4` to 2% for served risk. Adoption findings BA-44 and BA-20/21/24 demonstrate that a
headline pass/fail can hide root cause or silent data behavior.

**Improve:** define a parity manifest per output with alignment key, unit, absolute/relative tolerance,
missing-value policy, and acceptable explanation category. Compare event sets separately from numeric arrays.
On failure, report first mismatch, max absolute/relative gap, and a small neighboring window. Keep all
differences visible; do not update a reference during the test run.

### Medium: project boundaries are prescribed before evidence proves they help

The proposed workspace pre-allocates `qh_core`, `qh_data`, `qh_strategies`, `qh_sim`, two reports, and
`qh_server`, plus cross-project import rules. That is a large architecture commitment for one model. The
adoption README reports roughly 400 workaround lines, dominated by a 153-line long-table reader; some
workarounds are clearly generic, while others are firm conventions. Current findings also mix generic,
environmental, firm-owned, and inferred items, and use sparse BA numbering without a compact summary of
confidence/owner.

**Improve:** begin with the smallest workspace layout generated by released packs, then split a project only
when an independently owned lifecycle or dependency boundary requires it. For every finding record: evidence
artifact, reproduction command, confidence (measured/inferred), generic-vs-firm ownership, affected API,
workaround size, user impact, and a proposed disposition. Keep platform gaps, pack defects, and firm-model
design issues in separate sections.

### Medium: release and pack state contradict the “untouched generated projects” exit

The plan says generated projects' own tests must pass untouched, but also reports that the released `v1.1.0`
bundle contains `quant-apps 3.0.0` whose generated `strategy-backtest` fails Ruff and expects the firm to run
`ruff check --fix`. It later points to 3.0.1 from a later bundle/mirror. This is a real finding, but the
acceptance criterion and customer action disagree.

**Improve:** state whether the experiment measures the released tag exactly or a corrected pack set. If exact
tag behavior is the subject, preserve the failure as a release finding and do not call the generated project
green/untouched. If pack correction is allowed, pin the corrected pack explicitly and treat it as a separate
scenario. Add a release manifest that maps every generated project to the actual bundled or hub pack revision.

### Low: test/report facts are stale or inconsistent

The Brackwater README and original findings say 23 tests, while both tested trees collected 24 passing tests.
The adoption plan says “all 47 findings” but lists IDs through BA-60 with gaps; this may be intentional, but
count and numbering are easy to misread. Also the plan's initial status is “proposed” even though its release
section says decision 4 and release completion are taken.

**Improve:** generate counts from the test collection and findings table, state that BA IDs are stable and may
skip, and separate plan status from completed owner decisions. Include an “as measured at revision/date” line
for every test count.

## Proposed plan redesign

1. **Freeze the experiment contract.** Identify the qaos/pack revisions, Python/platform matrix, clean-home
   install method, and what is explicitly out of scope. Do not edit qaos during the adoption measurement.
2. **Qualify the customer path.** In an isolated workspace, install exact released artifacts; generate the
   minimal project set; run their untouched checks; record pack manifest, elapsed time, and manual edits. Stop
   here if the release path is not reproducible.
3. **Specify data and simulation semantics.** Approve schemas, source precedence, corrections/vintages,
   calendars/fill behavior, FX fixing choice, event timing, fees, cash, and final-bar behavior with small
   independent examples before building a large oracle.
4. **Build an independent reference fixture.** Save deterministic inputs and a signed/hashed manifest. Pair
   the legacy oracle with hand-known calculations and defect fixtures so a shared bug cannot silently pass.
5. **Implement one vertical slice at a time.** Start with one asset/sleeve and its generated app, then add
   multi-currency, lag, nested portfolio, and attribution only after each prior contract passes. Keep app/server
   validation separate from numerical parity.
6. **Run adversarial scenarios.** At minimum: alternate seeds; missing/stale/revised data; delisting; AM/PM
   fixing choice; nonzero fees; negative cash; lag and final close; strategy parameter mismatch; empty/short
   history; and a serving call against the same run snapshot. Each scenario maps to one finding or explicit
   accepted limitation.
7. **Publish a decision-ready report.** Separate confirmed generic gaps, pack defects, firm-owned decisions,
   and unverified hypotheses. Rank by customer impact and frequency, not only implementation severity. Recommend
   1.1.x/1.2 work only after the evidence and compatibility impact are clear.

## Immediate priorities

1. Rewrite phase/exit criteria around the exact released customer path and the accounting/timing contract.
2. Add a clean-install/generated-project harness distinct from `test_brackwater.py`.
3. Promote BA-58, BA-30/34, BA-40, and BA-42 into design gates with reproducible minimal tests; these expose
   identity, provenance, and event semantics that can make apparently valid served answers wrong.

