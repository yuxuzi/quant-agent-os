# 1.1: a harness for the loops clients run, and the mapping as a promise

Status: proposed on 2026-12-07. The owner decided that 1.1 introduces a harness. 1.1 also carries what
[1.0.4](release-1.0.4.md) leaves for it, and it still ships only after the owner's written decision, from
1.0.4's measurements, that the mapping holds. This plan does not authorize a release.

## What a harness means here

A harness is the code around a model that decides what it sees, what it can do, and when its work counts as
done. In qaos the client runs the loop and the platform calls no model
([decision 0016](../decisions/0016-clients-orchestrate.md)), so 1.1 does not add a loop. It adds the parts a
loop cannot be trusted to supply for itself:

- **gates**: deterministic checks that decide whether a step's result counts;
- **a ledger**: what was tried, counted from the run records, never from the model;
- **contracts**: what "done" means, written by the user before the work starts;
- **a one-use holdout**: data the search never sees until the user spends it once;
- **a benchmark**: whether clients, with our skills and tools, actually pass the gates.

The rule, from [Hard to Fool](agent-harness-research.md#2-agents-that-search-for-strategies): *the model
proposes, code decides, the user approves.* [Decision 0041](../decisions/0041-a-harness-without-a-server-loop.md)
records it; the [research notes](agent-harness-research.md) say where each idea comes from.

## Loop 1: onboarding a dataset

A fund engineer asks their client to get `px_ret_usd` ready to serve.

```text
1. Scan      check_dataset(px_ret_usd)                 -> findings, a draft rules file
2. Propose   the client explains the draft             -> each fix: class, evidence
3. Verify    check_dataset(px_ret_usd, rules=draft)    -> findings after, cells changed, gate: pass/fail
4. Approve   the user edits and saves quality/px_ret_usd.toml, and names it in the mapping file
5. Serve     the mapped store applies the saved rules on every read; the source never changes
6. Watch     the scheduled job runs the same rules and sends a notice on new findings (decision 0038)
```

- **Fix classes are decided by code.** *Mechanical* fixes lose nothing (sort dates, drop exact duplicate
  rows, percent to decimal when the evidence is unambiguous) and are on in the draft. *Lossy* fixes (fill,
  clip, drop disagreeing rows) are off until the user turns them on, as `qf.fix` already decides. Anything
  else is a finding with no fix. Each fix carries its evidence ("98% of |values| > 1; median 0.4").
- **The gate is a conjunction:** the targeted findings are gone, no new finding appears, every changed cell
  is in the change list, every other cell is identical, and row and key counts reconcile.
- **Nothing is applied by the client.** `check_dataset` is read-only, and a draft passed as `rules` is a dry
  run. Only a rules file the user saved, named in the mapping file the user wrote, changes what is served.
- **The client sees at most 20 flagged or changed cells per check,** never whole columns.

## Loop 2: selecting a strategy

A researcher asks their client whether 12-1 momentum works on the fund's universe.

```text
1. Hypothesis  find_related_signals, the quant-strategy skill  -> a cited spec
2. Contract    the client drafts studies/mom-12-1.toml; the user runs
               qaos study new studies/mom-12-1.toml           -> contract hashed into the run store
3. Search      run_backtest(..., study="mom-12-1")             -> confined to the in-sample window
4. Gate        selection_report(study="mom-12-1")              -> trials, DSR, PBO, costs, pass/fail
5. Holdout     the user runs qaos study holdout mom-12-1 --candidate <hash>
               -> receipt written first, frozen spec run once on the holdout, result recorded
6. Report      computed, retrieved, and interpretation evidence kept apart
```

- **The contract** names the universe, the in-sample and holdout windows, the parameter space, costs, and
  the criterion. Changing it starts a new study; trials of related studies are reported together.
- **Trials are counted from the ledger:** every backtest or signal call tagged with the study, and every
  untagged call on the same signal and returns by the same caller. Raw and distinct counts are both
  reported. A pre-registered hypothesis run once is one trial.
- **Leakage is stopped by structure, not statistics.** A leaky oracle passes DSR and PBO
  ([Gençay](agent-harness-research.md#2-agents-that-search-for-strategies)). In a study, calls cannot read
  the holdout window, the trade lag is at least one bar (today `lag=0` is allowed), and the as-of fields of
  1.0.4 say which vintage was used.
- **The gate is a conjunction:** a deflated Sharpe ratio above the contract's bar at the recorded trial
  count, positive net results at the contract's costs and at doubled costs, and a PBO below the bar. A
  ranking only chooses among passers.
- **The holdout opens once.** Its receipt is written before any data is read, a failure still spends it,
  and the report says whether any call touched the holdout window before the receipt, from the records.
  The report also says that a holdout before the client model's training cutoff cannot rule out its memory.

## Criteria

| # | Criterion | Acceptance evidence |
| --- | --- | --- |
| H1 | **Ledger.** Calls take an optional `study` and the client's own trace id; records keep both, with each call's date window; `qaos runs export` adds them | Record and export tests; the upgrade drill; old records read unchanged |
| H2 | **Onboarding.** `check_dataset` (findings, draft, dry-run gate) and a `quality` key per dataset in the mapping file | Every `quality.scenarios` case: planted problems found, clean data untouched; Corvane's and Sablecroft's real problems fixed only through saved rules |
| H3 | **Studies.** `qaos study new`, `show`, and `holdout`; optional `study`, `start`, and `end` on the backtest and signal tools; `selection_report`; PBO by CSCV in Quant Toolbox | Known-answer tests for DSR and PBO; a planted look-ahead caught by structure; the holdout refused a second time and spent by a crash |
| H4 | **Benchmark.** Tasks for both loops, offline with a scripted client in CI and opt-in with a live model; a dev split for tuning skills and a sealed test split for reporting | Per task: criteria passed, all-pass, pass^k over repeated runs, false discoveries, calls and bytes; baselines committed like the agent-efficiency evaluation |
| H5 | **Skills.** A data-onboarding skill, and the study loop in `quant-strategy` | `tests/server/test_skills.py`; agent-efficiency delta reported |
| C1, C2 | **The mapping as a promise** (carried from 1.0.4): the mapping file in the configuration reference, `MappedDatasetStore` in `quant_platform`'s `__all__`, and `qaos` commands to validate and preview a mapping | As 1.0.4 lists them, plus the `quality` key |
| C6 | **First use again,** with a mapping and loop 1 | A clean-environment rehearsal with its time and corrections recorded |
| C10 | **Valid data references** in tool schemas, per caller (carried from 1.0.4) | As 1.0.4 lists it |

Every change is an addition, as a minor release allows
([decision 0035](../decisions/0035-what-1.0-promises.md)): two tools, optional inputs, record fields, three
commands, a mapping key, and Quant Toolbox names. The 1.1 release pull request also moves the maturity
classifier to `4 - Beta` (owner's decision of 2026-12-03).

## Order

1. **Before 1.1:** 1.0.4 ships, and steps 2–4 (check, fix, rules) of the pandas data-quality plan
   (`quant-toolbox-quality-frame.md`, pull request #148) merge. Loop 1 is built on them.
2. **Ledger (H1).** Small, and everything else counts from it.
3. **Benchmark skeleton (H4)** with the scripted client, so each later phase reports its own numbers.
4. **Loop 1 (H2, H5)** with the mapping's promotion (C1, C2), since its rules are named in the mapping file.
5. **Loop 2 (H3, H5).**
6. **Live benchmark, first use again (C6), C10,** then the release candidate.

One pull request per phase, CI on Python 3.12 only, and the last one labelled `full-ci`.

## Decisions for the owner

1. **A model client for the live benchmark.** It needs a dependency in a development group (for example
   `anthropic`); the default suite stays offline. *Recommended:* a development-only group, opt-in by
   environment variable.
2. **Confining study calls to the in-sample window.** This adds a refusal, not a permission. *Recommended:*
   yes for calls tagged with a study; untagged calls are only reported.
3. **Findings left after the saved fixes.** Serve with a notice, or refuse the dataset. *Recommended:* a
   notice, with `severity = "error"` in the rules file to refuse.
4. **Studies and the holdout as commands, not tools.** *Recommended:* commands, because the user must run
   them; a tool would need a new consequential permission and per-call approval.

## Out of scope

- A loop, planner, or model call in the server; multi-agent features (decision 0016).
- A client applying fixes or opening a holdout; approvals created from tool or model output.
- An automatic optimiser for the skills (Meta-Harness). The benchmark and ledger come first.
- Gates graded by a model. A model-graded rubric may appear in the benchmark as a labelled measurement.
- Anything that places orders or reads live positions.

## Risks

- **Goodhart on the benchmark.** Tuning skills against it is itself a search. The sealed split is touched
  only for a release's report, and the touches are recorded.
- **Gates that encode an assumption models outgrow.** Each gate's docstring names its assumption, and the
  benchmark runs with it removed to show what it still buys.
- **Statistics with little power.** Most honest studies will end "not distinguishable from luck"; the
  report says so plainly, with the years of data a given Sharpe ratio would need.
- **Mistaking the report for advice.** Results carry the evidence kinds they have always carried, and a
  study's report says it is research, not a recommendation to trade.
