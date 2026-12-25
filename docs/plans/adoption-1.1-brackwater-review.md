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

## Follow-up: 120-fund seeded mock run and five critique passes

Run date: 2026-12-25. This follow-up now includes 25 rounds, each Brackwater plus 119 Census funds (120 funds
total per round). The Census runner builds its complete 125-fund estate for each seed, then runs the first
119 funds in the checked-in `funds.toml` order; Brackwater is built separately with the same seed. This
selection is explicit and reproducible, but it is not a stratified sample of the 125 Census shapes.

The new scenario changes generated market/return values, not the fund-shape definitions or planted vendor
quirks. The 25 seeds were `20261225` through `20261249`. This is a useful alternate-seed robustness
exercise, not evidence that a new kind of fund or data habit was added. Outputs were kept outside the
repository under `/tmp/qaos-120-seed-20261225/` through `/tmp/qaos-120-seed-20261249/` and were not
re-baselined into the checked-in fixtures.

### Run evidence

| Scope | Run | Result |
| --- | --- | --- |
| Census funds (each round) | `census_build.build(root, seed)` then `census_run.run_fund` for each selected fund | 544 QAOS/client observations: 119 each of listing, performance, risk, and tear sheet; 34 each of signal and backtest |
| Round 1 (`20261225`) | Census status / numeric differences | 492 `ok`, 52 `error`; 61 figure comparisons above `1e-9` relative tolerance |
| Round 2 (`20261226`) | Census status / numeric differences | 486 `ok`, 58 `error`; 59 figure comparisons above tolerance |
| Round 3 (`20261227`) | Census status / numeric differences | 489 `ok`, 55 `error`; 61 figure comparisons above tolerance |
| Round 4 (`20261228`) | Census status / numeric differences | 492 `ok`, 52 `error`; 61 figure comparisons above tolerance |
| Round 5 (`20261229`) | Census status / numeric differences | 486 `ok`, 58 `error`; 58 figure comparisons above tolerance |
| Brackwater (each seed) | Generate; run legacy pipeline and rebuild | 520 dates and 14 instruments each time; rebuilt USD returns exactly equal legacy USD returns in all five seeds. Final NAVs: `1.230913401706656`, `1.2147746426256194`, `1.0901666445435891`, `1.1792514051530094`, `1.1068425209586412` |
| Checked-in contracts | `uv run pytest tests/mock_funds/test_census.py tests/mock_funds/test_brackwater.py -q -o addopts='' --no-header` | 523 passed in 21.34s (default checked-in fixtures, not the alternate-seed files) |

In Round 1, the 52 errors occurred on malformed-input-shaped cases: 25 performance calls, 25 tear sheets,
and 2 risk calls. Examples include duplicate dates, duplicate asset columns, percentage text, Excel serial
dates, and summary rows. Several are intentional refusals in this corpus, but the count alone is not a
quality score. Its 61 numeric differences include both known problematic habits (such as short-history
exposure and percent-unit inputs) and cases that need per-fund attribution before any disposition. A future
harness should label each observation against an expected outcome manifest rather than treating “error” or
“different” as automatically good or bad.

### First five iteration rounds and critique (opinions)

#### Round 1 — Seed `20261225`

**Opinion:** the first run established the key reporting gap: 52 refusals and 61 above-tolerance numeric
comparisons cannot be summarized as “pass/fail” without expected-outcome labels. I also noticed the 119-fund
selection is deterministic but order-dependent. I kept the mismatches visible and added an explicit scope
statement instead of treating the sample as all 125 Census shapes.

#### Round 2 — Seed `20261226`

**Opinion:** the refusal count rose to 58 while the numeric-difference count was still 59. That movement
shows some outcomes are data-value sensitive, while the persistent high number of figure differences is
unlikely to be explained by one unlucky random seed. I now regard a seed-only rerun as robustness evidence,
not root-cause diagnosis; mismatches need grouping by fund, metric, and habit.

#### Round 3 — Seed `20261227`

**Opinion:** the 61 above-tolerance comparisons returned, despite a different seed. The repeated count
strengthens the case for a systematic semantic or expectation mismatch in the census path. The test suite
passing on default fixtures cannot clear this alternate-seed question. The evaluator should report exact
fund/metric deltas and compare them with known accepted limitations.

#### Round 4 — Seed `20261228`

**Opinion:** results matched Round 1's aggregate (52 errors, 61 differences), but equality of totals does not
mean the same individual rows failed. The current report shape hides that distinction. I would not use
aggregate rates for a release gate until the harness makes per-case verdicts stable and inspectable.

#### Round 5 — Seed `20261229`

**Opinion:** the lowest mismatch count was still 58, and refusals were 58. Across all five rounds, Brackwater
USD returns exactly matched the legacy oracle, which is encouraging but narrower than full portfolio parity.
The Census findings persist, so my final recommendation is to preserve all five runs, classify each delta,
and improve the expected-outcome/report contract before making a 120-fund quality claim.

### Five critique dimensions

#### Pass 1 — Experiment and design

**Opinion:** the breadth is useful, but “120 funds” is not yet a controlled coverage claim. The source
contains 125 Census shapes, while this run chose the first 119 plus Brackwater. That is deterministic but
order-dependent and not representative by design. The alternate seed changes values without changing the
scenario's structural challenges. The exercise needs a checked-in selection manifest and a scenario axis
(seed, shape/quirk set, expected disposition) so a reader can tell what was actually varied.

**Change I recommend:** select 119 Census funds by a documented, stratified rule or run all 125; record the
selected slugs and seed. Add at least one deliberately changed shape (not only a new random seed) if the goal
is to claim a new scenario.

#### Pass 2 — Code quality and testability

**Opinion:** `census_run.py` is compact and makes client-like calls, and the Census tests preserve a large
amount of real behavior. The measurement path is still too implicit: `run_fund` results are observations,
but no single report in this follow-up distinguishes expected refusals, allowed warnings, and unexpected
numeric drift. The tear-sheet path catches broad exceptions and converts them into observations, which is
appropriate for census collection but can make a failing implementation look like an ordinary row unless
the expected result is declared beside it.

**Change I recommend:** add a versioned expected-outcome manifest per fund/call with status, tolerance,
warning requirements, and reason. Keep the observation recorder broad, but make the evaluator fail on
unclassified outcomes and print the first mismatch plus a concise local context.

#### Pass 3 — Client and operator UX

**Opinion:** many input errors are actionable and identify the file, row, and likely correction. The
Pydantic traceback in the percent-like return error is much noisier than the platform's direct dataset
messages, and a 544-row table is not a decision interface. Operators need a summary that answers “what is
blocked, what can be trusted, and what do I do next?” without losing access to detail.

**Change I recommend:** normalize errors into a concise summary (fund, call, cause, affected input, next
action), retain the raw diagnostic as expandable/detail output, and summarize by root cause before printing
fund-level rows. Make output size and warning counts part of the UX budget, not just side metrics.

#### Pass 4 — Safety, provenance, and semantic trust

**Opinion:** data-by-reference and the read-only analysis path are good boundaries. The run also demonstrates
why successful status is not synonymous with trustworthy output: 61 figure comparisons exceeded the stated
tolerance, and several malformed-input cases are refused while other habits can still produce numbers.
The generated known answers are independent of QAOS (numpy-only), which helps, but the run record does not
bind each observation to a manifest of generator revision, selected funds, source hashes, tool/package
revision, and expected disposition.

**Change I recommend:** write a run manifest with seed, selected slugs, code/package revisions, input and
known-answer hashes, and per-call verdict. Require explicit interpretation for every numeric mismatch;
never infer safety or correctness from `status == "ok"` alone.

#### Pass 5 — Scale, maintenance, and product direction

**Opinion:** the Census makes broad regression measurement cheap (the 119-fund client pass completed in
seconds here), and the 523 existing tests provide valuable contract coverage. The cost is cumulative fixture
and finding maintenance: old round directories, new census cohorts, and the independent Brackwater path
have different reporting conventions. As coverage grows, a generic harness should own collection and
aggregation while fund-specific tests retain domain assertions. It should not turn into a planner or dynamic
plugin mechanism; the current client-orchestrates boundary remains important.

**Change I recommend:** share a small, deterministic run/manifest/summary utility across mock funds, keep
domain semantics in each fund, and version the expected-outcome schema. Add a dashboard-style summary to
the review artifact, not a server-side agent. Re-run only impacted cohorts for iteration, then run the full
suite at release gates.

### Initial overall opinion after five rounds

The first five seeds are meaningful robustness checks, and Brackwater's selected output matched its legacy
oracle on USD returns in every round. The Census is not a clean pass: those rounds recorded 275 refusals and
300 above-tolerance numeric comparisons, and I have not classified every comparison individually. This
initial conclusion is superseded by the 20 additional rounds below.

### Additional 20 seeded rounds

Seeds `20261230` through `20261249` repeated the same 119 Census funds plus Brackwater. Every round made
544 Census QAOS/client calls. Brackwater's rebuilt USD returns exactly matched the legacy pipeline in all
20 additional rounds.

| Seed | Census errors | Numeric comparisons > 1e-9 | Brackwater USD parity |
| --- | ---: | ---: | --- |
| 20261230 | 52 | 61 | exact |
| 20261231 | 52 | 61 | exact |
| 20261232 | 52 | 61 | exact |
| 20261233 | 55 | 61 | exact |
| 20261234 | 58 | 59 | exact |
| 20261235 | 61 | 59 | exact |
| 20261236 | 52 | 61 | exact |
| 20261237 | 55 | 59 | exact |
| 20261238 | 58 | 59 | exact |
| 20261239 | 54 | 61 | exact |
| 20261240 | 57 | 61 | exact |
| 20261241 | 55 | 61 | exact |
| 20261242 | 54 | 64 | exact |
| 20261243 | 55 | 59 | exact |
| 20261244 | 55 | 61 | exact |
| 20261245 | 52 | 61 | exact |
| 20261246 | 58 | 59 | exact |
| 20261247 | 55 | 61 | exact |
| 20261248 | 52 | 61 | exact |
| 20261249 | 55 | 61 | exact |

**Opinion after 20 more iterations:** the numeric-difference count is stable at 59–64 per seed and refusal
counts vary from 52–61. This is strong evidence that the Census discrepancies are systematic across seeds,
while a smaller subset is seed-sensitive. Brackwater's exact return parity is also stable, but checks only
the selected rebuilt return series, not all portfolio outputs. Across all 25 rounds there were 1,372 Census
refusals and 1,511 above-tolerance comparisons over 13,600 Census calls; none were rebaselined. The 523
checked-in contract tests were run once on default fixtures and do not turn these seeded outcomes into
passing tests.

**Next action:** classify the 1,511 comparisons by fund, metric, and planted habit; separate intentionally
unsupported inputs from unexpected calculation differences; then add an expected-outcome manifest and run
the evaluator against it. Until that classification exists, report these as observed differences, not
1,511 confirmed defects or a pass rate.

