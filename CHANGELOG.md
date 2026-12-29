# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### For firms

Three input rules change in this release ([decision 0047](docs/decisions/0047-declared-inputs.md), [the input
contract](docs/input-contract.md)), and one backtest result. Before you upgrade:

- **Result change: `walk_forward` rejects a return below -100%.** Before, such a return produced a result: the run
  booked it and could end with a negative NAV, with no warning. Now the run is refused, naming the asset, the bar,
  and the date. It means a price crossed zero (crude oil in April 2020) or a mistyped value; the served
  `strategy_backtest` and `strategy_weights` refuse it too. Model an instrument whose price can be negative by its
  P&L in money, or correct the value. A return of exactly -100% is still a total loss.
- **Return units must be declared.** Every dataset a tool reads as returns declares `decimal` or `percent`; the
  platform no longer infers units from the values, which no check can do for a low-volatility fund. Undeclared, the
  call is refused, saying where to declare. Percent is divided by 100 when read. **To upgrade:** in each server's
  datasets folder run `qaos data units decimal` once (it writes `units.toml`), and
  `qaos data units percent --id ID` for each dataset filed in percent; in a mapping file add `units = "decimal"` to
  each dataset; in code pass `units=` to `DirectoryDatasetStore`, `MemoryDatasetStore` (or `put`), and
  `SqlDatasetStore`. `list_datasets` and `qaos data list` show each dataset's units. A firm tool parameter marked
  `Returns` or `ReturnsSeries` is read the same way.
- **A time of day is refused, not dropped.** The platform's datasets read `2026-01-30 16:00:00` as 2026-01-30 and
  dropped the time; now, as in Quant Toolbox, only midnight (no offset, or UTC) is read as the date, and another
  time is refused, naming the line. Write your dates alone.
- **Newest-first files stay refused**, never reversed; Quant Toolbox's `Table` and `load_csv` now say "newest
  first" too.
- **Firm-hub template** (agent-tool): `publish` writes `units.toml` (`default = "decimal"`) with each snapshot. A hub
  made earlier: run `qaos data units decimal --dir server/data` once, or publish again from a new hub's `publish`.

- **A served backtest is the hub's own run** (BA-145). `Store(run_inputs=)` takes a function of the returns that
  gives `walk_forward`'s run keywords (`closed`, `listed`, `cash_return`, `funded`, `delisting_return`, and the
  rest). `Store.walk` and `Store.run`, so the served `strategy_backtest`, take them as defaults; a keyword given
  to `walk` wins, and any other key is refused. Before, a served backtest left out the cash rate and the delisting
  convention: on the firm-hub demo, trend returned +44.3% served against +96.2% from the hub's own `backtest`.
- **Firm-hub template** (agent-tool): `publish` writes a snapshot of everything a run reads (the returns, the
  `closed` and `listed` masks, the cash rate, each store series as `series-<name>`) and `snapshot.json`, which names
  each file's fingerprint and is written last. The server builds its store from the snapshot, never from the
  warehouse, so it needs no warehouse URL or driver (BA-146: `carry.example` failed on the documented image), and a
  folder whose files disagree with its manifest is refused. `Market.walk_inputs` holds the hub's run conventions
  for the command line and the server alike. The new `tests/test_served.py` checks that each strategy's served
  backtest and target equal the hub's own, with no warehouse reachable. The example `server/data` is now the demo
  warehouse's snapshot (about 1.5 MB), so the example server answers for every strategy.

#### Upgrading a hub made before 1.4

`qaos hub upgrade` moves the hub's pin and runs its checks; it never rewrites a hub's files, because a firm's hub is
its own code. A hub that only upgrades keeps working as before (`run_inputs` is optional), but its server still
answers as 1.3 did. To take the change, migrate these files by hand, keeping your own edits:

1. **Upgrade the pin.** `qaos hub qualify vX.Y.Z`, then `qaos hub upgrade vX.Y.Z`. Every check should pass
   unchanged.
2. **Render a reference hub** from the new release, in a scratch folder, with your hub's prefix:
   `qaos app new agent-tool/firm-hub reference` (answer the prefix question with yours). Compare each file below
   with yours, and copy the new parts; `<prefix>` is your package.
3. **Add `<prefix>/core/snapshot.py`** (new): `publish_snapshot`, `load_snapshot`, and `SnapshotError`.
4. **Add `Market.walk_inputs`** to `<prefix>/core/warehouse.py`. If your hub runs a strategy with conventions other
   than the template's (a funded book, another `delisting_return`), set them here: it is the one place both the
   command line and the server read.
5. **Pass `run_inputs` in `build_store`** (`<prefix>/strategies/store.py`):
   `run_inputs=lambda returns: market().walk_inputs(returns)`, beside your `series`.
6. **Call it in `walk`** (`<prefix>/sim/run.py`): `store.walk(name, market.returns, rebalance=rebalance,
   **market.walk_inputs(), **options)`, in place of the masks, cash, `funded`, and `delisting_return` it passed
   itself.
7. **Replace `publish`** in `<prefix>/sim/cli.py` with the template's, which calls `publish_snapshot`.
8. **Replace the server's store** in `server/<prefix>_server/server.py`: `STORE = build_store(market=lambda:
   load_snapshot(DATA))`, and `DATASETS = DirectoryDatasetStore(DATA)`. Keep your own apps and examples.
9. **Add `tests/test_served.py`** from the reference hub, and delete any `# firm code:` workaround that checked a
   served answer against the command line by hand.
10. **Publish once, then restart the server.** `uv run <prefix> publish` (or `--to` the server's folder). On a folder
    with no `snapshot.json`, the server refuses every backtest, and every target of a strategy that reads a series,
    saying to publish.
11. **Check.** `qaos hub check`: every test passes, `tests/test_served.py` included. A served backtest now includes the
    cash rate and your delisting convention, so its totals change from 1.3's (the template's demo trend: +44.3% to
    +96.2%); they now equal `<prefix> backtest`.

### Changed

- **Datasets read `#N/A`, `#NA`, and `#N/A N/A` as missing values**, as Excel and Bloomberg write a blank and as
  Quant Toolbox's cleaning already did. Before, the file was refused. A cell that is neither a number nor a
  missing value is still refused, and the message now lists the missing-value forms (census scenario SC-02).
- **A semicolon-separated file says so:** a European export (semicolons, decimal commas) is refused naming the
  separator, not with "line 2 has 3 cells, not 1" (SC-03). **A file whose dates run newest first says so**
  and asks to reverse it; other unordered dates are refused as before (SC-04).
- **Quant Toolbox:** `parse_dates` reads a midnight timestamp written as text (`2024-01-09 00:00:00`), so a tear
  sheet reads what the datasets read (SC-01).
- **One reading of a missing value:** Quant Toolbox's `load_csv` reads the same missing-value forms as the
  datasets (`N/A` was refused there), and a contract test keeps the two lists equal (SC-10).
- **`analyze_risk`'s "left out rows" warning lists tied series by name**, so the same data delivered with its
  columns in another order gives the same warning (SC-05).
- **Quant Toolbox:** a constant series is no longer called smoothed ("autocorrelation of 1.00"); numpy's standard
  deviation of a constant can round above zero (SC-07).

- **Return units are declared, never inferred** (decision 0047): a dataset read as returns is refused without
  `units`, and percent is read as decimals. `DatasetInfo.units` is new. The percent check stays a warning that says
  to check the declaration.
- **A time of day is refused by the datasets** as by Quant Toolbox: only a midnight stamp (no offset or UTC) is a
  date (decision 0047).
- **Result change: `walk_forward` refuses an asset return below -100%**, naming the asset, the bar, and the date.
  Such a return means a price crossed zero (crude oil in April 2020) or a mistyped value; before, the run booked
  it and could end with a negative NAV, with no warning. The served analytics tools already refused it. Model an
  instrument whose price can be negative by its P&L in money (SC-12).

### Added

- **Declared return units:** `units.toml` in a datasets folder, `qaos data units` and `qaos data add --units`,
  `units=` on `DirectoryDatasetStore`, `MemoryDatasetStore` (and `put`), and `SqlDatasetStore`, `units` in a mapping
  file, `Dataset.as_returns`, `ReturnUnitsError`, and the `Returns` and `ReturnsSeries` markers for firm tools.
- **[The input contract](docs/input-contract.md):** every rule a dataset must meet, and what each refuses.
- **The census's 20 scenarios** (`examples/mock-funds/census/census_scenarios.py`, `scenarios.toml`): ten market
  scenarios (a 2008 drawdown, a flash crash, a real +400% bar, an exchange halt, a money-market and a crypto
  scale, a short history, and more) and ten delivery scenarios (an Excel export, pandas' timestamps, `#N/A`
  blanks, a newest-first or truncated file, a European export, and more), each at every census fund.
  `census_eval.py --scenarios all` judges them: a market scenario against the changed market's known answers,
  a delivery scenario against the same run without it.
- **Brackwater's ten market scenarios** (`examples/mock-funds/brackwater/facility/warehouse/brackwater_scenarios.py`):
  every parity check with the legacy model runs under nine of them by default; under crude at -37.63 the rebuild
  must refuse.
### Fixed

- **A firm hub cloned on Windows refused its own snapshot.** Git converted the published files' line
  endings on checkout, so their sha256 no longer matched `snapshot.json`. The firm-hub template now
  ships a `.gitattributes` in `server/data` that keeps the bytes as published.

## [1.3.2] - 2026-12-27

### For firms

1.3.2 closes two of the three limits the 1.3.1 adoption tutorial listed, and makes a portfolio leaf run exactly as its
strategy's walk runs alone. Before you upgrade from 1.3.1:

- **Result change: a declared delisting on the run's last bar is written off.** With `walk_forward(listed=)`, an
  instrument listed once and not listed on the last bar is written off at `delisting_return` on that bar, even when its
  price stops only there (BA-140). Before, it earned 0 and was not forced out, so a run ending on a delisting day
  understated the loss. Without `listed`, a price missing only on the last bar is still a late report. In a hub from
  1.3.1, `tests/test_contract_bars.py`'s tripwire `test_delisting_on_the_last_bar_is_not_written_off` now fails, as it
  was written to: replace it with the template's `test_delisting_on_the_last_bar_is_written_off`.
- **Portfolio leaves take a `closed` mask per bar and instrument** (BA-141), as `walk_forward` does; the leaf is closed
  to its parent only on a bar every instrument is. Before, it was refused. Instruments on different calendars no
  longer need their own leaves.
- **`PortfolioLeaf.delisting_return`, and NaN returns where a leaf's instrument is not listed** (BA-142): a leaf with
  `listed` may leave an unlisted bar's return NaN, as `walk_forward` takes it, and a position held into the delisting
  earns `delisting_return` once (default -30%) and is written off at no cost. A leaf's NAV now equals `Store.walk`'s
  with the same inputs (measured: 0.0). Before, an unlisted return had to be 0, and the leaf paid a trading cost to
  leave a delisted instrument that its walk wrote off.
- **Firm-hub template** (agent-tool): `config/warehouse.toml` takes `[connection] session_sql`, run on every new
  connection, so connecting Oracle (schema, date format) edits only the config (BA-143); an unknown `[connection]`
  key is refused. `sim/portfolio.py` gives each leaf the walk's masks, NaN returns, and `delisting_return = 0.0`, and a
  test checks each example leaf against its walk.
- **`qaos hub qualify` and `qaos hub check` print progress:** a line as each step finishes (`hub · pytest ok (99 s)`,
  `qualify · generate-hub ok (70 s)`), so a run of several minutes no longer looks hung. The summary table and the
  manifest are unchanged. `qaos hub upgrade` to a commit links the commit, not a release page that does not exist
  (BA-144).
- **Templates:** agent-tool 2.4.0, quant-apps 3.1.2, quant-baseline 5.0.6, quant-data 1.0.7, and quant-strategies
  2.1.2 install 1.3.2 by default.
- **Still open:** a closed bar's return must be 0, so a non-USD instrument's FX move on its own market's holiday cannot
  be declared closed; carried closes without holidays remain the way (1.3.1 tutorial, step 2). Changing the zero rule
  of decision 0046 waits for 1.4.

### Changed

- `walk_forward(listed=)` writes off a declared delisting on the last bar (BA-140).
- `PortfolioLeaf.closed` takes one flag per bar or one per bar and asset; `PortfolioLeaf.delisting_return` is new, and
  an unlisted bar's return may be NaN (BA-141, BA-142).

## [1.3.1] - 2026-12-27

### For firms

1.3.1 makes adopting the platform shorter: a hub that runs on its first day, one command group to create and keep it,
and fixes for the traps the 1.3.0 adoption tutorial had to warn about. Results do not change, except where noted.
Before you upgrade from 1.3.0:

- **`qaos hub`:** `qaos hub new NAME --prefix bw` creates a firm hub (no answers file left behind); inside it,
  `qaos hub add data-quality` adds `bw-data` and joins it to the workspace; `qaos hub check` runs every check of the
  hub and its members; `qaos hub upgrade v1.3.2` moves the one pin and relocks; `qaos hub qualify v1.3.2` installs a
  release in a clean home, generates a hub and a joined project, checks them untouched, and writes a manifest.
- **The firm-hub template runs on day one** (agent-tool 2.3.0): a SQL warehouse reader whose datasets are declared in
  `config/warehouse.toml` (SQLite, Oracle, PostgreSQL, SQL Server through Quant Toolbox), with `listed` and `closed`
  built from the instrument master and the holiday calendar; a demo warehouse (`bw demo`); example trend and carry
  strategies (the carry one reads a warehouse series through a builder); a portfolio in `config/portfolios/`; and one
  command for developers and analysts: `bw data`, `bw backtest`, `bw debug NAME DATE [--pdb]`, `bw contract`,
  `bw portfolio`, `bw publish`. Tests run on the demo, or on a test snapshot of your warehouse
  (`BW_TEST_WAREHOUSE_URL`); parity, contract worked bars, and known answers are included, with tutorials for
  analysts, developers, and deployment in `docs/`. An existing hub is not changed: generate a new one and move your
  code in, or copy the parts you want.
- **`Store.walk(name, returns, ...)`** walks a strategy with the store's own inputs (its builder's panels and its
  series) and any of `walk_forward`'s options. `walk_forward(store=)` still only checks identity; the 1.3.0 tutorial's
  "`store=` checks, it does not supply" trap is gone if you call `Store.walk`.
- **Portfolio leaves get the store's inputs:** a `PortfolioLeaf` that gives neither `extra` nor `series` gets the
  store's builder panels and series, as `Store.walk` does. Before, such a leaf failed. `PortfolioLeaf.listed` (bars by
  assets) tells the leaf's rule which instruments exist. A leaf `closed` given per asset is refused with a message
  (it is one flag per bar), not a numpy error.
- **`walk_forward(delisting_return=)`** passes the return booked on a delisting to the backtest (default -30%, as
  before); use 0.0 when the delisting price is already in the returns, as for an expiring future.
- **Result change: the drifted book drops an instrument once it is not listed.** With `listed=`, `History.drifted`
  holds nothing of an instrument after its last listed bar. Before, it kept a ghost weight, and a rule trading bands
  against `drifted` saw a position the backtest no longer held. Rules that ignore `drifted` are unchanged.
- **The contract runs as many instruments as a per-instrument series has.** `Store.contract` level 1 generated 12
  instruments whatever the width of the store's series, so a builder reading a per-instrument series failed with a
  broadcast error.
- **Templates:** agent-tool 2.3.0, quant-apps 3.1.1, quant-baseline 5.0.5, quant-data 1.0.6, and quant-strategies
  2.1.1 install 1.3.1 by default.

## [1.3.0] - 2026-12-25

### For firms

1.3.0 runs a portfolio of strategies (decision 0045) and says what a strategy may trade and what its contract proves
(decision 0046). Defaults keep every result, with one exception: the contract now refuses a wrong declared warm-up.
Before you upgrade from 1.2.x:

- **A portfolio as data:** `quant_strategies.run_portfolio(PortfolioTree(...), store=STORE)` walks each leaf through
  your store and holds children at weights of their NAV, keeping every node's targets, books, valuation (NAV and P&L by
  source, adding up to the return), and events apart. Leaves may run on their own market's dates and split price from
  FX with `local_returns`, `fx_returns`, and the `fixing` name. Replace a hand-built parent loop with it.
- **Closed and delisted bars are declared, never inferred:** pass `walk_forward(closed=, listed=)` (and
  `run_backtest(closed=)`) when your data has holidays, halts, or delistings. Once you pass either mask, a NaN return on
  a listed, open bar is refused, naming the bar and asset; without them nothing changes.
- **The contract's levels:** `Store.contract(name)` runs levels 1 and 2 (mechanics, then the exact series the store
  declares); `assert_strategy_contract` alone is level 1. Level 3, economics, stays your known-answer tests. Generated
  `test_contract.py` files and `strategies check` use `Store.contract` (exit 3 when a declared input is unavailable).
  **Check your warm-ups:** a strategy whose first weighted bar is not its declared `warmup` now fails, naming the bar;
  correct the `warmup`.
- **Joining a hub:** `qaos app new` inside a firm-hub offers to add the project to the hub's workspace and drop its own
  pins (`--join-hub` in scripts); the hub root now also pins `quant-toolbox` from the same release.
- **Performance report books:** `books = [...]` in the generated report's `config.toml` chooses the book columns and
  their order (quant-apps).
- **New Quant Toolbox names:** `fetch_rows(dates=)` and `SqlDataset(dates=)` (no `detect_types` on SQLite),
  `SessionCalendar` calendars for a dataset, `pivot_long(line=)`, `inverse_vol_weights(missing="nan")`,
  `link_carino_share`, and `OptionLeg(strike_scale=)`. **`option_payoff` now refuses a strike more than 20 times from
  the spot**, which was a unit error; set `strike_scale` if your strikes are quoted in other units.
- **Splits:** an unadjusted split is warned about from 35 robust standard deviations, not 40, so check new warnings for
  real unadjusted prices.
- **Templates:** agent-tool 2.2.0, quant-apps 3.1.0, quant-baseline 5.0.4, quant-data 1.0.5, and quant-strategies 2.1.0
  install 1.3.0 by default.
- **Upgrade:** in a hub, change the one `rev` to `v1.3.0` and run `uv lock`; in separate projects bump the `rev` of
  `quant-agent-os` and `quant-toolbox` in each. Then run the tests, including the contract.

### Added

- **`link_carino_share` (1.3.0):** one leaf's linked share on the total's Carino coefficients, so leaves add up to the total.
- **`OptionLeg(strike_scale=)` (1.3.0):** a strike in other units than the spot is scaled, and `option_payoff` refuses one more than 20 times from the spot. Legs within that factor are unchanged.
- **`inverse_vol_weights(missing="nan")` (1.3.0):** a book with an unknown variance can be left unsized, not sized by the known assets. The default is unchanged.
- **Quant Toolbox SQL additions (1.3.0):** `fetch_rows(dates=)` and `SqlDataset(dates=)` read named columns as dates
  (no `detect_types` needed on SQLite), a `SqlDataset` calendar may be a `SessionCalendar`, and `pivot_long(line=)`
  names the source lines of a repeated pair. Without them, results are unchanged.
- **The performance report chooses its books (1.3.0):** `books = ["total", "fx"]` in the generated report's
  `config.toml` makes only those columns books, in that order; a name the file lacks is refused naming its columns.
  Left unset, every column that is not a benchmark is a book, as before. `reconcile` follows the same choice.
- **A portfolio's second slice (1.3.0, decision 0045):** a leaf may carry its market's `dates` and a parent runs on
  the union of its children's, carrying a child's NAV (only its cash accrues) on a session it lacks and waiting to
  rebalance it. A leaf may carry the firm's `local_returns` and `fx_returns`, so its price source splits into `price`
  and `fx`. A leaf's assets may be pairs or spreads. `PortfolioLeaf` gains `local_returns`, `fx_returns`, and `fixing` (the firm's name for the fixing, required with `fx_returns` and kept in the run's per-leaf record and fingerprint).
- **`History.closed`, `History.listed`, `History.tradable`, and `walk_forward(closed=, listed=)` (1.3.0, decision
  0046):** two facts a firm declares and the platform never infers from a missing value. `closed` (bars by assets):
  the asset cannot trade at this close but exists (a holiday, a halt). `listed`: the instrument exists; a delisting
  shows at the first bar after the last listed one. A rule sees both, cut at its bar, and `tradable` is
  `listed & ~closed`. Passing neither mask keeps every result. Passing either is explicit mode, where the other
  defaults strict and a NaN return on a listed, open bar is refused, naming the bar and asset. A closed bar's return
  is 0 or NaN (both are 0), as in `run_backtest`, and `prices_from_returns(closed=)` carries its price forward
  (Quant Toolbox).
- **The contract's three levels, and `Store.contract(name)` (1.3.0, decision 0046):** `assert_strategy_contract`
  claims only what it checks and returns a `ContractResult` saying so. Level 1 (mechanics, on generated data) runs on
  a walk of `warmup + 252` rows (a 1,008-bar warm-up is now checked, BA-85) with declared closed bars and one
  delisting, and checks structure, determinism, look-ahead, costs only cost, limits, the warm-up, the delisting rule
  against `listed` (from the bar after the first unlisted one, as the contract before checked, so a rule with a one-bar
  signal lag still passes), and a closed bar held through (not exited). The edge check runs with named series too, resampled
  by blocks of 21 bars, and refuses only when 40 independent walks are more than 3 standard errors from zero and a second
  40 agree in sign and size (a fixed batch fails by chance about one time in 500, BA-122), and its failure says what it cannot prove (BA-112). Level 2: `Store.contract(name)` runs
  look-ahead, determinism, limits, and warm-up on the exact series the store declares (BA-96); a series may be a
  function of no arguments, and one that raises is `InputUnavailableError` ("level 2 not run: input X unavailable"),
  never a pass. The pack's `strategies check` uses it, with exit code 3 for an unavailable input. Every failure
  starts `level N (<name>), <property>:`. Level 3, economics, is the firm's own known-answer tests.
- **`quant_strategies.run_portfolio`, `PortfolioTree`, `PortfolioLeaf`, `PortfolioParent`, `PortfolioRun`, and
  `PortfolioLeafRecord` (1.3.0, decision 0045):** a portfolio as data, run through a store: each leaf is walked with
  `walk_forward(store=)`, parents hold children at weights of their NAV, and every node's targets, books, valuation,
  and events are kept apart. `walk_forward(closed=)` marks closed bars: a trade due there waits for the next open
  close. A leaf's record keeps its `walk_forward` warnings. Defaults keep every result.
- **A project made inside a hub can join it (1.3.0).** `qaos app new` inside a firm-hub offers to add the new project
  to the hub's workspace `members` and drop its own `quant-agent-os` and `quant-toolbox` pins, so the hub's one pin applies. The firm-hub root now carries a
  `quant-toolbox` source from the same release (a hub made earlier gets it when a project joins). It is opt-in:
  a terminal sees the exact change and is asked (default No); scripts pass `--join-hub` (`--no-join-hub` stays
  standalone, as does no flag). Both files are written atomically; nothing else in them changes.

### Changed

- **The contract refuses a wrong declared warm-up (1.3.0):** the first bar with a nonzero weight must equal the
  strategy's `warmup`; a rule that gives zeros until it has more history than it declared is refused, naming the
  first weighted bar. A strategy that passed before still passes unless its warm-up was wrong. Failure messages now
  start with the level and property, and the contract's look-ahead cuts fall after the warm-up.
- The census has a machine-readable expected outcome for every call (`examples/mock-funds/census/expected.toml`) and an
  evaluator, `census_eval.py`, that fails on any refusal or figure difference it does not classify, over one seed or
  many. Examples and tests only; no platform change.

### Fixed

- **An unadjusted split is named on every seed (1.3.0):** a return the size of a split (2-, 3-, 4-, 5- or 10-for-1, or the
  reverse), within the existing tolerance, is named from 35 robust standard deviations out, not 40. On the 100-seed
  census, an unadjusted 2-for-1 on a 1.25%-noise asset sat 39 to 40 deviations out, so 5 seeds got a volatility off by
  up to 0.3% with no warning; they now name the bar.

## [1.2.1] - 2026-12-25

### For firms

1.2.1 is a patch: fixes and guards only, with no change to any public signature and no change of result. Before you
upgrade from 1.2.0:

- **SQLite tests stop warning about dates.** `fetch_rows` binds a `date` or `datetime` as a typed bind, so sqlite3's
  deprecated adapters are no longer used. SQLite gets the same text as before, so no query returns other rows. On
  Oracle a date bind is a DATE or TIMESTAMP, not text that depends on `NLS_DATE_FORMAT` (inferred, not run against a
  server). If a SQLite timestamp column compares wrongly, bind a `datetime`, not a `date` (BA-73, in part).
- **Parity reports say "candidate pattern",** not "cause": the evidence is the same, and when several patterns fit, the
  report says none is established.
- **Templates:** agent-tool 2.1.1, quant-apps 3.0.4, quant-baseline 5.0.3, quant-data 1.0.4, and quant-strategies 2.0.3
  install 1.2.1 by default, and a project with a long name passes its own lint.
- **Upgrade:** in a hub generated by 1.2.0, change the one `rev` to `v1.2.1` and run `uv lock`. In separate projects,
  bump the `rev` of `quant-agent-os` and `quant-toolbox` in each one. Then run the tests.

### Fixed

- **Date binds on SQL (BA-73, in part):** `quant_toolbox.data.sql.fetch_rows` binds a `date` or `datetime` (alone or in a
  list) as a typed bind, so SQLite no longer goes through sqlite3's deprecated default adapters (no
  `DeprecationWarning`) and Oracle gets a DATE or TIMESTAMP, not text. Results are unchanged: SQLite gets the text the
  old adapters made. The stored text still decides comparisons: bind a `date` for `YYYY-MM-DD` columns and a
  `datetime` for `YYYY-MM-DD HH:MM:SS` columns. Choosing per column is 1.3's `dates=` work.
- **Parity text:** `assert_parity` and `parity_report` call what a difference fits a *candidate pattern*, with the share
  of the column's cells it explains, not a cause; when several fit they say none is established, and when none fits
  they say no candidate pattern explains it. Wording only; `StageParity.causes` keeps its name and type.
- Projects generated with long names pass their own `ruff check` and `ruff format --check`: imports, docstrings, and
  calls that embed the name wrap (agent-tool 32-character names; the other packs tested to 56). A firm-hub's default
  prefix is cut to its 12-character limit.

### Added

- Opt-in test `QAOS_FIRM_HUB_DOCKER=1` builds `agent-tool/firm-hub`'s `server/Dockerfile`; a contract test checks that no
  pack file is ignored by git.

## [1.2.0] - 2026-12-24

### For firms

1.2.0 adds what the second Brackwater round needed: its data in Oracle, and three more strategy families (a multi-speed
trend book, a positioning commodity trend in tiers, and hedged equity books replayed from holdings). It only adds; no
result changes. Before you upgrade from 1.1.2:

- **Your hub can be generated:** `qaos app new agent-tool/firm-hub NAME` creates a firm's whole hub: one package
  (`core`, `strategies`, `sim`) plus its server as the only other project, with the import rule as one test. Plain
  `uv sync` installs it all, and there is one quant-agent-os pin. An existing hub keeps working as it is.
- **`examples/firm-tools` is gone.** If you copied it, nothing changes for you; new firms generate `agent-tool/firm-server`
  or `agent-tool/firm-hub` instead.
- **Reading Oracle:** `quant_toolbox.data.sql.connect(url, session_sql=[...])` sets the session (schema, NLS formats) on
  every connection, and `read_sql_datasets` reads your `[datasets.ID]` TOML. A repeated pair now names its rows.
- **Strategies with non-price inputs:** give the inputs to `Store(..., series=...)` and declare the builder with a
  `BuilderInput` parameter; the contract test then perturbs the inputs too. Only strategies whose builder reads series are
  held to their rows; families on different calendars use a store each. Add `store=STORE` to your own `walk_forward`
  calls so a simulation cannot run settings the store does not serve (`UnregisteredStrategyError`).
- **New Quant Toolbox names** (`quant_toolbox.signals`, the risk caps, option payoffs, `research.zscore_by_group`) can
  replace firm code; nothing existing changed.
- **Parity:** replace your own stage-by-stage comparison with `quant_toolbox.testing.assert_parity`; a failure now
  says where the first difference is and whether it is a scale, sign, lag, or offset.
- **Keys:** `qaos keys list` and `qaos keys revoke ID --reason TEXT` replace hand edits of the keys file.
- **Templates:** agent-tool 2.1.0 (new `firm-hub` profile), quant-apps 3.0.3, quant-baseline 5.0.2, quant-data 1.0.3,
  and quant-strategies 2.0.2 install 1.2.0 by default.

### Added

- **Parity diagnostics for a firm moving a model:** `quant_toolbox.testing.assert_parity(stages, reference)` compares
  a rebuild with the legacy model's saved run stage by stage (signal, target, weights, P&L), with a relative tolerance
  by default and a `Tolerance` per stage when one needs its own. When a stage differs it names the first differing row
  and column with both values, the largest absolute and relative gaps, the rows around it, and what the difference
  looks like (a constant scale, a sign flip, a lag of one row, an offset), as `qf.compare` diagnoses it.
  `parity_report` gives the same without raising, and `assert_same_events` compares trades as sets (findings BA-44 and
  BA-101; the adoption review's request for diagnostic parity).
- **`scripts/qualify_release.py`:** before a tag, installs the release in a clean home and uv cache as a firm does,
  generates every built-in profile (the firm hub included) and the bundled library with `qaos app new --defaults`,
  runs each project's own checks untouched, checks that every quant-agent-os pin names the release, and writes a
  manifest (version, Python, OS, packs, pins, lock hashes, times). The first Brackwater round's BA-01, a released pack
  whose project failed its own checks, is what it catches. Opt-in: it needs the network.
- **`qaos keys list` and `qaos keys revoke ID --reason TEXT`** (BA-59). List shows each key's id (the first 12
  characters of its hash), status, principal, scopes, groups, expiry, and creation time; disabled keys need `--all`,
  and key material is never shown. Revoke disables one key, keeps its entry, and records when and why; a running
  server stops accepting it at its next request. Each new key and each revocation appends a line to
  `api-keys.audit.jsonl` beside the keys file. New entries record `created`; older ones list as "unknown".
- **Quant Toolbox signal building blocks, for the trend, carry, positioning, and hedged-equity families**: a new
  `quant_toolbox.signals` subpackage (exponential means and kernels, a crossover signal in analytic standard errors,
  an exponentially weighted z-score, a bounded response, stochastic ranges, hysteresis bands, a hold state machine with
  a minimum hold, and one bar of drift); in `quant_toolbox.risk`, inverse-volatility weights, volatility-target scales,
  ex-ante volatility caps, historical VaR with caps (also per group), and option payoffs. Each is numpy only and states
  its convention and its NaN handling. See `packages/quant-toolbox/CHANGELOG.md`.
- **Strategy builders may read named series (BA-30)**: a builder whose one parameter is annotated `BuilderInput`
  receives the prices, the dates, the assets, and the store's `series` (named panels aligned to the price rows, such as
  a cash rate), and a rule reads them through `history.series`. Builders that take the prices alone are unchanged. The
  contract moves the series after each cut, so a look-ahead through one is refused.
- **A simulation cannot run settings its store does not serve (BA-58)**: `Store.check(strategy)` raises
  `UnregisteredStrategyError` when the store holds the strategy's name with another version or other parameters,
  naming each difference, and `walk_forward(..., store=STORE)` checks first. Nothing changes unless a store is passed.
  Firms that walk strategies themselves add `store=STORE`.
- **A store's series bind only the strategies that read them (BA-110)**: a strategy whose builder takes the prices
  alone runs on returns of any length in a store that holds series; families on different calendars use a store each.
- **`quant_toolbox.research.zscore_by_group`**: a z-score within each group in a bar, such as an asset class (BA-114).
- **`qaos app new agent-tool/firm-hub <name>`** generates a firm's quant hub as one package (`<prefix>.core` reads the
  warehouse, `<prefix>.strategies` holds the strategy store with one example family, `<prefix>.sim` is a simulation)
  and the server as the only other project, a workspace member. It has one lock file, one quant-agent-os pin, plain
  `uv sync` (no `--all-packages`), one import-rule test, and a Dockerfile for the server (agent-tool 2.1.0).
- **Reading a firm's Oracle database** (findings BA-74, BA-76, BA-77 of the second Brackwater round, whose data
  lives in Oracle): `data.sql.connect(..., session_sql=[...])` runs statements on every new connection (Oracle's
  `ALTER SESSION SET CURRENT_SCHEMA` and `NLS_DATE_FORMAT`, PostgreSQL's `search_path`);
  `data.sql.read_sql_datasets(path)` reads `[datasets.ID]` tables of a TOML file into `SqlDataset`s, refusing an
  unknown key; and `pivot_long`'s refusal of a repeated pair names the result rows that repeat it.

### Removed

- **`examples/firm-tools` is removed.** A firm's code lives in its own repository: generate its server with
  `qaos app new agent-tool/firm-server NAME` (or its whole hub with `agent-tool/firm-hub`, from 1.2.0). The
  deployment guide, section 8, says how. What the example proved is kept as a test fixture in
  `tests/fixtures/firm_tools`, not an example to copy.

## [1.1.2] - 2026-12-23

### For firms

1.1.2 fixes what the first customer round found
([examples/mock-funds/brackwater/adoption](examples/mock-funds/brackwater/adoption/README.md)). Before you upgrade from
1.1.0:

- **Backtests with costs give slightly different numbers.** The book now drifts by its net return, so costs are paid
  from it (BA-40). Expect differences of about 1e-4 of cost-bearing sums, and a fully invested book a little above
  one after a costly bar. A project's own known-answer tests that charge costs move by the same amount; nothing with
  no costs changes. Net returns rebuilt at another cost rate from a run's gross and turnover are now first order.
- **A strategy that keeps its book passes the contract** (BA-31): if you marked such a strategy's contract test as an
  expected failure, remove the mark.
- **New:** `quant_toolbox.data.model.load_long` reads a long vendor file to a wide table (BA-23), the one new name.
- **Warnings, not refusals:** `ewma_covariance` names the missing returns it reads as zero (BA-21), and the App Factory
  names a placeholder author from `factory.toml` (BA-02). Set yours with `qaos app settings set identity.author "NAME"`.
- **Templates:** agent-tool 2.0.1, quant-apps 3.0.2, quant-baseline 5.0.1, quant-data 1.0.2, and quant-strategies 2.0.1
  install 1.1.2 by default, and a bare `uv run mypy` checks each generated project. A project you already generated can
  add `files = ["<package>", "tests"]` under `[tool.mypy]`. On the hub, a strategy store is served only with `-c serve`.
- **Upgrade:** bump the `rev` of `quant-agent-os` and `quant-toolbox` to `v1.1.2` in each project, `uv lock`, and run
  each project's tests.

### Added

- **Quant Toolbox: `data.model.load_long` reads a long CSV file to a wide table** (finding BA-23 of the first customer round,
  `examples/mock-funds/brackwater/adoption`). Vendor deliveries are long (one row per date, name, and value);
  `load_csv` reads only wide files, and `to_wide` pivots only columns already in memory. `load_long(path, *, date,
  names, value, where, date_format)` reads the file and gives `to_wide`'s table: `where` picks one source or field
  (compared as text), a blank or absent value is NaN, never 0, and two rows for one date and name are refused naming
  both lines. Source precedence, corrections, and calendars stay a firm's rules. A new name only (a patch may add
  Quant Toolbox names, decision 0035); nothing else changes.

### Fixed

- **The backtest's book drifts by its net return: costs are paid from the book** (finding BA-40 of the first
  customer round, `examples/mock-funds/brackwater/adoption`). Between trades `research.run_backtest` divided each
  position by the book's gross growth, as though the bar's trading and holding costs were never paid from it, so the
  drifted weights, and the next trade sized on them, were slightly off after every costly bar. A position's weight is
  now its value over the book's value after the bar's costs, which `test_toolbox_backtest_ledger.py` checks against a
  ledger kept in money (to 1e-13). `walk_forward` and `History.drifted` drift the same way. **Results change for every
  backtest with a non-zero cost** (by about 1e-4 of the cost-bearing sums on the toolbox's known cases, and up to 9e-6
  of NAV over two years on the first customer's portfolio); a backtest with no costs is bit for bit unchanged. Because
  costs now move the book, a net return rebuilt at another cost rate from a run's gross and turnover (`selection_report`'s
  cost multiple, `cost_drag`'s break-even, per-asset rates summed) is exact at the run's own rate and first order at
  another (measured: 1e-7 a bar at double the cost). The tutorials' quoted backtest rows, the census Sharpe ratios, and
  the benchmark baseline are re-recorded with it, and `quant-apps` 3.0.2 relaxes its strategy-backtest known-answer
  tests to the same first-order and drift tolerances. **For firms:** a project generated from `quant-apps` 3.0.x
  whose own known-answer tests charge costs will see them move by this fix when it upgrades.

- **`assert_strategy_contract` accepts a rule that returns `None` to keep its drifted book** (finding BA-31 of
  the first customer round, `examples/mock-funds/brackwater/adoption`). 1.1.0 let a rule return `None`
  for no trade, and `walk_forward` records no decision at such a bar, but the contract still asked for weights at
  every bar after the warmup, so a rule that holds its book in a tracking-error band could never pass it. A `None`
  bar is now a kept book. The rule must still give weights at its first bar after the warmup (it has no book to
  keep before), every weight it returns is still checked for shape and finiteness, and every other check is
  unchanged. A rule that returns weights at every bar is checked exactly as before. The deprecated copy in
  `quant_toolbox.testing` is unchanged: its protocol predates `None`.

- **Quant Toolbox's weekly period ends keep a series' last week when it ends on a Friday** (BA-20 of the first customer
  round, `examples/mock-funds/brackwater/adoption`). See `packages/quant-toolbox/CHANGELOG.md`.

- **`risk.ewma_covariance` says when it reads a missing return as zero** (finding BA-21 of the first customer
  round, `examples/mock-funds/brackwater/adoption`). A missing or infinite return counted as 0 (a flat day in the
  EWMA half of a blend) with no message. The documented convention stays, so no result changes, and a
  `UserWarning` now names how many returns were read so; `sample_covariance` still refuses them.

- **Quant Toolbox's covariance functions accept `periods_per_year` as a number** (BA-27 of the first customer round,
  `examples/mock-funds/brackwater/adoption`): five-day annualising at `252 / 5` passes a strict type check. See
  `packages/quant-toolbox/CHANGELOG.md`.

- **`quant-apps` 3.0.1: a strategy-backtest project passes its own `ruff check` as generated.** 3.0.0 imported
  `quant_strategies` after `quant_toolbox` in three files, so the hub's lifecycle check failed it on import order
  (I001). Nothing else changed. A project generated from 3.0.0 can run `uv run ruff check --fix .` once.
  `tests/factory/test_quant_apps.py` now lints every application as generated.

- **The App Factory names the docs' placeholder author instead of writing it silently** (BA-02 of the first
  customer round, `examples/mock-funds/brackwater/adoption`). A `factory.toml` identity of `Ada Lovelace` (or `Your
  Name`) reached every generated `pyproject.toml` with no word. The plan's reasons and the create report now say so,
  naming `qaos app settings set identity.author "NAME"`; nothing is refused, so a `factory.toml` that copied the docs
  keeps working. The docs' example is now `Jane Analyst`.

- **A restatement names the postings it dropped** (BA-13 of the first customer round, `examples/mock-funds/brackwater/adoption`).
  A long delivery's repeated (date, id) keeps the last posting; the `restated` finding said how many ids, not which. It now
  names them (quant-data pack 1.0.2; Quant Toolbox's restated attrs gain `names`). Nothing kept or compared changes.

- **A sparse long source is read when its columns are named** (BA-17 of the first customer round): a `shape = "long"` source
  with one revision per instrument (no repeated id) was refused with "the id column has no repeated value", so a firm dropped
  the source. Quant Toolbox now reads a named id as the id (`qf.to_wide`, `qf.shape`); the automatic reading is unchanged.

- **Every generated project's bare `uv run mypy` checks the project** (BA-19 and BA-35 of the first customer round,
  `examples/mock-funds/brackwater/adoption`). The templates' `[tool.mypy]` named no files, so a bare run refused with
  "Missing target" and checked nothing; each now names the package and the tests, as its lifecycle check does. All five
  packs change (quant-data, quant-strategies, quant-apps, agent-tool, quant-baseline); a project already generated can
  add `files = ["<package>", "tests"]` under `[tool.mypy]`.

- **The hub's strategy store is served only with `-c serve`** (BA-03 of the first customer round): pytemplate-uv cannot
  make a component both default and optional, so `qaos app new strategy-store` (serve on, as documented) and the hub
  listing (serve off unless asked) differ. The mirror's README now gives the command with `-c serve`.

## [1.1.0] - 2026-12-22

### For firms

What a firm with qaos deployed needs to know before it upgrades from 1.0.x ([decision 0044](docs/decisions/0044-what-a-firm-owns.md)):

- **Nothing you own has to change.** Your server, your tools, your files, and the projects you generated keep
  working on 1.1.0: bump the pin in `uv.lock`, run each project's tests, and ship.
- **Deprecated, removed in 2.0:** the strategy protocol moved from `quant_toolbox.strategies` (and
  `quant_toolbox.testing.assert_strategy_contract`) to [Quant Strategies](docs/products/quant-strategies.md),
  `quant_strategies`. The old imports still work, with a `DeprecationWarning`; move them when convenient.
- **New starting points, not updates:** `quant-strategies` 2.0.0, `agent-tool` 2.0.0, `quant-apps` 3.0.0, and
  `quant-baseline` 5.0.0 change what *new* projects get (generated tools register with `FirmApp` and export
  `app`; a strategy store's serving is the platform's `strategy_store`). A project you already generated is not
  changed; each entry below says how to move one by hand, if you want to.
- **New:** `agent-tool/firm-server` generates the firm's one server that lists its apps. An application's app reads its own
  `config.toml` from the working directory, or the file its `<PACKAGE>_CONFIG` variable names: set that variable
  for the server's process when it lists an application.

### Added

- **A strategy can hold its drifted book, and `walk_forward` takes cash, financing, and holding costs** (1.1
  plan, step 9b, items B1 and B2; findings BW-8, BW-10, BW-13): a rule may return `None` for no trade, so the
  book it holds drifts with prices and is not traded back to its target. `History.drifted` gives that book at the
  close the rule is called on, after the drift and before any trade, so a tracking-error band can be written in
  the rule. Limits are checked only on the weights a rule returns, and `StrategyResult.decisions` records only the
  trades. `walk_forward` also takes `cash_return`, `funded`, `financing_spread`, `holding_bps`, and
  `periods_per_year`, and passes them to `run_backtest`. They are off by default, so every existing result is
  unchanged; with `cash_return` the book drifts by the cash it earns, as the backtest does.

- **A mapping can be checked before it is served** (1.1 plan, step 7, the C6 rehearsal): `open_platform(datasets=...)`
  serves another store, such as `MappedDatasetStore(load_mapping(path))`, so `check_dataset` reads a mapped
  dataset from Python. From your data to a first result now shows `check_dataset` and says what `as_of` does
  (it marks stale data; it does not cut the series). The configuration reference says the standard tables are
  long, with a pandas `melt` example, lists each table's required columns, and says what `as_of` is for a file
  that is never revised.

- **A mapping entry can serve one dataset per value, and a cold listing answers in time** (1.1 plan, step 5;
  1.0.4's leftovers): `[datasets."weights_{book}"]` with `each = { book = ["GQ", "LCC"] }` serves
  `weights_gq` and `weights_lcc`, the value lower case in the id and as written elsewhere; Corvane's two
  mapping files are 42 lines shorter each. `list_datasets` reads datasets for at most 5 s and lists the rest
  by id in `unread`, with a warning naming how to read them.

- **The generated applications check their data with Quant Toolbox's quality checks** (1.1 plan, step 6): performance-report, fund-dashboard, risk-monitor, strategy-backtest, alpha-research, and quant-lab run `quant_toolbox.quality.run_checks` once on the data they read, and report the findings with their other data notes or warnings, ten shown and a count. A finding is a warning and never stops a run. No new dependency; pandas and `quality.frame` are not used.

- **strategy-backtest runs a firm's `Strategy`** (1.1 plan, step 6; [decision 0043](docs/decisions/0043-a-strategy-protocol.md)):
  a Quant Toolbox `Strategy` in `firm/rules.py`'s `STRATEGIES`, named by `exposure`, runs through `walk_forward`
  at the application's rebalance schedule, lag, and costs, so it sees only the history up to each rebalance bar;
  the results carry its `spec_hash`, the identity a study counts. Array-function rules in `RULES` work as before.

- **Loop 1, onboarding a dataset** (1.1 plan, step 3, H2 and H5): the read-only tool `check_dataset` scans a
  served dataset, drafts quality rules (structural fixes on; each semantic or lossy fix proposed with its
  evidence and left off), and with `rules` dry-runs them on a copy behind a gate: the targeted findings gone,
  no new finding, every changed cell listed, and the rows reconciled. It shows at most 20 findings and changed
  cells. A mapping dataset's `quality` key names saved rules that the mapped store applies on every read; the
  source never changes, a bad rules file refuses the mapping, and a failing rule refuses the dataset. The
  `quant-onboarding` skill teaches the loop. Every wide quality scenario is checked through the tool; those
  planted outside the table (a calendar, an as-of date, a second source, lifetimes) are listed with the reason.

- **A mapping reads day-first and other date forms, and serves weights** (1.1 plan, step 3; census findings R-4,
  R-5): a table part's `date_format` (a `strptime` format such as `"%d/%m/%Y"`) reads its dates, and a date
  that does not match is refused with its row; a format that does not read a whole date back is refused when
  the file is loaded. Quant Toolbox's standard tables gain `weights` (`instrument`, `weight`, and optional
  `portfolio` and `date`), so a fund's weights column is served and read through `weights_ref`. A table's key
  is checked over the key columns it has.

- **`qaos connect claude-desktop`** configures Claude Desktop. It prints the entry, and with `--write` merges
  the `quant-agent-os` server into Desktop's own `claude_desktop_config.json` (macOS and Windows), keeping
  Desktop's other settings and servers, copying the previous file to `.bak`, and writing atomically. The entry
  always names `QUANT_AGENT_OS_HOME` as an absolute path. `--project` is refused for it, and `--write` is
  refused where Desktop does not run. `qaos connect claude` is unchanged.

- **A firm's strategies in studies** (1.1 plan, step 5c; [decision 0043](docs/decisions/0043-a-strategy-protocol.md),
  now accepted): a function registered with `FirmApp.expose` that returns Quant Toolbox's `StrategyResult` is
  a trial a study counts, with no flag. The platform adds `study`, `start`, and `end` to the tool, reads only
  that window, refuses a tagged call outside its contract (the in-sample window, the study's returns and
  signals, a lag at least the contract's), notes the per-bar series with the strategy's `spec_hash`, and
  returns a summary (totals, turnover, the hash, the conventions), never the series. `selection_report`
  counts a store's strategy and a served `run_backtest` in one *N* under one candidate identity, the hash of
  `{"name", "version", "params"}`: `run_backtest` is the strategy named by the tool at its major version, so
  the same strategy at a new version is a new candidate. Every `FirmApp` tool now notes the datasets it read,
  with their dates, so a firm tool's read of a holdout window is seen. `qaos study holdout` refuses a firm's
  candidate, which only the firm's server can run. The `quant-strategies` pack (2.0.0) serves
  `strategy_backtest` this way through `quant_strategies.strategy_store`, and the `quant-strategy` skill teaches it. Quant Toolbox's `StrategyResult`
  adds `name`, `version`, and `lag`.

- **`analyze_risk` can keep the dates a sparse asset leaves blank** (1.1 plan, step 5; finding R-21): with
  `missing="zero"`, a missing asset return counts as a flat day, so yelverton's risk uses all 1044 dates, not
  85; a warning says how many were counted and that risk is understated where they were not flat. Dropping
  the dates stays the default, and its warning now names the option.

- **The generated applications read day-first dates, weights by asset, and returns** (census 1.1b, rows P-6, P-10, P-14).
  `date_format` in config.toml (performance-report and fund-dashboard, quant-apps 2.6.0) reads every date of a CSV
  returns file with a strptime pattern such as `%d/%m/%Y`, and refuses a date that does not match, naming its line.
  risk-monitor (`positions`) and strategy-backtest (`--weights-file`, `weights_file`) accept a file of one row per
  asset (asset, weight), held at every date. strategy-backtest, alpha-research (quant-apps 2.6.0), and quant-lab
  (quant-baseline 4.3.0) take `returns = "<returns csv>"` instead of `data`, exactly one of the two, and build the
  prices with `prices_from_returns`; a file of returns given as `data` is refused, naming `returns`. Quant Toolbox
  gains `load_csv(path, date_format=...)` and `parse_dates(values, date_format=...)`.

- **A loop for `qaos legacy`** ([decision 0042](docs/decisions/0042-a-loop-for-legacy-conversion.md)): `check` runs the
  drafted contract test once and prints what changed and one next step, with the full output in a log;
  `status` reports without running; checkpoints are kept automatically and `restore` brings one back; the
  developer's decisions are `questions` that only the developer `approve`s, at a terminal, and a decision
  deleted without approval keeps the loop open. `wrap` now writes one contract test per tool. The
  `quant-legacy` skill runs the loop.

- **Studies and the selection gate** (1.1 plan, H3 and H5; [decision 0041](docs/decisions/0041-a-harness-without-a-server-loop.md)):
  `qaos study new`, `show`, and `holdout` register a study's contract in the run store, show its gate, and open its
  holdout once (the receipt is written first, so a failure still spends it). `run_backtest` and `analyze_signal`
  take optional `study`, `start`, and `end`: a tagged call must stay inside the in-sample window with a lag of at
  least the contract's, and any call with `start` or `end` reads only those rows. Every backtest keeps its per-bar
  gross returns and turnover on its record. The new read-only tool `selection_report` counts the trials from the
  records (tagged calls, and untagged ones on the study's data), and applies the gate: PSR at one trial or DSR at
  more, PBO by CSCV, positive net returns at the contract's costs and at a multiple of them, every call
  attributed, and no read of the holdout window before its receipt. The `quant-strategy` skill teaches the loop.
  The run store's schema is 6 (two new tables); an older qaos refuses a store this version upgraded.
- **The run ledger** (1.1 plan, H1; [decision 0041](docs/decisions/0041-a-harness-without-a-server-loop.md)): each
  call's record keeps the study it was tagged with, the client's trace id, and each dataset it read with its
  fingerprint, row count, and first and last date, so a study's trials can be counted from the records. A client
  passes its trace id as `_meta["qaos/trace"]` over MCP, `trace_id` in a REST call's body, or `ToolCall.trace_id`
  in the SDK; an id that is not 1 to 128 letters, digits, or `._:-` is refused as invalid input. `qaos runs
  export` adds the three fields. Records written before read back with them empty.
- **The harness benchmark, skeleton** (1.1 plan, H4): `tests/benchmark/` generates seeded synthetic strategy tasks (noise, a planted signal, a same-bar leak that pays only at lag 0, and a best-of-40 overfit trap) and runs a scripted naive client on them, offline and with no model. Its dev-seed results are committed as a baseline; its false discoveries are the baseline the selection gate must lower. An opt-in Claude Code target (`--target claude-code`, needs `QAOS_BENCHMARK_CLAUDE=1` and the `claude` program) runs a headless session per task with qaos as its MCP server, records its model, client version, and tool-call trace, and is never written to the baseline. `--target scripted-gated` runs the same client through a
  study and `selection_report`; on the dev seeds the gate cuts false discoveries from 4 to 0 and finds the planted
  signal in 1 of 3 tasks, against 3 of 3 for the naive client: the power the deflated Sharpe ratio costs at 8 trials
  over 3 years of daily data.
- **Valid data references in tool schemas** (1.1 plan, C10): the analytics tools' input schemas list the dataset
  ids served to the current caller as an `enum` on every `dataset` property, and their columns on `column` and
  `columns`, so a client chooses from valid references instead of guessing them. A refused dataset is absent, as a
  missing one is; a caller with no datasets, or a store that cannot be read, gets no enum; above 100 datasets or
  300 columns the enum is left out, never truncated. The executor still checks every call. `ToolSpec` and `tool`
  take an optional `references` function for a firm's own tools (`quant_agent_os.tools.references`). Agent
  efficiency: the platform's definition bytes grow from 13702 to 14970 with the evaluation's datasets listed.
- **The mapping as a promise** (1.1 plan, C1 and C2; [decision 0037](docs/decisions/0037-a-standard-data-model-by-mapping.md)):
  the 1.0.4 preview is now `quant_platform.mapping`, and `MappedDatasetStore`, `MappingError`, and `load_mapping`
  are in `quant_platform`'s public names (loaded on first use). The mapping file is in the
  [configuration reference](docs/configuration.md#mapping-files). `qaos mapping check MAPPING` checks a mapping's
  settings, each source's connection, and every dataset it serves; `qaos mapping preview MAPPING DATASET` prints
  at most 20 rows and 10 columns as tools would read them. Each SQL source's URL comes from an environment
  variable named by `--source NAME=ENV_VAR`, and is never printed. With 1.0.4 merged in, `MappedDatasetStore` also takes
  `ttl_seconds` (keyword-only, default 300), the preview's read cache.
- **Tutorials for 1.1.** [Analytics tutorial 7](docs/tutorials/analytics/7-is-the-best-one-real.md) runs tutorial
  5's search again as a study: a contract written first, a call outside the in-sample window refused, the trials
  counted from the record, a gate that fails and says why, a holdout opened once, and a study registered after
  tutorial 5 seeing its reads of the holdout. `walkthrough study` makes its calls with no model.
  [Quant Toolbox chapter 8](docs/tutorials/toolbox/README.md#8-data-quality-on-pandas-in-a-notebook) explores,
  checks, and fixes a DataFrame with `qf`, in `# %%` cells that open as a notebook.
- **[Quant Toolbox internals](docs/products/quant-toolbox-internals.md)**, a developer's guide to the toolbox's
  code for firms that run it on their own machines. It covers the rules the code keeps and the tests that hold
  them, the layers, what each subpackage does inside, one request traced end to end, where a firm adds its own
  loaders, metrics, checks, channels, and report sections, and what each error means. The product page now counts
  35 quality scenarios, not 32.
- **Quant Toolbox's building blocks for a multi-asset model** (1.1 plan, B2 to B6): `research.run_backtest` takes
  cash on an unfunded balance with a financing spread, and a holding cost per year on gross positions; its results
  report cash and holding costs per bar, and all of it is off by default. `risk` adds sample, shrunk, and blended
  covariance; `align_to_calendar(fill="each")` fills one market's holiday from its own column; and
  `performance.link_carino` links per-period attribution to the compounded return. The Brackwater model in
  `examples/mock-funds` drops the firm code that worked around each of these, and its findings BW-8, 9, and 13 to 16
  are closed.
- **The Quant Strategies product (`quant_strategies`): a firm's strategy store and its served app** (decision 0044, steps 1-2; [decision](docs/decisions/0044-what-a-firm-owns.md)). `Store(strategies, *, builders=None)` holds a firm's strategies by name, with the builders of the prepared data some of them read; a repeated name, or a builder that names no held strategy, is refused. `find` refuses an unknown name with the names the store holds (`UnknownStrategyError`); iterating a store, or `len`, gives its strategies in order; `listing()` gives each one's `StrategyListing`; `weights` gives the target weights at the last bar (`WeightsSummary`); `run` walks a strategy forward with the calendar and missing-value warnings and returns a `StrategyResult`; `backtest` gives its totals (`BacktestSummary`). A rebalance code is D, W, M, or Q (`REBALANCE_CODES`), and any other is refused (`RebalanceCodeError`). `read_returns(path)` reads a returns file, refusing a repeated column by name. `strategy_store(store, *, name="strategies", instructions=None)` serves a store as a `FirmApp`: `list_strategies`, `strategy_weights`, and `strategy_backtest`, with the strategy named by a string, so the three schemas are the same for every store. `strategy_backtest` returns a `StrategyResult`, so the ledger notes its series and a tagged call is windowed for its study (1.1 step 5c). The `quant-strategy` skill names the three tools, and `tests/server/test_skills.py` checks them against `strategy_store`'s schemas. Pandas loads in the functions that need it.

### Changed

- **`quant-strategies` 2.0.0: a store's behaviour comes from quant-agent-os, so a store now depends on it** (decision 0044,
  step 3; [decision](docs/decisions/0044-what-a-firm-owns.md)). The generated `backtest.py` is gone: finding a strategy,
  weights, backtests, rebalance codes, warnings, and summaries are the `Store` of the Quant Strategies product
  (`quant_strategies`). `server.py` is wiring, `app = strategy_store(STORE)`, and exports `app`, the `FirmApp` a firm's
  server lists. `store.py` builds `STORE = Store((...), builders=BUILDERS)`; the firm's strategies and builders are
  unchanged. `cli.py` calls `STORE` and `read_returns`. **A store now depends on quant-agent-os**: `quant-agent-os` is
  pinned in `pyproject.toml` the way the `serve` component pins it, with or without `serve`, which keeps only `server.py`
  and its test. The firm's files are `strategies/`, `store.py`, `data/`, `STRATEGIES.md`, and `tests/`; `AGENTS.md`
  and `LIMITATIONS.md` say which behaviour is quant-agent-os's.
  **You do not have to move a 1.x store.** It passes its own tests on 1.1.0 with only the pin changed (the
  1.1.0 upgrade drill: 25 of 25 stores, five with a firm's own edits). **To move one to 2.0.0** anyway, keeping its
  own edits, in this order:
  1. In `pyproject.toml`, if the store was generated without the `serve` component, add `"quant-agent-os"` to the
     dependencies and the sources (copy the lines from the 2.0.0 file); with `serve` it is there already.
  2. In `<package>/store.py`, keep the strategy imports and the entries of `STORE` and `BUILDERS`, move `BUILDERS`
     above `STORE` (1.x defines it after, and the new `STORE` reads it), and build
     `STORE = Store((...), builders=BUILDERS)` from `quant_strategies`. Delete the
     `from quant_toolbox.strategies import Strategy` import and the `STORE: tuple[Strategy, ...]` annotation, which
     the new line does not need.
  3. Replace `<package>/server.py` with the 2.0.0 file, then add back below `app = strategy_store(STORE)` any
     function you exposed yourself, as `app.expose(...)`, with the imports it uses. The app is now called `app`, not 1.x's `store`: change
     your firm server's import (`from <package>.server import app as strategies`), or add `store = app`.
  4. Replace `<package>/cli.py` and `<package>/card.py` with the 2.0.0 files; delete `<package>/backtest.py`; replace
     `tests/test_backtest.py` and `tests/test_server.py` with the 2.0.0 files, and in the new `test_server.py` add
     each function you exposed yourself to `TOOLS` and give it an example call (`check_app` asks for one). `tests/test_contract.py`
     and `tests/test_known_answers.py` changed in 2.0.0 too; the 1.x files still pass, so replacing them is optional.
  5. Rewrite `STRATEGIES.md` with the project's own command, `uv run <project-name> strategies card` (for example
     `uv run acme-strat strategies card`; its test compares the card with the store). Then run
     `uv run ruff check --fix .` (it sorts the imports step 2 changed), `uv run pytest`, and
     `uv run mypy <package> tests`. A 1.0.9 store's own `ruff` and `mypy` already failed on its
     `tests/test_backtest.py` (two long lines and a private import, a defect of the 1.0.9 pack, finding U-110-07);
     the 2.0.0 files fix it.

  **The strategy modules** (`<package>/strategies/*.py`) may keep importing `quant_toolbox.strategies` until 2.0:
  the store takes a Quant Toolbox `Strategy` with a DeprecationWarning and converts it, with the same numbers. To
  move them, change each module's import to `quant_strategies` (the same names: `Strategy`, `History`, `Limits`,
  `StrategyError`); nothing else in them changes. Quant Toolbox's copy is refused by a store in 2.0.

### Deprecated

- **The strategy protocol moves to Quant Strategies** (decision 0044): `quant_strategies` holds `Strategy`, `History`,
  `Limits`, `walk_forward`, `target_weights`, the examples, and `testing.assert_strategy_contract`. Quant Toolbox's
  `quant_toolbox.strategies` and its contract check are deprecated in 1.1.0: import them from `quant_strategies`;
  they are removed in 2.0. The copy in Quant Toolbox is frozen, so projects generated at 1.0.9 run unchanged. A
  `Store` takes a copy `Strategy` with a DeprecationWarning and converts it, with the same numbers, until 2.0. The
  ledger knows a `StrategyResult` from either package.

- **`quant-apps` 3.0.0: the strategy-backtest profile's rule is a Quant Strategies `Strategy`, so it depends on
  quant-agent-os** (decision 0044; [decision](docs/decisions/0044-what-a-firm-owns.md)). Its `backtest.py` runs
  `quant_strategies.walk_forward`, its `firm/rules.py` and tests import `Strategy` and the examples from
  `quant_strategies`, and `pyproject.toml` pins `quant-agent-os` the way the `agent-tools` component does, for this
  profile with or without that component. The profile's README and AGENTS.md say so. Moving to 3.0.0 is for the
  dependency and the import names; the other profiles are unchanged. A project generated at 2.6.0 keeps its
  Quant Toolbox imports and works unchanged until it moves its rule's imports to `quant_strategies`.

### Fixed

- **`walk_forward` and `Strategy` take a cost rate per asset** (1.1 plan, item A1; finding BW-11): `cost_bps`
  may be one array with one rate per asset, as `run_backtest` takes it. `walk_forward` used to fail on that with
  a `TypeError` from its conventions text. The conventions now name each asset's rate. The frozen copy in
  `quant_toolbox.strategies` gets the same fix and nothing else.
- **A rule's exception names its strategy, bar, and date** (1.1 plan, item A3; finding BW-18): an exception raised
  inside a rule is re-raised as `StrategyError` naming the strategy, the bar, and the date when the run has dates,
  with the original error as its cause. A rule that reads one bar too early now says where.
- **The conventions state the cost basis** (1.1 plan, item A2; finding BW-12): `StrategyResult.conventions` says a
  cost is per unit of one-way turnover (half the sum of absolute trades), and that a fee per traded notional is
  twice this rate. This is wording only; no result changes. A firm whose fee is per traded notional passes twice
  its rate.

- **The same numbers have one data version in every store** (finding R6-F2): a mapped dataset wrote a
  missing cell as an empty field, and a frame or SQL rows as `NaN`, so one table had two fingerprints.
  A mapping now writes `NaN` too, so a mapped dataset's fingerprint changes once.
- **`MappedDatasetStore.check()` refuses a CSV source without a mapped column** (finding R6-C6), naming
  the table, the part, and the column, before anything is served; `qaos mapping check` with it. A SQL
  source's columns are still checked on its first read.

- **The selection report carries what its candidates' calls said** (census round 1.1, findings D-12,
  A-5, B-21, C-1, E-2, E-3). Each candidate lists its last call's warnings, and fails the new check
  `returns_are_fractions` when they say its returns look like percentages or levels (returns x100 passed
  before). It says when its call charged a cost other than the contract's (it is re-costed, as before),
  when its calls read different versions of a dataset, and when its net returns are autocorrelated;
  `run_backtest` warns when the returns themselves are (smoothed marks let a look-ahead pay at lag 1). The
  report lists related studies on the same signals and returns, with their tagged calls, and says an
  untagged call counts in each. A Lo-adjusted Sharpe ratio in the gate remains the owner's decision.

- **A plain `uv tool install quant-agent-os` runs.** Every `qaos` command failed without an extra, even
  `--version`, because the CLI and the default analytics toolset import Quant Toolbox. Quant Toolbox, with numpy
  alone and at the release's version, is now a base dependency; its extras (`toolbox`, `analytics`, and the rest)
  still add charts, empyrical, and so on. Serving still needs the `server` extra, as `qaos doctor` says.

- **A tool refuses an argument it does not take** (findings R5-C1, R5-M3): `run_backtest` with a
  `universe` ran on every name and said nothing; any tool now returns `invalid_input` naming the argument
  and the ones it takes. A firm's tool whose input model allows extra fields is unchanged.
- **A blank last date is a late report, not a delisting** (finding C-8): a late private sleeve's empty
  final row was charged -30% in a backtest, holdout runs included. Quant Toolbox's `bar_returns` now
  delists only prices that stop before the last two bars; the tools warn about the late report.
- **A backtest names an asset blank on most dates** (finding E-17), with its share of the dates.
- **`analyze_risk` says how much weight it left out** (finding L2): `excluded_weight`, beside a
  `gross_exposure` that covers only the assets in the figures.

- **A `strategy-store` project passes its own checks** (pack `quant-strategies` 1.0.2): its tests import
  `prices_from_returns` from Quant Toolbox, not through the project's `backtest`, which strict mypy refused, and
  one test fits ruff's format; a project made without the `serve` component no longer imports `server` in
  `tests/test_backtest.py`, so its tests load. Strict mypy also passes on Python 3.11, whose numpy stubs
  refused the covariance mask and the known-answer test's prices. `tests/factory` now runs the project's tests, ruff, and strict
  mypy with and without `serve`, as it does for `quant-data`.

- **Studies say why a gate fails when every backtest failed** (census round 1.1b, L-7, L-8, L-15): the selection
  report's failed checks name `a_candidate_has_a_series`, and a statement quotes the first failed call's error;
  `qaos study holdout` on a study whose backtests all failed quotes that error instead of pointing at a report
  with no candidates; the holdout's own call carries its study in the run ledger.

- **The selection gate refuses a look-ahead it counted** (found by the census at 25 funds). An untagged
  `run_backtest` at lag 0 is not refused, and it counts as a study's trial; it could then pass the gate. Each
  candidate now has a `lag_at_least_contract` check, so a call traded sooner than the contract's `min_lag` counts
  and never passes. A failed gate's statements name the best candidate's failed checks, `gate_bars` shows the
  CSCV `blocks`, and a spent holdout's message reads "The holdout of study 's1' was spent".

## [1.0.9] - 2026-12-17

### Added

- **A strategy protocol in Quant Toolbox** ([1.0.9 plan](docs/plans/release-1.0.9.md)):
  `quant_toolbox.strategies` makes a firm's strategy a rule from the history up to a bar to target weights, with
  its name, version, params, limits, and convention. `walk_forward` runs it with the look-ahead cut off by
  construction and refuses a limit breach by bar, asset, and limit; `target_weights` gives today's weights;
  `testing.assert_strategy_contract` checks a strategy in one line. Three examples (equal weight, inverse
  volatility, momentum) with known answers, and tutorial chapter 10.

- **The `quant-strategies` template for `qaos app create`** (1.0.9 plan, P1; [plan](docs/plans/release-1.0.9.md#the-strategy-store-a-pack)): a firm's strategy store, one project in which each strategy is a module with a `STRATEGY` on Quant Toolbox's protocol, listed by hand in `store.py`, checked by `test_contract.py` through `assert_strategy_contract`, written up in `STRATEGIES.md`, and served through `FirmApp` as `list_strategies`, `strategy_weights`, and `strategy_backtest`, with the strategy named by a `Literal` of the store's names. It ships equal weight, inverse volatility, and momentum from Quant Toolbox, and minimum variance and risk parity, the two optimisers, whose scipy dependency stays in the generated project. `template = "quant-strategies"`, `profile = "strategy-store"` (experimental); the `serve` component is on by default. The fictional sample returns make every command and test run offline. Results are research, not orders. Its store takes prepared data through `BUILDERS` (the contract test and the served tools pass a strategy's builder to its rule), refuses a limit the served call breaks as a refusal with the reason, names a repeated column that a returns file holds twice, warns when a rebalance code is coarser than the file, and passes every missing return as NaN, never as zero (1.0.9 findings F-109-S01 to S04 and S06).

## [1.0.8] - 2026-12-14

### Added

- **The `quant-data` template for `qaos app create`** (1.0.8 plan, K1 to K4; [plan](docs/plans/data-quality-pack.md)): a data-quality project that keeps each delivery as a read-only original, fixes a copy into versions with a recorded plan, checks the current version against saved rules, and writes HTML and JSON reports, on Quant Toolbox's cleaning and quality checks. Its nightly `run` writes an index page, a page per source, and a JSON summary with exit codes 0, 1, and 2; its three percent notebooks open in Jupyter; with the `compare` component (default on), `[[compare]]` pairs in config.toml, `diff` and `compare` commands, comparison pages in `run`'s report and a `pairs` list in `summary.json`, and a fourth notebook on two sources; `template = "quant-data"`, `profile = "data-quality"`.
- **`quant-data` compare fixes** (1.0.8, census group P): a restated long vendor file is ingested with its last posting kept and named by `check` and `compare`; a pair that compares no cell under `dates = "exact"` with a period match exits 2 as `nothing` and says `dates = "period"`; the sample pair normalizes, so `run` counts the corrected breaks; the README has a compare section, and config.toml shows a long source.
- **Quant Toolbox compares two tables** (its [changelog](packages/quant-toolbox/CHANGELOG.md) has each name): `qf.shape` and `qf.to_wide` read and pivot a table's layout, `qf.compare` lines up two sources of the same figures and names each systematic difference as its cause (scale, sign, a one-period lag, an offset, levels against returns, zeros for blanks, dates, a restatement) apart from real breaks, and `[compare]` steps run in `qf.Rules`; with the cleaning fixes from the toolbox review (#189, #191) and a ninth tutorial chapter.

## [1.0.7] - 2026-12-12

### Added

- **Quant Toolbox's data quality on pandas** (`from quant_toolbox.quality import frame as qf`; its
  [changelog](packages/quant-toolbox/CHANGELOG.md) has each name): `qf.check` and `qf.fix` with every change
  listed, reports that show the data they checked (first and last rows, flagged cells), saved rules in TOML
  run by `qf.run` ([decision 0040](docs/decisions/0040-quality-rules-in-toml.md)), and checks and fixes for
  what 100 census funds file: identifier changes (`id_change`, `join_ids`, `data.join_successors`), zeros
  written for missing values, unadjusted splits on returns, summary rows, percent text and accounting
  parentheses, restated rows, stale runs by frequency, early ends, late starts, and repeated columns.
  Chapter 8 of the [toolbox tutorial](docs/tutorials/toolbox/README.md) walks through them.

### Fixed

Found by the census's round 1.1d (the findings are in `examples/mock-funds/census/findings-11d/`).

- **Data messages name the fault** (R-2, R-3, R-4, R-5, R-11): accounting parentheses such as `(0.53%)` are named as a negative, with the fraction to write; a title or footer line is named as one; a repeated date names the date and both its lines; a column of text says it holds text; dates that are Excel serial numbers are named, with an example, in `list_datasets` and in the refusal.
- **Analytics name identifier changes and one bad cell** (R-8, R-9, R-10): an id that starts where another ends within three periods is named as an identifier change, in the left-out note and the delisting warning (the -30% convention is unchanged); one cell far outside a small series is named as a typo, not as percentages.
- **Applications refuse levels and say when a unit is ambiguous** (P-1, P-11, P-16): performance-report and fund-dashboard refuse a NAV file before charting, instead of crashing; a file read as fractions with percent-sized values gets a data note naming the reading; quant-baseline no longer advises a `periods_per_year` setting its config refuses. Packs quant-apps 2.5.6 (which also carries 2.5.5's strict-mypy typing of alpha-research and strategy-backtest's data.py, published from main after 1.0.6) and quant-baseline 4.2.7.

### Changed

- Quant Toolbox and every served tool are at 1.0.7 (decision 0039). The packs install 1.0.7 by default:
  `quant-apps` 2.5.6, `quant-baseline` 4.2.7, `agent-tool` 1.1.6.

## [1.0.6] - 2026-12-11

### Fixed

Found by the census's third 25 funds (round 1.1c; the findings are on main, in `examples/mock-funds/census/findings-11c/`).

- **A summary row is no longer read as a period** (R-4, R-5): a dataset whose index holds dates and a label such as
  `Total` is refused, naming the line; before, with `periods_per_year` given, `Total` was compounded as one more
  return (edgecote: annualized return 14.5% for a known 6.8%).
- **Risk reads the frequency from every date, not only the rows it keeps** (R-14; round 1.1b, R-20): with blanks
  in many series, `analyze_risk` read 52 periods a year from the 276 of 1566 daily dates it kept (pennard:
  volatility 3.07% for a known 6.61%), or refused for no frequency (yelverton). A note now says when fewer than
  half the dates are used.
- **Scattered exact zero returns are named** (R-8 to R-11): missing values written as 0 were silent unless they
  ran three in a row or passed 5% of the window. `analyze_risk` names assets whose exact zeros pass 1% and are
  well beyond what the data's rounding gives.
- **Percent text is named as percent** (R-1, P-1): a cell such as `1.5%` is refused saying it is percent text.
- **strategy-backtest and alpha-research refuse calendar-day prices** (P-17, P-18): prices on every calendar day
  ran silently on 252 bars a year (glenmorris: Sharpe -0.49 for -0.59); the refusal no longer names a
  `periods_per_year` setting these applications do not have. Packs quant-apps.
- **fund-dashboard refuses a return below -100%** (P-4): percent points read as fractions drew -1115% and
  `check` said ok.
- quant-baseline 4.2.5: a quant-lab project generated from the 1.0.5 pack (4.2.4, never published) failed its own
  `ruff format --check` on two blank lines in `data.py`; `pytemplate pack check --lifecycle` caught it.

### Changed

- Quant Toolbox and every served tool are at 1.0.6 (decision 0039). The packs install 1.0.6 by default:
  `quant-apps` 2.5.4, `quant-baseline` 4.2.6, `agent-tool` 1.1.5.

## [1.0.5] - 2026-12-10

### Fixed

- A return at or below -1 is refused naming its series, period (and date, for a signal), and value, with the cause: a total loss (-100%), or a percent or mistyped series (census 1.1b, R-8, R-11 to R-13, R-16).
- The risk tool's "Left out" warning says when a left-out asset's last return is a total loss, with its date (census 1.1b, R-11, R-12).
- Day-first and month-first text dates are read when only one of the two reads every date in the column; a column both read (every day 12 or less) stays without dates, as before (census 1.1b, R-1, R-2, R-20).
- "The dates do not show a frequency" says how many dates remain after rows with a blank are dropped (census 1.1b, R-20).
- A CSV with a repeated or blank column name is refused naming the column (census 1.1b, R-14).
- The panel reports how many blank returns there are, and the asset with most, as they are left out cell by cell (census 1.1b, L-10).
- A dataset read retries when its file or index marker changes during the read, and is refused as being changed after three tries, rather than returning a mixed read (1.0.4 pre-release review).
- The mapping cache lock is not held while a table is read, so one slow table does not hold up cached tables (1.0.4 pre-release review).
- Quant Toolbox, from census round 1.1b at 50 funds: calendar-day data is annualized at 365, not 252;
  day-first and month-first date columns are read; a tear sheet of percent returns no longer crashes;
  refusals of non-positive prices and of one-row-per-asset files say what is wrong. New
  `quant_toolbox.data.unusual_returns` and `parse_dates` (see its changelog).
- The quant-apps strategy-backtest and alpha-research applications, and quant-baseline's quant-lab,
  refuse prices whose dates do not match the bars a year they were made for, naming the right count;
  monthly prices in a daily application printed "Net Sharpe nan" with no warning.
- `analyze_performance`, `analyze_risk`, `analyze_signal`, and `run_backtest` warn about unusual returns
  with Quant Toolbox's `unusual_returns`: a total loss, a value far outside its series' history (a fat
  finger, or a percent among fractions), and smoothing, the first three series spelled out (census 1.1b,
  R-9, R-10, L-4, P-5, P-8).
- The census reads its NAV dates with `parse_dates`, so day-first funds get their tear sheets.

## [1.0.4] - 2026-12-09

### Added

- **From your data to a first result** ([docs/first-result.md](docs/first-result.md)): an operator's own returns
  file to a computed result and a kept report, from Python with no AI client, rehearsed from an empty home in
  under a minute once packages are cached (the 1.0.4 plan, C6).
- **Result context and stale data** (the 1.0.4 plan, C3 and C4). `list_datasets` gives each dataset's
  `frequency` (from its dates), `source_date` (its last date with a value), and, where the store knows them,
  `currency` and `vintage` (the date the values were known on). These four optional fields on
  `quant_agent_os.data.DatasetInfo` default to None: an owner-approved exception to decision 0035, recorded in
  decision 0039 (2026-12-06). The mapping preview fills `currency` from the rows' currency column (several are
  listed, never read as one) and `vintage` from `known_on` or the latest `as_of`. `analyze_performance`,
  `analyze_risk`, `analyze_signal`, and `run_backtest` take an optional `as_of` date and return
  `data_context`, one entry per dataset read: with `as_of`, a dataset whose last value is more than two of its
  periods earlier (weekdays for daily data) is `stale`, with a warning (decision 0038); so is one with values
  after `as_of`, or whose frequency cannot be told. The performance view and the run report show the context.
  Agent efficiency: definition bytes 13,702 to 14,734 and result bytes 49,179 to 50,853; calls unchanged.
- **Quant Toolbox in seven chapters** ([docs/tutorials/toolbox/](docs/tutorials/toolbox/README.md)): the
  library in Python, on the analytics tutorials' fictional fund, with a script per chapter in
  `examples/toolbox-tutorial/`: a manager's file refused, cleaned by a plan, and checked for planted errors;
  performance with its conventions and the statistics that say whether a Sharpe ratio is skill; Euler risk
  contributions, factors, stress windows, and a what-if; a signal's information, its backtests at a cost, and a
  walk-forward choice; the bias checks catching four planted bugs; one report written to every format and as
  slides; and a nightly job that checks, records, and notifies. `tests/integration/test_toolbox_tutorial.py`
  checks every line of output the tutorial quotes.

- **Quant Analytics with an AI client** ([docs/tutorials/analytics/](docs/tutorials/analytics/README.md)): six
  tutorials at a fictional multi-asset fund, each a problem a fund meets in a week: a performance review and
  how far to trust its Sharpe ratio; a manager's file with percent text, a restated month, and a gap, cleaned
  with Quant Toolbox's cleaner; choosing between a short, smooth record and a long one by the probabilistic
  Sharpe ratio and minimum track record; a book's risk, stress windows, and a what-if; a signal whose
  backtest loses 9% a year once traded at 10 bps; and a branded board pack with slides. Each question was
  asked of Claude Code, and `examples/analytics-tutorials/walkthrough.py` makes the same calls with no model,
  to rehearse or as a fallback in a demonstration. The data is generated by `make_data.py`, and
  `tests/integration/test_analytics_tutorials.py` checks every line of `walkthrough` output the tutorials show.

- **A preview of the data mapping** (decision 0037; [the 1.0.4 plan](docs/plans/release-1.0.4.md), W1 and
  W2): `quant_platform._mapping` reads a TOML file that fills the standard tables from SQL sources or CSV
  files and serves each dataset under the id the firm already uses. A mapping is refused with every problem
  named (an unknown table, setting, or column, or a required column left unmapped), and so is a read whose
  source lacks a mapped column or whose rows fail `quant_toolbox.data.model.validate`; nothing is served
  partly. Restated figures serve their latest vintage, or the one known on a given day. A preview: its
  names are private and its file format may change before 1.1.
- **The data mapping preview, round 6** (a preview that promises nothing; its names are private and may change before 1.1): a name a standard table lacks is a fund's own column, kept on the rows and usable in `where`, `wide_by`, and `index`; a dataset is indexed by a column other than `date` (`index`), or serves columns as they are (`values`); holdings need only a quantity, market value, or weight; `validate()` names every problem before serving; a `where` that matches nothing names the values its column holds; and each table's read is cached for `ttl_seconds` (300 by default), with a CSV file re-read when it changes.
- **Twenty-five Quant Toolbox scenarios** ([examples/mock-funds/toolbox-scenarios](examples/mock-funds/toolbox-scenarios/README.md)):
  quants at fictional firms use the toolbox directly, from a monthly letter to PV01, purged
  cross-validation, Quarto tear sheets, and restated NAV vintages; 554 checks against numpy-only answers
  and named refusals run in about 3 seconds. Their findings fixed eleven unhelpful errors or silent
  results in Quant Toolbox ([its changelog](packages/quant-toolbox/CHANGELOG.md)).

### Fixed

- **Pre-release review of 1.0.4.** Staleness is judged on the columns a call reads, so a column that stopped
  early is not hidden by another in the same dataset that goes on; a stale warning says days, half-years, or
  years for those frequencies; a dataset indexed by something other than dates has no `source_date`, rather
  than its last label; the run report keeps each call's context for a dataset, so a later call's stale flag is
  not dropped. Datasets added to a folder store get the file mode a plain write gives under the umask (the
  release candidate's locked write made them owner-only), and a folder the command cannot write in is named at
  once instead of being reported, after 10 seconds, as locked by another command. The mapping preview refuses
  a blank value in the column a dataset pivots on (it was served as a column named `None`), names a CSV row
  shorter or longer than its header and a query whose column names collide, where `validate()` raised, and
  refuses a dataset id the folder store would refuse.

- **`analyze_performance`'s confidence in a Sharpe ratio now uses the risk-free rate it was given.** Its
  `sharpe_standard_error`, `probabilistic_sharpe_ratio`, and `minimum_track_record` were computed on raw
  returns while `sharpe_ratio` used returns in excess of `risk_free`. At 4%, a fund's Sharpe ratio fell from
  1.02 to 0.63 but its probabilistic Sharpe ratio stayed 0.998, as at 0%. They now describe the reported
  ratio, as `run_backtest` and Quant Toolbox's `analyze` already did; at the default rate of 0 nothing
  changes. Found by the analytics tutorials.
- **Website demo.** A slow live response no longer replaces a newer selection, and a failed live call says why,
  offers a retry, and labels the recorded response shown instead; it used to show the recording silently.
- **Concurrent `qaos data add` of one id.** Each add writes its own temporary file and holds a per-dataset
  lock while it replaces the file and its index marker, so the stored file, the fingerprint the command
  reports, and the index choice always come from the same add. A second add waits up to 10 seconds, then is
  refused with the lock's path.
- **Quant Toolbox 1.0.3's `cleaning fix` can be retried after an interruption** (see its changelog).
- Quant Toolbox reports: a Markdown or Quarto link or image written in report text is shown as text, not as a live link or image.
- Quant Toolbox reports: a failed `.md` or `.qmd` rewrite keeps the old text and the old chart folder together.
- Quant Toolbox reports: a `fund.MD` gets the chart folder `fund_MD_files`, with its suffix's case.
- Quant Toolbox reports: a plain `.md` rewrite removes the chart folder left by an earlier one with chart files.
- Quant Toolbox reports: a chart in a columns group nested inside another is sized to its own cell on a slide.
- Quant Toolbox reports: a group nested inside a PDF deck's group shares its cell's height, so it stays on the slide.
- Quant Toolbox reports: Markdown and Quarto text escapes `<`, `>`, `&`, so a title such as `<img onerror=...>` is shown as text, not run as HTML.
- Quant Toolbox reports: a `.qmd`'s `_brand.yml` now sits inside its chart folder, named by the front matter's `brand:`, not at the directory level.
- Quant Toolbox reports: chart files go in `<name>_<suffix>_files` beside each `.md` or `.qmd`, a rewrite replaces the folder as one set, and a long chart title is cut to 60 characters in its file name.
- Quant Toolbox reports: a `.qmd` deck puts its sources on the last slide, not on an untitled first one.
- Quant Toolbox reports: PDF decks no longer fail on an empty group, keep the numbers of grouped tables and charts, and lay out a group inside a group in one cell.
- Quant Toolbox reports: a static chart in a slide group of more than two columns is sized to its cell.
- Quant Toolbox reports: `slide_rows` must be a whole number; a fraction is refused.

## [1.0.3] - 2026-12-06

### Added

- **Quant Toolbox `cleaning`: profile, check, fix, and version a table** (CSV, JSON, or a pandas DataFrame),
  with an analysis report and `python -m quant_toolbox.cleaning`; the original is never changed. See the
  toolbox changelog.
- **A census of 25 more mock funds** (`examples/mock-funds/census/`): one per business shape, from a CTA and a
  cat-bond fund to crypto marked every calendar day and a 400-name stat arb, each with its data habits (gaps,
  late or stale assets, percent units, repeated dates, text columns, appraisal smoothing). Each fund's files are
  served and called as a client would, its figures checked against numpy-only known answers, and its tear sheet
  written with the new report options. `tests/mock_funds/test_census.py` keeps the findings true.
- **Quant Toolbox reports: Markdown chart files and Quarto** (`quant_toolbox.report`, R3 of
  [the reports plan](docs/plans/quant-toolbox-reports.md)): `markdown_charts="files"` writes each chart beside a
  `.md` as an SVG file and links it, and a new `.qmd` output (or `flavour="quarto"`) writes Quarto Markdown for
  `quarto render`: YAML front matter, Quarto callouts, columns, tab sets, numbered cross-references, and a
  `_brand.yml` for a firm's theme. Quarto runs outside the toolbox, which starts no program. Checked with Quarto
  1.11.9 for HTML, Typst PDF, and reveal.js, with an opt-in smoke test. The pptx and docx outputs are documented
  as tables and text only: their charts are embedded as SVG with no PNG fallback, and the pptx drops table
  captions. Default output is unchanged.
- **Quant Toolbox reports: options, tiles, groups, and section choice** (`quant_toolbox.report`, R1 of
  [the reports plan](docs/plans/quant-toolbox-reports.md)): a `ReportOptions` for the theme (accent, colours,
  font, logo, CSS), a contents list, numbered tables and figures, and the PDF page size, loaded from a firm's
  `report.toml`; `TableBlock(display="tiles")` for headline numbers; `GroupBlock` for columns and tabs, with
  `flatten` for formats that cannot draw them; `Document.author`; and `sections=` on the tear sheet, the
  factsheet, and the risk report. The default output is unchanged.
- **Quant Toolbox reports: slides** (`quant_toolbox.report`, R2 of
  [the reports plan](docs/plans/quant-toolbox-reports.md)): `layout="slides"` on `write_report` makes a deck
  in HTML or PDF from the same document. A title slide, then one slide per block or group; a table longer
  than `slide_rows` (12) continues on the next slide, and the footer is on the last slide only. HTML decks
  scroll slide by slide with no script and print one slide to a page (a taller slide runs on); PDF decks are 13.333 by 7.5 inch
  landscape pages. A deck is refused by name for `.md`, `.json`, and `.xlsx`. Default output is unchanged.
- **Website at quantagentos.com**: a workflow publishes `website/` to GitHub Pages on each push to `main`
  that changes it, with the domain, a canonical URL, social tags, `robots.txt`, and a sitemap. The header
  and footer link to the repository, getting started, releases, and the changelog. The published demo
  shows recorded responses and says how to call the tools live. Setup in `website/README.md`.
  The templates' pytemplate-uv link carries its mark, and the footer credits it.

### Fixed

- **`list_datasets` names an unreadable file instead of failing.** In the mock-fund census, one NAV file with a
  repeated date, or one holdings file with a text column, failed the whole listing, so a client saw no dataset
  at all. The listing now leaves that dataset out, or one the server cannot open, and names it with its error in
  `warnings` (five by name, then a count); a tool that reads it still refuses with the same error.
- **`analyze_risk` evidence states the ten largest volatility contributors and sums the rest** in one statement.
  A 400-name book returned 405 evidence statements that repeated its contributions table (70 KB of a 167 KB
  answer). The `contributions` table is unchanged.
- **Returns filed in percent are caught at every frequency.** The percent check used one threshold (a typical
  return above 0.2), a monthly figure, so a daily fund that filed 0.12 for 0.12% got a 543% annualized return
  with no warning. Quant Toolbox now takes the typical return of 200% annualized volatility as
  the limit (about 0.085 daily; monthly and quarterly unchanged). Every analytics tool passes the frequency, and
  `analyze_performance` checks the benchmark too.
- **An asset that returns exactly zero on every date is called a cash sleeve or a stale price**, not only a
  carried-forward price; two census funds' cash sleeves were reported as stale. Blanks do not count against it.

### Changed

- **pytemplate-uv 3.8.1, and the template packs pass its pack check.** The App Factory needs
  `pytemplate-uv>=3.8.1`. Its `pack check` (the one pytemplate-hub runs) found that most generated projects had
  no `AGENTS.md` or `CLAUDE.md`, that the fund dashboard's `AGENTS.md` left out `uv sync`, and that no pack
  carried its license. Every profile now writes both files, each pack has its MIT `LICENSE`, and a test keeps
  the check clean. Packs: `quant-apps` 2.5.1, `quant-baseline` 4.2.2, `agent-tool` 1.1.2.
- **Website: Portfolio Intelligence leads, and every figure is real.** The demo's recorded responses were
  partly invented (the growth book's report showed a -14.2% drawdown; the tool returns -24.0%); they are now
  excerpts of real calls, written by `website/record_demo.py`. The performance-report sample is the generated
  application's own output on its synthetic demo returns, and the invented reconciliation table is gone. The
  page opens with the Portfolio Intelligence workflow, says which side is probabilistic and which
  deterministic, and states the trust boundary: no hosted service, and the AI client's model provider is a
  separate one. Claims that went past the code ("no vendor access", "can never trigger side effects") are
  corrected. The build prerenders the page, and link previews carry a 1200 x 630 image.
- **Website: the lower sections are no longer faded.** The background grid's fade was a mask on the
  whole page, so Tutorial, Validation, and the footer dimmed to near-black; the grid now fades on a
  layer of its own.

## [1.0.2] - 2026-12-03

### Security

- **Per-caller access**: a tool a caller's access refuses now answers as a missing one (decision 0021,
  amended): status `unknown_tool` over MCP and HTTP 404 over REST, with the same message as an unknown
  name, so a caller cannot learn that a tool it may not call exists. An unknown name's error lists only
  the tools that caller is served, no longer every registered tool (round 3, Merrow). The refusal stays on
  the call's record (`refused`) for an auditor. A tool the server's permission policy refuses still
  answers `denied`.

### Added

- **Mock funds, round 5**: Corvane, Merrow, and Halyard adopt the backtest basics. The tool's monthly capped
  book matches a hand replica to 1e-12. Their findings added two Quant Toolbox pieces:
  `research.prices_from_returns` (two funds priced a late listing before it listed) and a `delisting_return`
  per asset in `run_backtest` (a future's expiry, or a cash merger, took -30%). See
  `examples/mock-funds/README.md`.
- **Quant Toolbox: data quality and notices** (decision 0038). `quant_toolbox.quality` checks a dataset
  before any metric reads it, with 20 built-in checks, structured findings, and 32 seeded scenarios as
  known answers; `quant_toolbox.notify` sends a notice to the channels a firm chooses (log, file outbox,
  SMTP email, or the firm's own Slack, Teams, or Discord class) and never raises into the job; it also
  sends a critical notice when a job fails or has not run on time. No agent
  tool sends a notice. An optional `pandera` extra runs a firm's pandera schemas as checks.
- **Mock funds, round 4**: Sablecroft, Halyard, and Corvane each run a nightly data-quality job with
  notices (`examples/mock-funds/*/site/*_quality.py`). Their findings shaped the checks: lifetimes for
  expired contracts and liquidated managers, per-series lateness, log returns, price jumps, per-market
  calendars, position limits, and weights that must add up.
- **`run_backtest` options**: `weighting="long_short"` (top and bottom quantiles), `max_weight` (a
  per-instrument cap on targets, clipped and reported), and `rebalance` ("W", "M", or "Q": after the first
  position, trade on the last date of each period). A `rebalance` that no date matches is refused. Quant Toolbox adds the same building
  blocks, plus universe masks (`top_n_universe`, `has_history`, `screen`) and `scale_gross`.

- **App Factory**: a `fund-dashboard` application in the `quant-apps` pack (2.5.0), and the
  `qaos app new fund-dashboard` shortcut. It puts the books a team watches on one page: status with
  stale books and drawdown stops, headline figures, growth, drawdown, rolling Sharpe, and exposures.
  `build` writes a self-contained `index.html`; `serve` rebuilds it when a file changes and serves it on
  127.0.0.1 only, keeping the last good page when a rebuild fails; `check` exits 1 when a book is
  flagged. A firm adds or replaces panels in `firm/panels.py`. No new dependency.
- **`docs/plans/archive/release-1.0.2.md`**: the 1.0.2 evolution plan: three more fund shapes, the dashboard,
  Quant Toolbox additions, and a measured answer to whether a cache or a queue is needed.
- **Quant Toolbox 1.0.2**: `risk.present_value`, `risk.pv01`, `risk.discount_factors`, `risk.net_books`,
  `research.rolling_volatility`, and `research.volatility_scale`. From this release the toolbox's version
  is the platform's.

### Changed

- **The template packs install Quant-Agent-OS 1.0.2 by default**: `quant-apps` 2.5.0, `quant-baseline`
  4.2.1, and `agent-tool` 1.1.1. A pack whose files change gets a new version, so each published
  version holds one content.
- **Quant Toolbox reports** read better after a UX audit over 20 seeded report scenarios: frequency-aware
  grids and labels, warnings above the numbers, chart data in Markdown and Excel, accessible HTML, and
  PDF fixes. See `packages/quant-toolbox/CHANGELOG.md`.
- **Served tools take the platform's version** (decision 0039). Every served tool is at the release version,
  1.0.2, so the tool versions are reset once: eight tools go down (`research_report` was 3.0.1, `analyze_risk`
  3.0.0, and so on) and three go up. No schema changed. The list is in [the tools changelog](docs/tools-changelog.md).
  Firms' own tools keep their own semver.
- **App Factory**: the `factory` extra needs pytemplate-uv 3.7.1 or later (was 3.4). With 3.7.1, a pinned
  pack has the same digest on Windows, so a pinned create there is no longer refused; 3.7.0 checks a pack's
  categories against the list pytemplate-hub uses.
- **Website**: redrawn logo mark, a brain with a clock and rising bars, wired like a chip.
- **Website**: "The one-hour test" is replaced by "Adopt it your way", with a Build tab (generate an
  app, start from the baseline, use your firm's template, wrap legacy Python) and a Serve tab (server
  file, keys, access rules, client connection, approvals and audit). "How it works" now follows build,
  serve, ask.

### Fixed

- **Datasets** may hold one row, such as a collateral or holdings table with one account; a header and
  no rows is still refused. A tool that needs a series refuses a one-row dataset itself, saying so
  (round 3, Ostley).
- **Quant Toolbox** refuses inputs that gave a plausible but wrong risk number: a period count of zero
  or less, a factor regression with no residual, and a negative specific variance or invalid factor
  covariance; damaged provenance warns instead of looking absent. `analyze` and `tear_sheet` refuse
  dates that repeat or go backward, and `data.model.validate` reports a short key column instead of
  crashing
  ([toolbox changelog](packages/quant-toolbox/CHANGELOG.md)).
- **Releases** attach the `quant-toolbox` wheel and sdist beside the platform's, so the toolbox can be
  installed from a release file on its own.
- **`quant-lab` projects pass their own tests on Quant Toolbox 1.0.2.** A run comparison keeps its 1.0.1
  table text (a blank corner, parameter names with spaces), which the project's test reads; the
  default suite now runs a generated `quant-lab` project's own tests, as it does each application's.
- **The docs and the website match 1.0.2.** The platform page lists only served tools (`generate_strategy` and
  `plan_app` are internal); the toolbox pages name its 1.0.2 additions; the website's tool catalogue shows each
  served tool at 1.0.2, and its sample outputs are the commands' real ones, with `--demo` where a new project
  has no data yet.
- **`quant-lab` projects' tests pass under GitHub Actions.** Typer colours its usage errors there, so
  the test of a second data flag compares the message without colour codes.

## [1.0.1] - 2026-11-29

### Added

- **Website** (`website/`): interactive product demonstration with a live demo, tools catalogue, one-hour
  test guide, tutorial labs, mock-fund validation, and competitive matrix. The logo mark appears as the
  header logo and browser favicon. Pricing section is hidden; demo scenarios use the demo fund's real
  asset names.
- **`docs/agent-products.md`**: product-by-product reference for agents working inside a specific product.
  Linked from `AGENTS.md`.
- **`docs/agent-layout.md`**: internal layer map of `src/quant_agent_os/` and the test directory
  structure, extracted from `AGENTS.md` for easier navigation.
- **`docs/plans/release-1.0.4.md`** (proposed as `release-1.1.md`): proposed plan for 1.1 — make customer data usable with less glue
  (mapped dataset store, validate/preview, trustworthy result context, and cross-fund proof at Corvane and
  Sablecroft).

### Changed

- **`AGENTS.md`** is shorter: per-product detail moved to `docs/agent-products.md` and the layer map to
  `docs/agent-layout.md`; references updated.
- **`docs/ENGINEERING_REVIEW_PLAN.md`** references the 1.1 plan and adds the data-mapping backlog item.
- **`docs/plans/archive/release-1.0.md`** marked released (`1.0.0` on 2026-11-24).
- The App Factory's template packs declare `categories` and `keywords`, so pytemplate-hub's site files
  them under its filters and search: quant-apps 2.4.0, quant-baseline 4.2.0, and agent-tool 1.1.0. No
  generated file changes. The `factory` extra now needs pytemplate-uv 3.4 or later, which reads those
  keys.

## [1.0.0] - 2026-11-24

1.0 is the release a fund can rely on ([plan](docs/plans/archive/release-1.0.md)). It speaks MCP 2026-07-28 as well as the
earlier handshake, keeps a record of AI use for compliance staff, draws a performance result in clients that show
MCP Apps, and runs in a fund's cloud with readiness, JSON logs, and file secrets. Five mock funds adopted it over two
rounds, and what they found is fixed or written down. From this release the public surfaces follow semantic
versioning ([decision 0035](docs/decisions/0035-what-1.0-promises.md)), and Quant Toolbox reaches 1.0.0 with it.

### Security

- **Third security review, for 1.0** (`docs/security-review.md`): JWKS sign-in, the caller assertion, standing
  approvals, MCP on SDK 2, views, `/readyz`, file secrets, service errors, and the AI-use report. Three low
  findings: F-16 (a JWKS provider with `client_ids` and no `token_use` also accepts ID tokens; `qaos serve` and
  `qaos doctor` now warn), F-17 (a JWT is valid until it expires), and F-18 (`/readyz` reads the stores without a
  credential).

### Added

- **What 1.0 promises** (decision 0035). From 1.0 the platform follows semver over its served tools, a firm's
  Python (`__all__` of `quant_platform`, `quant_agent_os.registration`, `quant_agent_os.testing`,
  `quant_agent_os.tools`, and `quant_agent_os.data`), the files and settings a firm writes, the `qaos`
  commands, the HTTP routes, and the run records. `tests/contract/public_api.lock.json` locks the Python
  names and signatures, and `quant_agent_os.registration` and `quant_agent_os.testing` now state theirs. The
  deprecation rule of decision 0015 returns: 90 days and one minor release before a removal, which is major.
- **`qaos runs report` shows how AI clients used the platform over a period.** It counts calls by principal, tool,
  and dataset, with refusals, approvals, and the platform versions seen, as Markdown, CSV, or JSON. It holds counts
  and names only, never arguments, outputs, retrieved text, or error text. It is an operator command, not a tool. See
  [operations](docs/operations.md#show-how-ai-was-used).
- **`qaos runs report` gives each principal's first and last call (UTC), and counts per-call approvals by the operator who granted them.** Groups and the documents a research call read are not in the report: the run record does not hold the groups, and the documents are only in the call's output.
- **A performance view in MCP Apps clients** (decision 0036). `analyze_performance` links a `ui://` page,
  `ui://quant-agent-os/performance.html`, which clients that show MCP Apps draw in place of the result's
  text: the series, its conventions, the metrics, warnings, and evidence. The server serves the page
  beside the tool, and every other client gets the same text result as before. Contract tests cover the
  metadata, the page resource, and the fallback over both MCP eras; a real client has not yet shown the
  page. See [the product page](docs/products/quant-analytics.md#see-the-result-in-your-client).
- **The performance view leads with four figures** (annualised return, volatility, Sharpe ratio, maximum drawdown), then groups the other metrics, adds the basis the output states, and names the benchmark only when the output does. The window's dates, the benchmark's name, and the risk-free rate's value are not in the tool's output, so the page does not show them.
- **Readiness.** `GET /readyz` answers `{"status": "ready"}` when the server's run store, knowledge store, and
  datasets each answer a read, and otherwise `503` with `"failed"` naming the stores that did not. It is on every
  REST app, including a firm's server from `serve_apps` and `build_server_app`, needs no key, and calls no
  identity provider or embedder. Its errors are never sent to the caller. `/healthz` is unchanged.
- **Datasets in readiness.** `/readyz` calls a dataset store's `check()` when it has one, and its `ids()` only when
  it does not. `DirectoryDatasetStore.check()` fails when its folder is missing or cannot be listed, so a datasets
  folder that does not exist is not ready. `SqlDatasetStore.check()` runs `SELECT 1` on each source, uncached, with
  a 5-second limit. `GuardedDatasetStore` and `MemoryDatasetStore` check the store they wrap. A firm's store should
  define `check()`; see the store notes in `docs/deployment.md` section 8.
- **JSON logs.** `QUANT_AGENT_OS_LOG_FORMAT=json` writes one JSON object per log line (`time`, `level`, `logger`,
  `message`, and `exception` when there is one), for a log service. The default stays `text`, and any other value
  stops start-up. Secrets are redacted from the exception text too, in both formats. A server started with
  `serve_http` or `serve_apps`, which a firm's own server uses, now follows the log format and level settings.
- **Secrets from files.** Each secret the platform reads (the hosted embedders' keys, `RAGFLOW_API_KEY`, the
  sign-in client secret, `PGPASSWORD`, the `call_service` token and caller secret, and the App Factory connection
  variables) can come from `NAME_FILE`, a file whose content is the secret, as container platforms mount them.
  Setting both `NAME` and `NAME_FILE` is refused, naming both, so nothing is guessed. The convention is in the
  configuration guide.
- **A cloud section.** `docs/deployment.md` section 11 covers Azure Container Apps and Amazon ECS on Fargate: one
  replica, the probes (`/healthz` for liveness, `/readyz` for readiness), JSON logs, secrets as `NAME_FILE` files,
  TLS and rate limits at the ingress, and sign-in. The mock funds' descriptors use `/readyz`, JSON logs, and file
  secrets. They are examples the tests check against the code, and no test deploys them.
- **A firm's image recipe.** `deploy/Dockerfile.firm` adds the packages a firm's datasets read, such as database
  drivers and SQLAlchemy, to the platform's image. uv installs them in a stage the final image does not keep, and
  a failed install fails the build. `docs/deployment.md` section 8, "Drivers in your image", shows a requirements
  file with one example per driver family.
- **A listing scope gap is a warning.** A sign-in file whose `scope_map` grants `tools:call` and never `tools:list`
  is warned about by `qaos doctor` and at `qaos serve` start-up, naming the provider. The listing needs `tools:list`, and
  `docs/deployment.md` section 10 now says so. The file is still accepted.
- **Standard data tables and stub adapters (decision 0037, pre-1.0 part).** Quant Toolbox's `quant_toolbox.data.model`
  describes the six standard tables (`securities`, `prices`, `returns`, `holdings`, `measures`, `reference`), validates
  them, applies the as-of vintage rule, and pivots long tables wide. `qaos data adapter new NAME --table TABLE` writes a
  stub adapter and a test that fails until the adapter is filled in; `--force` overwrites. The mapping file and
  `MappedDatasetStore` are not yet built. Documented in the deployment guide, section "Map your data to the standard tables".
- **`Refused`, for a firm's tool that refuses a caller.** Raising `quant_agent_os.registration.Refused("message")`
  from a `FirmApp` tool records the call as `denied` with that message, not retryable. A plain exception,
  including `PermissionError`, is still an internal error. Documented in the deployment guide, section 8.
- **`qaos app new --source`** sets where a generated project installs quant-agent-os (Quant Toolbox) from, a git+https URL with `@tag` or a local path, with `--defaults` as well. A template that installs no quant-agent-os refuses it. Before, `--defaults` always pinned the release on GitHub.
- **`performance-report`'s `reconcile` leaves a dated record.** Each run writes `reconcile.json` to a new run folder under `reports/`: the reference file's name and SHA-256, the tolerance, the comparisons and periods, every break (book, month, ours, reference, and bps), and provenance. A restatement after a report went out is then visible beside the report's own folder.
- **`performance-report` reconciles an administrator's own file as it comes.** A `[reference]` table in
  `config.toml` names the reference file and, when they differ from the returns file's, its unit
  (`percent`) and where its table starts in a workbook (`sheet`, `header_row`); `reconcile` then needs no
  argument. The benchmark column is no longer reported as missing from the reference. Before, a percent
  workbook with title rows could not be reconciled against a returns file in fractions without editing it.
- **`performance-report` takes one benchmark per book.** `benchmark` may be a table of `book = "column"` under `[benchmark]`, besides the single column name. Each benchmark-relative figure uses that book's benchmark, and the risk table names it in a Benchmark column. A book the table leaves out shows n/a and is noted; a table key that is not a book is refused.
- **`performance-report` notes a stale last date.** When the file's last date is more than two of its periods before the as-of date (`--as-of`, or today), the data notes name the last date and the gap, in days and periods. Daily data counts weekdays, so a Friday's file is current on the Monday.

### Changed

- **The server speaks MCP 2026-07-28, and still the 2025-11-25 handshake** (decision 0034). It runs on the
  MCP Python SDK 2 (`mcp>=2.3,<3`): a client that speaks the stateless 2026-07-28 revision gets it, over
  HTTP and stdio, and older clients keep the `initialize` handshake, from the same endpoint. Tools,
  results, and refusals are the same in both, and the contract tests run in both. The sign-in code moves
  from `httpx` to `httpx2`, which SDK 2 brings. A firm's own code that imported the SDK directly follows
  the SDK's migration guide.
- **Quant Toolbox 1.0.0.** Frequency inference, carried-forward and stale-date checks, and horizons by the data's
  own frequency are in its public API, shared by the template packs and Quant Analytics; independent known-answer
  tests hold annualisation, horizons, and drawdowns under both backends; seven internal names left its public API
  before the freeze; its README states its semver promise. Its changelog has the details.
- **`performance-report` reads the periods a year from the dates.** `periods_per_year` now defaults to `"auto"`: the median spacing of the dates gives daily (252), weekly (52), monthly (12), quarterly (4), or annual (1), and every report states the count and how it was chosen. Before, `--defaults` annualised monthly returns as daily (ITD 33.16% against 10.02% for the same file), with no warning. A set number that disagrees with the dates by more than 1.5 times is refused, naming what the dates look like; the `frequency` question is not asked for this application, and `periods_per_year` replaces it.
- **`performance-report` shows n/a for a horizon shorter than the data's period, and counts in the data's periods.** On quarterly data MTD is n/a (it was the quarter's return under a month's name); on annual data MTD and QTD are. The reconciliation counts quarter-ends or year-ends for such data, not months, e.g. "4 comparisons: 4 quarter-ends of 1 book".
- **Research settings are built, not read.** `EmbeddingSettings` and `RagflowSettings` are plain models now, built
  by `embedding_settings()` and `ragflow_settings()`, which read the keys through the secrets convention. Nothing
  else changes for a caller who uses `make_embedder` or `make_ragflow_loader`.
- **The template packs install Quant-Agent-OS 1.0.0 by default** (`quant-apps` 2.3.0, `quant-baseline` 4.1.2,
  `agent-tool` 1.0.3), so a generated application gets Quant Toolbox 1.0.0. `quant-apps` changes its
  `performance-report` as listed above; the other two change only the pin.

### Fixed

- **A server's first metric call no longer races its time limit.** The first call imported the metrics
  backend (empyrical, pandas, SciPy), which on a fresh wheel install compiles them and can take longer
  than a tool call's 10 seconds. `qaos serve`, `serve_apps`, and `build_server_app` now load it before
  serving when analytics tools are served. Seen as one-off timeouts in three test runs on a busy machine.
- **Readiness that reads.** A `/readyz` probe of the datasets no longer passes after the store's files or database
  are deleted: its `ids()` answered from a declared list. The run and knowledge stores were already read by a query.
- **A service outage reaches the caller as a message.** A `FirmApp.call_service` tool whose service is
  unreachable, does not answer in time, or fails with a 5xx status now says so ("The desk_limits service is
  not reachable."), without the service's address, instead of "failed with an internal error". Its HTTP timeout
  is the tool's `timeout_seconds` less a fifth of it (at most 2 s), so the service's timeout fires before the
  tool's own limit and the caller is not left to a race between the two. A 4xx status is unchanged.
- **A renamed column names its dataset.** A `SqlDatasetStore` dataset whose result lacks a column its declaration
  names now fails with `DatasetReadError` (a `LookupError`) that names the dataset, the missing columns, and the
  columns found. A query the database refuses fails the same way, with the dataset's id and no SQL. A failed read
  is not cached, so a repaired dataset is read again at once. A dataset a caller may not read still looks missing.
- **`analyze_risk` warns about carried-forward prices.** Exact zero returns in a run of three or more, or more than
  5% of a window with at least two, are named by asset and count, and a weekday on which every asset's return is
  exactly zero is noted as a closure carried forward (dates are known for a dataset). These are warnings only: the
  figures are unchanged, and the tool's schema and version are too.
- **Mock-fund images install with uv, and fail on error.** Sablecroft's `Dockerfile.firm` installed its driver with
  `pip ... || true`, which hid a failed install. Corvane's and Wrenfield's images ran `uv` or installed DuckDB and
  pyarrow where the platform's final image has no uv. Each now installs in a build stage with uv, which the final
  image does not keep. `tests/contract/test_deploy_files.py` now fails on `|| true`, on a bare pip install in any
  Dockerfile, and on a uv install in a stage without uv.
- **A long description no longer breaks a `performance-report` project's checks.** The description is wrapped in the package docstring, so a description of 101 characters or more passes `ruff check`.
- **A `header_row` that holds no data says what it read.** A wrong `[excel] header_row` (or `[reference]`)
  now names the row read as the column names, its cells, and the row below it, with the first date's row,
  in place of "no rows of data below row N".

## [0.9.0] - 2026-11-19

A Quant Toolbox release: it carries Quant Toolbox 0.8.0, and no served tool or skill changed. The
missing tags for 0.3.0, 0.4.0, and 0.6.0 now exist, and every install pin names this release, which a test
holds.

### Added

- **PDF reports.** The `pdf` extra now also brings Quant Toolbox's `pdf` extra (fpdf2), so
  `quant_toolbox.report.pdf.write_pdf` writes any report, such as a tear sheet, as a PDF. Quant Toolbox
  also gains trading calendars, a returns table of a fund against its benchmarks by period, and a firm's
  own metric set in `analyze`; its changelog has the details.
- **Factsheets and risk reports.** Quant Toolbox builds a fund's monthly factsheet (`report.factsheet`) and
  a book's risk report (`report.risk_report`) from sections a firm can also compose itself, and
  `report.write_report` writes any report as HTML, Markdown, JSON, PDF, or Excel by its file's suffix.

## [0.8.0] - 2026-11-19

0.8.0 was driven by a pilot at a fictional multi-asset fund, Kestrel Point Capital
([plan](docs/plans/archive/proposals-0.8.md)): install the platform from a built wheel, sign the fund's people in through
its own gateway, read its warehouse in place, answer its research, backtest, and risk questions, and serve its
existing code. `examples/pilot-fund/drill.sh` runs that day offline in about 30 seconds; what it found, and what
was fixed, is in part 5 of the plan. Four more mock funds in `examples/mock-funds/` record where the platform
still falls short. Quant Toolbox moves to 0.7.0, released by this tag. Generated projects pin `v0.8.0`; the
template packs' own versions do not change.

### Added

- **A firm's service can be told who called** (decision 0030). `FirmApp.call_service(...,
  forward_caller=True, caller_secret_env="NAME")`, off by default, sends each call an `X-QAOS-Caller` header:
  `v1.<payload>.<signature>`, with the verified caller's principal, tenant, and groups, the tool, a 60-second
  lifetime, and a nonce, signed with HMAC-SHA256 under a secret read from the environment at each call and
  never shown or recorded. A call with no authenticated caller, or an unset or short secret, is refused before
  anything is sent; registration refuses the option without a secret variable, and plain http off loopback.
  The service checks it with `verify_caller` from `quant_agent_os.registration` (standard library only), or a
  documented 30-line copy; `sign_caller` signs one for its tests, and `check_tool` and `check_app` take
  `caller=`. `qaos legacy wrap`'s service draft carries a commented hook.
- **Standing approvals for named tools** (decision 0030). `QUANT_AGENT_OS_PREAPPROVED_TOOLS='{"network":
  ["risk_desk_var"]}'` lets exactly those tools use a consequential permission without a per-call approval;
  another tool needing it still waits for one. Patterns, unknown permissions, and permissions that need no
  approval are refused, and a named tool the server does not serve draws a start-up warning.
- **`qaos ingest --pdf-parser ragflow` parses PDFs with a firm's own RAGFlow server.** Its DeepDoc parser
  reads layout and tables and runs OCR, so scanned PDFs get indexed. Each PDF goes to a temporary dataset on
  `RAGFLOW_URL` (https, or plain http only on this machine) with `RAGFLOW_API_KEY`, and the dataset is deleted
  afterwards. Quant Research still does the chunking, linking, and citing: a citation names the page and a line
  range within the page text RAGFlow returned. A table RAGFlow recognises is kept in one passage, as one line
  per row with cells separated by `|`, and splits between rows only beyond 4,000 characters, so a search
  for a number finds its row and column headers with it. A chunk that comes back without a page is refused
  rather than guessed. Serving never contacts RAGFlow, and the default parser is still pypdf. It needs no new
  dependency. Tested offline against a fake server; its quality on real papers has not been measured yet.
- **Richer agreed cases for `qaos eval` and `run_acceptance`.** A `value` path can index a list (`rows.0.t_stat`)
  and pick an item by a field (`sectors[sector=Industrials].selection`); a numeric case can state
  `relative_tolerance` instead of, or as well as, `tolerance`; `[[exact]]` cases agree text, flags, counts, and
  lists such as breach dates; and `[[refusal]]` cases state that a caller cannot reach a tool or dataset,
  optionally with the message. A misspelt tool or argument fails a refusal case. Measured gap of all four mock
  funds (row 5 of `examples/mock-funds/README.md`).
- **`SqlDatasetStore` reads a firm's SQL databases as datasets** (decision 0032). Datasets are declared as
  `SqlDataset` (SQL with `:name` binds, a shape, and a duplicates policy) over named SQLAlchemy engines, long rows
  are pivoted wide, and the result goes through the platform's own CSV parser, so fingerprints match a file with
  the same cells. A stamp per source (a version query, a time to live, or a function) decides when to read
  again; a derived dataset is a marked Python function. It works under per-caller access, and
  `quant_platform` loads it on first use. New `sql` extra (`quant-toolbox[sql]`, SQLAlchemy); the database's
  driver is the firm's install. See "Read your firm's database as datasets" in the deployment guide. Quant
  Toolbox gains `data.sql` (see its changelog).
- **Sign-in checks JWTs against the provider's keys, for Entra ID and Amazon Cognito** (decision 0031). A
  `[[authorization_servers]]` entry with `verify = "jwks"` needs no introspection endpoint: the server checks
  the token's RS256 (or another listed asymmetric) signature against the issuer's JWKS, found by `jwks_uri` or
  by the issuer's `/.well-known/openid-configuration`, kept for an hour, and fetched again for an unknown key
  id at most once every 30 seconds; a failed fetch refuses the token. It requires an exact `iss`, an `aud` in
  `audiences` (any string, such as `api://...` or a GUID) or, for tokens with no `aud`, a `client_id` in
  `client_ids`, `exp`, `nbf` and `iat` within `leeway_seconds`, and optionally a `token_use`. New optional
  settings read the provider's claims: `principal_claim`, `scope_claims` with `scope_map`, `groups_claims`
  with `group_aliases`, and `provider_tenant_claim`, which adds Entra's `tid` to the principal in the audit
  trail. App roles in `roles` can entitle machine tokens, and Entra's groups overage is read as no groups.
  Introspection stays the default, and existing sign-in files work unchanged. `deployment.md` section 10
  now shows Entra and Cognito files.
- **Four more mock funds** (`examples/mock-funds/`), fictional and offline: a CLO manager on Azure with SQL
  Server, a long-only equity manager on AWS with Snowflake, an alternatives allocator on Azure with
  Databricks, and a credit hedge fund on AWS with PostgreSQL and DuckDB. Each adopts the platform with its own
  tools, store, server, and acceptance cases, and records where the platform falls short in `FINDINGS.md`;
  `examples/mock-funds/README.md` ranks what they found together. DuckDB joins the dev group for their tests.
- **`get_source_passage` can return the passages around one** (tool version 1.1.0). With `context` 1 or 2,
  it adds that many passages before and after the requested one, from the same document and in reading
  order, each citing its own location. A short PDF passage that starts mid-argument can be read in full
  without a second search. The idea comes from RAGFlow's parent-child chunks, without a second index.
- **`find_related_signals` can search part of the corpus** (tool version 1.2.0). `source_prefix` keeps the
  sources whose location starts with it, such as `notes/`, and `published_from` and `published_to` keep
  those whose published date overlaps the range; undated sources are left out of a date search, with a
  warning. Keyword, mention, vector, and graph search all apply the filter in the store, before the limit,
  on SQLite and PostgreSQL alike. It narrows a search and is not access control. The idea comes from
  RAGFlow's metadata filter.
- **`qaos legacy` drafts tools from a fund's existing Python** (decision 0029). `qaos legacy scan PATH` reads a
  package with `ast`, never importing it, and classifies each public function and method as *expose as is*,
  *needs a facade*, or *needs a service*, with the reasons: missing hints or docstrings, pandas data, module
  settings, environment variables, databases, files, printing, network calls, state, slow set-up, and caches.
  `--json` prints it for machines, and `--write FILE` writes an editable TOML inventory. `qaos legacy wrap
  INVENTORY --out DIR` drafts typed facades, a server file registering every tool with `FirmApp.expose`, a
  FastAPI service with `FirmApp.call_service` stubs for stateful code, and a `check_app` test that fails while
  any `TODO` is left; it never overwrites without `--force`. Permissions follow what the scan saw. The output
  is a draft for a developer to finish, not finished code.
- **`qaos legacy scan` tells a module cache from state.** A module-level memo dict, or a connection opened
  once, makes a facade with a `TODO(review)` on freshness, not a service; on the pilot's `kestrel_quant`,
  services fell from 20 of 26 callables to 8.
- **Drafted facades are safe on several threads.** They run legacy code under one lock, so concurrent calls
  that print no longer leave `sys.stdout` pointing at stderr.
- **The draft is a package.** `qaos legacy wrap` writes an `__init__.py` and relative imports, so a firm's
  server imports `legacy_tools.server` without changing `sys.path`.
- **A drafted facade returns one date of a whole table.** When legacy code returns a dates-by-names panel,
  the facade takes `as_of` and returns that date's row (the last by default), with a `TODO(review)`, since a
  long panel is over the 100 KB output limit; a function served as it is gets the same `TODO(review)`.
- **The drafted test's examples fit their parameters.** Optional data parameters get a dataset reference,
  untyped names such as `desk` or `as_of` are hinted and filled as strings, and each guessed value is a
  `TODO(data)` the test lists, so a wrong-typed placeholder no longer passes silently.
- **`check_tool` and `check_app` show an internal error's exception** in their message, in brackets, so a
  firm's own test says why a tool failed without opening the run record.
- **The `quant-legacy` skill** steers a coding agent through scan, review, wrap, test, and fix with the
  developer, and reports done only when the generated test passes.
- **A mock fund's facility for the 0.8.0 pilot** (`examples/pilot-fund/facility/`). Kestrel Point Capital is
  fictional, and its facility is written as its own code, importing nothing of the platform: a deterministic
  SQLite warehouse of three years of prices, positions, trades, signals, benchmarks, average daily value, and a
  vendor factor model, with planted known answers; a legacy `kestrel_quant` package with simple signal and
  report functions and a stateful risk engine; sixteen research documents, one carrying an injected
  instruction; a standard-library mock identity provider answering RFC 7662 introspection with a tenant and
  groups; and desk entitlements in the access-file format. Tested in `tests/pilot_fund/`. Its known answers
  state each signal's mean rank IC, IR, and Newey-West t-statistic both as planted (a signal on day t against
  day t+1's return, `lag: 0`) and at the platform's default `lag: 1`, which `analyze_signal` reproduces.
- **Signal studies and backtests as tools.** `analyze_signal` (1.0.0) reads a signal frame and a returns frame
  by reference, both dates by instruments, and reports mean IC and rank IC, the rank IC's IR and Newey-West
  t-statistic per horizon, quantile mean returns and the top-minus-bottom spread, and the signal's
  autocorrelation, with a summary first. `run_backtest` (1.0.0) trades the same signal as dollar-neutral or
  long-only top-quantile weights, with a trade lag (one bar by default) and costs in basis points on
  turnover, and reports the net returns' annualised return and volatility, Sharpe, maximum drawdown, hit
  rate, turnover, and cost drag, with a benchmark comparison. Both compute through Quant Toolbox's
  `research`, state their timing and cost conventions, warn about look-ahead and short samples, and are
  served only with a dataset store; a backtest is labelled a simulation, not advice.
- **Historical stress and vendor factor models in `analyze_risk`** (2.2.0). Daily, dated asset returns add
  today's weights over each covered `SCENARIOS` window (`historical_stress`), and otherwise a note says why
  there is none. `factor_model` takes a vendor's loadings, factor covariance, and specific variances by
  dataset id and reports the volatility under that model, split into factors, specific risk, and assets; a
  model whose shapes do not line up is refused, naming what is missing. Both fields are additive.
- **`analyze_risk` takes the weights by reference** (2.3.0). `weights_ref` names a dataset instead of inline
  `weights`: `{dataset}` for a frame of dates by assets, whose latest row is the book unless `as_of` names a
  date, or `{dataset, column}` for one row per asset. Missing cells are assets not held and are left out, with a
  note; `conventions.weights` says which row was read. Exactly one of the two is accepted, each refusal names
  what to fix, and the read goes through the access guard, so a refused dataset looks missing. The tool lock
  now counts an input that may also take another type, such as `T` to `T | None`, as a minor change.
- **Agreed cases run as named callers.** A cases file's `[caller]` table, or a case's own `caller`, gives the
  principal and groups a case runs as, and `run_acceptance(..., caller=...)` takes the run's caller in code. With
  an access policy, each case reaches what that caller would; a case with no caller is not run and fails, saying
  why. Without one, the report warns that named callers checked nothing. `qaos eval --access FILE` applies an
  access file, by default the configured one.
- **`quant_platform.build_server_app` builds a firm's server without serving it.** It takes `serve_apps`'s
  arguments, plus `keys`, `runs`, and `sign_in`, and yields the HTTP app `serve_apps` serves, with the same
  catalog, keys or sign-in, access, and run store, so a firm tests its own server in process with Starlette's
  `TestClient` and no patching. A run store given as a path is closed when the block ends; one given as a store
  is the caller's. The [deployment guide](docs/deployment.md#8-add-your-own-tools) and the firm-tools example's
  test use it.
- **Opt-in OAuth sign-in on `qaos serve --http` and `serve_apps`**
  ([decision 0028](docs/decisions/0028-oauth-sign-in-on-a-firms-server.md)). A sign-in file, named by
  `QUANT_AGENT_OS_SIGN_IN_FILE` or `--sign-in`, lists the identity providers the server trusts and its resource
  URL. With one, `/mcp` and REST `/v1` accept tokens checked by introspection beside API keys, the token's
  subject is the recorded principal, its groups claim feeds `access.toml`, and the RFC 9728 metadata is
  published. A bad file or an unset secret stops the server from starting, and `qaos doctor` reports each
  provider's settings. Off by default: without a sign-in file nothing changes.
- **The pilot at the mock fund** (`examples/pilot-fund/site/`, `drill.sh`, and the
  [pilot runbook](docs/pilot-runbook.md)). The fund's own server serves the platform's toolsets with its
  warehouse through one `DatasetStore` adapter, its documents, and its legacy code as finished facades and a
  risk-engine service, behind its gateway's sign-in and desk entitlements. `drill.sh` installs the built wheels
  into a clean folder and runs the fund's day offline, timed, from install to audit;
  `tests/integration/test_pilot_fund.py` tells it in process. What it found is in part 5 of the
  [0.8.0 plan](docs/plans/archive/proposals-0.8.md#5-what-the-pilot-found).

- **The tutorial runs on 0.8.0.** It shows sign-in through a firm's identity provider beside API keys, standing
  approvals for named tools, and a new optional Lab 10 that drafts tools from the pilot fund's legacy code and
  runs the finished draft's tests.

### Fixed

- **A drafted legacy service calls its set-up method.** When a stateful class loads in a method such as
  `load()` rather than in `__init__`, and that method is not served, `qaos legacy wrap` now calls it once when
  the service starts, with a `TODO(config)` to confirm it, instead of answering every request with an error.
- **`qaos runs show` lists each run's principal**, so the operator sees who called what without opening each
  run.

### Changed

- **Smaller outputs from wide datasets.** A firm tool that reads many columns of a dataset now cites it
  once (its column count, the first few names, rows, and fingerprint) and gives one missing-value warning
  per dataset, not one per column. Measured on the mock funds: Corvane's currency effect fell from 134,651
  bytes (over the 100,000 limit) to under 5,300, Larchmere's compliance tests from 89,657 to 5,469, and
  Wrenfield's DTS from 67,663 to under 5,300.
- **`analyze_risk` 3.0.0 keeps its window when one asset's history is short.** A held asset with returns on
  fewer than 90% of the dates is left out, its weight reported, instead of every date it misses being cut
  for all (Sablecroft keeps 60 months, not 42; Corvane 109 days, not 29). A weight with no returns column
  is refused naming the assets; an asset with no factor loadings has specific risk only.
- **`analyze_signal` 2.0.0 picks horizons from the dates.** Without `horizons`, daily data gets 1, 5, 21 bars,
  weekly 1, 4, 13, monthly 1, 3, 12, and quarterly 1, 2, 4, stated in `conventions.horizons`; before, monthly
  data got 21 months. It warns when the signal changes much less often than a horizon (a monthly score
  carried forward onto daily dates) and when there are fewer than 30 instruments.
- **`list_datasets` 2.0.0 summarises wide datasets.** A listing names each dataset's first 20 columns, with
  `column_count`, and `prefix` narrows it; `dataset_id` still gives every column of one. Larchmere's 19
  datasets list in 10,517 bytes, down from 25,387.
- **`qaos eval` and `run_acceptance` apply per-caller access.** `run_acceptance` now checks the catalog's access
  policy for each case, and `qaos eval` applies the configured `QUANT_AGENT_OS_ACCESS_FILE`, which it ignored
  before. A cases file run where an access file is configured needs a `[caller]`, or its cases fail unrun.
- **`QUANT_AGENT_OS_PREAPPROVED_PERMISSIONS` warns at start-up** that it approves the permission for every tool
  the server serves, and `qaos doctor` says so and shows per-tool standing approvals. It works as before.

## [0.7.0] - 2026-11-17

0.7.0 is the first tagged release since 0.5.0; it includes 0.6.0, which was never tagged. Quant Toolbox stays at
0.6.0, released by this tag.

### Added

- **The analytics tools report more of Quant Toolbox 0.6.0.** `analyze_performance` (2.1.0) adds bias-adjusted
  skewness and excess kurtosis, the best and worst period, the Sharpe ratio's standard error, the probabilistic
  Sharpe ratio against 0, and the minimum track record, and with a benchmark, up and down capture and
  correlation. `analyze_risk` (2.1.0) adds the portfolio's 95% Cornish-Fisher value at risk, its Gaussian
  expected shortfall, its Herfindahl index, and its effective positions. Every new number states its
  convention and comes with `computed` evidence; the existing fields are unchanged.

### Changed

- **App Factory needs pytemplate-uv 3.2** (`factory` extra, `pytemplate-uv>=3.2,<4`). It offers the new bundled
  `library` profile, a typed package without a command line (`qaos app new library my-lib`), and the
  `devcontainer` and `release` components; `release` adds a PyPI trusted-publishing workflow for `v*` tags. A
  template pack's errors now count as an invalid request, so they exit with code 1 like other invalid specs.
- **Generated applications use more of Quant Toolbox 0.6.0** (`quant-apps` 2.2.0).
  - `strategy-backtest` reports what costs take: the annual cost drag, the cost per unit of turnover, and the
    break-even cost in basis points. Walk-forward takes `purge`, the bars dropped from the end of each training
    window (0 by default, so results are unchanged).
  - `risk-monitor` has a `historical_stress` section, today's book over twelve named US equity windows from 2007
    to 2024, from daily prices; a window the prices do not cover says so. Exposures add the Herfindahl index.
  - `alpha-research` reports each signal quantile's annualised mean return and the rank IC information ratio,
    and can winsorize or z-score the signal per bar (`winsorize` and `zscore` in `config.toml`, off by default).

## [0.6.0] - 2026-11-17

Quant Toolbox is now its own package, `quant-toolbox` 0.6.0, released by the same tag; its changes are in
[packages/quant-toolbox/CHANGELOG.md](packages/quant-toolbox/CHANGELOG.md).

### Changed

- **Quant Toolbox is its own distribution, `quant-toolbox`,** a workspace member at `packages/quant-toolbox`
  with its own version, changelog, README, MIT license, and tests
  ([decision 0027](docs/decisions/0027-quant-toolbox-package.md)). The import name is still `quant_toolbox`.
  The `toolbox`, `interactive`, `excel`, and `empyrical` extras now install the matching `quant-toolbox` extra
  at the same release, so installs from a tag with uv keep working; uv resolves the workspace member from
  the same checkout. Installing the platform's wheel file alone, with pip, or from an index also needs the
  `quant-toolbox` wheel, which the release does not yet build (see [releasing](docs/releasing.md)). A missing optional library's error now says
  `uv add "quant-toolbox[<extra>]"`, where the extras are `charts`, `interactive`, `excel`, `pandas`, and
  `empyrical`.
- **Generated applications depend on `quant-toolbox` alone** (`quant-apps` 2.1.0, `quant-baseline` 4.1.0),
  from the repository at the generating release with `subdirectory = "packages/quant-toolbox"`, and on
  `quant-agent-os` only with the `agent-tools` component. A project without agent tools installs no
  business-source-licensed code.

## [0.5.0] - 2026-11-17

Quant Toolbox is new in this release and versioned with it; while it is 0.x, a minor release may change its
API, always with an entry here.

### Added

- **Quant Toolbox** (`quant_toolbox`), the library under Quant Analytics and every generated application,
  so a formula, a table reader, or a report renderer exists once ([decision 0026](docs/decisions/0026-quant-toolbox.md),
  [product page](docs/products/quant-toolbox.md)). MIT licensed, and it imports nothing of the platform. Seven
  subpackages in layers: `data` (tables, price panels, configuration files, checks, synthetic data),
  `performance` (metrics, horizons, drawdowns), `risk` (exposures, Euler contributions, factors, stress),
  `research` (signal statistics, weights, the backtest engine), `report` (documents, charts, run reports),
  `audit` (provenance and run folders), and `testing` (bias checks for a firm's own signals and strategies).
  - **empyrical first, numpy otherwise.** Metrics run through empyrical-reloaded when it is installed and
    through the toolbox's numpy formulas when not; the toolbox cleans inputs first, so both answer the same,
    and a test holds them to 1e-12 on clean data and on constant, one-sided, short, and gappy series.
    `QUANT_TOOLBOX_BACKEND=numpy` forces one. Omega, tail ratio, stability, and alpha gained numpy forms.
  - **Only numpy is required.** pygal draws static SVG charts (the default, with no script and no link),
    plotly's graph objects draw interactive ones, openpyxl reads and writes workbooks, and pandas converts
    tables for notebooks; each loads in the function that needs it, and a missing one names its extra.
  - **A locked API.** `tests/toolbox/api.lock.json` records every public name and signature; a change needs
    the lock rewritten and an entry here.
- **Extras:** `toolbox` (numpy, pygal), `interactive` (plotly), `excel` (openpyxl), and `empyrical`.
  `analytics` is now `toolbox` plus `empyrical`.

### Changed

- **Quant Analytics computes through Quant Toolbox.** `quant_analytics.metrics` and `quant_analytics.risk`
  are removed; import `quant_toolbox.performance` and `quant_toolbox.risk`, whose undefined metrics are NaN
  rather than None. The tools' names, schemas, and numbers are unchanged, and `conventions["source"]` names
  the backend. The analytics toolset needs numpy rather than empyrical, so it also runs on the numpy backend.
- **Generated applications build on Quant Toolbox** (`quant-apps` 2.0.0, `quant-baseline` 4.0.0). A project
  depends on `quant-agent-os[toolbox]` from the release that generated it, `@v0.5.0` by default, and every
  profile asks where to install it from (`quant_agent_os_source`; a git source's `@ref` becomes a uv `rev`).
  It no longer carries copies of `metrics.py`, `risk_metrics.py`, `tables.py`, `document.py`, `horizons.py`,
  `excel.py`, `evaluation.py`, `report.py`, or `synthetic.py`, and its tests cover its own code, with bias
  checks from `quant_toolbox.testing`. Reports draw charts with pygal, or with plotly when `config.toml` sets
  `charts = "interactive"`. To take a later toolbox fix, move the tag and run the project's tests.
- **`FirmApp.expose` takes a data parameter hinted as a union with a NumPy array,** such as Quant Toolbox's
  `ndarray | Sequence[float]`, and passes the array, so a toolbox metric can be exposed unchanged. The
  tutorial's Lab 5 exposes `quant_toolbox.performance.max_drawdown`.
- **A spec's `quant_agent_os_source` reaches a user pack,** so a fork of a built-in pack installs Quant Toolbox
  from where the spec says.

- **The tutorial is written for a fund's CEO and CTO,** and checked on 0.4.0. It generates a `risk-monitor`
  application, customizes it at each of the four levels, serves it to an AI client with `FirmApp`, and then
  tests authentication (keys, scopes, expiry, revocation) and authorization (an access file, refusals, and an
  auditor's key), each lab ending with what it shows. `examples/tutorial/env.sh` gains `call` and `get`
  helpers, and `lab_first_tool.py` is removed: Lab 5 registers an existing function with `expose` instead.

### Removed

- **`quant-lab`'s `metrics` component.** Its metrics come from Quant Toolbox in every project, so a spec that
  names the component is refused.

### Fixed

- **The tutorial's Labs 5 to 7 work as written, from any folder.** `examples/tutorial/env.sh` finds the clone
  it is in, so sourcing it in a new terminal, or from the generated application, no longer points `$REPO` at the
  wrong folder; it prints what it set and the line to source in a new terminal, and drops the unused `KB`. The
  server runs in the foreground in a second terminal, so a port still held by an earlier server shows as an error
  instead of a silent "Unknown or revoked API key". Each lab starts with a `cd` to its folder, the Claude Code
  step starts and removes its connection in the folder it was added in, and `call` says when no server answered.

- **A firm's own check no longer breaks a generated `risk-monitor`'s tests.** The tests of the built-in limits and
  tools ran every check in `firm/checks.py` too, so adding one, as the project invites, failed them. The example
  in that file also failed the project's lint (`zip` without `strict`).
- **A tool registered with `FirmApp.expose` names its code's version when the package is an editable install,**
  as a project under development usually is. Before, `code_version` was empty, because an editable install
  records only a `.pth` file.

## [0.4.0] - 2026-11-15

### Fixed

- **A program a tool runs returns at its timeout,** even when a process it started left its process group, and
  its output no longer grows memory or disk: only the tail is kept as it is read. When a program exits by itself,
  what it left running in its process group is killed too (POSIX). Before, an escaped process kept the call
  waiting until it exited, and a noisy program's whole output was held in memory (`run_command`).
- **A firm's service tool cannot be steered to another endpoint.** A path argument that is empty, `.`, `..`, or
  holds `/` or `\` is refused, where it could have changed which path of the service the call reached, directly
  or through a proxy that decodes `%2F` (`FirmApp.call_service`).
- **Stored runs and logs lose the secrets error messages quote:** a password in a URL, a bearer token, and a
  value after a secret-sounding name such as `password=`. The log filter also redacts the embedding API keys
  `qaos` holds.
- **An exactly hedged portfolio has no volatility** in `analyze_risk` (2.0.1). Rounding left a volatility near
  1e-10, which made a diversification ratio of about 1.5e8 and contributions from noise.
- **The configured log level applies.** `QUANT_AGENT_OS_LOG_LEVEL` and `log_level` in `config.toml` were read and
  never used. `qaos` now logs every platform package at that level to stderr, and stops when the level is not
  a known one.
- **An approval store that fails approves nothing, and the call is recorded,** with the detail kept for the
  operator. Before, the error was raised out of the executor, which promises to record failures.
- **The install commands name a tag that exists.** The README and getting started installed from `v0.3.0`, which
  was never pushed.

### Changed

- **App Factory needs pytemplate-uv 3.1 or later** (`quant-agent-os[factory]`). Its `python` profile gains the `mcp`
  component, a standalone MCP server, which a spec may now name.
- **A generated project is a starting point, and no command upgrades it**
  ([decision 0025](docs/decisions/0025-templates-are-starting-points.md)). pytemplate-uv 3.1 removed
  `pytemplate update`. The packs no longer say that later template updates skip `config.toml` and `firm/`, and the
  `quant-apps` pack drops the rule that made them skip. To take a later fix, generate a fresh project from the newer
  template and compare. Packs: `quant-apps` 1.0.1, `quant-baseline` 3.1.1, `agent-tool` 1.0.1.
- **`qaos app template list` prints every template as `pack/profile`,** the name `qaos app new` takes, with each
  pack's version and where it came from.

### Added

- **Git packs are held to a commit and a digest.** `qaos app template add` records both for what it fetched.
  `--commit` and `--digest` refuse a pack that differs, so a moved tag cannot change what you build from. The
  values are the ones pytemplate-uv's `--template-commit` and `--template-digest` take.
  `qaos app template check NAME` fails when a cached git pack's files changed after it was fetched.

## [0.3.0] - 2026-11-11

### Removed

- **The `qaos hosted` command group: tenants, plans, and usage export.** Each firm runs its own installation, and
  there is no multi-tenant service. A firm that needs separate desks runs one installation for each. OAuth and the
  approval page move, unchanged, to `quant_platform.identity`, for a firm's own server. See
  [decision 0023](docs/decisions/0023-no-hosted-service.md).

### Changed

- **The license is now the Business Source License 1.1,** from the commit that adds it. Anyone may read,
  modify, and evaluate the code; production use needs a commercial license; and each version becomes
  Apache 2.0 four years after its release. Versions up to v0.2.0 and earlier commits stay MIT, and so do
  `skills/`, `clients/`, and the template packs. See
  [decision 0019](docs/decisions/0019-business-source-license.md).
- **`quant-lab` projects use Typer** (the `quant-baseline` pack is now 3.1.0), like the `quant-apps` applications.
  The commands and flags are the same. Generated projects depend on `typer`, their script points at `cli:app`, and a
  mistake in data or parameters now exits with status 1 and a message, not a usage error with status 2.

### Added

- **Register a firm's own functions in a few lines.** `FirmApp.expose(desk_var, returns=Series)` serves an
  existing typed function as a tool: the input schema comes from its type hints, the descriptions from its
  docstring, and a parameter marked `Series`, `Frame`, or `Prices` takes a dataset reference and reaches the
  function as a list, a NumPy array, or a pandas object. Every result carries the data's fingerprints, the
  code's version, the stated convention, and `computed` evidence. `serve_apps` serves apps beside the
  platform's toolsets, and `check_app` tests them in a firm's CI, with an optional schema lock. The
  firm-tools example's own file shrank from 47 lines of code to 20, none of them platform code. See
  [add your own tools](docs/deployment.md#8-add-your-own-tools) and
  [decision 0024](docs/decisions/0024-registering-a-firms-functions.md).
- **Serve a firm's internal service as a tool.** `FirmApp.call_service(desk_limits, url=...)` takes a typed stub
  for the schemas and sends each call to a fixed host, with GET or POST, and an optional bearer token from an
  environment variable. Data references are sent as values, the JSON answer is checked against the stub's return
  type, redirects are not followed, and results carry `retrieved` evidence. The tool needs `network`. See
  [internal services](docs/deployment.md#8-add-your-own-tools).
- **Applications for each stage of a fund's work.** `qaos app new` now builds `alpha-research`, `strategy-backtest`,
  `risk-monitor`, and `performance-report`. They chain through ordinary files, and each works as generated and is
  meant to be changed: choose your tear sheet's sections, and add your own signals, portfolio rules, risk checks, and
  report sections in a `firm/` folder. `performance-report` covers returns by horizon, return tables, risk basics, Excel
  input and output, and a month-by-month reconciliation against reference figures. See
  [Quant App Factory](docs/products/quant-app-factory.md#applications-for-each-stage-of-a-funds-work) and
  [decision 0022](docs/decisions/0022-one-application-per-stage.md).
- **The Portfolio Intelligence demonstration.** `examples/portfolio-intelligence/demo.py` runs a fictional
  firm's tool, data, research, access rules, and audit trail over real HTTP and MCP, with no model, and
  `--serve` runs the server for a real client. [The guide](docs/demo.md) has a ten-minute script.
- **Per-caller access.** `qaos serve --http --access access.toml` gives groups of keys their own tools and
  datasets, with `qaos keys new --group`, and anything not listed is denied. Tool lists and errors show a caller
  only what it may reach, a refused dataset looks like a missing one, and refusals are recorded for auditors.
  A firm can connect its own entitlement system through `AccessPolicy`. Nothing changes without an access
  file. See [decide who reaches what](docs/deployment.md#9-decide-who-reaches-what).
- **A firm's own tools on the server.** `compose(extra_tools=...)` serves your Python tools beside the
  platform's, under the same permissions, validation, limits, and recording, and `serve_http` and
  `serve_stdio` are public. Your own `DatasetStore` feeds the analytics tools too. See
  [add your own tools](docs/deployment.md#8-add-your-own-tools) and `examples/firm-tools`.
- **A notebook path.** `quant_platform.open_platform()` opens the home's knowledge store, datasets,
  and run log in one call. `platform.data.put("fund", df)` adds a pandas DataFrame or Series for the
  session, with the same date, alignment, and missing-value handling as a CSV file, and writes
  nothing to the home. See [getting-started.md](docs/getting-started.md#use-it-from-a-notebook).
- **Parquet datasets.** With the new `parquet` extra (pandas and pyarrow), `qaos data add` takes a
  `.parquet` or `.pq` file. It is converted to CSV when added, so tools and the server are unchanged,
  and the fingerprint is the stored CSV's. The dataset limits still apply.
- **A firm vocabulary.** `qaos ingest DIR --vocabulary firm.toml` merges your own signal and factor
  names over the bundled vocabulary. The store keeps the result, so serving and later ingestion match
  what ingestion saw.
- **API key expiry and reload.** `qaos keys new --expires-in-days N` sets an `expires` time on a
  key. A running HTTP server re-reads the keys file when it changes, so issuing or revoking a key
  needs no restart. **While the file is missing or invalid, the server accepts no key.**
- **A `busy` call status.** Each executor runs at most 16 tool calls at once in one bounded pool,
  instead of one new thread per call. A call beyond that returns `busy` with `retry_after_seconds`
  (REST: 503 with `Retry-After`), and spends no quota or approval. A timed-out call keeps its slot
  until its thread returns.
- **A local embedder.** The new `local-embeddings` extra adds `--embedder local`: semantic search
  with `BAAI/bge-small-en-v1.5` on your machine, off by default. On the 21 real papers it raises
  topic MRR from 0.899 to 1.0 and paraphrase hits from 0.833 to 1.0, and still abstains on all 28
  off-topic questions. Ingestion takes about 3 minutes instead of 10 seconds. It is not in the `all`
  extra because `onnxruntime` has no Python 3.15 wheel.
- **`record.result()`** returns a call's output, or raises `ToolCallError` with its status and a
  hint. `Platform.call` still never raises.
- **A `doctor` service in both compose files,** so `qaos doctor` checks the deployed volumes. It now shows the
  version, really opens the run store (a store the server would refuse used to read `ok`), and checks an access
  file. Its output holds no secrets, so it can go in a support ticket, and a test checks that.
- **Backups, upgrades, and rollback for a team server.** [Operations](docs/operations.md) covers each volume, what
  to do when a store refuses to open, and rollback, which is a restore of the backup taken before the upgrade. New
  `backup` and `restore` compose services stream the volumes as a tar, one volume or all. `restore` reads the whole
  archive before it changes anything.
- **An upgrade drill and a no-network install.** `deploy/upgrade-test.sh` builds a real tagged release, seeds it,
  upgrades to this commit, rolls back, and checks that runs and answers survive, on SQLite or PostgreSQL. Operations
  covers `docker save` and `docker load`, what needs network and when, and `QAOS_POSTGRES_IMAGE` for a loaded image.
- **`abstained` on `find_related_signals`,** true when no passage qualified, so a client or an acceptance test need
  not infer it from empty `passages`.
- **Retention and audit export.** `qaos runs prune --older-than 90d` removes old ended runs with their calls and
  retrieved text, and overwrites the freed space. Nothing removes runs unless an operator asks, and audit events and
  usage events always stay. `qaos runs export` writes the audit trail as JSON lines for a firm's own log system, with
  hashes and statuses but no arguments or outputs. See [retention and export](docs/operations.md#retention-and-export).
- **`qaos eval --gold cases.toml`,** an operator command that runs agreed test cases against the served tools: numbers
  within a stated tolerance, a question that must find a source, and a question that must abstain. It writes a pass or
  fail report in Markdown or JSON, with the platform version, the hash of the cases file, and the data versions, to attach
  to acceptance. See [check it against agreed cases](docs/operations.md#check-it-against-agreed-cases).
- **The security model says who is responsible for what.** A trust-boundary diagram, a table of what the platform and the
  firm each do, what is stored where, and what this does not protect against. [The review](docs/security-review.md) now
  covers a firm's own tools, per-caller access, and the operator commands. It stays an AI agent's review, and recommends an
  independent one before production use.

### Changed

- **The docs have one route:** README, then getting started, then the tutorial. `docs/walkthrough.md` is
  gone, with its quant-project guide and limitations now in the product docs. `architecture.md` describes
  what exists today, at half the length. The engineering plan is reduced to what is open, and finished plans
  are in `docs/plans/archive/`.
- **Quant Research is described as what it measures:** cited keyword search with entity linking and a small
  graph of extracted facts, plus optional semantic search. Nothing about retrieval changed.
- **The App Factory profile `quant-research` is now `quant-lab`,** so it no longer shares its name with
  the Quant Research product: `qaos app new quant-lab my-lab`. Specs that name the old profile are
  refused with the new name, and the `quant-baseline` pack is now 3.0.0, also at its public mirror. The shortcuts `python-cli` and `fastapi-service` are now `python` and
  `fastapi`.
- **The README leads with what a firm connects and operates:** its own tools, research, and data, under its control, on a
  server it runs. Analytics reads as workflows on the platform, and App Factory moves below as optional. No measured claim
  changed.

### Removed

- **`kind` in app specs, and the quant-baseline 1.x names** `alpha-research`, `backtest`, and `report`.
  A spec names `template` and `profile`. A spec with `kind` is refused and says what to set.
- **The FTS5 fallback.** A SQLite without FTS5 is now refused with what to do, instead of ranking
  keyword search by a second, simpler path. Python builds from uv include FTS5.
- **The mock `hashing` embedder.** `--embedder hashing` and `open_research(vector=True)` are gone; it
  was a test double and now lives with the tests. Use `--embedder local`, or pass an `embedder`.
- **The `usage` service in `deploy/compose.yaml`.** A single firm's server has no need of it; usage export stays
  a hosted feature, as `qaos hosted usage export`.

### Fixed

- **Noise reported as a Sharpe ratio.** `analyze_performance` returned figures such as 4.5e16 for a
  constant series, and a similar information ratio when returns and benchmark differ by a constant.
  Both are now undefined, as documented. Generated quant projects had a similar flaw: `beta` against a
  constant market returned noise and is now NaN. Existing generated projects keep the old code.
- **Two messages named the removed `dataset push`.** `list_datasets` and the undated-alignment
  refusal now name `qaos data add`.

- **The install command pins Python 3.13.** Without it, uv may choose 3.15, where the `analytics`
  extra compiles `bottleneck` from source and fails if the machine has no working C compiler.
- **The tutorial matches 0.2.0.** All its labs were run again: its setup check named a removed
  command, Lab 7's `show.py` no longer printed the open questions, and Lab 6 counted tools no longer
  served. It now uses one home, so `--store` and the other path flags are gone from its single-store
  labs.
- **The team-server guide taught a command that does not exist.** Adding a dataset is `datasets add`, not
  `datasets push`, and the backup advice now names the `datasets` volume. The doc test now resolves each
  `docker compose run` line in the guide and the compose files against the service and the real commands.
- **`qaos ingest` no longer downgrades a newer knowledge store.** An older version ingesting into a store from
  a newer one stamped the file with its own schema version, as the read-only error told operators to do. It now
  refuses, on SQLite as PostgreSQL already did, and says to upgrade or restore instead.
- **An invalid API keys file no longer puts key hashes in the error.** The message repeated the input.
- **Access rules that would silently not apply.** Keys with groups on a server with no access file now draw a warning at
  start-up and from `qaos doctor`, because the groups do nothing there. A custom server whose catalog's access policy is not the configured access file is warned that the
  file does not apply, and the start-up check reads the keys already loaded, so a keys file that changes meanwhile no
  longer stops the server.

## [0.2.0] - 2026-11-05

One install, one command, one home, and a smaller surface. **This release breaks existing setups,
with no migration:** the old commands and environment variables are gone, and files are not moved
for you. Install again from the tag, then run `qaos doctor`, which warns about a store in
`./.quant-research` or an old `factory-runs.db`; move those to the home by hand. Reconnect clients
with `qaos connect`, because their server command changed. See
[getting-started.md](docs/getting-started.md).

### Removed

- **The orchestrator** ([decision 0016](docs/decisions/0016-clients-orchestrate.md)):
  `Orchestrator`, `Platform.run`, `ModelProvider`, `FakeModelProvider`, `Plan`, the `plan-schema`
  command, and the `QUANT_AGENT_OS_MODEL_PROVIDER`, `_MODEL_NAME`, `_API_KEY`, and
  `_MAX_PLAN_STEPS` settings, which had no effect. Only a fake model could ever drive it; clients
  do the planning. `PlanStep` is now `ToolCall`, in `quant_agent_os.runtime`.
- **`generate_strategy` and `plan_app` are no longer served by the platform.** `research_report`
  now returns the cited `spec`, and `check_spec` returns the exact files.
- **`quant-factory serve-mcp --confirm-in-client`.** Creating a project is a terminal command.

### Changed

- **One command, `qaos`**, replaces `quant-agent-os`, `quant-research`, `quant-factory`, and
  `quant-platform`: `ingest`, `search`, `strategy`, `data add|list`, `keys new`, `runs`, `serve
  [--http]`, `catalog`, `app ...`, and `hosted ...`. `serve` is the one way to start a server;
  `quant-research serve-mcp` and `serve-api`, `quant-factory serve-mcp`, and `quant-platform
  serve-http` are gone, and `--toolsets` serves any subset. `data add` takes its id from the file
  name unless given `--id`. `info` became `doctor`.
- **One wheel with extras** ([decision 0018](docs/decisions/0018-one-wheel.md)). The five
  distributions are now one, `quant-agent-os`, with extras `analytics`, `server`, `pdf`, `postgres`,
  `factory`, and `all`. Sources moved to `src/` and tests to `tests/`; import names did not change.
- **One home.** `QUANT_AGENT_OS_HOME` (default `~/.quant-agent-os`) holds `config.toml`, `.env`,
  `knowledge.db`, `datasets/`, `runs.db`, `api-keys.toml`, and `factory.toml`, and every command
  uses it without flags. Factory runs join the one run store, replacing `factory-runs.db`.
- **`.env` is read only from the home, never the working directory**, which a client that launches
  the server chooses. `config.toml` may set paths and the log level, and refuses permissions: those
  come only from the environment or the home's `.env`.
- **One environment prefix.** `QUANT_RESEARCH_SCHEMA` and `QUANT_RESEARCH_EMBEDDING_TIMEOUT` are now
  `QUANT_AGENT_OS_*`. `QUANT_RESEARCH_VOYAGE_API_KEY`, `QUANT_RESEARCH_OPENAI_API_KEY`, and
  `QUANT_FACTORY_SETTINGS` are gone: use `VOYAGE_API_KEY`, `OPENAI_API_KEY`, and the home.
- **Hosted features moved to `qaos hosted`** ([decision 0017](docs/decisions/0017-hosted-behind-a-command-group.md)):
  `hosted serve` takes `--tenants`, `--approval-url`, and `--resource-url`, and `tenant` and
  `usage` are under `hosted`. The default `qaos serve --http` serves one team with API keys. Their
  modules moved from `quant_agent_os` to `quant_platform.hosted`. (Removed by [decision 0023](docs/decisions/0023-no-hosted-service.md).)
- **App Factory is off by default on the server**, and the plugin no longer installs it. Add it with
  `--toolsets research,analytics,factory`. Its commands are under `qaos app`.
- **The `quant-strategy` and `quant-app-factory` skills need server 0.2.0**, because they rely on
  `research_report` returning `spec` and `check_spec` returning the exact files.

### Added

- **`qaos init [--sample]`** makes the home and can load a sample corpus and dataset, now in the
  wheel. **`qaos connect claude|cursor|vscode`** prints a client's config, or with `--write` adds
  it to the project's file. **`qaos doctor`** checks the home, store, datasets, extras, and
  permissions, and says how to fix what is off.
- `qaos serve` takes `--embedder` and `--embedding-model`, so vector search works on the one server.
- `Platform.report(goal, calls)` runs named calls as one recorded run and returns the
  evidence-linked report. `examples/your-own-model` drives the tools from your own model.

## [0.1.2] - 2026-11-05

A correctness release: analytics could report wrong numbers with no warning. **If you ran
`analyze_performance`, `analyze_risk`, or `research_report` on daily or weekly data without passing
`periods_per_year`, or compared datasets dated like `20240102`, please recompute those results.**

### Fixed

- **Analytics no longer change a number silently.** `analyze_performance`, `analyze_risk`, and
  `research_report` used to annualise any series as monthly unless told otherwise, so daily data
  reported a Sharpe ratio about 4.6 times too low, with no warning. They now infer the frequency
  from the dataset's dates, warn when a given value disagrees, and refuse to guess when there are
  no dates. **Calls with inline values must now pass `periods_per_year`.**
- **`YYYYMMDD` and `YYYYMM` dates are dates.** They were read as a numeric column, so datasets
  skipped the alignment check, and a benchmark one row off computed a wrong beta with status `ok`.
- **Series from different datasets are joined on their dates**, and the rows left out are
  reported, instead of the call being refused for any difference.
- **Files with gaps load.** Blank and `NaN` cells are kept as missing, and the rows are left out of
  a calculation and counted. Nothing is filled in. Repeated dates and dates out of order are now
  refused, because returns compound in row order.
- Returns that look like percentages get a warning.

### Added

- `quant-agent-os dataset push --index COLUMN` names the date column, and the command reports the
  frequency the dates show. `list_datasets` reports it too.
- A hands-on [tutorial](docs/tutorial.md): eight labs with flow charts, sample data, things to
  try, and a feedback template. Its files are in `examples/tutorial/`.

## [0.1.1] - 2026-11-03

A security release for remote servers: two of the security review's findings are fixed (F-1
and F-5), and F-2 to F-4 remain open ([docs/security-review.md](docs/security-review.md)). No
tool, schema, or storage changes.

### Security

- **Internal errors no longer reach callers** (security review F-5). A tool that raises
  `ValueError` or `LookupError` still returns its message, because tools raise those for
  requests the caller can fix. Any other exception, and `KeyError` or `IndexError`, returns
  "failed with an internal error" with the call id. The exception text is kept in the run
  record's `error_detail` for the operator; `GET /v1/runs/{id}` leaves it out.
- **Introspection is bounded** (security review F-1), so unauthenticated requests cannot make
  the server flood a tenant's identity provider. A provider's refusal is cached for 30 seconds,
  and each provider gets at most 600 introspections a minute and 8 at once
  (`IntrospectionVerifier(introspections_per_minute=, max_concurrent=)`); beyond that a token
  is refused without asking.

## [0.1.0] - 2026-11-03

The first release (MVP), for local use and self-hosted team servers. All five packages ship at
0.1.0, and every tool at 1.0.0 ([tools changelog](docs/tools-changelog.md)). Known
limitations: a public, multi-tenant endpoint needs the steps in
[docs/security-review.md](docs/security-review.md) first (open findings F-1 to F-5), and the
model-provider features (B-12, B-15, B-16, B-20) are not in this release.

### Changed

- The run store is at schema 5 (usage events, B-36); older stores upgrade in place.
  `RunRecorder.resume` takes the original steps (B-35). `RunStore.add_call` takes the call's
  usage event, and `RunRecorder` takes `toolsets` (tool name to toolset).
- Calls have a new status, `quota_exceeded`, with `retry_after_seconds` on the record, in
  `failure_details`, and in the REST response (B-36). `ToolExecutor` takes `usage` (a
  `UsageGate`) and `max_output_bytes`; `RunStore` has `count_billable`.
- The team Docker image serves the platform (`quant-platform serve-http`: research and
  analytics over MCP and REST) instead of `quant-research serve-api`, with a read-only
  `datasets` volume and an operator `datasets` service. The platform's App Factory toolset is
  now an optional extra, `quant-agent-os-platform[factory]`, and is not in the image (B-33).
- `apps/quant-ai-assistant`, a superseded placeholder, is removed; `quant-factory`'s
  settings-configured factory is public as `default_factory()` (B-31).
- The agent surface costs clients less context (B-30, [plan](docs/plans/archive/agent-surface.md) P1):
  - **Leaner definitions.** `tools/list` and `GET /v1/tools` drop the `title` keywords pydantic
    derives from names, and Quant Analytics serves only `analyze_performance` and
    `analyze_risk`: `annualized_return` and `max_drawdown` remain importable
    (`SINGLE_METRIC_TOOLS`) but are not in `analytics_tools()`. Definition bytes per turn fall
    20%, from 10 tools to 8.
  - **Concise search.** `find_related_signals` takes `detail` (`concise` by default, or
    `full`). Concise returns 300-character previews and no edges repeated from an entity's
    path; rankings, entities, and evidence are unchanged.
- Quant App Factory asks less and prints less (B-29):
  - **One-command start.** `quant-factory new quant-research my-lab --defaults` writes the spec
    and creates the project after one confirmation; add `--yes` for scripts.
  - **Only questions that apply.** The database component asks only for the secrets its kind
    uses (none for SQLite or DuckDB), and components are a numbered menu.
  - **Quiet output.** `plan` and `create` print a summary by default; `--verbose` lists the
    reasons, dependencies, and every file.
  - **One way to name a target.** Docs and `new` use `template` and `profile`, `kind` remains
    a documented shortcut, and every documented spec is checked in the tests.
- Quant baseline projects are now one `quant-research` project (B-28 S1, quant-baseline
  2.0.0):
  - **Commands.** `study`, `backtest`, and `report` subcommands, plus `check-connection` with
    the database component. These replace three separate projects and the `--check-connection`
    flag.
  - **Parameters.** Research parameters live in a generated `config.toml`, and flags override
    them for one run.
  - **Old names.** `kind = "alpha-research"`, `"backtest"`, or `"report"`, and those profile
    names, still work for one release: they build `quant-research` and warn.
  - **Prompts.** `quant-factory new` skips the profile question when a template has one
    profile.
  - **Tools.** Projects with `agent-tools` offer `evaluate_signal`, `backtest_signal`, and
    `render_report` together.
- Quant research runs are experiments (B-28 S2):
  - **One folder per run.** Each `study` or `backtest` writes its own folder under `results/`
    and never overwrites another.
  - **Provenance.** `results.json` (version 2) records a SHA-256 fingerprint of the price data,
    the code version, and the time.
  - **Parameter snapshot.** A `config.toml` in the folder holds the exact parameters, and
    `--config` pointing at it repeats the run.
  - **Report.** `report` defaults to the latest run and shows the provenance. Runs print a
    one-line headline, and `--out` is replaced by `--results DIR` and `--label`.
- Quant research projects have a `walk-forward` command (B-28 S3). It chooses the lookback
  per fold on training data only, from a small grid, by net Sharpe or rank IC, and reports
  out-of-sample results only, with a folds table.
- Quant research backtests take an `exposure` (B-28 S4): `dollar-neutral` (default),
  `beta-neutral` (zero beta to the equal-weight market, rolling betas), or `long-only` (top
  quantile, with information ratio and tracking error against the equal-weight market). Every
  backtest reports its realised beta.
- Quant research reports compare runs (B-28 S5): `report RUN ...` puts parameters, metrics,
  calendar-year returns, and provenance side by side, and every report with a return series
  gets an SVG equity curve and a calendar-year table.
- Quant research projects read their data from `config.toml` (`data = "demo"`, `"database"`,
  or a price file), so commands need no data flag (B-28 S6). Agent tools (`evaluate_signal`,
  `backtest_signal`, `walk_forward_signal`) read that data instead of taking inline prices,
  take no paths, return metrics without series, and declare `network` for PostgreSQL.
- `quant-factory` records runs in `factory-runs.db` beside `factory.toml`, so
  `QUANT_FACTORY_SETTINGS` moves both.

- Serving `find_related_signals` with a hosted embedder now needs `network` both granted and
  pre-approved (`QUANT_AGENT_OS_PREAPPROVED_PERMISSIONS`), because each `network` call needs
  an approval.
- Python 3.15 is supported and tested in CI (3.11–3.15 on Linux, macOS, and Windows).

### Fixed

- Quant baseline studies now use the backtest's trade timing (B-27 R1). A study scored a
  signal against the return starting at the signal's own close, while the backtest trades one
  bar later, so a signal with a one-bar edge looked strong in the study (rank IC 0.27) and
  earned nothing in the backtest. Studies, IC decay, and quantile spreads now measure returns
  from the trade, using `config.TRADE_LAG`; results record the lag, and both CLIs take
  `--lag`. Regenerate existing projects, or re-run studies, to get comparable numbers.
- Quant baseline backtests and studies no longer drop delisting losses (B-27 R2). A held
  asset whose prices stop now earns `config.DELISTING_RETURN` (default -30%) once instead of
  0, and studies count it instead of dropping the asset. Positions are carried through price
  gaps, which settle at the price ratio when prices resume. Results count forced exits.
- Quant baseline backtests rebalance on a schedule and let holdings drift (B-27 R3).
  `config.REBALANCE_EVERY` (21 bars for daily data, 4 weekly, 1 monthly; `--rebalance-every`)
  sets the schedule. Trades are the target minus the drifted holdings, so costs now include
  the drift that a constant-weight book must trade back, which was modelled as zero. Results
  add `annual_turnover`.
- Quant baseline IC t-statistics use Newey-West (HAC) standard errors (B-27 R4), with at
  least horizon - 1 lags, so overlapping forward returns no longer inflate them. IC decay
  reports a t-statistic at each horizon (`ic_decay_mean_rank_ic`, `ic_decay_t_stat`), which
  replaces the `ic_decay` series.
- Quant baseline loaders parse dates (B-27 R5). CSV, Parquet, and database dates become
  `datetime.date`, so order is checked as dates rather than text. Dates must be ISO
  (`2024-01-09`) and unique; other formats are refused with an example. Synthetic panels use
  weekdays, and the price tools take optional `dates` (warning when they are missing).
- Quant baseline signals default to the standard definitions (B-27 R6): 12-1 momentum
  (a year's return, skipping the latest month) and one-month reversal, scaled to the data's
  frequency. Momentum takes `skip` (`--skip`), results record the parameters used, and bad
  parameters or data are reported as CLI errors rather than tracebacks. The old momentum
  default (20 bars, skip 1) is `--lookback 20 --skip 1`.
- Quant Research on real papers (measured on 21 arXiv papers, `docs/plans/real-corpus-eval.md`):
  - Searches for things the corpus never mentions now return no passages instead of
    passages that share a few common words.
  - Typed relations are no longer read from tables, reference lists, run-on sentences, or
    entity types a predicate cannot join. Labelled precision rose from 0.30 to 0.75.
  - PDF text has ligatures expanded and line-break hyphenation undone, so terms such as
    "momentum" match across line breaks.
  - Stores re-process on the next ingest, because the extractor (`rules-v5`), chunker
    (`page-v2`), and PDF loader (`pdf-v2`) versions changed.
- Serving and searching open the knowledge store read-only, so they never migrate or write it,
  and a read-only mount works. Answers read one consistent corpus state. Snapshots are built
  and published atomically. The schema migration is atomic and can be re-run.
- Hosted query embedding has a deadline inside the tool timeout and degrades to the other
  channels on failure. Repeated queries are cached instead of sent to the provider again.
- MCP: `openWorldHint` is also set for `external_action` tools, and a missing `mcp` extra
  gives the install hint instead of a traceback.

### Added

- Metering (B-36, [decision 0015](docs/decisions/0015-metering-quotas-and-entitlements.md)
  P7.1):
  - **A usage event per call.** Every recorded call gets one, in the same transaction: tenant,
    principal, interface, tool and version, toolset, status, duration, and input and output
    bytes, never arguments or outputs. `ok`, `error`, and `timeout` are billable.
  - **Usage export.** `quant-platform usage export [--tenant T] [--from D] [--to D]
    [--by day|tool] [--format csv|jsonl]`, an operator command; the team compose file has a
    `usage` service for it.
- Plans and limits (B-36, decision 0015 P7.2):
  - **Plans in the tenants file.** `[plans.<name>]` sets `toolsets`, `calls_per_minute`,
    `monthly_calls`, and `max_output_bytes`; a tenant names its `plan`
    (`quant-platform tenant add --plan`). Out-of-plan tools are not listed.
  - **Checked before a call starts.** A refused call records `quota_exceeded` and is not
    billable; REST answers 429 with `Retry-After`. The rate limit is per process; the monthly
    quota counts billable usage events.
  - **Approval page limits.** Five failed submissions deny a request; each client address may
    submit 30 forms a minute.
- Tool compatibility (B-36, decision 0015 P7.3; [tools changelog](docs/tools-changelog.md)):
  - **Semver tool versions.** Every tool is `1.0.0` (was `"1"`); `@tool(version=...)` must be
    `MAJOR.MINOR.PATCH`. `Deprecation` marks a tool's replacement and removal date, shown in
    its description and in MCP `_meta` (`qaos/version`, `qaos/deprecated`).
  - **A tool lock.** `tool-versions.lock` records each served tool's version, permissions, and
    schemas; the tests fail when a schema changes without a big enough bump
    (`quant_agent_os.tools.compatibility`).
  - **Server info.** The `server_info` tool and the `qaos://server/info` resource give the
    platform version, every tool's version and deprecation, and the registry digest. MCP
    `resources/list` lists resources without variables. Each skill checks the major.
  - **One version.** Every package is released at the same version.
- Operations (B-36, decision 0015 P7.4):
  - **OpenTelemetry per call.** A span `execute_tool <tool>`, the counter `qaos.tool.calls`,
    and the histogram `qaos.tool.duration`, labelled by tenant, tool, and status, never
    arguments, outputs, callers, or keys. Only the API is used, so it does nothing until an
    operator configures an SDK; `opentelemetry-api` is now a direct dependency of the `mcp`
    and `api` extras. `ToolExecutor` takes the `tenant` it serves.
  - **Service levels.** Availability and p95 latency per tool in
    [deployment](docs/deployment.md), with an example Grafana dashboard in
    `deploy/observability/`.
  - **Security review.** [docs/security-review.md](docs/security-review.md) checks the remote
    surface against the OWASP API Top 10 and the MCP security best practices, with five open
    findings and the steps before a public endpoint.
- Skills and client packaging (B-32, [plan](docs/plans/archive/agent-surface.md) P3):
  - **Skills.** Four instruction-only skills in `skills/`: `quant-research`,
    `quant-analytics`, `quant-strategy`, and `quant-app-factory`. They teach cited search,
    data by reference, numbers quoted as computed, cited strategy specs and reports, and App
    Factory specs created locally. Each states the minimum server version it needs. A test
    checks that every name a skill uses is served, and that every served tool, prompt, and
    resource is taught.
  - **Claude Code plugin.** `claude plugin marketplace add yuxuzi/quant-agent-os`, then
    `claude plugin install quant-agent-os@quant-agent-os`, installs the platform server and
    the skills.
  - **Cursor and VS Code (Copilot).** `clients/` holds the same server command with the
    skills as a rules file, generated from the skills.
  - **The platform server finds its store.** It reads `QUANT_AGENT_OS_STORE` or
    `~/.quant-agent-os/knowledge.db`, and starts without the research tools, with a warning,
    when there is none.
  - **Efficiency.** The agent-efficiency evaluation counts the skills: 1,114 bytes of
    descriptions per turn, with calls and success unchanged.
- Approving without leaving the client (B-35, [decision 0014](docs/decisions/0014-approvals-in-the-client.md)):
  - **Approval page.** With `quant-platform serve-http --approval-url URL`, a call that waits
    for an approval sends the MCP client to `/approve/<id>` (URL elicitation). An approver
    key (new scope `runs:approve`, never combined with `tools:call`) approves it once, and
    the retried call runs in its original run. Four eyes outside the `local` tenant,
    configurable with `separate_approver`.
  - **Local confirmation.** `quant-factory serve-mcp --confirm-in-client` serves
    `create_app` and `check_app`, and the client asks the user to confirm each call.
- Tenants and OAuth (B-34, [decision 0013](docs/decisions/0013-identity-and-tenancy.md)):
  - **Many tenants on one server.** `quant-platform serve-http --tenants FILE` serves each
    caller its own tenant: its knowledge store (a PostgreSQL schema or SQLite file), datasets,
    toolsets, and permissions. `quant-platform tenant add/list/disable` manage the file.
  - **The tenant comes from the credential.** `api-key new --tenant`, an OAuth token's tenant
    claim; runs record the tenant, and `/v1/runs` shows only the caller's.
  - **OAuth 2.1 for MCP connectors.** Tokens from the identity providers listed in the tenants
    file are checked by introspection: active, audience, pinned issuer, and tenant. The server
    publishes the Protected Resource Metadata, and its 401s point to it (`--resource-url`).
  - **Operator commands per tenant.** `quant-research ingest/search --schema` and
    `quant-agent-os dataset push/list --tenant`.
- Remote MCP (B-33, [decision 0012](docs/decisions/0012-remote-mcp-over-http.md)):
  - **`quant-platform serve-http`** serves MCP at `/mcp` and REST at `/v1` on one port, with
    the same API keys, policy, and run store. Add it to Claude Code with
    `claude mcp add --transport http <url>/mcp --header "Authorization: Bearer <key>"`.
  - **Stateless Streamable HTTP** with JSON responses. A missing or unknown key gets 401; each
    MCP method checks the key's scope (`tools:list` or `tools:call`); calls are recorded with
    actor `mcp-http` and the key's principal; DNS-rebinding protection admits loopback and
    `--allowed-host` names. `quant_agent_os.mcp.http.add_mcp_route` adds it to any app.
- One MCP server for every toolset (B-31, [plan](docs/plans/archive/agent-surface.md) P2):
  - **Platform server** (`apps/quant-platform`): `quant-platform serve-mcp` serves the
    research, analytics, and factory toolsets (`--toolsets` narrows them), and
    `quant-platform catalog` lists what a client will see.
  - **Resources and prompts.** `ResourceSpec` (a URI template read through a tool, with that
    tool's permissions, limits, and run record) and `PromptSpec`. Resources:
    `qaos://passage/{chunk_id}`, `qaos://strategy/{focus}`, `qaos://dataset/{dataset_id}`,
    and `qaos://template/{template}[/{profile}]`. Prompts: `research_signal`,
    `report_on_signal`, `analyze_returns`, and `draft_app_spec`.
  - **Datasets by reference.** `quant-agent-os dataset push FILE --id ID` adds a CSV table to
    `QUANT_AGENT_OS_DATASETS_DIR`; `list_datasets` describes them; with a dataset store,
    `analyze_performance` and `analyze_risk` take `{dataset, column}` references, and each
    dataset's fingerprint becomes a data version. Analysing a year of daily returns now costs
    the model about 125 argument bytes instead of 3,750.
  - **`research_report`**: a cited, evidence-linked report on a signal, with metrics of a named
    series, in one call. A fixed plan, no model.
- Typed, actionable results for agents (B-30 P1):
  - **Output schemas.** Every MCP tool definition carries `outputSchema` and a `title`; clients
    validate `structuredContent` against it, and `check_tool` does too.
  - **Failure hints.** A failed call reports `status`, `error`, `hint` (what to do next), and
    `retryable`, as MCP `structuredContent` and in the REST call response
    (`quant_agent_os.runtime.failure_details`).
  - **Untrusted text.** Research results that carry corpus text say `"trust": "untrusted"`,
    and the research server tells clients never to follow instructions in passages.
  - **Agent-efficiency evaluation** (`tests/evaluation/agent_efficiency.py`): definition,
    argument, and result bytes, calls, and success for typical tasks over the MCP servers,
    with a baseline the default suite enforces.
- A PostgreSQL knowledge store with pgvector (B-14, the `postgres` extra with
  `psycopg[binary]`; [decision 0004](docs/decisions/0004-knowledge-store.md)).
  - **Usage.** `--store postgresql://user@host/db` works with every `quant-research` command,
    and `open_research` takes the URL too.
  - **Same answers.** It gives SQLite's answers for the same corpus: keyword search is FTS5's
    BM25 computed in SQL, and ties break in the same order.
  - **Contract tests.** They run every case on both stores against an SQLite reference. CI
    runs them against `pgvector/pgvector:0.8.6-pg17`.
  - **Passwords** come from `PGPASSWORD` or `.pgpass` and are redacted from every message.
  - **pgvector is optional.** Without it, the vector channel reports unavailable.
- The team server runs on PostgreSQL too (`deploy/compose.postgres.yaml`).
  - **Roles.** The server connects as a role that can only read, and ingestion connects as
    the schema's owner.
  - **Network.** PostgreSQL sits on an internal network.
  - **Smoke test.** It covers both stores, and checks that the server's role is refused
    writes by permission.
- A Docker team server (B-19, [docs/deployment.md](docs/deployment.md)).
  - **The image.** `deploy/Dockerfile` builds an image that runs `quant-research serve-api`
    as a non-root user. It holds code only: the locked dependencies of Quant Research with the
    `api` and `pdf` extras, on Python and uv base images pinned by digest.
  - **Compose.** `deploy/compose.yaml` mounts the knowledge store and API keys read-only and
    the run store writable. It runs with a read-only root filesystem and no capabilities,
    publishes on loopback only, and adds operator services for `ingest`, `keys`, and `runs`.
  - **CI.** A new job runs `deploy/smoke-test.sh` on every pull request. It builds the image,
    checks that the image holds no data or secrets, and brings the server up with `docker
    compose up`. It then checks authentication, a real call, and the principal on the
    recorded run.
  - **Storage.** It uses the SQLite store for now; PostgreSQL follows with B-14.
- A REST interface with scoped API keys (B-18, [decision 0011](docs/decisions/0011-rest-api-and-api-keys.md);
  optional `api` extra with FastAPI and uvicorn):
  - **Serving.** `quant-research serve-api` serves the research tools over HTTP on
    `127.0.0.1:8000` by default. It lists tools, calls them, and reads runs, through the same
    executor and run recorder as MCP, so a REST result equals the MCP result.
  - **Keys.** `quant-agent-os api-key new --principal alice --scope tools:call` prints a key
    once and stores only its SHA-256 hash, in `~/.quant-agent-os/api-keys.toml` or
    `QUANT_AGENT_OS_API_KEYS_FILE`. The scopes are `tools:list`, `tools:call`, and
    `runs:read`. They narrow access and never widen the permission policy, which stays
    read-only by default.
  - **Audit.** Every REST call is a run with actor `rest` and the key's principal, on the run
    and on every audit event (run-store schema 3; older stores upgrade in place).
  - **Defaults.** The server does not start without an enabled key or a run store, offers no
    route to approve calls, publishes no schema pages, caps request bodies at 5 MiB, and warns
    when bound beyond loopback.
- `analyze_risk` in Quant Analytics (B-21). From a portfolio's weights and its assets' returns,
  it returns annualised volatility and each asset's marginal, component, and percent
  contribution to it. The contributions are Euler's, so they add up exactly, and a negative
  share marks a hedge. It also returns gross and net exposure and the diversification ratio.
  With factor returns, it adds OLS factor exposures for the portfolio and each asset, and the
  share of portfolio variance each factor explains, with the specific share as the remainder.
  Collinear factors and short samples are flagged. empyrical has no risk decomposition, so the
  formulas use numpy; known-answer tests pin every convention, and the single-factor beta
  matches empyrical's. Like `analyze_performance`, it needs no permissions.
- `generate_strategy` in Quant Research (B-17). It drafts a structured strategy specification
  for one signal, factor, or strategy from the user's corpus. The spec has sections for
  signals, universe, data, methods, metrics, risks, and context. Risks are what contradicts
  or explains away the focus. Every item cites the passages that state it, and anything the
  corpus leaves undecided (parameters, a missing universe or dataset) becomes an open question
  rather than a default. The spec is not code and is not built by a model, so the same corpus
  snapshot always gives the same spec. The tool is read-only; `quant-research strategy
  "trend following" --json` prints the same spec locally.
- Quant Analytics (`packages/quant-analytics`, B-13; decision 0010). The `analyze_performance`
  tool returns a series' performance in one read-only call. Without a benchmark it gives
  annualised return and volatility, Sharpe, Sortino, Calmar, Omega, maximum drawdown, tail
  ratio, stability, value at risk, and hit rate. With a benchmark it adds alpha, beta, active
  return, tracking error, and information ratio. Each result carries its conventions,
  warnings, and computed evidence. The formulas are empyrical-reloaded's, pinned by
  known-answer tests; pyfolio was considered and not used, because it adds only plotting at
  more than twice the footprint. The example `annualized_return` and `max_drawdown` tools now
  come from this package.
- A quant review of the templates and App Factory (`docs/plans/archive/quant-review.md`).
  - **Measured flaws.** The study and the backtest use different trade timing, delisted
    positions lose nothing, and costs ignore drift.
  - **Plan.** Fixes in three tested phases, B-27 to B-29: correct numbers, then one project
    with out-of-sample results, then less to decide.

- App Factory review fixes:
  - **Connection check.** It runs only for built-in templates, and redacts URL-encoded forms
    of secrets too.
  - **TLS.** Generated PostgreSQL connections verify the server certificate by default
    (`sslmode=verify-full`).
  - **Pack drift.** The approval for `create_app` binds a digest of the previewed pack, and a
    pack changed after its preview is refused.
  - **Retries.** `quant-factory check` (the `check_app` tool, approved per call) re-runs an
    existing project's checks.

- Template forks and registered packs (B-26):
  - `quant-factory template fork` copies a built-in profile into your own pack, optionally
    renaming it, then checks and registers it.
  - `template check` loads a pack and plans every profile.
  - `template add` registers a local pack, or a git pack pinned to a tag and cached locally.
  - `template list` shows the built-in and registered templates.
  - Specs can name a registered template.
  - Walkthrough §11: settings, questionnaire, study, backtest, report, and fork, on database
    prices.

- Database guidance (B-25):
  - **The `data-database` component** of `alpha-research` and `backtest` loads prices with
    one read-only query from PostgreSQL, SQLite, or DuckDB.
  - **The generated app** reads credentials only from `DATABASE_URL` or `DATABASE_PASSWORD`,
    ships a `.env.example`, and has a `--check-connection` flag.
  - **Saved connections.** Specs can name a connection saved in `factory.toml`.
    `quant-factory new` offers saved connections and saves new ones.
  - **The factory's check.** `quant-factory create --check-connection` passes only the
    referenced variables and redacts them from the output.

- Guided specs and factory settings (B-24; decisions 0007 and 0008 accepted):
  - **Read-only tools.** `describe_template` lists a template's profiles, components,
    questions, and runtime settings, with secret ones marked. `check_spec` reports `ready` with
    the exact files and the spec as TOML, or every problem.
  - **Commands.** `quant-factory new` asks a template's questions in the terminal.
    `quant-factory serve-mcp` serves the guiding tools to Claude (not `create_app`).
  - **Factory settings.** `quant-factory settings` edits `~/.quant-agent-os/factory.toml`:
    identity, plus connections that hold environment-variable names, never secrets.
  - **Specs.** `AppSpec.settings` holds runtime settings as values or `env:NAME` references.
    Author, email, and license default from the settings file, then `git config`.

- Quant baseline templates (B-23):
  - **Profiles.** App Factory's `quant-baseline` pack has `alpha-research`, `backtest`, and
    `report`, with the kinds of the same names. The projects are portable numpy projects with
    one `metrics` module and known-answer tests.
  - **Bias tests.** Every project checks for look-ahead, the trade lag, and cost ordering, and
    carries a `LIMITATIONS.md`.
  - **Components.** Optional `data-parquet` and `agent-tools`.
- **App specs.** `AppSpec` accepts `template` (a built-in pack, `bundled`, or the path of
  your own pack), `profile`, and `answers`. `kind` stays a shortcut.

- Planned quant templates and a guided App Factory (`docs/plans/archive/app-factory-questionnaires.md`,
  backlog B-23–B-26, proposed decisions 0007–0009):
  - `quant-baseline` templates (`alpha-research`, `backtest`, `report`), with bias tests;
  - user packs;
  - stateless guidance (`describe_template`, `check_spec`, `quant-factory new`);
  - a factory settings file, with secrets as environment-variable names only;
  - database setup;
  - template forks.
- Approval gate (B-09, decision 0005 accepted).
  - **Gate.** `write_local_data`, `execute_code`, `network`, and `external_action` calls need
    a single-use operator approval, bound to the run, the tool, and the input hash. Without
    one, the call records `approval_required`.
  - **Operator path.** `Platform.approve` and `Platform.resume`.
  - **Standing approvals.** `QUANT_AGENT_OS_PREAPPROVED_PERMISSIONS`, empty by default.
  - **Run store.** Schema 2 adds approvals and upgrades version 1 in place.
- `quant_agent_os.runtime.runner.run_command`: run programs with an allowlisted environment
  and a timeout that kills the process tree.
- `quant_agent_os.testing.check_tool`: the platform's contract checks, for tool packages'
  own tests.
- Quant App Factory foundation (B-10):
  - `AppSpec`, `ArchitecturePlanner`, and the `ScaffoldProvider` port;
  - `PytemplateUvScaffolder`, which uses the pytemplate-uv library (`pytemplate.api`,
    `pytemplate-uv>=3.0,<4`; decision 0006);
  - an `agent-tool` template pack;
  - the `plan_app` tool (read-only, with the exact file preview) and the `create_app` tool;
  - `quant-factory plan` and `quant-factory create`.

- Run persistence (B-08): `quant_agent_os.runs` with in-memory and SQLite run stores, a
  `RunRecorder`, append-only audit events, and redaction of secrets.
  - The orchestrator and the MCP adapter record runs when given a recorder.
  - `quant-research serve-mcp` records every call to `runs.db` (`--runs`, `--no-record`).
  - `quant-research runs` lists runs and shows one run in full.
- SDK facade (B-07): `quant_agent_os.sdk.Platform` with `call`, `run`, `get_run`, and `runs`,
  producing the same records as the MCP path.
- A walkthrough (`docs/walkthrough.md`) from a clean checkout to cited answers in Claude Code
  and Claude Desktop, with recorded runs and known limitations, plus an SDK example
  (`examples/quant-research/sdk_demo.py`).
- An opt-in real-paper evaluation (`packages/quant-research/tests/real_corpus.py`) over 21
  pinned arXiv papers, with gold questions and hand-labelled relations.
- Graph RAG answers carry `path`, the cited chain of edges from the query entity, and the
  `quant-research search` CLI shows it with direction. Graph expansion aggregates parallel
  edges into a `support` count.
- A mock world with an answer key (`tests/mock_world.py`), a graph evaluation
  (`tests/graph_eval.py`, baseline `graph_baseline.json`), and an opt-in scale benchmark
  (`tests/research_bench.py`).

### Fixed

- Extraction (`rules-v4`): negated statements no longer become relations, passive voice no
  longer reverses edges, and "X explains Y" is extracted as `Y explained_by X`. Negation counts
  only right before the relation cue, so "X, which is not small, predicts Y" and "not only"
  keep their relation.
- Ingestion re-processes unchanged files when the pipeline (loader, chunker, extractor, or
  vocabulary version) changes, reported as `reprocessed`. This is schema version 3 and is
  migrated in place.
- Graph paths: equally short paths are chosen by total confidence, independent of seed order.
  Excluding the `vector` channel skips query embedding. `GraphEdge` requires
  `support >= 1`.
- Two-hop expansion no longer slows down with repeated facts: 1.1 s to 14 ms p50 at 3,000
  documents.

- MCP server over stdio: `quant_agent_os.mcp.server` (optional `mcp` extra, built on the
  official MCP Python SDK) forwards `tools/list` and `tools/call` to the existing adapter.
  `quant-research serve-mcp --store PATH` serves the read-only research tools to Claude Code,
  Claude Desktop, and other MCP clients. Tool annotations (read-only, idempotent, open-world)
  are derived from declared permissions.

- uv workspace: Core stays at the root; `packages/quant-research` and
  `packages/quant-app-factory` (skeleton) are members, and a contract test enforces the import
  boundaries.
- Run provenance: `call_id`, `run_id`, `started_at`, `input_sha256`, and `data_versions` on
  every `ToolCallRecord`; `run_id`, `registry_digest`, and `data_versions` in `RunMetadata`;
  `deterministic` and `idempotent` flags on `ToolSpec`.
- Quant Research:
  - Markdown and text ingestion with front matter;
  - the bundled `quant-v1` vocabulary and rule-based extraction;
  - a SQLite knowledge store (FTS5, recursive-CTE graph expansion);
  - hybrid keyword, mention, and graph retrieval with rank fusion;
  - evidence packets that cite every passage and graph edge;
  - the read-only tools `find_related_signals` and `get_source_passage`;
  - the `quant-research` CLI;
  - a retrieval-quality evaluation with a recorded baseline;
  - the `examples/quant-research` demo;
  - an optional vector channel (`Embedder` and `VectorIndex` ports, an offline
    `HashingEmbedder`, exact cosine search in SQLite), off by default after a measured
    no-gain result; `--embedder hashing` enables the mock;
  - hosted embedding models over HTTPS with no new dependency: `VoyageEmbedder` (default
    `voyage-finance-2`) and `OpenAIEmbedder`, chosen with `--embedder voyage|openai` and
    `--embedding-model`. Keys come from `VOYAGE_API_KEY` or `OPENAI_API_KEY` as secrets, and
    query embedding makes `find_related_signals` declare the `network` permission;
  - PDF ingestion with page-level citations through the optional extra
    `quant-agent-os-research[pdf]`, with scanned and corrupt PDFs reported;
  - knowledge-store schema version 2 with in-place migration.

### Changed

- Repositioned the project as Quant-Agent-OS: a platform consumed by AI clients over MCP and the
  SDK, with two products, Quant Research (Graph RAG) and Quant App Factory. Rewrote
  `docs/architecture.md` and `docs/ENGINEERING_REVIEW_PLAN.md` (gap analysis, MVP, 30- and 90-day
  roadmap, backlog). Removed the uv-template planning content; `pytemplate-uv` 3.0 is used as an
  external tool.
- Added proposed decision records 0003 (brand and product structure), 0004 (knowledge store),
  and 0005 (approval gates). Marked the Quant AI Assistant placeholder as superseded.

## Foundations (developed before 0.1.0, and part of it)

### Changed

- CI and release workflows use Node.js 24 actions (`actions/checkout@v7`,
  `astral-sh/setup-uv@v10.3.2`, `actions/upload-artifact@v7`, `actions/download-artifact@v8`).

### Added

- A tool contract (`ToolSpec`, `@tool`) with typed pydantic input and output, declared
  permissions, timeouts, and output-size limits; an explicit `ToolRegistry`; and a read-only-by-
  default `PermissionPolicy`.
- `ToolExecutor`, which records every call (ok, invalid input, denied, unknown tool, timeout,
  error) with its version and duration.
- A single bounded `Orchestrator`: provider-proposed plans are validated against the registry,
  allowlist, and step limit before execution.
- `Evidence` and `SourceRef` models that keep computed, retrieved, and interpretation statements
  distinct; structured `Report` output with Markdown rendering.
- A `ModelProvider` protocol and `FakeModelProvider`; `QUANT_AGENT_OS_*` settings with secret
  handling; log redaction.
- An MCP adapter (`tool_definitions`, `call_tool`) over the same executor.
- The `quant-agent-os` CLI: `info`, `plan-schema`, `--version`.
- An offline `examples/portfolio-research` workflow on synthetic data.
- Architecture, configuration, security, and getting-started docs; decision records 0001 and
  0002; and the QuantFoundry engineering plan, moved here from pytemplate-uv.
