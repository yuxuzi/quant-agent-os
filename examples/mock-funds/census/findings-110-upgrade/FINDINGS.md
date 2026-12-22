# Findings: the 1.1.0 upgrade drill (U-110-NN)

Drill: `tests/mock_funds/test_upgrade_drill_110.py`, run with `-n auto` on the candidate
(`test/110-upgrade-drill`). Wall time of the clean run: 763 s (pytest's own count 12:40).

## Results

| Project kind | Count | Control at 1.0.9 | Candidate, pin bumped only | Notes |
| --- | --- | --- | --- | --- |
| Strategy store (census funds, 5 with a firm edit) | 25 | 25 pass | 25 pass | all 25 served on their own returns; only `pyproject.toml` and `uv.lock` changed |
| quant-apps `risk-monitor` (agent-tools) | 1 | pass | pass | only the pin changed |
| quant-apps `strategy-backtest` (agent-tools) | 1 | pass | pass | only the pin changed |
| Firm server (`agent-tool/firm-server`, candidate) listing a 1.0.9 store and the 1.0.9 risk monitor | 1 | n/a | pass | lists `desk_var`, `list_strategies`, `strategy_weights`, `strategy_backtest`, `store_size`, `risk_report`, `check_risk_limits` |
| Migration to 2.0.0, as the note is written | 2 | n/a | fail (2) | U-110-01 |
| Migration, builders moved above STORE | 1 | n/a | fail (1) | U-110-02 |

Totals of the clean run: 28 passed, 3 failed (the three migration tests). Every store and app
test passed with only the pin changed. The DeprecationWarnings from `quant_toolbox.strategies` appear
once per store (pytest's warnings summary); the two apps show none in their output (not investigated).

## Findings

### U-110-01: the 2.0.0 note's `Store((...), builders=BUILDERS)` fails on import (note gap)

- **Fund.** brackenridge (as-written), calloway (as-written).
- **Did.** Took the 1.0.9 store, replaced `server.py` and `cli.py`, deleted `backtest.py`, and replaced
  the `STORE` tuple by `STORE = Store((...), builders=BUILDERS)` as the note says.
- **Failed.** Every test errors at collection with
  `acme_strat/store.py:33: builders=BUILDERS  NameError: name 'BUILDERS' is not defined`.
  The 1.0.9 `store.py` defines `BUILDERS` after `STORE`. Candidate return code 2.
- **Kind.** Note gap. The note does not say that `BUILDERS` must come above `STORE`.

### U-110-02: a migrated store's shipped card is stale, and the note does not mention the card (note gap)

- **Fund.** calloway, with `BUILDERS` moved above `STORE` (the step the note leaves out, see U-110-01).
- **Did.** Ran the migration and the tests.
- **Failed.** `tests/test_cli.py::test_the_shipped_strategies_md_is_the_store_card`: the `STRATEGIES.md`
  row for `calloway_equal` carried hash `46dfec51…`, and the store gives `7d8da9d2…739694ba`. Candidate
  return code 1, one failure. Running `strategies card` (README step 5) regenerated `STRATEGIES.md`, and
  then `tests/test_cli.py` and `tests/test_contract.py` passed (12 tests).
- **Checked.** The spec hash is the same before and after conversion: `Store((strategy,))` gives the
  same `spec_hash` as the Quant Toolbox strategy (both `7d8da9d2…739694ba`), so the hash is not changing
  inside the platform.
- **Kind.** Note gap: the note should say to regenerate `STRATEGIES.md` after moving a store. The drill's
  migration path also did not run the card step after adoption, so the stale file is partly the drill's
  omission; the store-level path does run it.

### U-110-03: replacing `server.py` drops the firm's own additions (note gap)

- **Fund.** brackenridge. At 1.0.9 the firm exposed `store_size` on the store's `FirmApp` in `server.py`,
  with `tests/test_firm.py` importing it.
- **Did.** Ran the note's replacement of `server.py`. The migration run stopped earlier (U-110-01), so I
  moved `BUILDERS` above `STORE` in a copy to reach this step.
- **Failed.** `tests/test_firm.py` collection error: `ImportError: cannot import name 'store_size' from
  'acme_strat.server'`.
- **Kind.** Note gap. The note does not say where a firm's own functions go when `server.py` is replaced
  (for example, into `store.py`, or exposed on the new `app`).

### U-110-04: the 2.0.0 server exports `app`, not `store` (note gap, read from the file, not run)

- The 1.0.9 store's `server.py` exports `store: FirmApp`. The 2.0.0 `server.py` exports `app = strategy_store(STORE)`
  only. The note says "exports `app`" for new projects but does not say that a migrated store's name
  changes, so a firm server that imports `store` (as this drill's firm server does) breaks on migration.
  Not run: I did not migrate the firm server. The evidence is the 2.0.0 file's contents.

### U-110-05: the note omits two test files that changed in 2.0.0 (note gap)

- `tests/test_contract.py` (imports from `quant_strategies`, iterates `STORE.strategies`) and
  `tests/test_known_answers.py` differ between 1.0.9 and 2.0.0. The note names only `test_backtest.py` and
  `test_server.py`. The 1.0.9 versions still ran (the deprecated imports work), so this did not fail a test.

### U-110-06: the note's dependency step is already done for these stores (note gap, minor)

- The 1.0.9 stores carry the `serve` component (on by default), which already puts `quant-agent-os` in
  `dependencies` and `sources`. The note says to add it without saying that a store generated without
  `serve` is the case where it is needed. Not run for a store without `serve`.

### U-110-07: a fresh 1.0.9 strategy-store fails its own ruff and mypy checks (platform bug, the pack; stopped, not fixed)

- **Fund.** None: an untouched 1.0.9 render (`quant-strategies/strategy-store`), no census modules. Found
  while running the lint report on the drill's stores.
- **Failed.** `ruff check .`: `tests/test_backtest.py:179` and `:184`, E501 (108 and 103 characters).
  `ruff format --check .`: `tests/test_backtest.py` would be reformatted. `mypy acme_strat tests`:
  `tests/test_backtest.py:111: Module "acme_strat.backtest" does not explicitly export attribute
  "prices_from_returns"`.
- **Consequence.** All 25 drill stores fail the same three checks on the candidate, because they carry the
  same file. It is not caused by the pin: the same checks fail on the untouched 1.0.9 render.
- **Kind.** Platform bug in the 1.0.9 pack (its own lifecycle commands include ruff and mypy). Recorded and
  not fixed, per the brief. I did not check whether the 2.0.0 pack still has these lines.

### U-110-08: the census generator's fund modules fail lint (examples, not the platform; report only)

- The fund module `calloway_strategy.py` has an E501 at line 59 (its convention string is one long line)
  and mypy `no-any-return` at line 27. The migrated `store.py` also has an I001 import order problem. The
  census generator writes the same convention line into each fund module; I checked calloway only.
- **Kind.** Generator issue in `examples/mock-funds/census`, not a platform bug. Not changed here.

### U-110-09: a firm's new tool needs an example call in its store's own test (expected, found at 1.0.9)

- **Fund.** brackenridge. Its 1.0.9 control failed: `App 'strategies' breaks the contract: store_size has
  no example call; add one to examples.` The store's `tests/test_server.py` lists one example per tool.
- **Kind.** Expected. The platform's contract check did its job. The drill's edit now adds
  `"store_size": {}` and the count of records, and the drill's served check covers the extra tool.
  It is not an upgrade failure: it happens before the pin changes.

### U-110-10: the firm server's app name must be snake_case (expected, drill error)

- The drill first named the risk app `"risk-monitor"`: `App name 'risk-monitor' must be snake_case, start
  with a letter, and be at most 32 characters.` Corrected to `risk_monitor`. Expected behaviour; my error.

### U-110-11: the risk monitor's tools need `RISK_MON_CONFIG` in a firm server (note gap, inferred)

- The 1.0.9 risk monitor's `_view()` reads `config.toml` from the working directory, or the file named by
  `RISK_MON_CONFIG`. The firm server's own tests passed only with `RISK_MON_CONFIG` set to the risk
  project's `config.toml`. Not run without it: the evidence is the code of `_view()`. The firm-server
  template does not say to set the variable.

## Not investigated

- The firm server's `ruff check` failed (mypy and format passed). Not inspected; report only.
- The strategy-backtest app shows no DeprecationWarning in its output, although its 1.0.9 `backtest.py`
  imports `quant_toolbox.strategies`. Not investigated.
- The census's `funds.toml` changed after the tag (50 funds at 1.0.9, 125 now). The drill uses the
  candidate's census scripts, as the 1.0.9 store round test does.
