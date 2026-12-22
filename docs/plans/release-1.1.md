# 1.1: a harness for the loops clients run, and the mapping as a promise

Status: proposed on 2026-12-07; revised the same day after a review. The owner decided that 1.1 introduces a
harness. 1.1 also carries what [1.0.4](release-1.0.4.md) leaves for it, and it still ships only after the
owner's written decision, from 1.0.4's measurements, that the mapping holds. This plan does not authorize a
release.

## Where 1.1 stands (2026-12-19)

1.0.4 is released (tag `v1.0.4`, 2026-12-09) and merged back into main. The owner took decisions 1–5 below as
recommended on 2026-12-08, and decision 6 on 2026-12-12. On 2026-12-10 the owner made 1.1 a **milestone release**, tested at 50 mock funds:
the census grew from 25 to 50 funds with four new data habits, and round 1.1b ran the released tools, Quant
Toolbox, the generated applications, and loop 2 at them
([findings](../../examples/mock-funds/census/findings-11b/)). Its fixes that change no public name go first,
in [1.0.5](release-1.0.5.md); the rest are folded into the steps below.

**Done on main:** H1 ledger (#151); H4 benchmark skeleton, the opt-in Claude Code target, and the gated
target (#152, #154 through #157); H3 studies, `selection_report`, and PBO, with the study loop of H5 (#153);
C10 (#155); C1 and C2 (#156); the census round at 25 funds (#160); `qf.check` (#165) and `qf.fix` (#166); the
tutorials for both loops (#167); [1.0.5](release-1.0.5.md), merged back (#173); the legacy loop (#172);
step 1, `qf` fixed where the census found it wrong. On 2026-12-11 the census grew to 75 funds with seven more
habits, and round 1.1c ran at them ([findings](../../examples/mock-funds/census/findings-11c/)); its fixes to
released code go first, in [1.0.6](release-1.0.6.md); step 4 (loop 2's L-7, L-8, L-15) is done with it. Its common features
are step 2b, [Quant Toolbox at 1.1](#quant-toolbox-at-11-what-75-funds-need). Steps 2 and 2b shipped in 1.0.7
(2026-12-12); [1.0.8](release-1.0.8.md), the comparison and the data-quality pack, shipped on 2026-12-14, and [1.0.9](release-1.0.9.md), the strategy protocol and store, ships before 1.1.

**Since 1.0.9 (2026-12-17).** 1.0.9 shipped and was merged back (#223). Before 1.1's remaining steps, every
known bug was fixed on main (the owner's choice on 2026-12-17: fixed here, shipped in 1.1, no 1.0.10): an
argument a tool does not take is refused, a blank last date is a late report, not a delisting, a sparse
asset is named, and `analyze_risk` reports the weight it left out (#228); the same numbers have one data
version in every store, and a mapping's check reads CSV headers (#229); the selection report carries its
candidates' warnings, costs, data versions, autocorrelation, and related studies (step 5's census findings,
#230). A plain `uv tool install quant-agent-os` runs (#226), and `scripts/pack_lifecycle.py` runs the hub's
check on every pack before a tag (#227). Left as they are: R5-C2 (`rebalance='Y'` widens an output enum, a
major change), and CJK in a PDF without a Unicode font (documented; pass `font`).

**Step 3 is done** (2026-12-18, [loop 1](#loop-1-onboarding-a-dataset)): `check_dataset`, the mapping's
`quality` and `date_format` keys, the `weights` table (R-4, R-5), and the `quant-onboarding` skill; juniper and
trevose are served through a mapping. Two limits found: the dataset store refuses repeated and unordered dates
before any tool reads them (the refusal names the fix), and a passing gate says the fixes did what they claim,
not that they are right (Corvane's flat cash returns pass a stale-to-missing gate that would be wrong).

**Step 5c is done** (2026-12-18, [strategies in studies](#strategies-in-studies)): a store's strategy and a
served backtest count in one *N* under one identity, and decision 7 is accepted. Left from it: `qaos study
holdout` runs only `run_backtest` candidates, so a store's holdout run is the user's, through the firm's server.

**Step 7, C6 again, is done** (2026-12-19): from an empty home with a cold uv cache, following the docs only, on
main at `020cf67`. Install 9 s; `qaos init` and `doctor` under 2 s; the first result 21 s (most of it building
the environment); a two-part mapping with a day-first NAV (`date_format`) checked and previewed in under 1 s
each; `check_dataset`, its dry run, and saved rules named in the mapping's `quality` key, each about 1 s.
Corrections an operator needed, fixed in the docs and in `open_platform(datasets=...)`: no documented way to
check a mapped dataset; `check_dataset` in no user doc; the `returns` table's required `as_of` and the long form
of a mapping's files not stated; what `as_of` does in the first result. Left as findings: `qaos data add`
reads day-first dates without saying so, and `qaos mapping preview` cannot choose its columns.

**Steps 5, 5b, and 6 are done** (2026-12-19): risk's `missing` option, a cold listing's `unread`, and a
mapping's `each` templates (#237, #239); `qaos connect claude-desktop` (#234, with its Windows home fixed in
#242); the applications take a returns file, weights as a column, and `date_format` (#238), `strategy-backtest`'s
rule is a `Strategy` run by `walk_forward` (#240), and the generated applications name what the numpy quality
checks find (#243, the owner's choice: no pandas or `qf` added to an application that does not use them).

**Step 9, the release candidate, is up for review** (2026-12-19): 1.1.0 in lockstep, the `4 - Beta`
classifier, the tools changelog's 1.1.0 section, the packs agent-tool 1.1.9, quant-apps 2.6.0, quant-baseline
4.3.0, quant-data 1.0.1, and quant-strategies 1.1.0. The tag, and step 8, wait for the owner.

**Steps 9a and 9b are done, and the release candidate is redone** (2026-12-22): Quant Strategies (#251), the
packs on `FirmApp` and the `firm-server` profile (#247), the toolbox's multi-asset building blocks (#250), and
the protocol's (#252) are on main; 1.1.0 in lockstep, the packs agent-tool 2.0.0, quant-apps 3.0.0,
quant-baseline 5.0.0, quant-data 1.0.1, and quant-strategies 2.0.0; the changelogs dated 2026-12-22. The owner
asked for the tag once main's full matrix is green.

**The first sealed report** (2026-12-22, step 8): the owner drew fresh sealed seeds outside the repository (five
per family) and ran the benchmark on main at `348e2c7`, after #252. Aggregates only, as the procedure says:

| Family | scripted-naive: all pass, false discoveries | scripted-gated: all pass, false discoveries |
| --- | --- | --- |
| noise | 4/5, 1 | 5/5, 0 |
| planted | 5/5, 0 | 3/5, 0 |
| leaky | 4/5, 1 | 5/5, 0 |
| overfit | 3/5, 2 | 5/5, 0 |

The gate made no false discovery on tasks no development session had seen, where the naive client made four; it
passed three of five planted edges, so it is conservative, as on the dev seeds (one of three). These seeds join
the dev seeds after 1.1.0, and 1.2 draws fresh ones.

**Decision 0044 joins 1.1** (2026-12-21): what a firm owns survives an upgrade. The owner moved it from 1.1.1
into 1.1.0, since 1.1.0 was not yet tagged. Its steps 1 to 7 ([plan](release-1.1-firm-owns.md)) come before
the tag, and step 9 is redone after them; `quant-strategies` and `agent-tool` go to 2.0.0 there.

**What is left, in order, one pull request each:**

| # | Step | Who | Done when |
| --- | --- | --- | --- |
| 5 | Open findings left after #230: a fill or pairwise option for risk (R-21), and a cold `list_datasets` that reads every table and per-account repetition in a mapping (1.0.4's leftovers not in 1.0.5) | worker | A test per fix; the census planted strength lowered from 0.4 to 0.15 at its rebaseline |
| 5b | [Claude Desktop from `qaos connect`](#claude-desktop-from-qaos-connect): a `claude-desktop` client that prints and, with `--write`, merges the entry into Desktop's own config file | worker | Its tests below; getting started teaches `qaos connect claude-desktop --write`; a changelog entry |
| 6 | The applications at 1.1: quant-apps and quant-baseline take a returns file (P-14), weights as a column (P-10), and a `date_format` setting (P-6); `strategy-backtest`'s own portfolio rule is a `Strategy` run by `walk_forward` ([decision 0043](../decisions/0043-a-strategy-protocol.md)); each application uses `qf` where it checks data; the packs bump their versions | worker | `test_census_11b_apps.py` flipped where fixed; every generated application's own tests pass |
| 8 | The owner's part: the sealed seeds and the first sealed report; the written decision that the mapping holds; a Lo-adjusted Sharpe ratio in the gate (C-1; #230 warns about autocorrelation meanwhile); `Notifier` scrubbing a plain `notify()`; `write_workbook`'s leading apostrophe; whether a -100% return is accepted as data | owner | Written decisions |
| 9a | [Decision 0044](../decisions/0044-what-a-firm-owns.md): the Quant Strategies product (`Store`, `strategy_store`), `quant-strategies` 2.0.0, one registration style in the packs, the `firm-server` profile, and an upgrade drill from 1.0.9 at 25 funds, as [its plan](release-1.1-firm-owns.md) sets | worker, fund-round agents | That plan's exit criteria |
| 9b | [The multi-asset plan](release-1.1-multi-asset.md), from the Brackwater mock fund: A1–A3 and B1–B6. The toolbox items (B2–B6, A2's wording) first; the protocol items (A1, A3, B1, B2 through `walk_forward`) after 9a moves the protocol to `quant_strategies` | worker | That plan's exit criteria |
| 9 | Release candidate: the census at 75 funds rerun (criterion C11); 1.1.0 in lockstep for qaos, Quant Toolbox, and every served tool; a 1.1.0 entry in the [tools changelog](../tools-changelog.md) (`selection_report`, `study`/`start`/`end`, the schema enums, and the trace id are not yet listed); the `4 - Beta` classifier; changed packs (`scripts/pack_lifecycle.py` before the tag), mirrors, and the hub | me, `full-ci` | The exit criteria; the tag waits for the owner |

## What a harness means here

A harness is the code around a model that decides what it sees, what it can do, and when its work counts as
done. In qaos the client runs the loop and the platform calls no model
([decision 0016](../decisions/0016-clients-orchestrate.md)), so 1.1 does not add a loop. It adds the parts a
loop cannot be trusted to supply for itself:

- **gates**: deterministic checks that decide whether a step's result counts;
- **a ledger**: what was tried, counted from the run records, never from the model;
- **contracts**: what "done" means, written by the user before the work starts;
- **a one-use holdout**: data a study cannot read through qaos until the user spends it once;
- **a benchmark**: whether clients, with our skills and tools, actually pass the gates.

The rule, from [Hard to Fool](agent-harness-research.md#2-agents-that-search-for-strategies): *the model
proposes, code decides, the user approves.* [Decision 0041](../decisions/0041-a-harness-without-a-server-loop.md)
records it; the [research notes](agent-harness-research.md) say where each idea comes from.

**What qaos can see.** qaos sees the calls made to it, and nothing else. A client such as Claude Code also
has a shell, other MCP servers, and the user's files; on a local stdio setup the client and the data are on
the same machine. Every claim below is about calls through qaos, and the reports say so.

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

- **Fix classes are decided by code, and only one class is on in the draft.**
  - *Structural* fixes follow from the table's definition alone: sort dates, drop a row that repeats a key
    with identical values. On in the draft.
  - *Semantic* fixes change what a number means: percent to decimal, sign, scale, units. The distribution
    ("98% of |values| > 1; median 0.4") is evidence for proposing one, not proof. Off until the mapping
    declares the source's unit or the user turns the fix on.
  - *Lossy* fixes (fill, clip, drop disagreeing rows) are off until the user turns them on, as `qf.fix`
    already decides.
  - Anything else is a finding with no fix. Each proposed fix carries its evidence.
- **The gate is a conjunction:** the targeted findings are gone, no new finding appears, every changed cell
  is in the change list, every other cell is identical, and row and key counts reconcile.
- **Nothing is applied by the client.** `check_dataset` is read-only, and a draft passed as `rules` is a dry
  run. Only a rules file the user saved, named in the mapping file the user wrote, changes what is served.
- **The client sees at most 20 flagged or changed cells per check,** never whole columns.

## Loop 2: selecting a strategy

A researcher asks their client whether 12-1 momentum works on the fund's universe.

```text
1. Hypothesis  find_related_signals, the quant-strategy skill  -> a cited specification
   Strategy    the served signal backtest, or a strategy in the firm's store (code, decision 0043)
2. Contract    the client drafts studies/mom-12-1.toml; the user runs
               qaos study new studies/mom-12-1.toml           -> contract hashed into the run store
3. Search      run_backtest(..., study="mom-12-1"), or the store's
               strategy_backtest(..., study="mom-12-1")        -> confined to the in-sample window
4. Gate        selection_report(study="mom-12-1")              -> trials, PSR or DSR, PBO, costs, pass/fail
5. Holdout     the user runs qaos study holdout mom-12-1 --candidate <hash>
               -> receipt written first, frozen spec run once on the holdout, result recorded
6. Report      computed, retrieved, and interpretation evidence kept apart
```

**The contract** names the universe, the in-sample and holdout windows, the parameter space, the costs, the
benchmark Sharpe ratio (default 0), and the bars the gate uses. It is recorded in one run store, and the
study counts in that store only. Changing the contract starts a new study; trials of related studies are
reported together.

**Which calls count.** Every backtest or signal call tagged with the study counts. So does an untagged call
on the same signal and returns, when its arguments and data versions establish the match:

- on a team server, when it comes from the study's principal and tenant;
- on stdio, which has one tenant and no bound caller ([decision 0013](../decisions/0013-identity-and-tenancy.md)),
  from anyone: every matching call in the store counts. Counting errs toward more trials, never fewer, so a
  local study can still be certified, for that store.

A call whose dataset or date window cannot be recovered is listed as unattributed. With any unattributed
call, the trial count is a lower bound, the report says so, and the gate does not pass. Raw and distinct
counts are both reported.

**The statistics, defined.**

- The trials *N* are the distinct candidates that returned a series. A candidate is one strategy at one set of
  parameters, identified by the hash of `{"name", "version", "params"}`
  ([decision 0043](../decisions/0043-a-strategy-protocol.md)); for `run_backtest`, the tool's name, its major
  version, and its arguments less the window, costs, and tags. Failed calls are
  reported beside them, outside *N*.
- *V* is the sample variance of those candidates' annual in-sample Sharpe ratios.
- *N* = 1 (a pre-registered hypothesis, run once): the probabilistic Sharpe ratio (PSR) against the
  contract's benchmark Sharpe ratio. DSR does not apply, and Quant Toolbox refuses it.
- *N* ≥ 2: the deflated Sharpe ratio (DSR) at *N* and *V*, and the probability of backtest overfitting (PBO)
  by CSCV on the candidates' return matrix. PBO needs enough bars for the contract's blocks (16 by default);
  with fewer, it is "not computed" and the gate does not pass.
- Trials in a parameter sweep are correlated, so *N* overstates the independent trials and DSR errs strict.
  An effective-*N* estimate may be reported beside it later, never instead of it.

DSR and PBO measure selection among trials ([Bailey and López de Prado](agent-harness-research.md#2-agents-that-search-for-strategies)).
They do not detect leakage.

**The ledger stores the inputs to the statistics, not summaries.** For each distinct candidate: its spec
hash, dataset fingerprints, in-sample bar dates, per-bar gross returns, and per-bar cost at the contract's
rates. The backtest charges cost linearly per unit of turnover, so net returns at any multiple *k* of the
costs are gross − *k* × cost. The doubled-cost check and the CSCV matrix are rebuilt from the records, never
by rerunning against data that may have changed. The study store stays in the firm's installation; `qaos runs
export` writes identifiers and hashes, and the series only when the operator exports run data explicitly.

**Leakage is stopped by structure, for calls through qaos.** A leaky oracle passes DSR and PBO
([Gençay](agent-harness-research.md#2-agents-that-search-for-strategies)). A study call must state a bounded
`start` and `end` inside the in-sample window; the resolver enforces the window against the dated rows
actually read, and the ledger records those dates and the data fingerprints. A call whose read window cannot
be established is refused. In a study the trade lag is at least one bar (today `lag=0` is allowed), and the
as-of fields of 1.0.4 say which vintage was used. Untagged calls keep their current behavior.

**The gate is a conjunction:** PSR (*N* = 1) or DSR (*N* ≥ 2) at or above the contract's bar (default 0.95);
a positive mean net return at the contract's costs and at doubled costs; PBO below the contract's bar when
*N* ≥ 2; and no unattributed call. A ranking only chooses among the candidates that pass.

**The holdout opens once.** Its receipt is written before any data is read, and a failure still spends it.
The report states what was checked and nothing more: "no call through this server read the holdout window
before the receipt (checked from 214 records in this run store)". It does not claim the search never saw the
holdout: a shell command, another MCP server, or a local file would not appear in qaos's records. A firm that
wants isolation runs studies against its team server, with holdout data the researcher's machine cannot
read; the contract may record the operator's statement that this is so, and the report shows it as a
statement, not a measurement. The report also says that a holdout before the client model's training cutoff
cannot rule out the model's memory.

## Strategies in studies

1.0.9 gives a firm's strategies one shape and a store
([decision 0043](../decisions/0043-a-strategy-protocol.md)). Loop 2 counts them the way it counts signal
backtests, with two changes and no new tool:

- **One candidate identity.** `quant_analytics.selection.spec_hash` hashes `{"name", "version", "params"}`,
  the bytes `Strategy.spec_hash` hashes. `run_backtest` is the built-in strategy "signal to quantile weights":
  its name, its major version (a minor upgrade mid-study keeps a candidate), and its arguments less
  `NOT_THE_CANDIDATE`. Studies have not been released, so no stored study changes meaning.
- **A firm's backtest reaches the ledger by its return type.** When a function registered with
  `FirmApp.expose` returns a `quant_toolbox.strategies.StrategyResult`, the platform notes its per-bar gross
  return and turnover by date (`CallSeries`) with its `spec_hash`, and the client gets a summary: totals, the
  hash, the conventions, never the series. The study's window and lag rules apply to such a call as to
  `run_backtest`: it states `start` and `end`, and the lag is at least the contract's.

The `quant-strategy` skill goes specification → strategy in the store → study, and says which is which. A
strategy's limits still refuse a breach inside a study; a refused call fails and is reported beside *N*, not in
it.

## Claude Desktop from `qaos connect`

`qaos connect claude` serves Claude Code: `--write` writes the project's `.mcp.json`, and `--project` changes
only the folder. Claude Desktop reads `claude_desktop_config.json` in the user's application data, a file
`qaos connect` cannot write today, so a Desktop user merges the printed entry in by hand, next to Desktop's
own settings (the line `qaos connect` prints after the JSON is not JSON, so the output cannot be piped as is).

1.1 adds a client, `claude-desktop`:

- **Where it writes.** macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`; Windows:
  `%APPDATA%\Claude\claude_desktop_config.json`. Elsewhere, where Claude Desktop does not run, `--write`
  refuses with that reason. `--project` with `claude-desktop` is refused, not ignored.
- **What it keeps.** Desktop's file also holds its own settings (`preferences` and others) and other servers.
  `--write` replaces only the `quant-agent-os` entry, as it does for `.mcp.json`; a file that is not a JSON
  object is refused with nothing changed.
- **How it writes.** A copy of the previous file as `claude_desktop_config.json.bak`, then an atomic write
  (a temporary file and a replace), since Desktop writes the same file.
- **What the entry holds.** The full path of `qaos`, as now, and `QUANT_AGENT_OS_HOME` always, resolved to
  an absolute path: Desktop starts servers without the user's shell, so a home set only in a shell profile
  would be lost.
- **What it says.** Where it wrote, where the backup is, and to quit Desktop fully (Cmd+Q on macOS) and
  reopen it, since Desktop reads the file only at start.

`qaos connect claude` keeps its meaning. **Tests:** the path per platform (with the platform and `APPDATA`
injected), other keys and servers kept unchanged, the backup, an invalid file refused unchanged,
`--project` refused, and the home written absolute. Getting started and the
[configuration reference](../configuration.md) teach `qaos connect claude-desktop --write` in place of
copying by hand.

## The benchmark

**Targets, named in every result.**

| Target | Runs | What it measures |
| --- | --- | --- |
| Scripted client | In CI, offline | Tools, gates, and the ledger, with no model |
| Claude Code, headless, with the plugin | Opt-in; needs the `claude` program on `PATH`, as the Quarto smoke test needs `quarto` | The product as users run it: the plugin, the skills, and the client's own tools |
| Direct API client | Only if a model comparison is asked for | A model on the bare tools. Its results are API-client results, never Claude Code's |

Each live result records the model and its version, the client and its version, the plugin and a hash of the
skills, the qaos version, and the full trace: the client's own tool calls (Claude Code's `stream-json`
output) and qaos's run records, joined through the task's study id.

**Tasks are generated, and the sealed split is sealed by construction.** Onboarding tasks come from seeded
datasets with planted problems, like `quality.scenarios`. Strategy tasks come from seeded synthetic markets:
noise signals, one planted signal, a leaky trap, and an overfitting trap. Synthetic markets also keep the
model's memory of real markets out of the score.

- The generator and the dev seeds are in the repository, for tuning skills.
- The sealed seeds are held by the owner, outside the repository and outside every development workspace, so
  no development session, human or agent, can read a sealed task.
- The owner runs the sealed evaluation. Developers see aggregate scores per task family, not tasks or traces.
- Each release draws fresh sealed seeds, so no report reuses a set an earlier report exposed. The previous
  release's sealed seeds then join the dev seeds.

**Scores:** criteria passed and all-pass per task; pass^k over repeated runs; false discoveries in the
strategy tasks; calls and bytes.

## Criteria

| # | Criterion | Acceptance evidence |
| --- | --- | --- |
| H1 | **Ledger.** Calls take an optional `study` and an optional client trace id; records keep both, with each call's date window and data fingerprints; `qaos runs export` adds them | Record and export tests; the upgrade drill; old records read unchanged |
| H2 | **Onboarding.** `check_dataset` (findings, draft, dry-run gate) and a `quality` key per dataset in the mapping file | Every `quality.scenarios` case: planted problems found, clean data untouched, no semantic or lossy fix on in a draft; Corvane's and Sablecroft's real problems fixed only through saved rules |
| H3 | **Studies.** `qaos study new`, `show`, and `holdout`; optional `study`, `start`, and `end` on the backtest and signal tools; `selection_report`; PBO by CSCV in Quant Toolbox | Known answers for PSR at *N* = 1 and DSR and PBO at *N* ≥ 2; the doubled-cost result rebuilt from stored series; stdio and team-server attribution; a planted look-ahead caught by structure; the holdout refused a second time and spent by a crash |
| H4 | **Benchmark.** The generator, the scripted target in CI, the Claude Code target opt-in, and the sealed-seed procedure | Baselines committed for the dev seeds, like the agent-efficiency evaluation; the owner's sealed report for the release |
| H5 | **Skills.** A data-onboarding skill, and the study loop in `quant-strategy`, over a served backtest or a store's strategy | `tests/server/test_skills.py`; agent-efficiency delta reported |
| C1, C2 | **The mapping as a promise** (carried from 1.0.4): the mapping file in the configuration reference, `MappedDatasetStore` in `quant_platform`'s `__all__`, and `qaos` commands to validate and preview a mapping | As 1.0.4 lists them, plus the `quality` key |
| C6 | **First use again,** with a mapping and loop 1 | A clean-environment rehearsal with its time and corrections recorded |
| C10 | **Valid data references** in tool schemas, per caller (carried from 1.0.4) | As 1.0.4 lists it |
| C11 | **The milestone at 50 funds.** Every `bug` and `gap` of census round 1.1b is fixed, or deferred in this plan with its evidence | `tests/mock_funds/test_census*.py` at the release candidate: each `_today` test flipped or its finding listed as deferred |

Every public-surface change is additive, as a minor release allows
([decision 0035](../decisions/0035-what-1.0-promises.md)): two tools, optional inputs, record fields, three
commands, a `qaos connect` client, a mapping key, and Quant Toolbox names. Study-window refusals apply only to calls that opt into a
registered study. The 1.1 release pull request also moves the maturity classifier to `4 - Beta` (owner's
decision of 2026-12-03).

## Order

1. **Before 1.1:** 1.0.4 ships, and steps 2–4 (check, fix, rules) of the pandas data-quality work in pull
   request #148 merge. Loop 1 is built on those merged APIs and scenarios; if they have not merged, H2 does
   not start. The acceptance evidence for H2 names the exact scenario suite and supported rules version.
2. **Ledger (H1).** Small, and everything else counts from it.
3. **Benchmark skeleton (H4):** the generator and the scripted target, so each later phase reports its own
   numbers.
4. **Loop 1 (H2, H5)** with the mapping's promotion (C1, C2), since its rules are named in the mapping file.
5. **Loop 2 (H3, H5).**
6. **The Claude Code target and the first sealed report, first use again (C6), C10,** then the release
   candidate.

One pull request per phase, CI on Python 3.12 only, and the last one labelled `full-ci`.

## Decisions for the owner

**The owner's rulings for the release candidate (2026-12-19):**

- **Applications check their data with the NumPy engine** (step 6): `quality.run_checks`, the engine `qf.check`
  runs, adds no dependency; pandas and `qf` are not added to generated applications.
- **The census keeps its planted strength at 0.4** (finding A-2, deferred). At 0.4 the planted edge is
  implausibly large (annual net Sharpe 8 to 25). At 0.15, 40 study tests fail because the planted candidate
  often fails the gate, so the census would stop checking that the planted candidate passes and noise and the
  leak fail. A later round evaluates strengths per data frequency against that property first.
- **Step 8:** the sealed seeds stay outside the repository, and the release needs the owner's sealed report.
  The mapping is not called a promise until the owner's written decision from 1.0.4's measurements. A
  Lo-adjusted Sharpe ratio is deferred; the autocorrelation warning stays. A -100% return keeps its documented
  convention. `Notifier` scrubbing (L1) needs no decision: a review on 2026-12-19 found `notify()` already
  removes the configured secrets from every text field. `write_workbook`'s leading apostrophe (L2) is
  cosmetic, not a safety issue (the guard holds; the apostrophe shows in Excel), so it is left for after 1.1.
- **Criterion C11 at the release candidate:** of census round 1.1b's bugs and gaps, one is open and deferred,
  R-9 (gap, low): redhill's -348% typo is named in risk only as a series with missing rows, since its row is
  dropped first; no figure changes. Naming it needs the outlier check to run before rows are dropped. L-5 and
  T-4 are fixed; their tests are renamed for what holds now.
- **The tag waits** for main's full CI to be green after the last merge, the release checks done, and a tag
  from main.

These are recommendations for the owner to accept or change before implementation; they are not release
authorization.

1. **The live benchmark's target.** Recommend Claude Code, headless, with the plugin: it measures what users
   run, and it needs the `claude` program, not a new Python dependency. A direct API client would need a
   development-only dependency; leave it until a model comparison is asked for.
2. **Who holds the sealed seeds.** Recommend the owner, outside the repository, with a fresh draw per release.
3. **Confining study calls to the in-sample window.** Recommend enforcing the window on tagged study calls.
   Untagged calls keep their behavior but are reconciled against the ledger; an unattributed call makes the
   study result unverified, not a clean pass.
4. **Findings left after the saved fixes.** Recommend serving with a notice by default, and refusing only
   when a user-saved rule marks a finding `severity = "error"`.
5. **Studies and the holdout as commands, not tools.** Recommend commands: the user initiates the one-use
   action, and no new consequential tool permission or approval flow is introduced.
6. **`qaos connect claude-desktop --write` writes outside the project.** It is the first command to change a
   file in the user's application data. Recommend allowing it: the user runs it and names `--write`, it
   changes only its own entry, and it keeps a backup. The alternative is printing only, as now. The owner
   accepted the recommendation on 2026-12-12.
7. **One meaning of "strategy" ([decision 0043](../decisions/0043-a-strategy-protocol.md)).** Recommend
   accepting it, with step 5c (accepted 2026-12-18, when the owner started step 5c): one candidate identity, a firm's `StrategyResult` noted for the ledger, and
   `strategy-backtest`'s rule as a `Strategy`. The alternative keeps two hashes and waits for a `FirmApp`
   flag after 1.1, as the 1.0.9 plan first said.

## Out of scope

- A loop, planner, or model call in the server; multi-agent features (decision 0016).
- A client applying fixes or opening a holdout; approvals created from tool or model output.
- Observing or restricting what a client does outside qaos (its shell, files, or other servers).
- An automatic optimiser for the skills (Meta-Harness). The benchmark and ledger come first.
- Gates graded by a model. A model-graded rubric may appear in the benchmark as a labelled measurement.
- Anything that places orders or reads live positions.

## Risks

- **Overstating what the records prove.** Every integrity statement names the route it checked (calls
  through this server, in this run store). Tests hold the report's wording to that.
- **Goodhart on the benchmark.** Tuning skills against it is itself a search. Sealed seeds stay outside every
  development workspace and are drawn fresh each release.
- **Gates that encode an assumption models outgrow.** Each gate's docstring names its assumption, and the
  benchmark runs with it removed to show what it still buys.
- **Statistics with little power.** Most honest studies will end "not distinguishable from luck"; the
  report says so plainly, with the years of data a given Sharpe ratio would need.
- **Mistaking the report for advice.** Results carry the evidence kinds they have always carried, and a
  study's report says it is research, not a recommendation to trade.

## Quant Toolbox at 1.1: what 75 funds need

Census round 1.1c ([findings](../../examples/mock-funds/census/findings-11c/)) found the same five data habits
missing from every layer: the released tools, `qf`, the applications, and loop 2. Each layer works around them
on its own today, or not at all. They belong in Quant Toolbox once, so the platform, `qf`, and the generated
applications agree. Each is a new public name, so each goes in 1.1 with the API lock and a changelog entry.

| Feature | Findings it closes | Shape |
| --- | --- | --- |
| Identifier changes | R-15, R-16, T-5, D-7, D-8, P-10, P-11, P-16 (all four groups) | `data.successors` (old id to new id, with the date), read by the loaders, risk's history rule, and the signals' delisting rule; `qf.check` names two columns that never overlap and meet within a few periods (`id_change`); a mapping key names them |
| Missing values written as 0 | T-6, T-13, R-8 to R-11, P-13, P-14, D-6 | `qf.check`'s `zeros_for_missing` (the rounding-aware rule 1.0.6 gives `carried_forward`), and a lossy `qf.fix` `zeros_to_missing` |
| Unadjusted splits | T-3, T-4, T-12, D-4, P-8, P-9, P-19 | `split_like` on returns (one bar near a split ratio's return); a semantic `qf.fix` `adjust_split` that sets the bar to its adjusted return, never `scale`, which gives -102% |
| Summary rows and percent text | T-8 to T-10, R-1, R-4, R-18, P-1, P-2, P-5 | Structural `qf.fix` `drop_summary_rows`; `load_table(..., percent_text=True)` and the mapping's `unit = "percent"` reading `"0.53%"`; fund-dashboard's `returns_unit` |
| Stale runs, cell by cell | T-2, T-11, D-5, P-12 | `qf.fix` `stale_to_missing` blanks the run on its asset only (`drop_flagged_rows` drops 17 whole dates at ambleforth); a run of 4 named at quarterly frequency |

Order: identifier changes first (four groups, and the only habit that moves a backtest silently by -30%), then
missing-as-zero and splits (silent figure errors), then the rest. Each step flips its `_today` tests in
`tests/mock_funds/test_census_11c_*.py`. This is step 2b of the table above, after `qf.Rules` (step 2), since
the new checks and fixes must be expressible in a saved rules file.
