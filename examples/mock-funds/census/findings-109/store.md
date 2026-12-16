# Census 1.0.9, part 2: the 125 funds adopt the quant-strategies store, and the store's findings fixed

Test: `tests/mock_funds/test_census_109_store.py` (185 passed, no xfail). The `quant-strategies` project
(`strategy-store` profile) is rendered once per worker from this checkout. Each fund is then adopted as the
project's README tells a user to: its `<slug>_strategy.py` goes into `strategies/`, one import and one line
go into `store.py`, a leak's builder goes into `BUILDERS`, `strategies card` writes `STRATEGIES.md`, and the
project's contract test runs on that fund's strategy. The five template strategies are checked once, in
their own test. The clean funds are then served: `check_app` on the store's FirmApp calls
`list_strategies`, `strategy_weights` and `strategy_backtest` on the fund's own returns file, and the served
spec hash and weights are checked against the module and `mandate.toml`.

This file records part 2 as first run (the first try, with the store as it shipped in 1.0.9 part 2) and the
fixes made after it. Part 3 of 1.0.9 is the store's fixes, in the same branch.

## Detection

| Family | Planted | Refused by the store's test, by name | Refused, not by name | Missed |
| --- | --- | --- | --- | --- |
| Look-ahead leak | 10 | 10 ("would not have had"), once its builder is in `BUILDERS` | 0 (as shipped, 10 `KeyError`s: the store had no place for a builder) | 0 |
| Limit breach | 10 | 10 ("breaks the protocol": group, gross, or long only) | 0 | 0 |
| Defect | 10 | 10 (delisted asset 3; not deterministic 3; warmup, bar 0, 4) | 0 | 0 |

| Clean | Passed the store's contract | Served (`check_app`, spec hash and mandate) | Refused when served, by name |
| --- | --- | --- | --- |
| 95 | 95 | 91 | 4: 2 by `read_returns` (repeated column: langridge, zetland); 2 by the sector cap (a ticker change adds an id the cap does not name: kersey, zelston, F-109-S07) |

Timing: `uv run pytest tests/mock_funds/test_census_109_store.py -q -n auto` took **1066 s before** (17m46s,
with the full suite's coverage option) and **138 s after** (2m18s, `--no-cov`, eight workers), with 185 tests.
The cut comes from running each fund's own strategy in the project's contract test (a node id, not the whole
list), rendering once per worker, and checking the five template strategies once. The sibling module
`tests/mock_funds/test_census_109_strategies.py` runs in 18 s.

## Findings

| # | Tag | Funds | What happened | Status, and the test that holds it |
| --- | --- | --- | --- | --- |
| F-109-S01 | bug, gap | the 10 planted leaks (tidewater, eskerfield, ivelmoor, kittering, harrowby, rosscarbery, netherby, alderbury, juniper, orby) | The template's contract test called `assert_strategy_contract(strategy)` with no `extra`, and the template had no place for a builder. A leak's rule reads `history.extra`, so it failed on a missing key (`KeyError`), not on its leak. The served tools never passed `extra` either. | **Fixed.** `store.py` has `BUILDERS: Mapping[str, Builder]`, checked at import (each key names a strategy in `STORE`). The contract test and the CLI's `check` pass `extra=BUILDERS.get(name)`. `backtest.py` builds the panels from the served returns (prices compound from 1.0; a missing return is a missing price, see the README) and passes them to the rule, weights and backtest alike. Held by `test_a_planted_leak_is_refused_by_name_once_its_builder_is_in_the_store` (10), and by the pack's `tests/test_backtest.py` (a builder-strategy passes with its builder, is served by both tools, and a leaking builder is refused with "would not have had"). |
| F-109-S02 | bug | the 12 clean funds with a sector cap (pellingham, saltash, zennor, chedworth, kersey, uffington, zelston, meldreth, northcote, wrington, zouch, ashwell) | A sector cap keyed by asset name passed the store's contract, whose random walks named assets `asset0..N`, and failed the served call, which names the file's columns (`KeyError`). | **Fixed in the toolbox and the store.** `assert_strategy_contract` takes `assets=`, passed to every `walk_forward` it makes; with none, the contract names its columns by the keys of `limits.groups`. The census generator keys the groups by the file's own names (`ASH000`, ...), and the cap stays in `Limits(groups=...)`. The served refusal of a limit is the toolbox's `LimitError` with its message, not "internal error". Held by `packages/quant-toolbox/tests/test_toolbox_contract_assets.py` (7) and `test_a_sector_cap_is_keyed_by_the_files_names_and_checked_on_them` (12). |
| F-109-S03 | gap | the 47 daily funds (`frequency = "D"`) | Served with the default `"M"`, a daily fund is decided at month ends only (`brackenridge`, `zetland`: 46 decisions where the calendar makes 981). Nothing said so. | **Fixed.** A backtest warns when its rebalance code is at least twice as coarse as the file's bar spacing, with the decisions, the bars, the code used, and the code that decides every bar: "rebalance 'M': decided on 46 month ends of 981 bars; pass rebalance='D' to decide every bar". The README says the code is the store's calendar and the rule's own cadence runs inside it. Held by `test_a_daily_fund_served_on_the_monthly_code_is_named_as_decided_on_month_ends` (47) and the pack's `test_a_monthly_code_on_a_daily_file_...`. A calendar-day fund (`D365`, 4 funds) takes `D`, as before: its 30-bar cadence holds, and it is a doc point. |
| F-109-S04 | bug | langridge, zetland (the file repeats its first asset's column at the end) | pandas renamed the repeat `ZET000.1`, so it was held as a tenth asset. | **Fixed.** `read_returns` reads the header itself and refuses a repeated asset name, naming it. Held by `test_a_repeated_column_is_refused_by_name` (2) and the pack's `test_a_repeated_column_is_refused_by_name`. The served tools take a dataset already read by the platform; a repeat the platform renames is not seen there (see below). |
| F-109-S05 | bug (census generator, not the store) | ashwell (the only capped fund with fewer than ten names: 9) | The generator's cap `floor(0.5 * k)` with `k = max(1, n // 5) = 1` is zero, so no name was eligible and the fund was served as zeros. | **Fixed in `census_strategies.py`.** The capped rule uses `k = max(2, n // 5)`. The brief asked for `max(1, ...)` on the cap; that is not enough: with one name held, its weight is the whole gross, which breaks the sector's half-of-gross cap, so the contract refuses it. Two names, one per sector, hold. The census is reproducible (the same seed, the same funds; only ashwell's rule changes, since `k` is 2 only when `n < 10`). Held by `test_a_sector_capped_fund_with_under_ten_names_holds_a_book`. |
| F-109-S06 | doc | all funds with missing returns | The store passed a gap as NaN, and said so only in the toolbox's terms. | **Fixed (doc and warning).** The README says a missing return is passed as NaN, never as zero, and each result says how many cells are missing and in which assets: "returns: N of M columns have missing values (C cells), passed as NaN, never as zero: ...". Held by the pack's `test_a_missing_return_is_passed_as_nan_and_the_warning_says_so` and `test_a_missing_return_is_not_a_flat_bar_in_the_prices`. |
| F-109-S07 | gap (new in part 3) | kersey, zelston (both sector-capped, with a ticker change in the file: a new id `...N` at the change) | The ticker change adds a column the fund's sector map does not name. The store refuses the served call: "asset 'KER044N' has no group, but group_max is set". The refusal is correct (fail closed); the census's sector map is what is incomplete. | **Not a store fault: recorded.** Held by `test_a_clean_fund_passes_the_store_test_and_is_served_within_its_mandate` and `test_a_sector_cap_is_keyed_by_the_files_names_and_checked_on_them` (branch `_assert_refused_by_missing_group`), and by `tests/mock_funds/test_census_109_strategies.py`. A firm adds the new id to its map when the id changes. |

## Limits that remain

- The served tools do not run the contract. A leak whose builder is registered is refused by the project's
  contract test (run in CI and by `strategies check`), not by `strategy_weights`. The served path would
  serve it. A firm that serves a store runs the contract test with it.
- A repeated column is refused by `read_returns` (the CLI and the census). A served call takes a dataset
  the platform has already read; a platform that renames the repeat (`NAME.1`) hands the store a tenth
  asset it cannot tell from a real one.
- A calendar-day fund has no rebalance code; it takes `D`.

## Corrections a user had to make (part 2, the first try)

1. Leaks (10 funds): wire the builder into `store.py` and the contract test (F-109-S01). Now the store has
   `BUILDERS` and the contract test passes it; the census adds the builder as the README says.
2. Sector-capped funds (12): move the sector cap into the rule, keyed by position (F-109-S02). Now the cap is
   keyed by the file's names in `Limits`, and the rule uses them too.
3. Rebalance code (47 daily, 4 calendar-day funds): pass the fund's own code (F-109-S03). Now the store warns
   when the code is coarser than the file, and the census still passes each fund's code.
4. Duplicate columns (2 funds): none made; the store held the repeat as an asset (F-109-S04). Now refused by name.

## What was guessed

- The brief asked for `max(1, ...)` in the generator's cap (F-109-S05). That is not enough, as above: `max(2, ...)` on `k`.
- `assets=` on the contract: a column count mismatch with given prices is refused, and so are duplicate names. The
  rule is run on the groups' keys when `assets` is None, so a rule with groups but no matching file is refused
  on the first asset with no group, not silently.
- The calendar warning fires when the code is at least twice as coarse as the file's median bar spacing (D 1 day,
  W 7, M 31, Q 92); a file's spacing code is D up to two days, W up to ten, M up to 45, otherwise Q.
- The served refusals: the toolbox's `StrategyError` and `LimitError`, the store's unknown name and bad rebalance
  code, are `ValueError`s, which the platform passes to the client as an error with the message (not `Refused`,
  which records a caller denied). A `KeyError` or `IndexError` is still an internal error.
- The census's "clean" count: 95 clean, of which 91 are served. The 2 duplicate-column funds are clean strategies on
  a bad file, refused by name; the 2 ticker-change funds are refused by the store's no-group check.
