# Census round 1.1: brief for each fund-round agent

Worktree: `/Users/yuxuz/projects/quant-agent-os/.claude/worktrees/census-11` (branch `feat/11-census-round`).
Run every command from it, with `uv run` (ignore the VIRTUAL_ENV warning). Never `cd` elsewhere.

## What you test

1.1's loop 2 (studies, the selection gate, the one-use holdout, the run ledger) at five census funds,
one scenario each, as a client and its user would. Read, in this order and nothing else unless a
scenario needs it:

1. `examples/mock-funds/census/census_study.py` (the `StudyBench` you drive; about 230 lines)
2. `examples/mock-funds/census/census_research.py` (the candidate signals: planted, noise, leak)
3. `tests/analytics/test_studies.py` (how the platform's own tests drive studies; copy its idioms)
4. `src/quant_agent_os/runs/studies.py` lines 36-135 (the contract) and
   `src/quant_analytics/selection.py` lines 50-122 (the report's fields)
5. `examples/mock-funds/census/funds.toml` for your funds' entries only

## What you write (only these two files)

- `tests/mock_funds/test_census_11_<group>.py`: one or more tests per scenario. A module-scoped
  fixture builds the funds under `tmp_path_factory`; use `MemoryRunStore` unless the scenario
  needs `SqliteRunStore`. Start with this header:

  ```python
  import sys
  from pathlib import Path

  ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
  if str(ROOT) not in sys.path:
      sys.path.insert(0, str(ROOT))
  import census_build  # noqa: E402
  from census_study import StudyBench  # noqa: E402

  FUNDS = {spec.slug: spec for spec in census_build.load_funds()}
  ```

  Each test asserts what a client would see: record status and error text, report fields
  (`gate`, `failed_checks`, `trials.n`, `trials.raw_calls`, `trials.lower_bound`, `pbo`,
  `candidates[i].confidence`, `holdout.statement`, ...). Where a finding is a bug or a gap, write
  the test so it PASSES on today's behavior and name it for what it shows
  (`test_..._is_silent_today`), so the suite keeps the finding true. The whole module must run in
  under 20 seconds.
- `examples/mock-funds/census/findings-11/<group>.md`: a heading, then one table:

  `| # | Fund | Scenario | What happened | Evidence | Kind | Severity |`

  `#` is `<G>-1`, `<G>-2`, ... (G is your group letter). Evidence is a test name plus the number
  you measured (a confidence, a trial count, bytes, seconds, an error text). Kind is `holds`
  (worked as the plan says), `bug` (contradicts the plan or a docstring: quote it), or `gap`
  (the plan is silent or a user would be misled). Severity: `none`, `low`, `medium`, `high`.
  After the table, at most 10 lines: the generic fixes you recommend, most important first.

The plan is `docs/plans/release-1.1.md` (section "Loop 2: selecting a strategy"); quote it when you
call something a bug.

## Rules

- Never edit platform code (`src/`, `packages/`), `census_study.py`, `census_research.py`,
  `census_build.py`, or anything outside your two files. If the bench lacks something, work around
  it inside your test (subclass or call the platform directly) and record that as a finding.
- Never `git commit`, `git stash`, or `git checkout`. Others work in this worktree at the same time.
- Before you finish, all three must pass on your test file:
  `uv run pytest -q tests/mock_funds/test_census_11_<group>.py`,
  `uv run ruff check <file> && uv run ruff format <file>`, and `uv run mypy <file>`
  (mypy may need `# type: ignore[...]` only where test_studies.py uses one).
- Final reply, at most 15 lines: tests passed and seconds, then your findings that are `bug` or
  `gap`, one line each.
