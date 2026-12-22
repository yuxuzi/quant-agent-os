# Findings: the 1.1.0 upgrade drill (U-110-NN)

Drill: `tests/mock_funds/test_upgrade_drill_110.py`, on the candidate (`test/110-upgrade-drill`, and
`release/1.1.0-rc2` for the resolutions). The full clean run took 763 s of wall time (pytest's own
count 12:40). The migration rerun, with the 2.0.0 note's steps 1 to 5, took 81 s for its three tests.

## Results

| Project kind | Count | Control at 1.0.9 | Candidate, pin bumped only | Notes |
| --- | --- | --- | --- | --- |
| Strategy store (census funds; 5 with a firm edit) | 25 | 25 pass | 25 pass | all 25 served on their own returns; only `pyproject.toml` and `uv.lock` changed |
| quant-apps `risk-monitor` (agent-tools) | 1 | pass | pass | only the pin changed |
| quant-apps `strategy-backtest` (agent-tools) | 1 | pass | pass | only the pin changed |
| Firm server (candidate `agent-tool/firm-server`) listing a 1.0.9 store and the 1.0.9 risk monitor | 1 | n/a | pass | lists `desk_var`, `list_strategies`, `strategy_weights`, `strategy_backtest`, `store_size`, `risk_report`, `check_risk_limits` |
| Migration to 2.0.0, as the note's steps 1 to 5 now read (brackenridge, calloway): tests | 2 | n/a | pass (2) | `ruff check --fix` run before pytest; the migrated package code is lint-clean |
| Migration: `ruff check`, `ruff format --check`, `mypy <package> tests` | 2 | n/a | fail (2) | only the census-generated strategy module fails (U-110-15, from U-110-08) |
| Firm server | 1 | n/a | pass (tests) | `ruff check` still fails in the firm server (not inspected) |

Before the note's rewrite, the migration as written failed in the earlier clean run (3 failures, U-110-01
and U-110-02). The rewritten note's steps 2, 3, and 5 fix those; step 4 still misses the test pin (U-110-12).

## Resolutions by finding

### U-110-01: `Store((...), builders=BUILDERS)` fails on import (note gap)

**Resolution.** The 1.1.0 note's step 2 now says to move `BUILDERS` above `STORE`. The migration follows it,
and the migrated stores import and pass.

### U-110-02: the shipped `STRATEGIES.md` is stale after a migration (note gap)

**Resolution.** The note's step 5 now says to rewrite `STRATEGIES.md` with `strategies card`. The drill runs
that step and both stores pass `test_the_shipped_strategies_md_is_the_store_card`.

### U-110-03: replacing `server.py` drops the firm's own function (note gap)

**Resolution.** Step 3 now says to add the firm's function back below `app = strategy_store(STORE)` as
`app.expose(...)`. The drill carries `store_size` that way, and `tests/test_firm.py` imports it again.

### U-110-04: the server's name changes from `store` to `app` (note gap)

**Resolution.** Step 3 names the import change (`from <package>.server import app as strategies`) and offers
`store = app`. Checked: the migrated store's `from acme_strat.server import app` works and its name is `strategies`.
The firm server in this drill still imports the 1.0.9 `store`, unchanged.

### U-110-05: `test_contract.py` and `test_known_answers.py` changed in 2.0.0 (note gap)

**Resolution.** The note now says the 1.x files still pass and replacing them is optional. The drill keeps
the 1.0.9 copies, which pass after migration with a PytestRemovedIn10Warning only.

### U-110-06: the dependency step applies only without `serve` (note gap, minor)

**Resolution.** Step 1 now says it applies only to a store generated without `serve`. These stores carry
`serve`, and the drill records the step as already done.

### U-110-07: a 1.0.9 strategy store fails its own ruff and mypy (platform bug in the 1.0.9 pack)

**Resolution.** Fixed for new stores: the factory tests run each generated project's ruff and strict mypy, so
2.0.0 generates a clean `tests/test_backtest.py`. For 1.0.9 stores the note's step 4 names the file and replaces
it. Checked after migration: `tests/test_backtest.py` now passes ruff and format. The migrated stores still
fail lint for other reasons: U-110-08 and U-110-13.

### U-110-08: the census generator's fund modules fail lint (examples; left)

**Resolution.** Left as it is. The census fund modules are generator output in `examples/mock-funds/census`, not
platform code. The drill's lint line is report-only.

### U-110-09: a firm's new tool needs an example call in its store's test (expected)

**Resolution.** Expected, and now in the note: step 4 says to add an example call for each exposed function.
The drill does it, and the platform's gate enforces it.

### U-110-10: the firm server's app name must be snake_case (expected)

**Resolution.** Expected; the drill's own naming error, fixed to `risk_monitor`.

### U-110-11: the risk monitor's tools need `RISK_MON_CONFIG` in a firm server (note gap)

**Resolution.** The changelog's firm-server entry now says the server reads its `<PACKAGE>_CONFIG` variable, so the
firm server states the risk project's `config.toml`. Read from the entry; not re-run without the variable.

## New findings from the rerun

### U-110-12: step 4 misses the test that pins the app's names to exactly three tools (note gap, wording)

**Resolution.** Resolved in the note (step 4 now adds each exposed function to `TOOLS`). The drill follows it.

- **Fund.** brackenridge, with its `store_size` carried into the app as step 3 says.
- **Did.** Replaced `tests/test_server.py` with the 2.0.0 file and added `"store_size": {}` to its examples,
  as step 4 says.
- **Failed.** `tests/test_server.py::test_the_app_serves_the_three_store_tools`: the 2.0.0 file asserts
  `set(app.names) == TOOLS` with `TOOLS` of exactly the three store tools. The exposed function makes it four.
  Return code 1, one failure.
- **Wording problem.** Step 4 says "add to the new `test_server.py` an example call for each function you exposed",
  and does not mention `TOOLS`. Suggested wording: "and add each such function's name to `TOOLS` in the same file".
- **Resolved in the drill** (the drill adds the name to `TOOLS`). Not changed in CHANGELOG.md, per the coordinator.

### U-110-13: `card.py` is not named, and the migrated store fails mypy (note gap, wording)

**Resolution.** Resolved in the note (step 4 replaces `card.py`). The drill copies it; the mypy errors in
`card.py` and `cli.py` are gone from the migrated package.

- **Fund.** calloway and brackenridge after the note's steps 1 to 5. Test results pass; lint still fails.
- **Failed.** mypy on `acme_strat/card.py:43`: `Argument 1 to "_row" has incompatible type
  "quant_strategies._protocol.Strategy"; expected "quant_toolbox.strategies._protocol.Strategy"`, and on
  `acme_strat/cli.py:28`: the same for `describe_limits` with `Limits`. ruff: `acme_strat/store.py:12` I001 (import order)
  after step 2's rewrite. These come from the 1.0.9 `card.py`, which the note does not replace.
- **Wording problem.** The note replaces `server.py` and `cli.py` but not `card.py`, which the 2.0.0 pack also ships
  and which types its functions against Quant Toolbox's protocol. Suggested: add `<package>/card.py` to step 4's
  replacement list. Not run with 2.0.0's `card.py` in this drill; the drill's check reports mypy only.
- The note's step 5 says the 2.0.0 file fixes `tests/test_backtest.py`'s lint. That holds (`test_backtest.py` now passes
  ruff and format). It does not hold for the whole project; the sentence should say so.

### U-110-14: wording gaps in steps 2, 3, and 5 (note gap, wording)

**Resolution.** Resolved in the note: step 2 deletes the toolbox import and the annotation, step 3 says to carry the
imports, and step 5 gives the literal command. One wording gap is left, see U-110-16.

- **Step 2** keeps "the strategy imports" but does not say to delete `from quant_toolbox.strategies import Strategy` or the
  `STORE: tuple[Strategy, ...]` annotation. The drill deletes both, since the new `Store` line needs neither.
- **Step 3**: the function carried back uses `dataclass` and `STORE`. The note does not say to import `dataclass`
  (the 2.0.0 `server.py` does not import it). The drill adds `from dataclasses import dataclass`.
- **Step 5** writes `uv run <project> strategies card`. The project's script is named by its project name
  (`acme-strat`), so the command is `uv run acme-strat strategies card`. Suggest writing the literal command.

## Not investigated

- The firm server's `ruff check` failed in the clean run (mypy and format passed). Report-only; not inspected.
- The strategy-backtest app prints no DeprecationWarning, although its 1.0.9 `backtest.py` imports
  `quant_toolbox.strategies`. Not investigated.
- The census's `funds.toml` changed after the tag (50 funds at 1.0.9, 125 now). The drill uses the candidate's
  census scripts, as the 1.0.9 store-round test does.

### U-110-15: the census-generated strategy modules fail the migrated store's lint (examples; report)

- **Fund.** brackenridge and calloway, after the note's steps 1 to 5. The migrated package code, the tests, `card.py`,
  `cli.py`, `server.py`, and `store.py` are clean: `ruff check --fix` plus the drill's own steps leave no error there.
- **Failed.** Only `acme_strat/strategies/<slug>_strategy.py`: E501 at line 58 (the 217-character `convention=` line),
  `ruff format --check` (line 35), and mypy `no-any-return` at line 26 (`Returning Any from function declared to
  return "ndarray"`). The census generator writes these into every fund module (U-110-08).
- **Kind.** The census generator's output, in `examples/mock-funds/census`. The note does not cover strategy modules'
  lint, and changing the generator changes the census fixtures that the 1.0.9 store round tests use. Not changed here;
  it needs your decision. Until then the drill's migration lint assertion fails for the two stores.

### U-110-16: where to put the carried imports is not said (note gap, wording)

- Step 3 says "with the imports it uses", but not where they go. My first placement put `from dataclasses import
  dataclass` above the 2.0.0 module docstring, which gave E402 (module-level import not at top) on two later
  imports. Placed among the 2.0.0 imports, the E402 is gone. Suggested: "add them to the import block of the 2.0.0 file".
