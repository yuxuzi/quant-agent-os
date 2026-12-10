# Census round 1.1b: 50 funds test 1.1 as a milestone

Worktree: `/Users/yuxuz/projects/quant-agent-os/.claude/worktrees/census-50` (branch `feat/11-census-50`).
Run every command from it, with `uv run` (ignore the VIRTUAL_ENV warning). Never `cd` elsewhere.

The census now has 50 funds (`examples/mock-funds/census/funds.toml`). The second 25 (ashcombe to
zetland) bring four new data habits: `outlier`, `day_first_dates`, `delisting`, `duplicate_column`
(the docstring of `census_build.py` says what each does). `tests/mock_funds/test_census.py` leaves
those funds out of its exact-answer tests; finding out what happens to them is part of your job.

You are one of four groups. Your group, its letter, and its scenarios are at the end of this brief.
Read only the files your group lists, plus `census_build.py` lines 1-45 and your funds' entries in
`funds.toml`.

## What you write (only these two files)

- `tests/mock_funds/test_census_11b_<group>.py`. Start with this header:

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
- `examples/mock-funds/census/findings-11b/<group>.md`: a heading, then one table:

  `| # | Fund | Scenario | What happened | Evidence | Kind | Severity | Release |`

  `#` is `<G>-1`, `<G>-2`, ... Evidence is a test name plus the number or text you measured. Kind is
  `holds` (works as documented), `bug` (contradicts a docstring, a doc, or the plan: quote it), or
  `gap` (nothing promises it, but a user would be misled or stuck). Severity: `none`, `low`,
  `medium`, `high`. Release: `1.0.5` if the fix changes no public name or signature (a wrong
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
  `uv run pytest -q --no-cov tests/mock_funds/test_census_11b_<group>.py` (under the time your group
  states), `uv run ruff check <file> && uv run ruff format <file>`, and `uv run mypy <file>`.
- Final reply, at most 15 lines: tests passed and seconds, then your `bug` and `gap` findings, one
  line each with their Release.

## Groups

### A: `released` (letter R), under 30 seconds

The tools a 1.0.4 user already has, at all 50 funds. Read `examples/mock-funds/census/census_run.py`
(you call `census_run.run_fund(spec, estate)` and get `Observation`s), `tests/mock_funds/test_census.py`,
and `tests/server/test_mapping_preview.py` (how a mapping file is written and checked).

1. For each of the 25 new funds, every call `run_fund` makes: status, error, warnings. One test per
   habit (`outlier`, `day_first_dates`, `delisting`, `duplicate_column`) saying exactly what a user
   sees. Is the outlier (100 times too large) named anywhere? Are day-first dates read as dates, or
   is the frequency lost? Is a -100% delisting refused, and is the message right for a real loss?
   Does the duplicated column come through silently as a new asset?
2. Percent units: `ulverston` (daily) only warns, while `penhallow` (monthly, with gaps) is refused.
   Pin down why and whether the message helps the user.
3. Compare every figure `run_fund` returns at the 25 new funds without those habits against
   `known_answers.json` (as `test_census.py` does). Any mismatch is a `bug`.
4. Write a mapping file for three new funds' folders (`juniper`, `kelsall`, `trevose`) and run the
   mapping check and preview as `test_mapping_preview.py` does. Can the mapping fix the day-first
   dates or the column of weights? If not, that is a `gap` for 1.1.

### B: `toolbox` (letter T), under 30 seconds

Quant Toolbox's data quality on pandas (`quant_toolbox.quality.frame`: `explore`, `check`, `fix`), on
the raw files of all 50 funds, read with `pandas.read_csv(..., index_col=0)`. Read
`packages/quant-toolbox/src/quant_toolbox/quality/frame/__init__.py`, `_check.py`, `_fix.py`, and
`packages/quant-toolbox/tests/test_toolbox_quality_frame_check.py` for idioms.

1. One test per planted habit, at every fund that has it: does `check` name it (gaps, stale asset,
   late asset, early end, cash asset, outlier, percent units, repeated date, day-first dates,
   duplicate column, text column, delisting)? A habit `check` cannot see is a `gap`; a habit it
   names wrongly is a `bug`.
2. False alarms: at funds with no habits (`marlowe`, `saltash`), and on clean columns elsewhere,
   `check` should find nothing. Count findings per fund; any on clean data is a `bug`.
3. `fix` on each fund with a fixable habit: the change list matches the cells changed, the original
   frame is unchanged, and lossy fixes stay off unless turned on.
4. Time `check` on `lowther` and `langridge` (300 and more assets); over 2 seconds is a `gap`.

### C: `apps` (letter P), under 120 seconds

The generated applications: the `quant-apps` pack's five profiles and `quant-baseline`'s `quant-lab`,
rendered offline once each and run on census funds' files. Read `tests/factory/test_quant_apps.py`
(its `_spec`, `_render`, `_run_python`, `_app` helpers and the chain test) and, for each profile, its
`README` under `src/quant_app_factory/packs/quant-apps/<profile>/`. Funds: `eskerfield` (monthly,
smoothed), `kittering` (calendar days), `lowther` (300 names, long/short), `marlowe` (plain monthly),
`hartsdown` (Tokyo calendar, outlier), `juniper` (day-first dates), `kelsall` (quarterly, delisting),
`trevose` (weights as a column).

1. Each profile on each fund whose files it can take: the command, exit code, and the first error
   line. A crash with a traceback instead of a message is a `bug`; a file shape real funds have that
   no profile accepts is a `gap`.
2. Do the applications' figures match `known_answers.json` (annualized return, volatility, max
   drawdown) where they print them?
3. Does each application warn about the habit its fund has, as the platform's tools do?
4. Render each profile once in a module fixture; never render per test.

### D: `loop` (letter L), under 30 seconds

1.1's loop 2 (studies, the selection gate, the one-use holdout, the run ledger) at the new signal funds:
`ashcombe`, `dovercourt`, `hartsdown`, `juniper`, `netherby`, `redhill`. Read
`examples/mock-funds/census/census_study.py` (the `StudyBench` you drive),
`examples/mock-funds/census/census_research.py`, `tests/mock_funds/test_census_11_gate.py` (idioms),
and `examples/mock-funds/census/findings-11/gate.md` (what round 1.1 found; do not re-report it).

1. One study per fund, planted, noise, and leak candidates: does the gate pass the planted edge,
   refuse the noise, and catch the leak? Record each fund's `trials.n`, `trials.lower_bound`,
   `pbo`, and the planted candidate's confidence.
2. Habits under a study: `dovercourt` and `hartsdown` (outlier), `juniper` (day-first dates),
   `redhill` (calendar days, outlier, gaps). Does the habit change the gate's verdict, and does the
   report say why?
3. The holdout: spent once, refused the second time, at two funds.
4. The ledger: export the run store (as `census_study.py` or the tests do) and check each call has
   its study, its date window, and its data fingerprint.
