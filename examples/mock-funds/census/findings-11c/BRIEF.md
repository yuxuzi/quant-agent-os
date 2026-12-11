# Census round 1.1c: 75 funds test 1.0.6 and 1.1

Worktree: `/Users/yuxuz/projects/quant-agent-os/.claude/worktrees/census-75` (branch `feat/11-census-75`).
Run every command from it, with `uv run` (ignore the VIRTUAL_ENV warning). Never `cd` elsewhere.

The census now has 75 funds (`examples/mock-funds/census/funds.toml`). The third 25 (ambleforth to
zeals, after zetland in the file) bring seven new data habits: `stale_run`, `split_unadjusted`,
`ticker_change`, `zero_for_missing`, `month_start_dates`, `percent_text`, `summary_row` (the
docstring of `census_build.py` says what each does). For those habits `known_answers.json` holds the
TRUE figures, not what the misfiled values would give. `tests/mock_funds/test_census.py` leaves these
funds out of its exact-answer tests; finding out what happens to them is your job. Round 1.1b's
findings are in `findings-11b/`; do not re-report them unless the behavior changed.

You are one of four groups. Your group, its letter, and its scenarios are at the end of this brief.
Read only the files your group lists, plus `census_build.py` lines 1-55 and your funds' entries in
`funds.toml`.

## What you write (only these two files)

- `tests/mock_funds/test_census_11c_<group>.py`. Start with this header:

  ```python
  import sys
  from pathlib import Path

  ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
  if str(ROOT) not in sys.path:
      sys.path.insert(0, str(ROOT))
  import census_build  # noqa: E402

  FUNDS = {spec.slug: spec for spec in census_build.load_funds()}
  ```

  A module-scoped fixture builds the funds you need under `tmp_path_factory`
  (`census_build.build_fund(FUNDS[slug], path)` for each). Each test asserts what a user would see:
  a status, an error text, a figure, a warning, a finding's name. Where a finding is a bug or a gap,
  write the test so it PASSES on today's behavior and name it for what it shows
  (`test_..._is_silent_today`, `test_..._is_refused_today`), so the suite keeps the finding true.
- `examples/mock-funds/census/findings-11c/<group>.md`: a heading, then one table:

  `| # | Fund | Scenario | What happened | Evidence | Kind | Severity | Release |`

  `#` is `<G>-1`, `<G>-2`, ... Evidence is a test name plus the number or text you measured. Kind is
  `holds` (works as documented), `bug` (contradicts a docstring, a doc, or the plan: quote it), or
  `gap` (nothing promises it, but a user would be misled or stuck). Severity: `none`, `low`,
  `medium`, `high`. Release: `1.0.6` if the fix changes no public name or signature (a wrong
  figure, a crash, a misleading message, a missing warning), `1.1` if it needs a new name, input,
  or key, `-` for `holds`. After the table, at most 10 lines: the generic fixes you recommend, most
  important first, each naming the file and function to change.

## Rules

- Never edit platform code (`src/`, `packages/`), the census's `.py` files, `funds.toml`, or
  anything outside your two files. If something lacks a hook, work around it inside your test and
  record that as a finding.
- Never `git commit`, `git stash`, `git checkout`, or `git add`. Others work in this worktree.
- No network. No new dependencies.
- Before you finish, all of these pass on your test file:
  `uv run pytest -q --no-cov tests/mock_funds/test_census_11c_<group>.py` (under the time your group
  states), `uv run ruff check <file> && uv run ruff format <file>`, and `uv run mypy <file>`.
- Final reply, at most 15 lines: tests passed and seconds, then your `bug` and `gap` findings, one
  line each with their Release.

## Groups

The new funds are: ambleforth, brantwick, carrowmore, deverell, edgecote, fallowfield, glenmorris,
hollinsclough, ickworth, kilnsey, lindridge, merriott, norbury, ottercombe, pennard, rushmere,
stainmore, treborough, undercliffe, wolvercote, yarcombe, zeals, abbotsbury, beckhampton,
cotterstock. Signal funds among them: deverell, glenmorris, ickworth, pennard, stainmore, yarcombe,
cotterstock.

### A: `released` (letter R), under 40 seconds

The tools a 1.0.5 user already has, at the 25 new funds. Read `examples/mock-funds/census/census_run.py`
(you call `census_run.run_fund(spec, estate)` and get `Observation`s), `tests/mock_funds/test_census.py`,
and `tests/server/test_mapping_preview.py` (how a mapping file is written and checked).

1. For each new fund, every call `run_fund` makes: status, error, warnings. One test per habit saying
   exactly what a user sees. Is `percent_text` ("0.53%") read, refused with a clear message, or
   misread? Is the `summary_row` ("Total") refused, dropped, or read as a date? Do `month_start_dates`
   NAV files keep their frequency? Is an unadjusted split (-50%) or a stale run of 0.0 named in any
   warning? Does `ticker_change` show as one asset or two, and what does risk do with the weights'
   new id?
2. Compare every figure `run_fund` returns against `known_answers.json`. A mismatch on a fund with
   no habit that corrupts values is a `bug`; on a misfiled fund, record the error size and whether any
   warning appeared (silent wrong figures are `gap`, high).
3. Write a mapping file for `beckhampton` and `ickworth` and run the mapping check and preview. Can a
   mapping read percent text or drop a summary row? Can it join two ids into one asset?

### B: `toolbox` (letter T), under 30 seconds

Quant Toolbox's data quality on pandas (`quant_toolbox.quality.frame`: `explore`, `check`, `fix`), on
the raw files of the 25 new funds, read with `pandas.read_csv(..., index_col=0)`. Read
`packages/quant-toolbox/src/quant_toolbox/quality/frame/__init__.py`, `_check.py`, `_fix.py`, and
`packages/quant-toolbox/tests/test_toolbox_quality_frame_check.py` for idioms.

1. One test per new habit, at every fund that has it: does `check` name it, and with what name and
   advice? `stale_run` (a run of exact zeros on one asset), `split_unadjusted` (one -50% bar),
   `ticker_change` (two columns that never overlap), `zero_for_missing` (2% exact zeros),
   `month_start_dates`, `percent_text` (text cells), `summary_row` (a non-date index label). A habit
   `check` cannot see is a `gap`; a habit named wrongly is a `bug`.
2. False alarms: count findings at every new fund on the columns with no habit; any is a `bug`
   unless the data really is extreme (say so).
3. `fix`: what it offers or does for each habit; the change list matches changed cells; the input
   is unchanged; lossy fixes stay off unless turned on.
4. Time `check` on `ickworth` (151 columns, 7 years daily); over 2 seconds is a `gap`.

### C: `apps` (letter P), under 150 seconds

The generated applications: the `quant-apps` pack's profiles and `quant-baseline`'s `quant-lab`,
rendered offline once each and run on census funds' files. Read `tests/factory/test_quant_apps.py`
(its `_spec`, `_render`, `_run_python`, `_app` helpers and the chain test),
`tests/mock_funds/test_census_11b_apps.py` (round 1.1b's idioms; copy them), and each profile's
`README` under `src/quant_app_factory/packs/quant-apps/<profile>/`. Funds: `beckhampton` (percent
text, summary row, month starts), `edgecote` (summary row), `ickworth` (split, ticker change, 150
names), `glenmorris` (calendar days, zeros for blanks), `carrowmore` (monthly, month starts, stale
run), `cotterstock` (split, ticker change, stale run).

1. Each profile on each fund whose files it can take: the command, exit code, first error line. A
   traceback instead of a message is a `bug`; a file shape real funds have that no profile accepts is
   a `gap`.
2. Figures against `known_answers.json` where printed.
3. Does each application name the habit in its Data notes, as the platform's tools do?
4. Render each profile once in a module fixture; never render per test.

### D: `loop` (letter L), under 40 seconds

1.1's loop 2 (studies, the selection gate, the one-use holdout, the run ledger) at the new signal
funds. Read `examples/mock-funds/census/census_study.py` (the `StudyBench` you drive),
`examples/mock-funds/census/census_research.py`, `tests/mock_funds/test_census_11b_loop.py` (idioms;
copy them), and `examples/mock-funds/census/findings-11b/loop.md` (do not re-report).

1. One study per signal fund (deverell, glenmorris, ickworth, pennard, stainmore, yarcombe,
   cotterstock): planted, noise, and leak candidates. Record `trials.n`, `trials.lower_bound`, `pbo`,
   the planted candidate's confidence, and the verdict for each.
2. Habits under a study: an unadjusted split (-50% in one bar), a stale run, zeros for blanks, and a
   ticker change. Does the habit change the gate's verdict, and does the report or a call warning say
   why? A habit that silently moves a verdict is `gap`, high.
3. Calendar days (glenmorris, D365): is the gate's Sharpe annualized with 365?
4. The ledger: each call has its study, date window, and data fingerprint.
