# Census round 1.1d: 100 funds test 1.0.6, qf's saved rules, and Quant Toolbox's 1.1 features

Worktree: named in the prompt that started you. Run every command from it, with `uv run` (ignore the
VIRTUAL_ENV warning). Never `cd` elsewhere.

The census now has 100 funds (`examples/mock-funds/census/funds.toml`). The fourth 25 (aldwincle to
buckden, after cotterstock in the file) bring nine new data habits: `ticker_chain`, `ticker_overlap`,
`reverse_split`, `holiday_zeros`, `nav_levels`, `paren_negatives`, `excel_serial_dates`,
`header_notes`, `restated_row` (the docstring of `census_build.py` says what each does). For
`reverse_split` (misfiled, like 1.1c's `split_unadjusted`), `known_answers.json` holds the TRUE
figures. `holiday_zeros` are true zeros: a check that calls them missing data is a false alarm.
`tests/mock_funds/test_census.py` leaves these funds out of its exact-answer tests; finding out what
happens to them is your job. Rounds 1.1b's and 1.1c's findings are in `findings-11b/` and
`findings-11c/`; do not re-report them unless the behavior changed.

You are one of four groups. Your group, its letter, and its scenarios are at the end of this brief.
Read only the files your group lists, plus `census_build.py` lines 1-75 and your funds' entries in
`funds.toml`.

## What you write (only these two files)

- `tests/mock_funds/test_census_11d_<group>.py`. Start with this header:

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
- `examples/mock-funds/census/findings-11d/<group>.md`: a heading, then one table:

  `| # | Fund | Scenario | What happened | Evidence | Kind | Severity | Release |`

  `#` is `<G>-1`, `<G>-2`, ... Evidence is a test name plus the number or text you measured. Kind is
  `holds` (works as documented), `bug` (contradicts a docstring, a doc, or the plan: quote it), or
  `gap` (nothing promises it, but a user would be misled or stuck). Severity: `none`, `low`,
  `medium`, `high`. Release: `1.0.7` if the fix changes no public name or signature of the platform
  (a wrong figure, a crash, a misleading message, a missing warning; a new Quant Toolbox name is also
  `1.0.7`), `1.1` if it needs a new platform tool input, mapping key, or application setting, `-` for
  `holds`. After the table, at most 10 lines: the generic fixes you recommend, most important first,
  each naming the file and function to change.

## Rules

- Never edit platform code (`src/`, `packages/`), the census's `.py` files, `funds.toml`, or
  anything outside your two files. If something lacks a hook, work around it inside your test and
  record that as a finding.
- Never `git commit`, `git stash`, `git checkout`, or `git add`. Others work in this worktree.
- No network. No new dependencies.
- Before you finish, all of these pass on your test file:
  `uv run pytest -q --no-cov tests/mock_funds/test_census_11d_<group>.py` (under the time your group
  states), `uv run ruff check <file> && uv run ruff format <file>`, and `uv run mypy <file>`.
- Final reply, at most 15 lines: tests passed and seconds, then your `bug` and `gap` findings, one
  line each with their Release.

## Groups

The new funds are: aldwincle, barnack, chedworth, dunsford, eyam, fotheringhay, grinton, hartington,
ilmington, kersey, lavenham, minstead, nunney, orford, polperro, quenington, ravenglass, shilstone,
tideswell, uffington, wendens, yoxford, zelston, alfriston, buckden. Signal funds among them:
aldwincle, fotheringhay, kersey, polperro, wendens, alfriston, buckden.

### A: `released` (letter R), under 40 seconds

The tools a 1.0.6 user already has, at the 25 new funds. Read `examples/mock-funds/census/census_run.py`
(you call `census_run.run_fund(spec, estate)` and get `Observation`s), `tests/mock_funds/test_census.py`,
and `tests/mock_funds/test_census_11c_released.py` (idioms; copy them).

1. For each new fund, every call `run_fund` makes: status, error, warnings. One test per habit saying
   exactly what a user sees. Are `nav_levels` (100, 101.3, ...) read as returns of +10,000%, refused,
   or named as levels? `paren_negatives` ("(0.53%)"): read, refused with a clear message, or misread
   as positive? `excel_serial_dates` (46356): read as dates, refused, or read as nanoseconds since
   1970? `header_notes`: refused with a message naming the title line, or crashed? `restated_row`:
   which value is kept, and is the repeat named? `reverse_split` (+900% in one bar): named? Do
   `ticker_chain` and `ticker_overlap` show as one asset or two or three, and what does risk do with
   the weights' newest id? `holiday_zeros`: is a true zero misnamed as missing or stale?
2. Compare every figure `run_fund` returns against `known_answers.json`. A mismatch on a fund with
   no habit that corrupts values is a `bug`; on a misfiled fund, record the error size and whether any
   warning appeared (silent wrong figures are `gap`, high).

### B: `toolbox` (letter T), under 30 seconds

Quant Toolbox on pandas (`quant_toolbox.quality.frame`: `explore`, `check`, `fix`, `Rules`, `run`,
and the 1.1 features: identifier changes, `zeros_for_missing`, `split_like` on returns, the summary
row and percent text fixes, `stale_to_missing`), on the raw files of the 25 new funds, read with
`pandas.read_csv(..., index_col=0)`. Read `packages/quant-toolbox/src/quant_toolbox/quality/frame/`
(every file), `packages/quant-toolbox/CHANGELOG.md` (the Unreleased section says what is new), and
`tests/mock_funds/test_census_11c_toolbox.py` (idioms).

1. One test per new habit, at every fund that has it: does `check` name it, and with what name and
   advice? Does the documented fix repair it (compare the fixed frame with the truth the generator
   holds: `census_build` writes the truth in `known_answers.json`, and for returns you can rebuild
   the clean frame by building the fund with the habit removed from its spec via
   `dataclasses.replace(spec, quirks=...)`)? A chain of two identifier changes and an overlapping one
   must join into one column with no doubled period. A habit `check` cannot see is a `gap`; a habit
   named wrongly is a `bug`.
2. False alarms: count findings at every new fund on the columns with no habit, and on the
   `holiday_zeros` assets; a true zero called missing is a `bug`.
3. Saved rules: for three funds, build a `qf.Rules` that checks and fixes the fund's habits, write it
   with `to_toml`, read it back, and run it with `qf.run`. The findings and the fixed frame must equal
   the notebook calls'. A habit's check or fix that cannot be expressed in a rules file is a `gap`.
4. Time `check` on `fotheringhay` (48 columns, 5 years daily) and `qf.run` with five checks and three
   fixes; over 2 seconds is a `gap`.

### C: `apps` (letter P), under 150 seconds

The generated applications: the `quant-apps` pack's profiles and `quant-baseline`'s `quant-lab`,
rendered offline once each and run on census funds' files. Read `tests/factory/test_quant_apps.py`
(its `_spec`, `_render`, `_run_python`, `_app` helpers and the chain test),
`tests/mock_funds/test_census_11c_apps.py` (round 1.1c's idioms; copy them), and each profile's
`README` under `src/quant_app_factory/packs/quant-apps/<profile>/`. Funds: `barnack` (NAV levels),
`dunsford` (parentheses, summary row), `eyam` (Excel dates, percent), `orford` (title lines,
restatement), `wendens` (reverse split, ticker change), `zelston` (ticker chain, zeros for blanks).

1. Each profile on each fund whose files it can take: the command, exit code, first error line. A
   traceback instead of a message is a `bug`; a file shape real funds have that no profile accepts is
   a `gap`.
2. Figures against `known_answers.json` where printed.
3. Does each application name the habit in its Data notes, as the platform's tools do?
4. Render each profile once in a module fixture; never render per test.

### D: `loop` (letter L), under 40 seconds

1.1's loop 2 (studies, the selection gate, the one-use holdout, the run ledger) at the new signal
funds. Read `examples/mock-funds/census/census_study.py` (the `StudyBench` you drive),
`examples/mock-funds/census/census_research.py`, `tests/mock_funds/test_census_11c_loop.py` (idioms;
copy them), and `examples/mock-funds/census/findings-11c/loop.md` (do not re-report).

1. One study per signal fund (aldwincle, fotheringhay, kersey, polperro, wendens, alfriston,
   buckden): planted, noise, and leak candidates. Record `trials.n`, `trials.lower_bound`, `pbo`, the
   planted candidate's confidence, and the verdict for each.
2. Habits under a study: a reverse split (+900% in one bar), a chain of two identifier changes, an
   overlapping identifier change (both ids priced for three periods), true holiday zeros, and a
   restated NAV row. Does the habit change the gate's verdict, and does the report or a call warning
   say why? A habit that silently moves a verdict is `gap`, high.
3. Weekly (alfriston) and calendar days (polperro, D365): is the gate's Sharpe annualized with 52 and
   365?
4. The ledger: each call has its study, date window, and data fingerprint.
