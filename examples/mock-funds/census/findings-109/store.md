# Census 1.0.9, part 2: the 125 funds adopt the quant-strategies store

Test: `tests/mock_funds/test_census_109_store.py` (189 passed, no xfail). The `quant-strategies` project
(`strategy-store` profile) is rendered once per worker from this checkout. Each fund is then adopted as the
project's README tells a user to: its `<slug>_strategy.py` goes into `strategies/`, one import and one line
go into `store.py`, `strategies card` writes `STRATEGIES.md`, and the project's own contract test runs. The
clean funds are then served: `check_app` on the store's FirmApp calls `list_strategies`, `strategy_weights`
and `strategy_backtest` on the fund's own returns file, and the served spec hash and weights are checked
against the module and `mandate.toml`.

## Detection

| Family | Planted | Refused by the store's test, by name | Refused, not by name | Missed |
| --- | --- | --- | --- | --- |
| Look-ahead leak | 10 | 0 as shipped; 10 once the builder is wired ("would not have had") | 10 as shipped (`KeyError`) | 0 |
| Limit breach | 10 | 10 ("breaks the protocol", group, gross, or long only) | 0 | 0 |
| Defect | 10 | 10 (delisted asset 3; not deterministic 3; warmup, bar 0, 4) | 0 | 0 |

| Clean | Passed the store's contract (as adopted) | Served (`check_app`, spec hash and mandate) |
| --- | --- | --- |
| 95 | 95 (12 after the sector-cap correction) | 95 |

Timing: `uv run pytest tests/mock_funds/test_census_109_store.py -q -n auto` took 1066 s (17m46s) on this
machine with the full suite's coverage option. Each contract run takes about 19 s (six strategies, five of
them the template's examples, which are the same in every fund), and the module makes about 147 of them. The
brief's "a few minutes" is not met; see "What was guessed".

## Findings

| # | Tag | Funds | What happened | Status, and the test that holds it |
| --- | --- | --- | --- | --- |
| F-109-S01 | bug, gap | the 10 planted leaks (tidewater, eskerfield, ivelmoor, kittering, harrowby, rosscarbery, netherby, alderbury, juniper, orby) | The template's contract test calls `assert_strategy_contract(strategy)` with no `extra`, and the template has no place to give a builder. A leak's rule reads `history.extra`, so it fails on a missing key, `KeyError: 'signal'` (for the `next_bar` and `centred_window` leaks) or `KeyError: 'volatility'` (for `full_sample`), read from the rule. It is refused, but not by the leak check. The served tools never pass `extra` either, so a leak's rule fails on the first served call with `KeyError` too. Reproduction: render the project, copy `tidewater_strategy.py` into `strategies/`, add it to `STORE`, run `pytest tests/test_contract.py`: `tidewater_trend` fails with `KeyError: 'signal'`. Correction a user made: a `BUILDERS` map in `store.py` and `extra=BUILDERS.get(strategy.name)` in the contract test. After that the same test refuses the leak with "decides differently at bar 84 ... its weights read a price it would not have had". **Not fixed here.** Tests: `test_a_planted_leak_is_refused_as_shipped_by_a_key_error_and_by_name_once_wired`, `test_a_leak_with_its_builder_still_cannot_be_served_by_the_store`. |
| F-109-S02 | bug | the 12 clean funds with a sector cap (pellingham, saltash, zennor, chedworth, kersey, uffington, zelston, meldreth, northcote, wrington, zouch, ashwell) | A sector cap keyed by asset name (`GROUPS["asset3"]`, as the census module writes it) passes the store's contract, because the contract's random walks name assets `asset0..N`. The served call names the file's columns (`ASH000`, ...), so `GROUPS[...]` raises `KeyError: 'ASH002'`. `check_app` shows the `KeyError`; a client sees "failed with an internal error" and a call id, which is by design (finding F-5). A map keyed by the file's names fails the contract, and one keyed by `asset{i}` fails the served call. Keying the cap by position in the rule passes both, and `Limits(groups=...)` then has to go. A map carrying both sets of names would also pass; not tried. Correction a user made: sector cap keyed by position in the rule, `groups=None`, `group_max=None`. Tests: `test_a_sector_capped_fund_fails_its_first_served_call_on_the_file_names`. | 
| F-109-S03 | gap | the 47 daily funds (`frequency = "D"`) | The store's `strategy_backtest` takes a rebalance code (D, W, M or Q), and the rule keeps its own cadence in bars (21 for a daily fund). A daily fund served with the default `"M"` is decided at month ends only: `brackenridge` and `zetland` make 46 decisions where their own calendar makes 981. The book is held between decisions, so the total return moves only a little for these equal-weight rules (zetland 0.1561 against 0.1566; brackenridge 0.0997 against 0.1009), but nothing says the calendar was not the fund's. The warnings the store gives are about missing values, not the calendar. A calendar-day fund (`D365`, 4 funds) has no code: the store takes `D`, the rule's 30-bar cadence still holds, and this is recorded as a doc point rather than a defect. Correction a user made: pass each fund's own code (`D` for daily and calendar-day funds, `W`, `M` or `Q`). Tests: `test_a_daily_fund_served_with_the_default_monthly_code_decides_on_month_ends_silently`. |
| F-109-S04 | bug | langridge, zetland (the duplicate-column habit: the file repeats its first asset's column at the end) | The store's `read_returns` reads the file with pandas, which renames the repeat `ZET000.1`. The repeat is then a tenth asset: the equal-weight rule holds 0.1 of it, so the first asset is held at 0.2 in effect. The mandate checks pass and no warning is given. Reproduction: `strategy_weights` of `zetland_equal` on `zetland_returns.csv`: ten weights of 0.1, including `ZET000.1`. The store should refuse a repeated name (or warn) rather than hold it as a new asset. Tests: `test_a_repeated_column_is_held_as_a_tenth_asset`. |
| F-109-S05 | bug (census generator, not the store) | ashwell (the only capped fund with fewer than ten names: 9) | The generator's cap is `floor(0.5 * k)` with `k = max(1, n // 5)`. With `n = 9`, `k = 1` and the cap is 0, so no name is eligible and the rule holds nothing. The fund passes its contract and is served as zeros. The store does say so: "the rule returned zero weights at every rebalance bar: the book never held a position." This is the store working as designed; the fault is in `census_strategies.py`, which this part does not change. Tests: `test_a_sector_capped_fund_with_under_ten_names_is_served_as_a_book_of_zeros`. |
| F-109-S06 | doc | all funds with missing returns | The store passes missing returns as NaN and says so in its warnings (for example "returns: 1 of 20 columns have missing values (522 cells), passed as NaN: BRA019."). No clean rule failed on a gap. The served output and the warning are the place a user looks; the docs should say that a gap is not a zero. Not tested beyond the warnings above. |

## Corrections a user had to make

1. Leaks (10 funds): wire the signals builder into `store.py` and the contract test (F-109-S01).
2. Sector-capped funds (12): move the sector cap into the rule, keyed by position, and out of `Limits` (F-109-S02).
3. Rebalance code (47 daily, 4 calendar-day funds, and the rest): pass the fund's own code, not the default `M` (F-109-S03).
4. Duplicate columns (2 funds): none made; the store held the repeat as an asset, and the test records it (F-109-S04).

## What was guessed

- "As a user would" is the README's four steps run in a subprocess per fund. `uv sync` is not run (the
  project's dependencies are this checkout's, through its `PYTHONPATH`). `strategies card` runs as
  `python -c` on the project's CLI, not as `uv run acme-strat`, which needs the console script.
- Each fund is adopted in its own copy of the rendered project. The 5 template strategies stay in `STORE`,
  so each fund's contract run checks six strategies, as the README's `uv run pytest` would.
- The served calls use `check_app` with the fund's returns read by the store's `read_returns`, so each
  tool runs up to three times (the platform's determinism check). That is how the platform checks a tool,
  not a benchmark.
- The rebalance code mapping: D and D365 to `D`, W to `W`, M to `M`, Q to `Q`. The calendar-day code is the
  one a user has to choose for himself, and `D` is the closest the store offers.
- The sector-cap check in the mandate test uses the census convention (sector = position mod 6 in the file's
  column order). The module's own `GROUPS` is not read after the correction.
- Subprocesses, not in-process imports, because each fund's copy has the same package name `acme_strat`. The
  brief asked for in-process checks: `check_app` is in-process inside each subprocess, which is the platform's
  own check, but the test process itself does not import the package.
- The leak correction (a `BUILDERS` map) is the simplest one that works; the template has no place for a
  builder, and this part does not design one.
- Runtime: 1066 s with `-n auto` on this machine. The cost is the project's own contract test, which this
  part runs as written. Running only each fund's case would cut it by about 70% but would change what the
  test runs; not done.
