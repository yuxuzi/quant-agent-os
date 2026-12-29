# Changelog

Quant Toolbox's own changes. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
the package uses [Semantic Versioning](https://semver.org/): while it is 0.x, a minor release may change its
public API, always with an entry here and a rewritten `tests/api.lock.json`.

## [Unreleased]

## [1.4.0] - 2026-12-29

### Added

- **`performance.bar_returns(listed=)` and `research.run_backtest(listed=)`:** an explicit
  per-row, per-asset listing mask identifies the first unlisted bar as a delisting, including on
  the final row, and books `delisting_return` once. A pre-listing reference price is allowed, but
  prices after delisting and relisting in the same column are refused. The existing per-asset
  `delisted=` declaration remains available as a separate, mutually exclusive input.

### Changed

- **`parse_date` and `parse_dates` read a midnight timestamp written as text** (`2024-01-09 00:00:00`,
  `2024-01-09T00:00:00Z`), as pandas and spreadsheets export a date column, so a tear sheet reads the dates the
  platform's datasets already read. Another time of day is refused, as for a `datetime`. Before, the text was
  refused as not an ISO date (census scenario SC-01).

- **`load_csv` reads the platform's missing values** (`NA`, `N/A`, `NaN`, `null`, `none`, `#N/A`, `#NA`, `#N/A N/A`,
  any case), as the platform's datasets do; before, only a blank was missing and `N/A` was refused. `-` is still
  refused. The cleaning tools' `MISSING_TOKENS` adds `#N/A N/A` (census scenario SC-10).

### Fixed

- **A constant series is not called smoothed.** `unusual_returns` (and `return_notes`, the tear sheet's warnings)
  named a constant series, such as a steady carry, as having "a first-order autocorrelation of 1.00", because
  numpy's standard deviation of a constant can round to about 1e-19. A constant is now told by its range
  (census scenario SC-07).

## [1.3.2] - 2026-12-27

### Added

- **`bar_returns(delisted=)` and `run_backtest(delisted=)`:** one flag per asset the firm declared delisted (an
  instrument master's last date). A declared asset whose price stops only on the last bar is written off at
  `delisting_return` on that bar; without the flag it is a late report, as before. Default None changes nothing.

## [1.3.1] - 2026-12-27

No change to Quant Toolbox: its version follows the platform's release
([decision 0039](../../docs/decisions/0039-tool-versions-follow-the-release.md)).

## [1.3.0] - 2026-12-25

### Added

- **`link_carino_share(effects, total_returns)` (1.3.0):** links one leaf's per-period effects with the TOTAL's Carino
  coefficients, so the leaves' linked shares add up to the total's linked effect. `link_carino` is unchanged.
- **`OptionLeg(strike_scale=)` and `option_payoff` refusing a strike in other units (1.3.0):** `strike_scale` (default 1.0)
  times `strike` is the strike in the spot's units, used by `option_payoff` and `leg_coverage`. `option_payoff` refuses
  a leg whose scaled strike is more than 20 times above or below the spot (the median finite spot, for an array),
  naming the leg and suggesting `strike_scale`. A strike within that factor gives the same payoff as before.
- **`inverse_vol_weights(missing=)` (1.3.0):** `"zero"` (the default) keeps today's result; `"nan"` leaves every
  weight NaN when any variance is NaN, instead of weighting the rest. Another value is refused.
- **`fetch_rows(dates=)`, `SqlDataset(dates=)`, and a `SqlDataset` calendar that is a `SessionCalendar` (1.3.0):**
  `dates` names the columns read as `datetime.date` (a `datetime` when the value has a time), whether the driver
  returns text or a datetime, so a SQLite warehouse needs no `detect_types`; a value that is no date is refused,
  naming the column and row. A dataset's `dates` are read the same way (and in a TOML declaration), and leave as ISO
  text. A long dataset's `calendar` may be a `SessionCalendar`: its sessions between the first and last day held are
  the index. Without them, results are unchanged.
- **`pivot_long(line=)` (1.3.0):** the name of a column holding the source line; a refused repeated pair then names
  its source lines. Without it, the message is unchanged.
- **`account_leaf(dates=, local_returns=, fx_returns=)`, and `account_parent` on a union calendar (1.3.0, decision
  0045, second slice):** a leaf may have its own `dates`; a parent whose children's dates differ runs on their union,
  carries a child's NAV on a session it lacks (price return 0, its cash accruing by its own convention), and waits
  to rebalance a child that has no session. `NodeAccount` gains `dates`, `carried`, `cash_rate`, `balance`, and
  `financing_spread`. With `local_returns` and `fx_returns`, the price source splits into `price` and `fx`. Children on
  one calendar give the same results as before. Sources are split as decision 0045 writes them: cash is `max(b, 0) * c`
  and financing is `min(b, 0) * (c + s)`, so a borrowed balance's base rate is financing, not cash (the total is the same).
- **`research.prices_from_returns(closed=)` (1.3.0, decision 0046):** `closed` (one flag per bar, or per bar and
  asset) marks the bars a market is closed. A closed bar's return must be 0 or NaN (any other value is refused, as
  in `run_backtest`), and its price is the last close carried forward, so a NaN price then means "not listed"
  only. Without it, results are unchanged.
- **`research.account_leaf`, `account_parent`, `NodeAccount`, `NodeBooks`, `NodeValuation`, and `PortfolioEvent`
  (1.3.0):** a node's targets, books, valuation (NAV and P&L by source, adding up to the return to 1e-12), and events,
  for a leaf from its `BacktestResult` and for a parent holding children at weights of its NAV, with cash, a
  rebalance fee, and a rebalance that waits for a closed child. Reproduces decision 0045's worked example.
- **`run_backtest(closed=)` (1.3.0):** one flag per row of `prices`; nothing trades at a closed close, a trade due
  there waits for the next open close, and a closed row's asset returns are declared zero (NaN is read as zero; any
  other value is refused, naming the row). Without it, results are unchanged.

### Fixed

- **An unadjusted split is named on every seed (1.3.0):** a return the size of a split (2-, 3-, 4-, 5- or 10-for-1, or the
  reverse), within the existing tolerance, is named from 35 robust standard deviations out, not 40. On the 100-seed
  census, an unadjusted 2-for-1 on a 1.25%-noise asset sat 39 to 40 deviations out, so 5 seeds got a volatility off by
  up to 0.3% with no warning; they now name the bar.

## [1.2.1] - 2026-12-25

### Fixed

- **`data.sql.fetch_rows` date binds (BA-73, in part):** a `date` or `datetime` bind is typed, not left to sqlite3's
  deprecated default adapters: no `DeprecationWarning`, SQLite receives the same text as before (no result changes),
  and other dialects get the Python value to bind as DATE or TIMESTAMP (Oracle inferred from the compiled statement,
  not run). On SQLite the stored form decides: a `date` for `YYYY-MM-DD` columns, a `datetime` for
  `YYYY-MM-DD HH:MM:SS`. Per-column choice is 1.3.
- **Parity text:** `testing.assert_parity` and `parity_report` call each diagnosis a *candidate pattern* (with its
  evidence, the share of the column's cells it explains), say when several fit that none is established as the
  cause, and say when none fits. Wording only; `StageParity.causes` and the API lock are unchanged.

## [1.2.0] - 2026-12-24

### Added

- **`testing.assert_parity`, `testing.parity_report`, `testing.Tolerance`, `testing.Parity`, `testing.StageParity`,
  and `testing.assert_same_events`:** a rebuild compared with a reference run stage by stage. Each stage is compared by
  `abs(result - reference) <= atol + rtol * abs(reference)` (defaults 1e-12 each), with its own `Tolerance` and
  missing-value policy when it needs one. A failure names the first differing stage, row, and column with both values,
  the largest absolute and relative gaps, the neighbouring rows, and any constant scale, sign, lag, or offset that
  explains it (the causes `quality.frame.compare` names). Events compare as multisets (findings BA-44, BA-101).
  They live in `quality`, beside the causes they use, which exports them too.

- **`research.zscore_by_group`** standardises each bar's signal within its group (such as an asset class), as
  `zscore` does across all assets (finding BA-114 of the second Brackwater round).
- **`quant_toolbox.signals`: signal building blocks (new subpackage, layer 3)**, numpy only, each with its convention
  and NaN handling stated and known-answer tests: `ewm_kernel` and `ewm_mean` (a finite window of `length` rows with
  an e-folding length in bars); `crossover_signal` (the fast minus the slow mean of a cumulative log-return level, in
  analytic standard errors, not a crossover on raw prices); `ewm_zscore` (statistics up to and including the bar);
  `bounded_response` (odd, peaks at 1 at sqrt(2), clipped); `stochastic` (position in the trailing range);
  `hysteresis` (entry and exit bands); `hold_state` (long, short, or flat with a minimum hold and a block on entries);
  `drift_weights` (one bar of buy-and-hold drift).
- **`risk` sizing and caps**: `inverse_vol_weights`; `vol_target_scale` (a scale per bar, with the estimator lag stated
  apart from any trading lag); `ex_ante_vol` and `cap_ex_ante_vol`; `historical_var`; `cap_var` and
  `cap_var_by_group`, which scale down only.
- **`risk` option payoffs**: `OptionLeg` (right, strike, expiry, signed quantity, multiplier), `option_payoff` at
  expiry, and `leg_coverage` (the signed notional a leg protects while in the money).
- **Reading a firm's Oracle database** (findings BA-74, BA-76, BA-77 of the second Brackwater round, whose data
  lives in Oracle): `data.sql.connect(..., session_sql=[...])` runs statements on every new connection (Oracle's
  `ALTER SESSION SET CURRENT_SCHEMA` and `NLS_DATE_FORMAT`, PostgreSQL's `search_path`);
  `data.sql.read_sql_datasets(path)` reads `[datasets.ID]` tables of a TOML file into `SqlDataset`s, refusing an
  unknown key; and `pivot_long`'s refusal of a repeated pair names the result rows that repeat it.

## [1.1.2] - 2026-12-23

### Added

- **`data.model.load_long` reads a long CSV file to a wide table** (finding BA-23 of the first customer round,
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
  another (measured: 1e-7 a bar at double the cost).

- **`period_ends(..., "W")` counts a Friday last session as a week end** (BA-20 of the first customer round,
  `examples/mock-funds/brackwater/adoption`): Saturday shares the Friday's ISO week, so a series ending on a Friday
  dropped its last week. When the calendar never opens on a weekend, that week is now complete. A calendar that trades
  on weekends, or whose last session is before Friday, is unchanged.

- **`risk.ewma_covariance` says when it reads a missing return as zero** (finding BA-21 of the first customer
  round, `examples/mock-funds/brackwater/adoption`). A missing or infinite return counted as 0 (a flat day in the
  EWMA half of a blend) with no message. The documented convention stays, so no result changes, and a
  `UserWarning` now names how many returns were read so; `sample_covariance` still refuses them.

- **`periods_per_year` is a number in the covariance functions** (BA-27 of the first customer round,
  `examples/mock-funds/brackwater/adoption`): `sample_covariance`, `ewma_covariance`, and `volatility_contributions`
  annotate it `float`, not `int`, so a static check accepts a five-day annualisation such as `252 / 5` without a
  type-ignore. The runtime already accepted it; no result changes. API lock updated (annotation only).

- **A restatement names its ids** (BA-13 of the first customer round, `examples/mock-funds/brackwater/adoption`):
  `to_wide`'s `attrs["restated"]` entries gain `names`, the ids whose first posting `duplicates="last"` dropped. Nothing kept changes.

- **A named id is the id, even with no repeated value** (BA-17 of the first customer round): `shape` and `to_wide`
  refused a sparse long frame (one revision per instrument) with "the id column has no repeated value" when `date` and `id`
  were named. A named id is now read as the id; an unnamed one keeps the repeat rule, so an automatic reading is unchanged.

## [1.1.0] - 2026-12-22

### Added

- **`quality.frame.draft`: first rules from a report** (1.1 plan, H2): `qf.draft(report, kind)` returns a
  `Draft` whose `rules` turn on only structural fixes (`sort_dates`, `drop_repeated_rows`), whose `proposals`
  are the semantic and lossy fixes that answer the other findings, each a `Proposal` with the finding as its
  evidence and left off, and whose `unanswered` names the checks no fix answers. `qf.ANSWERS` maps each check
  to its fix. `Rules.to_text` and `Rules.from_text` write and read rules as TOML text, as `to_toml` and
  `from_toml` do a file. `quality.scenarios.Scenario.subject` builds a wide scenario's data, so the same data
  can be served and checked another way (None for the five that compare sources, check a long table, or set
  their own thresholds).
- **`data.model.TABLES` has a seventh standard table, `weights`** (1.1 plan, step 3; finding R-5): `instrument`
  and `weight` required, `portfolio` and `date` optional, keyed by `(portfolio, instrument, date)`. `validate`
  checks a table's key over the key columns it has, so an undated weights table is keyed by instrument; for
  the other six tables, whose key columns are all required, nothing changes.
- **`strategies.StrategyResult` names its strategy and lag** (1.1 plan, step 5c): `name`, `version`, and
  `lag`, set by `walk_forward`, so a ledger can name a candidate and check its trade lag from the result
  alone. They have defaults, so code that builds a `StrategyResult` keeps working.
- **`load_csv` and `parse_dates` take `date_format`** (census 1.1b, P-6): a strptime pattern such as `"%d/%m/%Y"`
  reads every date of the file by that pattern, and a date that does not match is refused, naming its line (or its
  position in `parse_dates`) and the value. Without it, dates are read as before: ISO, or day or month first when
  only one order reads every date.
- **`research.run_backtest` takes cash, financing, and holding costs** (1.1 plan, B2 and B3): `cash_return`, one
  rate or one per bar, is earned on the unfunded balance, which is one minus the weight of the `funded` assets (all
  assets when not given). A negative balance also pays `financing_spread`. With `cash_return`, the book drifts by the
  total return, cash included. `holding_bps`, one rate or one per asset a year, is charged on the gross position per
  bar, with `periods_per_year` (the bars a year: 252 for daily, 52 for weekly). `BacktestResult` gains `cash` and
  `holding_costs` per bar; `gross` now includes cash, and `net = gross - costs - holding_costs`. Everything is off by
  default, so existing results are unchanged. A keyword that would do nothing is refused: `funded` or
  `financing_spread` without `cash_return`, and `periods_per_year` without `holding_bps`.
- **`run_backtest` states the cost basis** in its docstring: `cost_bps` is per unit of one-way turnover (half the sum
  of absolute trades), so a fee per traded notional is twice this rate. No result changes.
- **`risk.sample_covariance`, `risk.shrink_covariance`, and `risk.blend_covariance`** (B4): an annualised sample
  covariance with one degree of freedom; shrinkage of a covariance toward a constant-correlation or diagonal target;
  and a blend of matrices whose weights sum to one. numpy only.
- **`data.align_to_calendar(fill="each")`** (B5): also fills a missing cell from that column's previous session, so one
  market's holiday on a session another market traded is carried over. `fill="previous"` is unchanged.
- **`performance.link_carino`** (B6): Carino linking of per-period effects of any sources. The linked effects sum to
  the compounded return, and a period's effects must sum to its return. The attribution module's "not done" line now
  says that Menchero's linking is not done.

### Deprecated

- **`quant_toolbox.strategies` and `testing.assert_strategy_contract` are deprecated: the strategy protocol moved to
  Quant Strategies** (decision 0044, step 1 of the strategy protocol move). Deprecated in 1.1.0: import it from
  `quant_strategies` (Quant Strategies); removed in 2.0. The copy here is frozen: its names, signatures, and behaviour
  do not change, so projects generated at 1.0.9 run unchanged. Importing `quant_toolbox.strategies` emits a
  `DeprecationWarning`. The API lock is unchanged; the protocol's known answers and contract tests are in the
  repository's `tests/strategies`.

### Fixed

- **Excel serial dates passed to `data.parse_dates` now get the same conversion guidance as
  `data.load_csv`**, including the ISO date that the first serial represents.
- **`report.tear_sheet` refuses simple returns below -100%** with the offending date and value,
  while keeping its likely percentage-unit diagnosis. Gains above 100% remain report warnings;
  exactly -100% remains governed by the existing convention. The lower-level `performance.analyze`
  keeps its quality-warning behavior for percentage-like inputs.
- **`performance.bar_returns` (and so `research.run_backtest`) no longer delists a price blank only on
  the last bar** (finding C-8): no later bar can tell a late report from a delisting, so that bar
  returns 0 and nothing exits. A price that stops before the last two bars is a delisting, as before.

## [1.0.9] - 2026-12-17

### Added

- **`quant_toolbox.strategies`: a strategy is a rule from history to weights, run walk-forward** (1.0.9 plan, step S1). `History` (read-only copies of the bars up to the one it is called on: `returns`, `prices`, `dates`, `assets`, `held`, `extra`) is all a rule sees, so it cannot read later data, even through `.base`. `Strategy` (name, version, `rule(history, **params)`, `params`, `limits`, `convention`, `warmup`, `cost_bps`) has a `spec_hash` (SHA-256 of canonical JSON of name, version, and params; params that are not JSON are refused at construction), and it is called on prices, so it is a `testing.Strategy`. `Limits` (`long_only`, `max_weight`, `gross`, `net`, `groups`, `group_max`) are checked on every weight a rule returns, and a breach raises `LimitError` naming the bar and the asset or group; nothing is clipped. `walk_forward(strategy, returns, *, dates, assets, rebalance, cost_bps, lag, extra) -> StrategyResult` calls the rule at each flagged bar from the warmup on, holds the weights until the next, and runs `research.run_backtest` with the same lag and costs; its `StrategyResult` has the backtest, the decisions, the `spec_hash`, the conventions, warnings, the bar `dates`, and the `cost_bps` charged, so net returns rebuild at any rate (1.0.9 plan, step 1b); `target_weights` gives the weights of the last bar. Both refuse a wrong shape or a missing weight, naming the bar (`StrategyError`); a refusal on the first decision also names the warmup and says it may be too short. `testing.assert_strategy_contract(strategy, prices=None, *, extra=None)` checks first that two runs decide the same weights and give the same returns (named "not deterministic"), then that the weights decided up to a bar, at the three fixed quarters and at up to five bars where the rule re-decides, do not change when later closes do (which catches a one-bar look-ahead that returns cannot show), then the bias checks, with the edge check at zero cost, then one finite weight per asset after the warmup, the limits on random walks, and a delisted asset held at 0 after it. `extra` is the builder of a prepared panel the rule reads through `history.extra`; the contract rebuilds it from every price panel it uses, so a leak in the panel is refused. `quant_toolbox.strategies.examples` has `equal_weight`, `inverse_volatility`, and `momentum` with their ready `EQUAL_WEIGHT`, `INVERSE_VOLATILITY`, and `MOMENTUM` strategies and stated conventions. Plan: [release-1.0.9](../../docs/plans/release-1.0.9.md#the-protocol-quant-toolbox-numpy-only). `testing.assert_strategy_contract` takes `assets=` (passed to every `walk_forward` it makes, and the random walks then have that many columns), and with none it names its columns by the keys of the rule's `limits.groups`, so a sector cap keyed by a firm's own asset names is checked on those names (1.0.9 finding F-109-S02).
- **Three example strategies with known answers, and tutorial chapter 10** (1.0.9 plan, step S2). `quant_toolbox.strategies.examples` has `equal_weight`, `inverse_volatility` (sample volatility, ddof 1, zero or missing volatility gets 0), and `momentum` (top 1 / `quantiles` by compounded return, then `cap_weights` if `max_weight` is given), each a rule and a ready `EQUAL_WEIGHT`, `INVERSE_VOLATILITY`, or `MOMENTUM` `Strategy`; known answers on a 3-asset panel, and each passes the contract. `examples/toolbox-tutorial/10_strategies.py` writes a rule, wraps it, contract-checks it, walks it forward, gives its target weights, and refuses a planted one-bar leak; the tutorial is now ten chapters.

## [1.0.8] - 2026-12-14

### Added

- **`quality.frame.compare`: two tables of the same figures, side by side, in a notebook** (compare plan step C2). `qf.compare(left, right, *, value=None, dates="exact", ids=None, columns=None, start=None, end=None, atol, rtol) -> Comparison` aligns a wide or long table on its dates and ids (a long side is pivoted with `to_wide` for `value=`), then classifies every shared cell as equal, differ, missing on the left, or missing on the right; a blank on both sides is equal, and a zero against a blank is named. `Comparison` has `structure` (a `Structure`: columns and dates on one side only, dtypes that differ, each side's frequency, the overlap and its share of each side's grid, and any time of day or time zone dropped), `columns` and `rows` (counts per column and per date, with the largest and mean absolute difference and the correlation for numeric columns), `breaks` (every break, differences first and the largest first), the aligned `left` and `right`, `diff`, `mask`, `kinds`, and `style()`. `dates="period"` matches dates by the coarser side's frequency; `ids=` takes a mapping or a function, with `qf.ids.strip_suffix`, `upper`, and `chain`. Tolerances follow numpy's `isclose` (defaults `atol=1e-8`, `rtol=1e-5`) and may be mappings by column. Causes and `normalize=` are in the next entry. Needs the `pandas` extra. Plan: [quant-toolbox-compare](../../docs/plans/quant-toolbox-compare.md#4-values-equal-different-or-missing-on-one-side).
- **`quality.frame.shape` and `quality.frame.to_wide`: a DataFrame's layout, and the pivot from long to wide** (compare plan step C1). `qf.shape(df, date=None, id=None) -> Shape` reads the layout from column dtypes and repetition only: `wide` (dates by one numeric column per asset, percent text and Excel serial dates included), `long` (dates, one text id column that repeats, and numeric value columns), `cross_section` (one row per asset, no date), or `unknown` with the reason. It names the date and id columns it chose, `date=` and `id=` override them, and two readings that both fit are refused by name. `qf.to_wide(df, *, date, id, value, duplicates="refuse")` pivots a long frame to dates by ids for one value column (a dict of frames, one per field, when `value=None` and there are several); a repeated (date, id) is refused naming the first three, `duplicates="last"` keeps a restatement, and `"first"` keeps the first. The wide frame's `attrs` record `source_shape`. Needs the `pandas` extra. Plan: [quant-toolbox-compare](../../docs/plans/quant-toolbox-compare.md#1-shapes-wide-long-and-converting-both-to-wide).
- **`cleaning.Versions.record` keeps a version a text plan cannot describe**: a table already fixed (for example by a `quality.frame` scale, sign flip, or join) is kept as the next version with its changes, under the same commit lock. Its `vN.made.json` holds `made_by` (what made it, as JSON) and the parent's source and fingerprint, in place of a plan. `cleaning.from_fixed(fixed)` turns a `qf.fix` result into the table and the changes `record` takes; it refuses a frame that repeats a date.
- **`quality.frame.compare` names the causes before it counts** (compare plan step C3). Before the cell counts, `compare` tests the values both sides have for six systematic differences: a `scale` (right is left x 100, 0.01, 10000, or 0.0001, with the median ratio within 1% and the scaled values equal), a `sign` flip, a `lag` of one period either way, a constant `offset` on at least 95% of dates, `levels` against `returns` (one side positive and slowly moving, the other centred near zero), and a `restatement` (every column of at least three breaks on at most 5% of the dates, holding at least half the breaks). Each `Cause` (new, exported from `quality.frame`) has its `kind`, `column` (None for the frame), `share` of the cells it explains, `text`, and `applied`. `Comparison.causes` lists them, the headline and display show them, and `Structure.renames` lists probable renames: a column only on one side whose values equal a column only on the other on at least 95% of at least three dates, with the share that agree; the one-side column must take at least three distinct values, so two constant columns are not a rename. `compare(..., normalize=True)` applies only the scale, sign, and lag causes that explain at least 95% of a column's cells, then compares again; `Comparison.right` then holds the values compared. Offsets, levels, restatements, and renames are named, never applied, and a rename never changes the columns. Plan: [quant-toolbox-compare](../../docs/plans/quant-toolbox-compare.md#5-causes-systematic-differences-named-before-they-are-counted).

- **`source_mismatch` shares the compare core; `[compare]` in `qf.Rules`; `Comparison.to_notice`** (compare plan step C4). `source_mismatch` now uses the cell rule and the cause tests that `compare` uses, with the same tolerance it had (`mismatch_tolerance`, absolute), and its message gains `Named cause: ...` when a cause explains the mismatch; its findings are otherwise unchanged, and a test records them on every `quality.scenarios` case. `Rules.compare(atol=, rtol=, dates=, ids=)` sets the options `qf.compare` takes: numbers or a mapping of column to number for the tolerances, `"exact"` or `"period"` for `dates`, and a mapping of names, or the name of a function given at run time, for `ids`. They are saved as a `[compare]` table that `from_toml` reads back equal. `Rules.compare_options(functions=None)` returns them as keywords for `qf.compare`, and an `ids` function is taken from `functions=` by name. `qf.run` refuses rules that have `[compare]` rather than drop it. `Comparison.to_notice(*, name="compare", source="", link="", limit=10)` returns a `Notice`: info when the frames agree, a warning otherwise, with its key changing only when the causes, the breaking columns, or the one-side columns change. The numpy core moved to `quant_toolbox.quality._compare` (cell rule, neighbours) and `quality._causes` (the cause tests, formerly `quality.frame._causes`); `Cause` is still exported from `quality.frame`. `Rules` keeps its fields: the settings are a `compare` step kept last in `check_steps`, written as the `[compare]` table, so the API lock gains no changed line. `qf.compare` now classifies cells by the same core rule as `source_mismatch`, so an infinity is never equal (an infinity equal to itself was equal under `np.isclose`) and a blank pair is equal; the rule for a finite pair is unchanged. Tutorial chapter 9 (`examples/toolbox-tutorial/9_compare.py`) runs a two-vendor comparison end to end. Plan: [quant-toolbox-compare](../../docs/plans/quant-toolbox-compare.md#7-where-it-lives-and-what-it-reuses).
- **`qf.compare` names two more causes: `zeros` and `dates`** (compare fix round, census K5 T-15 and T-5). `zeros`: the right side writes 0 where the left is blank, named for the frame when such zeros are at least half of the cells only the right side fills; `normalize=True` blanks them when they are 95%. `dates`: with `dates="period"`, the sides date the same period on different days (a month-start against a month-end), named and applied. In exact mode, when `dates="period"` would match more than half of the dates, a structure line says so. No parameter is added; `Cause.kind` takes the two new values.
- **`to_wide` records the postings it drops** (census K5 T-14): with `duplicates="last"` or `"first"`, `attrs["restated"]` lists each date posted twice with its ids and how many changed, and `attrs["duplicates"]` the rule; `compare` names them as a restatement.

### Changed

- **`qf.compare` reads a long side with a date posted twice** (census K5 T-1, T-2): it keeps the last posting and names the restatement (applied), where it refused before with advice to pass `duplicates='last'`, which `compare` does not take.
- **Scale, sign, and lag are tested together** (census K5 T-10, T-11): a vendor in percent and one period late is named as both, and `normalize=True` applies both; at the five such census pairs no cell agreed before. An offset is named only when it explains more cells than the best scale, sign, and lag, so a percent-and-lag pair no longer names a false fee.
- **A vendor's move is the file's** (census K5 T-19): once at least half the columns move the same way, `normalize=True` applies that move to each other column it makes no worse, such as a column of zeros, without naming a cause there.
- **The date a lag moves the right's values past is left out** (census K5 T-18): after `normalize=True` applies a lag, the edge date has no right value to compare, so it is dropped from the comparison with a structure note, not counted as a break in every column.
- **A restatement is judged after normalize, on the cells both sides fill** (census K5 T-12, T-13): percent units or zeros written for blanks no longer hide a restated date.
- **Probable renames are tested under a scale and a one-period lag, and only on informative dates** (census K5 T-7, T-8): the dates a column's most common value fills are left out, at least three others must agree, and each column keeps its best match only. At the census pairs, suffix renames under percent units are now found, and the false suggestions on steady returns (255 at one pair) are gone.
- **A cause found in several columns is one cause** (census K5 T-16, T-17): the headline and the notice title count kinds of difference; `cause_lines` gives one line with the columns counted; `to_notice` lists the breaking columns first, then each cause once. `cause_lines` says "normalize=True applies it" for a cause normalize would apply (T-6).
- **The headline of an empty comparison says what is missing** (census K5 T-9): no column on both sides (with the probable renames, and that `ids=` makes them), or no date on both sides (with `dates='period'` when it would match).

### Fixed

- **Notifier redacts configured secrets from every outbound notice field**, including subject, summary, facts, links, and deduplication key.
- **Risk-share helpers use one missing-return convention:** NaN returns count as zero, as documented for historical simulation; infinite values are refused by name/API rather than overflowing covariance calculations. Empty exposures are documented as a valid empty book, distinguishable by `positions == 0`.
- **`cleaning` plans name the table they were made for** (code review): `check --plan` and each `vN.plan.json` write `{"format": 1, "source", "fingerprint", "steps"}`, and `python -m quant_toolbox.cleaning fix --plan` refuses a plan whose fingerprint is not the table it would change (another file, or the original once `v1` exists) or that names none, saying to run `check --plan` again. `load_plan` still reads an older plan, a bare list of steps.
- **A malformed `cleaning` plan is refused by name** (code review): `Fix` checks its fields' types, its params' names (`kind` and the read options) and values, and its decision; `load_plan` names the step. `"params": null` was a traceback; now `fix` exits 2 with the reason.
- **A refused `cleaning fix` writes nothing** (code review): the plan is read and tried before the versions folder is made, so a first `fix` that needs a choice leaves no folder behind.
- **A CSV row's line is the physical line it starts on** (code review): a quoted cell with a line break moved later rows' lines in issues, changes, and `set_missing` steps one short per break.

## [1.0.7] - 2026-12-12

### Added

- **`qf.fix` `keep_last_repeat` (structural): keep the restatement.** For a date on more than one row, it keeps the last row and drops the earlier ones, listing each dropped cell. The `duplicate_dates` advice names it; `drop_repeated_rows` keeps its meaning (exact repeats only). Census 1.1d, T-20.
- **`Rules.fix("join_ids", successors={"OLD": "NEW"})` is saved** as an inline table of sorted pairs in the TOML and reads back equal; other mappings are refused by name. Census 1.1d, T-24.
- **`quant_toolbox._zeros.closure_rows`: one closure rule** for `data.carried_forward`, `zeros_for_missing`, and `stale_to_missing`: a date is a market closure when every asset is exactly zero, or when at least three and a quarter of them are (census 1.1d, T-8).
- **`data.carried_forward` and `zeros_for_missing` leave out closure zeros** (census 1.1d, T-8): a run of zeros wholly on closures (a holiday) is not carried forward; `stale_to_missing` keeps a zero on a closure date.
- **`data.Successor` and `data.join_successors`: an asset that changed its id is one column.** `Successor(old, new, on)` names the change; `join_successors` moves each old column's values into its new column, joins chains into their last id, and refuses a clash (naming the first date and both ids), a name that is not a column, or a loop. `data.merge_identifiers` is the same on arrays.
- **`qf.check` `id_change` (WARNING) and `qf.fix` `join_ids` (semantic): one asset under two ids.** `id_change` names two columns where one ends and the other starts within `QualityConfig.id_change_gap` periods (3 by default), or overlaps by at most 3 periods with equal values, and says to join them; `join_ids` joins them, from `successors={"OLD": "NEW"}` or the report's pairs. `early_end` and `late_start` stay silent for a column in such a pair.
- **`qf.check` `zeros_for_missing` (WARNING) and `qf.fix` `zeros_to_missing` (lossy): zeros that are missing values.** `zeros_for_missing` names exact zero returns that rounding does not explain, leaving out market closures (a quarter of the columns, and two, zero together) and stale runs; `zeros_to_missing` blanks the zeros the report names, and needs `on=`.
- **`split_like` on returns and `qf.fix` `adjust_split` (semantic): an unadjusted split, named and fixed.** A return whose growth, 1 + r, is a split ratio (2, 3, 4, 5, 10, forward or reverse) and an outlier is named with its ratio; `adjust_split` sets it to the split-adjusted return (-0.5115 at 2-for-1 gives -0.0230).
- **`load_csv(path, percent_text=True)`, `data.percent_value`, and `qf.fix` `drop_summary_rows` and `percent_text` (structural).** Cells such as `0.53%` and `(0.53%)` read as fractions; without the option the refusal says to pass it. `drop_summary_rows` drops Total, sum, average, mean, subtotal, and grand total rows; both text fixes run before any number is read, and `qf.run` applies them before its check.
- **`stale_values` by frequency, and `qf.fix` `stale_to_missing` (lossy).** A stale run is `stale_run` at daily, one less at weekly (4), two less at monthly and quarterly (3). `stale_to_missing` blanks the run's cells on their own asset, never the whole date, and needs `on=`.
- **A quality report shows the data it checked.** `qf.check`'s `FrameReport` gains `data` (a copy of the frame's first and last 5 rows, or all of a short frame) and `overview` (one line: rows by columns, first to last date, the share of blank cells, the flagged cells). Printing a report, or displaying it in a notebook, shows the headline, the overview, those rows (in a notebook with the flagged cells coloured), then the findings, with a long list of dates shortened to its first and last (the `findings` DataFrame keeps every date). A `Run` prints its report the same way, then the fixes' headline, which `Fixed.headline()` now gives.
- **`quality.frame.Rules` and `qf.run`: save a notebook's quality rules, and run them.** `qf.Rules(kind=...)` builds an immutable set of checks with their options, severities, fixes, and allowed fix classes (`.check`, `.severity`, `.fix`, `.allow`). `to_toml(path)` writes it as TOML and `Rules.from_toml(path)` reads it back equal; the file holds data only. A firm's own check is named in the rules and supplied at run time: `qf.run(frame, rules, functions={"my_rule": fn_or_pandera_schema})`. `run` returns a `Run` with `report` (the `FrameReport` of `check`), `fixed` (the `Fixed` of `fix` on that report, or None without fixes), and `frame` (the fixed frame, or the input). Its findings and fixes are those of the equivalent `check` and `fix` calls. Refusals name what to change: an unknown check, fix, option, or severity; a named check with no function; a function the rules do not name. Step 4 of the [pandas quality plan](../../docs/plans/quant-toolbox-quality-frame.md); [decision 0040](../../docs/decisions/0040-quality-rules-in-toml.md).
- **Three built-in checks for the shape of a dataset:** `early_end` names a column that ends before the last date while another still has values (its trailing blanks: an exit, a default, or a delisting, with a total loss named as such; one blank is "reported late?"), `late_start` names a column that starts after the first date while another has values (a late listing, or an identifier that changed), and `duplicate_column` (error) names a column equal, cell for cell, to another, or named `X.1` for a repeat of `X`. A column whose lateness is declared in `late_periods` is not an early end up to that allowance. When at least three columns, and a third of the frame, start late or end early together (futures contracts in turn, managers yet to report a month), that is the panel's shape and neither check names them; `lifetimes` and `late_periods` check such a panel column by column. Census findings T-2, T-3, T-4, T-12, and T-16.
- **`quality.frame.fix`: fix a DataFrame in a notebook, with every change listed.** `qf.fix(df, *fixes, on=, allow=, **options)` applies fixes in order to a copy of the frame and returns a `Fixed`: `frame` (the fixed DataFrame), `changes` (one row per changed cell: fix, date, column, before, after; a dropped row has one row per column with `dropped` True), `applied`, `moved`, and `dropped`, with an HTML headline. Each fix has a class in `FIXES`: the structural fixes (`sort_dates`, `drop_repeated_rows`) always run; the semantic ones (`percent_to_decimal`, `flip_sign`, `scale`) and the lossy ones (`ffill`, `clip`, `drop_flagged_rows`) run only when `allow=` names their class. `on=` takes the `FrameReport` of `check` and limits a cell-level fix to the cells it flags. The input frame is never changed. Needs the `pandas` extra. Step 3 of the [pandas quality plan](../../docs/plans/quant-toolbox-quality-frame.md).
- **`quality.frame.check`: data quality on a DataFrame, in a notebook.** `qf.check(df, *checks, **options)` runs the built-in checks (the same numpy engine and findings as `run_checks`, so `qf.check` and the scheduled run agree), a firm's own function that returns a boolean DataFrame of the same shape, or a pandera schema. It returns a `FrameReport`: `report` (the numpy `QualityReport`), `findings` (a DataFrame: check, severity, column, dates, count, message), `mask` (the flagged cells, as a boolean DataFrame), `style(df)` (the frame with the flagged cells coloured), and an HTML headline and table. Keyword options are `QualityConfig` fields (`outlier_mads=8`) or `Subject` fields; any other is refused by name. Needs the `pandas` extra. Step 2 of the [pandas quality plan](../../docs/plans/quant-toolbox-quality-frame.md).

### Fixed

- **`outliers` names a return below -100% as a typo** (census 1.1d, T-11): "cannot lose more than 100%: a typo, such as a value 100 times too large?"; "a total loss" is reserved for exactly -100% (within 1e-9).
- **`qf.check` and `qf.fix` refuse Excel serial dates by name** (census 1.1d, T-15): an index of integers, or of datetimes within a second of 1970, from 20000 to 80000 is refused with `pd.to_datetime(frame.index, unit='D', origin='1899-12-30')`.
- **`qf.check` names percent text in parentheses** (census 1.1d, T-17): the refusal of a non-numeric column says so and points to `qf.fix(frame, 'percent_text')`.
- **`percent_units` names levels as levels** (census 1.1d, T-14): a NAV or a price reads "looks like levels ... convert with frame.pct_change()", not as a percent. A score is named as percent units with how to leave the check out (T-13).
- **`id_change` advice is the call that runs** (census 1.1d, T-3): `qf.fix(frame, "join_ids", on=report, allow=("semantic",))`.
- **`id_change` joins a signal's ticker change after its warm-up** (census 1.1d, T-4): the leading rows blank in every column are not a gap, so trailing-return signals join.
- **`stale_to_missing` keeps a zero on a market closure** (census 1.1d, T-8).
- **A warning from `qf.run` points at the caller's line** (census 1.1d, T-27): `run` passes its caller's stack level through.
- **`duplicate_dates` advice names `keep_last_repeat`** (census 1.1d, T-20).
- **`qf.check` says what a misfiled column is** (census round 1.1c, T-3, T-8, T-9): percent text such as `"0.53%"` is named with how to convert it, never with advice that leaves no column; a non-date index label such as `Total` is named as a summary row to drop; an outlying return the size of a split (-50% for 2-for-1) says to check the corporate actions; a frame with no columns is refused, not passed.
- **`quality.frame` on the census's 50 funds** (findings T-7, T-10, T-13 to T-15, T-18, T-25, T-27 of round 1.1b).
  `check` read text dates such as ``31/01/2026`` with pandas' month-first guess, so 754 of a day-first file's
  2087 dates were wrong and reported as unordered; text dates written day first or month first are now read as
  `data.parse_dates` reads them, in whichever order reads every one, and an index that reads both ways is
  refused. `fix`'s `sort_dates` sorts by those dates, not the text. Without ``periods_per_year``, `check` uses
  the frequency the dates show, so daily percent returns (0.12 for 0.12%) are named by `percent_units`. A refusal
  of a non-numeric frame names the column, and one of an index that is not dates, on a one-column frame, says how
  to turn weights filed as a column into a dated row. `fix` warns when ``on=`` flags no cell.
- **`outliers` says what a far value may be** (both engines). A loss of 100% or more that is also an outlier is
  its own finding, a total loss to confirm and end the series at, not a mistyped value. Other outliers name how
  far the furthest is, in robust standard deviations: within `data.OUTLIER_MADS` (40), where fat tails reach,
  the advice is a real move to confirm; beyond it, a real jump or a mistyped value, which distance cannot tell
  apart. The thresholds and which values are flagged are unchanged.
- **`data.percent_like` names levels as levels** (census round 1.1d, R-1): a positive series with a median above 0.5 and a first-order autocorrelation above 0.9 is a NAV or a price, and the warning says so and to convert it with `pct_change`, not that it looks like percentages.
- **`data.unusual_returns` names a split** (census 1.1d, R-6, P-14): a return whose growth, 1 + r, is within 3% of a split ratio's 1/k or k (k in 2, 3, 4, 5, 10), a rise as well as a drop, is named as the size of an unadjusted k-for-1 split (or 1-for-k reverse split), not as a percent among fractions. The classifier is `quality`'s, in a private module.
- **`data.carried_forward` leaves out market closures** (census 1.1d, R-7): exact zeros on dates when at least a quarter of the assets (and two) are zero together are not counted or run, as `quality`'s `zeros_for_missing` does; a run of zeros as long as a stale run (5) is still counted, so a real stale run beside a closure is not lost.
- **`data.return_notes` names one asset under a chain of ids once** (census 1.1d, P-15): the ids `quality`'s id-change rule pairs are named as `XYZ039 -> XYZ039N -> XYZ039NN: one asset whose identifier changed`, not as separate late-start and early-end notes.
- **`load_csv` names accounting parentheses** (census 1.1d, P-5): `(0.6432)` with no percent sign is refused with "write it as -0.6432".
- **`load_csv` refuses Excel serial dates by name** (census 1.1d, P-8): a date column of integers from 20000 to 80000 is refused with the serial numbers named, and the ISO format asked for, before the one-row-per-asset advice.
- **`load_csv` names a title above the header, and a footnote below the data** (census 1.1d, P-12): the title's line and the header's line are named, and a last line of one text cell is named as a footnote.
- **`load_csv` names a repeated date with both lines** (census 1.1d, P-13): "2026-06-30 appears twice (lines 41 and 42): a restatement? keep the row that is right and remove the other." `Table` gives the same advice for a repeated date it is given.

## [1.0.6] - 2026-12-11

### Fixed

- **`data.carried_forward` flags scattered exact zeros** (census round 1.1c): besides a run of three, or two zeros
  over 5% of the window, an asset whose exact zeros pass 1% and are well beyond what the returns' rounding gives
  (missing values written as 0).
- **`data.unusual_returns` names a split-sized return** (census round 1.1c): an outlying return near a split
  ratio (-50% for 2-for-1) says to check the corporate actions.
- **A table's summary row and percent text are named** (census round 1.1c): a date cell such as `Total` is
  refused as a summary row to remove, and a number cell such as `1.5%` as percent text.

## [1.0.5] - 2026-12-10

### Added

- **`data.unusual_returns`: returns a metric would take at face value.** One sentence each for a loss of
  100% or more, returns more than `OUTLIER_MADS` (40) robust standard deviations from the series' median
  (a fat finger, or a percent among fractions), and smoothing (a first-order autocorrelation above 0.4
  over 24 returns or more). `return_notes` now includes them. Thresholds measured at the census's 50 funds:
  Student-t tails reach 30, planted outliers 50 or more, appraised funds 0.48 to 0.63.
- **`data.parse_dates`: a column of dates in one order.** ISO dates as before, or text written day first or
  month first (``31/01/2026``, with `/`, `-`, or `.`) when only one of the two reads every date; both is
  refused as ambiguous. `load_csv` reads its dates with it.
- **`data.load_cross_section`: a file with one row per asset.** Holdings and weights as administrators
  file them (`asset,sector,weight`) read as a one-row table dated ``on``; ``column`` picks the value column,
  and may be left out when only one holds numbers. `load_csv`'s refusal of such a file points to it, and
  the refusal of negative prices points to `research.prices_from_returns`.

### Fixed

- `infer_frequency` read dates on every calendar day (crypto) as 252 a year, so a census fund's
  annualized return was 1.80 points too high and its volatility 6.13 points too low. More than a tenth of
  the dates on weekends now gives 365, `"daily, calendar days"`, as the platform's datasets do.
- A tear sheet of returns filed in percent stopped with "Unknown format code '%' for object of type
  'complex'": a horizon's annualized return raised a negative growth to a fraction. It is now NaN, as
  `annualized_return` is, and the percent warning shows.
- "Prices must be positive." names the asset, the date, and the price, and says a 0 is a total loss and a
  negative price usually a file of returns.
- A file with one row per asset (weights filed as a column) is refused as such, not as "not an ISO date".
- The quality checks' outlier and jump findings no longer call a real crash or deal "a mistyped value";
  they ask the user to check it is a real move.

## [1.0.4] - 2026-12-09

### Added

- **`quality.frame.explore`: profile a DataFrame in a notebook.** Import `from quant_toolbox.quality import
  frame as qf`; `qf.explore(df)` returns a `Profile` of pandas objects: a summary with one row per column
  (dtype, values, missing, distinct, first and last date, then `describe`), the missing cells by date, the
  repeated dates, the dates' frequency, and `info`'s text. It displays as a table in a notebook, judges
  nothing, and changes nothing. Needs the `pandas` extra. The first step of the
  [pandas quality plan](../../docs/plans/quant-toolbox-quality-frame.md).
- **`performance.probability_of_backtest_overfitting`** (PBO by CSCV, Bailey, Borwein, López de Prado and Zhu, 2017) gives the share of splits in which a trial's in-sample best falls at or below the out-of-sample median, with one logit per split; `OverfittingResult` holds the result. Candidates must be compared on the same bars, and it measures selection among the trials tried, not leakage.

### Fixed

- **Pre-release review of 1.0.4.** `cleaning.Versions.commit` refuses while another commit to the same folder
  runs (a `commit.lock` file), so two commits never write the same version; the retry of an interrupted
  commit is unchanged. `report.write_report` creates Markdown and Quarto files and their chart folders as a
  plain write would, so the umask sets who may read them (the release candidate's atomic write had made
  them readable by every local user).
- **Bad input refused by name**, as the 25 toolbox scenarios found
  (`examples/mock-funds/toolbox-scenarios/FINDINGS.md`): a tail `cutoff` outside 0 to 1 in
  `value_at_risk`, `expected_shortfall`, and `risk.expected_shortfall_contributions` (was numpy's percentile
  message); `risk.ewma_covariance` given both `halflife` and `decay` (`decay` was ignored);
  `risk.stress_return` with a shock count unlike the weight count (was a matmul error);
  `risk.discount_factors` with an annual rate at or below -100% (gave -1 or NaN); `risk.factor_exposures`
  with factor and asset returns of different lengths (was `LinAlgError`); `research.purged_kfold_splits`
  leaving a fold no training bars (gave an empty set); `cleaning.fix` with an unknown step (now the documented
  `CleaningError`); `notify.Notice` with a severity that is not a `Severity` (failed later, at send); and a
  `periods_per_year` that is not a number (now a `TypeError` naming it).
- `data.model.to_wide` raises the documented `TableError`, not `SqlError`, for two rows of one date and name,
  and points at `as_of` for restated vintages.
- `probabilistic_sharpe_ratio` and `deflated_sharpe_ratio` give NaN, not 0, for a NaN benchmark.
- Unequal series name both lengths; `data.excel.read_workbook`'s header message names its `header_row`
  argument; docstrings state `MIN_PAIRS` for `information_coefficient`, negative costs as rebates in
  `run_backtest`, row 0 of `market_returns`, and what `assert_future_does_not_change_the_past` can catch.
- **`Versions.commit` recovers from an interrupted commit.** A commit that stopped after writing `vN.csv`
  but before `versions.json` listed it left a folder whose next commit failed on the existing file.
  A version now exists once the index lists it, and committing again replaces the files the interrupted
  commit left. Files of listed versions are still never overwritten.
- Report Markdown and Quarto text: a `[link](...)` or `![image](...)` in a title, line, cell, or source is shown as text, not written as a live link or image.
- A `.md` or `.qmd` rewrite writes its text and its chart folder as one update: if either step fails, the old text and the old folder are both kept.
- A chart folder keeps its text file's suffix case: `fund.MD` gets `fund_MD_files`, so it never shares `fund.md`'s folder.
- A plain `.md` rewrite (no chart files) removes the chart folder an earlier `markdown_charts="files"` report left beside it.
- HTML slides: a chart in a columns group nested inside another columns group is as wide as its own cell, not the whole slide.
- PDF decks: the blocks of a group nested inside a group share its cell's height, so many of them stay on the slide instead of spilling onto more pages.
- Report Markdown and Quarto text: titles, text, callouts, cells, sources, and footers escape `<`, `>`, `&`, and backslashes, so no raw HTML reaches `quarto render`.
- A `.qmd`'s theme (`_brand.yml`) now sits inside its chart folder, and its front matter names it with `brand:`, so no file is left at the directory level; the logo is named relative to that folder.
- Report chart files: each text file's charts go in `<name>_<suffix>_files` (`fund_md_files` beside `fund.md`), so `.md` and `.qmd` never share a folder; a rewrite replaces the folder as one set, a missing logo or charts extra writes nothing, and a chart title is cut at 60 characters in its file name.
- A `.qmd` deck puts its sources on the last slide, just before its footer, so they no longer make an untitled first slide; a deck with no blocks shows its sources and footer on the title slide.
- PDF decks: an empty group shows its heading only (it used to fail); a grouped table or chart keeps its "Table 1." or "Figure 1." number; and a group inside a group takes one cell, laid out in its own columns or tabs.
- HTML slides: a static chart in a group of more than two columns is sized to its own cell, not the two-column width.
- The public API lock now pins each tuple, string, int, and float constant's value, so a change to one (such as `REPORT_FORMATS` gaining `.qmd`) is caught. No public name changed.
- Report options: `slide_rows` must be a whole number; a fraction such as 1.5 is refused.

- `data.model.TABLES["holdings"]` takes `quantity` as optional, so a benchmark that has weights and no
  shares can be a holding. `validate("holdings", ...)` refuses a table with none of `quantity`,
  `market_value`, and `weight`, naming all three.

## [1.0.3] - 2026-12-06

### Added

- **`quant_toolbox.cleaning`**, a new subpackage for a table as it arrived: `load` reads CSV, JSON (records,
  columns, or pandas' split form), a pandas DataFrame, a dict, or records as text cells; `check` profiles each
  column (kind, count, missing however spelled, distinct, mean, median, standard deviation, range, outliers
  beyond 10 median absolute deviations, the forms its cells are written in, unreadable cells) and returns its
  issues with their source lines, a suggested plan (`Fix` steps: `normalize`, `set_missing`, `drop_duplicates`,
  `keep_last`, `sort`), and `document()`, an analysis report for `write_report`; `fix` applies a plan and logs
  every `Change`; `Versions` keeps the original read-only and each fixed version, its plan, and its changes,
  never overwriting a file; `to_frame` returns a typed DataFrame; `enable` and `load_plan` edit a plan;
  `python -m quant_toolbox.cleaning` runs check, fix, and history. Only numpy is needed.
- **Markdown chart files and the Quarto flavour** (`quant_toolbox.report`, R3 of
  [the reports plan](../../docs/plans/quant-toolbox-reports.md)). `markdown_charts="files"` writes each chart of a
  `.md` as an SVG file in `<stem>_files/`, drawn with the theme, and links it by a relative path; it needs the
  `charts` extra. The new `.qmd` suffix (added to `REPORT_FORMATS`) and `flavour="quarto"` write Quarto Markdown:
  YAML front matter (title, subtitle, date from `as_of`, author, `toc`, and `format: html` or `revealjs` for a
  deck), `callout-note`, `callout-warning`, and `callout-important` for the three callout levels, column divs
  for a columns group, a `panel-tabset` for tabs, and, with `numbered`, `{#tbl-…}` and `{#fig-…}` labels so
  Quarto numbers and cross-references them. A `.qmd` has no executable cell and always writes its charts as
  files beside it. A theme other than the default is also written as `_brand.yml` beside it, with the logo copied
  into the chart folder. `charts="interactive"` is refused for a `.qmd`, and the message says to write `.html`.
  The toolbox never runs Quarto; `quarto render` is the firm's own step. The output was checked with Quarto
  1.11.9 (Pandoc 3.10): HTML, Typst PDF, and reveal.js render with no edits, which an opt-in test checks.
  Quarto's pptx and docx outputs are documented as tables and text only: their charts are embedded as SVG
  with no PNG fallback, which was not checked in Office, and the pptx drops table captions. Default output
  is unchanged.
- **`ReportOptions`** (`quant_toolbox.report`): how a report is shown, kept apart from what it says. A
  frozen dataclass with the theme (`colours`, `accent`, `font`, `logo`, `css`), contents (`toc`), numbering
  (`numbered`: "Table 1.", "Figure 2."), and the PDF page (`page`: `a4` or `letter`). `markdown_charts` and
  `flavour` are described under Markdown and Quarto below. `layout` and `slide_rows` are described under slides below. `ReportOptions.load(path)` reads a flat `report.toml`; a
  relative `logo` resolves against its folder, and a missing logo is a `ValueError` that names it. The
  options are the keyword `options=` of `render_html`, `render_markdown`, `write_report`, `render_pdf`, and
  `write_pdf`. The docstring says which format uses each option. Default options give the output they gave
  before.
- **Slides: `write_report(..., options=ReportOptions(layout="slides"))`**: a deck in HTML or PDF from the same
  document. A title slide (title, subtitle, author, as-of date, sources), then one slide per top-level block
  or group. A table of more than `slide_rows` rows (default 12) continues on the next slide, headed
  "(continued)", with its header repeated and its note on the last piece. The footer is on the last slide
  only. HTML slides are 16:9 and scroll-snap from one to the next with no script; a print gives one slide per
  page (`@page` is 13.333 by 7.5 inches), and a slide too tall for a page continues on the next one. Static charts are drawn at slide size; plotly leaves its title off a
  slide, since the heading shows it. PDF slides are landscape pages of the same size, with a group's columns
  side by side. `page` does not apply to slides, and `toc` does not either. A deck is refused by name for
  `.md`, `.json`, and `.xlsx`, and `render_markdown` refuses it too.
- **`TableBlock.display="tiles"`**: headline numbers as tiles in HTML, one tile per column, with an optional
  second row of comparisons coloured by sign. Any other shape is refused when the block is built. PDF,
  Markdown, Excel, and JSON show the table, and JSON writes `display` only for tiles. Tiles are not numbered.
- **`GroupBlock(title, blocks, arrange="columns" | "tabs", columns=2)`**: blocks side by side or as tabs, in
  the `Block` union, nested once. Tabs use CSS radio inputs, so a page with tabs runs no script; inactive
  panels are hidden with `visibility`, `height`, and `overflow`, not `display: none`, so a chart in a hidden
  tab keeps its width. Interactive HTML inlines plotly.js once, in the first chart in reading order, however
  the charts nest.
- **`flatten(document)`**: a document with each group replaced by its blocks, for a renderer that cannot
  draw a group. Columns become a sequence; tabs become blocks titled "Group — Child". Markdown, PDF, and Excel
  use it.
- **`Document.author`**: shown first in the provenance line of every format, and in JSON only when set.
- **`sections=`** on `tear_sheet`, `factsheet`, and `risk_report`, with `TEAR_SHEET_SECTIONS`,
  `FACTSHEET_SECTIONS`, and `RISK_REPORT_SECTIONS` naming each report's sections in their default order. The
  default is every section, as before; an unknown or repeated name is refused, and the message lists the
  valid names. The `"tiles"` section (tear sheet and factsheet) is optional: the first four headline metrics,
  or the fund's YTD, 1Y, 3Y, and ITD returns, computed by the section code and not again.
- **Typed tuples in configuration**: `data.load_config` reads a `tuple[str, ...]`, `tuple[int, ...]`, or
  `tuple[float, ...]` field by its element type, and refuses a wrong item by its key and position.
- `chart_svg(theme=, width=)`, `figure(theme=)`, and `chart_html(theme=, responsive=)`: the theme's colours
  and font, and a width for a column; the defaults are today's look. `svg.COLUMN_WIDTH` is the width of a
  chart in a column.
- `examples/report_options.py`: a runnable example, with numpy's synthetic data, that writes an HTML report
  with tiles, a columns group, and a tabs group, and the `report.toml` for its options. It needs the
  `charts` extra.

### Changed

- The API lock records the new keywords and fields (`options=`, `theme=`, `responsive=`, `sections=`,
  `Document.author`, `TableBlock.display`) and the `Block` union, which now includes `GroupBlock`. Every
  change is additive, and every default output is unchanged: the golden files of the fixture document in
  every format, and 20 seeded report scenarios in JSON, Markdown, and HTML, are byte for byte the same.

### Fixed

- The percent check follows the frequency: `percent_like(..., periods_per_year=)`, `analyze`,
  `quality.Subject(periods_per_year=)`, and the tear sheet's data warnings flag a typical return above what a
  series with 200% annualized volatility shows (about 0.085 daily, 0.071 at 365), capped at 0.2, so monthly and
  quarterly data are checked as before and crypto at 150% a year is not flagged. The new `data.percent_threshold`
  gives the figure. Found by the census's daily fund filed in percent, whose 543% annualized return and -99%
  drawdown came with no note. Calls without a frequency keep 0.2.
- `risk.volatility_contributions` refuses bad inputs with a ValueError that says what to pass, where it raised a
  KeyError, NumPy's message, or a NumPy RuntimeWarning: no weights, one return per asset (a sample covariance
  needs two), a weighted asset with no returns, and assets of different lengths. A constant asset now has zero
  volatility and no contributions, not a volatility of about 1e-17 with percent contributions.

## [1.0.2] - 2026-12-03

### Added

- `research.prices_from_returns`: the prices of a returns panel, with nothing priced before a column's
  first return, for `run_backtest` and `has_history` (the platform's own helper, now public). Mock funds
  used `performance.wealth`, which carries wealth through missing returns, and so priced a late listing
  at 1.0 before it listed (round 5, Corvane and Merrow).
- `delisting_return` in `run_backtest` and `performance.bar_returns` takes one return per asset, as
  `cost_bps` does: 0 for a future that expires at its last settlement, a premium for a cash merger
  (round 5, Halyard and Corvane).
- `TableBlock.row_kinds`: one kind per row (percent, ratio, number, or text) for a table's non-text
  columns, so each row of metrics is formatted in its own kind in every format; JSON emits `row_kinds`
  only when it is set, and `TableBlock` rejects a `row_kinds` list of the wrong length.
- **`quant_toolbox.quality`** (layer 2; decision 0038): data-quality checks on a table as it arrived.
  A `Subject` holds dates, columns, and values before they become a `Table` (so repeated or backward dates
  can be named), its kind (returns, prices, weights), and optionally a calendar, an as-of date, a second
  source, the prices returns come from, per-column `lifetimes` (listing to expiry), `late_periods`,
  `calendars`, and a `target_sum` for weights. `run_checks` runs the 20 built-in `CHECKS` (dates, sessions,
  lateness, units, gaps, stale values, outliers, price jumps, splits, coverage, constant columns, prices at
  or below zero, position limits, weights that do not add up, leverage, a second source, returns against
  prices) or a firm's own `Check`s, with the thresholds of a `QualityConfig` read from TOML. A check that
  lacks what it needs is listed as skipped. `check_model` and `check_restatements` check the standard long
  tables. A `QualityReport` holds structured `Finding`s and becomes a notice (`to_notice`) whose key changes
  only when the problems do. `quality.scenarios.SCENARIOS`: 32 seeded datasets, each with its planted
  problem and the exact findings it must produce.
- **`quant_toolbox.quality.pandera`** and the **`pandera` extra**: `schema_check` runs a firm's pandera
  `DataFrameSchema` or pydantic-style `DataFrameModel` as a quality check, each failure a finding with its
  date.
- **`quant_toolbox.notify`** (layer 1, standard library only; decision 0038): `Notice` and `Severity`; the
  `Channel` protocol; a `Notifier` that sends to every channel at or above a minimum severity, mutes repeats
  of a key (optionally across runs, in a state file), returns a `Delivery` per channel, removes secrets from
  errors, and never raises; `MemoryChannel`, `LogChannel`, `FileChannel` (a JSON-lines outbox), and
  `EmailChannel` (SMTP with STARTTLS or TLS; it refuses to log in over a plain connection); `render_text`,
  `render_markdown`, and `redact`. Slack, Teams, and Discord are not shipped: the README shows each as a
  short class a firm owns.
- **A job that fails or never runs is noticed**: `Notifier.guard(source, heartbeat=)` sends a critical
  notice when a job's block raises (and raises again) and records a heartbeat when it finishes;
  `overdue(path, every, source=)` returns a critical notice when the last heartbeat is older than the
  job's interval, or missing; `heartbeat` and `last_beat` write and read it (Sablecroft R4-S17, N8).
- `quality`: a `turnover` check (the sum of absolute weight changes in a period), off until
  `QualityConfig.max_turnover` is set (Halyard: target weights moved up to 400% in a day).
- `testing.assert_channel_contract` checks a firm's own channel against the `Channel` contract.
- **Reports**: `CalloutBlock` (info, warning, error) puts statements above the numbers in every format;
  `Document.as_of` and `Document.sources` show under the title (`provenance`); `quality_block` turns a
  `QualityReport` into a callout. `render_pdf` and `write_pdf` take `font=`, a Unicode TTF.
- `report.quarterly_table` and `report.annual_table` for quarterly and annual series;
  `report.run_document` and `report.comparison_document` return a run report as a `Document`, so it can
  be written in every format (`run_markdown` and `comparison_markdown` now render them). New optional
  keywords: `facts_table(kinds=)` and `factsheet(facts_kinds=)` (a fee as a percent, AUM as a number),
  `breakdown_table`/`breakdown_chart`/`factsheet(dimension=)`, and `tail_risk_table(periods_per_year=)`.
- Backtest building blocks in `quant_toolbox.research`: `long_short_weights` (equal weights on the top
  and bottom quantiles, gross 1, net 0); `scale_gross` and `cap_weights` (clips each absolute weight,
  without redistributing); universe masks `top_n_universe` and `has_history`, combined with `&` and
  applied with `screen`; and `rebalance_dates`, the `rebalance_on` mask for weekly, monthly, quarterly,
  or yearly rebalancing on a calendar's last sessions.

- `risk.present_value`, `risk.pv01`, and `risk.discount_factors` value cash flows on a zero curve: rates
  interpolated linearly between tenors and held flat beyond them, continuous or annual compounding
  (`risk.COMPOUNDING`), flows at or before the valuation date left out. PV01 is `PV(r + 1bp) - PV(r)`
  (`risk.BASIS_POINT`) by default, negative for positive flows; `bump=-BASIS_POINT` gives IE01 on a real curve.
- `risk.net_books` sums several books' weights by instrument and returns a `risk.NettedBooks`: the netted
  weights, their gross, the sum of the books' own gross, the offset netting removes, and net.
- `research.rolling_volatility` is the annualised sample standard deviation over a trailing window, per
  column, known at the close of its bar.
- `research.volatility_scale` is the multiplier `min(cap, target / vol)` that sizes each column to a target
  annualised volatility, from the sample standard deviation of a trailing window. It is known at the close
  of its bar, and NaN before a full window, across a missing return, or with no variance.

### Changed

- Metric tables list metrics as rows, one column per series (the headline, the benchmark comparison,
  and the distribution table), so they read top to bottom. Values stay floats in JSON.
- **Reports read better** (a UX audit over 20 seeded report scenarios, now tests):
  - A tear sheet follows the series' frequency: quarterly data gets a quarterly grid and annual data a
    list of years, year totals compound the periods present, and the last horizon is "Last day", "Last
    month", or "Last quarter", not "1D".
  - A series with no valid returns gives one error callout instead of empty tables; gaps and moves beyond
    100% in a period get a warning callout above the numbers.
  - Reader text says "blank until a full window", not "NaN"; notes cover only the metrics shown; labels
    keep acronyms (VaR, CVaR, PSR, YTD); ratios show two decimals in reports; headline tables hold numbers,
    so JSON has floats; the subtitle names the frequency and the benchmark, and `as_of` is set.
  - Sections of a one-fund report are not prefixed with its name, and titles are distinct within a document
    ("Calendar-year returns chart", "Breakdown by sector"). Report output calls the ungrouped bucket "Other".
  - Markdown shows each chart as a small table of its values instead of a placeholder.
  - Excel writes each chart's data with a native chart, and names sheets "NN Title" within Excel's limits.
  - A PDF without `font=` says when it could not show a character. Tables of more than 8 columns go on a
    landscape page. Lists are kept on one page, and the footer is printed on every page.
  - HTML tables have row and column headers and captions, and charts are labelled figures. A contents
    list appears above more than six sections, with dark-mode and print styles.
  - A number below 100 that is not whole shows two decimals ("0.50", not "0").
  - Charts have ten colours, each at least 3:1 against white.

### Fixed

- `performance.bar_returns` returns 0 after a price of 0 (a total loss) instead of NaN, which made a
  backtest's returns NaN from there on. `rebalance_dates` reads a calendar known only from inside the
  last period from its first day instead of raising `CalendarError`.
- Docstrings: `scale_gross` scales the net exposure by the same factor (it said the net was kept);
  `volatility_scale` states the `run_backtest` lag and that either simple or log returns work.
- `research.rebalance_dates` flags the last date when its period's last session is on or before it,
  so monthly data stamped on a weekend month end, or a Saturday bar, ends its period; it was left
  unflagged.
- Invalid inputs are refused instead of answering a plausible number (a release review):
  `periods_per_year` of zero or less raises `ValueError` in every function that annualises (it gave a
  volatility of 0); `risk.factor_exposures` needs more periods than factors plus one (two periods and a
  factor fitted exactly, with R squared 1); `risk.factor_risk` refuses a negative or non-finite specific
  variance and a factor covariance that is not finite or not positive semidefinite (a negative variance
  was reported as a riskless book). `data.read_meta` still gives an empty dict for a missing sidecar,
  but warns, naming the file, when one exists and cannot be read or is not a JSON object.
  `performance.analyze` (and so `report.tear_sheet`) refuses dates that repeat or go backward, as
  `data.load_csv` does, rather than measuring horizons and drawdowns in the wrong order;
  `data.period_noun` refuses a count of zero or less (it divided by zero, or named a "-3-month"
  period); `data.model.validate` names columns of unequal length instead of raising `IndexError`
  when a key column is the short one.
- `comparison_markdown` keeps the table text of 1.0.1 now that it renders `comparison_document`: the
  first header cell is blank (`| | a | b |`) and parameter names have spaces, not underscores
  (`rebalance every`), so a project's test that reads them still passes. Markdown writes any unnamed
  column's header as `| |`.

## [1.0.0] - 2026-11-24

The first stable release: from here the names in `tests/api.lock.json` follow semantic versioning (see the
README's Stability section). Released with Quant-Agent-OS 1.0.0.

### Removed

- **Six internal names leave the public API before 1.0 freezes it:** `audit.json_safe`, `data.BoolArray`,
  `performance.BoolArray`, `performance.months_before`, `report.COLOURS`, `report.format_cell`, and
  `research.newey_west_t_stat` (use `research.hac_t_stat`). Nothing outside the toolbox used them; the
  functions remain inside it.

### Added

- `data.model` describes the six standard tables of decision 0037 (`securities`, `prices`, `returns`,
  `holdings`, `measures`, `reference`): `TABLES` maps each name to its `TableSpec` (columns with
  types, the key, and a docstring). `validate(table_name, columns)` returns every problem as text,
  naming missing required columns, wrong types with their row, empty required cells, and repeated
  keys. `as_of(rows, date, vintage=None)` keeps each key's latest vintage on or before the date, or
  the exact vintage asked for. `to_wide(columns, ...)` pivots a long table to a wide `Table`.

- `data.infer_frequency(dates)` returns a `Frequency` (name and periods a year) from the median spacing
  of the dates, and `data.check_frequency(dates, periods_per_year)` checks a stated count against
  them. The performance-report template used to carry this logic in its own `frequency.py`; it now
  calls these. `data.period_noun` names one period for a count, and `data.periods_behind` and
  `data.STALE_PERIODS` count how far a last date lies behind an as-of date.
- `performance.shorter_than_period(label, periods_per_year)` says whether a horizon is shorter than the
  data's period (MTD on quarterly data, MTD or QTD on annual data), so the template can show n/a.
- `data.carried_forward(assets, dates)` returns the facts behind carried-forward warnings: assets with
  exact zero runs (`ZeroRuns`), and weekdays on which every asset is exactly zero. Quant Analytics words
  its warnings from these; the thresholds moved here with the detection.

### Changed

- `performance.horizon_return` returns None (n/a) for a horizon shorter than the data's period: MTD on
  quarterly data, and MTD or QTD on annual data. The performance-report template used to do this itself.

- `data.excel.read_workbook` says what it read when no data follows the header row: the row it read as
  the names, its cells, the row below it, and the first date's row. It said "no rows of data below row
  N", which did not show a blank row or a text row as the cause.

## [0.8.0] - 2026-11-19

Released with Quant-Agent-OS 0.9.0.

### Added

- **Trading calendars** (`quant_toolbox.data`, numpy only; decision 0033).
  `as_calendar(source, first, last, holidays=, open_days=)` reads an `exchange_calendars` or
  `pandas_market_calendars` calendar, a pandas `CustomBusinessDay` or holiday calendar (such as
  `USFederalHolidayCalendar`), a `numpy.busdaycalendar`, any object with `name`, `first`, `last`, and
  `sessions(start, end)` (the `Calendar` protocol), or nothing (weekdays), by duck typing, so none of those
  libraries is a dependency. `holidays` adds ad hoc closures to the source's own, and `open_days` overrides
  the source, so US federal rules plus Good Friday, less Columbus and Veterans Day, give NYSE's 252 sessions
  of 2024. The result, a `SessionCalendar`, knows its days from `first` to `last` and raises `CalendarError`
  outside them rather than guessing; it has `sessions`, `count`, `is_session`, `mask`, `offset`, `roll` (the
  ISDA following, preceding, and modified conventions), `sessions_from`, `period_ends` (last session of each week, month,
  quarter, or year), and `sessions_per_year`. `joint` and `either` combine calendars. Its name records the
  caller's edits, for a report to state. A firm may subclass it, and `as_calendar` returns the subclass as is.
- **A default calendar and alignment to it.** `set_default_calendar` sets the fund's calendar once for the
  process, and `using_calendar` another for one `with` block (per thread or task), for a fund on several
  exchanges; with neither, `default_calendar()` is weekdays, named `"weekdays (no holidays)"`, and
  `configured_calendar()` is None, so a check that would be noise against weekdays can skip.
  `align_to_calendar(table, calendar=None, fill=, off_session=)` gives a table one row per session (NaN, or
  the previous value), and refuses a row on a non-session, naming it, unless told to drop it. `session_gaps`
  returns the sessions a table lacks and its rows on non-sessions.
- **Calendars in use.** `demo_panel`, `demo_returns`, and `demo_book` take `calendar=` and date their rows by its
  sessions, or by the default calendar when none is given (identical to weekdays until a calendar is set).
  `return_notes(table, calendar=)` notes rows on non-sessions and missing sessions when a calendar is given or
  configured, and is unchanged otherwise.
- **`run_backtest(rebalance_on=)`** rebalances on the closes a per-bar flag marks, such as month ends from a
  calendar, as well as on the first close with a position. It needs `rebalance_every` left at 1, and one
  flag per bar.

- **A firm's own metric set.** `analyze(metrics=)` and `tear_sheet(metrics=)` take any function with
  `all_metrics`'s signature (the `MetricsFunction` protocol); None, the default, is `all_metrics`. A set can extend the
  standard one by calling it, or replace it. Its result is checked to be numbers by name, `conventions["metrics"]`
  names a set other than the default, and the tear sheet shows the standard headline metrics the set has, then
  the rest.

- **A returns section, by period** (`report.returns_table`, `RETURN_PERIODS`): a row per series (a fund,
  its benchmarks, peers) and a column per period (`1D`, the return on the last date, then MTD, QTD, YTD,
  1Y, 3Y, 5Y, ITD, or any horizon), with the fund's excess over each other series in rows of its own.
- **A monthly factsheet** (`report.factsheet`), the common elements of UCITS and hedge-fund factsheets: fund
  facts, returns by period against the benchmark and peers, calendar-year returns (a table and a chart),
  growth of 1, risk measures over 1, 3, and 5 years, rolling volatility, top holdings, and a breakdown by
  group against the benchmark's, with a disclaimer as the footer. Only the fund's returns are needed; each
  other input adds its section. Its sections stand alone: `facts_table`, `calendar_year_table`,
  `calendar_year_chart`, `risk_measures_table` (return, volatility, Sharpe, Sortino, drawdown, and with a
  benchmark beta, alpha, correlation, R squared, tracking error, information ratio, and up and down
  capture, over the horizons of the returns table), `rolling_chart` (volatility or beta),
  `holdings_table`, `breakdown_table`, and `breakdown_chart`.
- **A risk report** (`report.risk_report`) of a book's weights and asset returns, laid out from
  `quant_toolbox.risk`: exposure and concentration, exposure by group, historical and parametric value at
  risk and expected shortfall, contribution to risk, historical stress, liquidity by bucket (with ADV and
  positions), factor risk (with a factor model), and correlation among the largest positions. Its
  sections stand alone too: `exposure_table`, `group_exposure_table`, `tail_risk_table`,
  `contribution_table`, `stress_table`, `liquidity_table`, `factor_table`, and `correlation_table`.
- **One call to write a report** (`report.write_report(document, path, charts=)`, `REPORT_FORMATS`): HTML,
  Markdown, JSON, PDF, or Excel by the file's suffix, creating folders; an unknown suffix, or interactive
  charts for a format other than HTML, is refused.
- **Shaded tables and a footer.** `TableBlock(shade=True)` colours numbers by sign in HTML and PDF (gains
  green, losses red), and `Document(footer=)` (a disclaimer, say) follows every block in every format.
- **PDF reports** (`quant_toolbox.report.pdf`, the new `pdf` extra: fpdf2, pure Python). `render_pdf(document)`
  and `write_pdf(document, path)` draw any `Document` on A4: tables, and charts drawn as vectors from their
  data. Without the extra, the call raises `MissingExtraError` naming `uv add "quant-toolbox[pdf]"`.

### Changed

- **The tear sheet's returns table** compares the fund with its benchmark and with each series in the
  new `compare=`, adds excess rows and a `1D` column, and takes `periods=`; it was one row of the fund's
  horizons.
- Horizons (`horizon_return`, `analyze(calendar=)`) use a calendar's month-end sessions and session
  coverage when a calendar is given or configured, and are unchanged otherwise. `analyze` records the
  calendar's name in `conventions`, and `tear_sheet` passes its `calendar=` through.
- **Calendars in use.** `demo_panel`, `demo_returns`, and `demo_book` take `calendar=` and date their rows by its
  sessions, or by the default calendar when none is given (identical to weekdays until a calendar is set).
  `return_notes(table, calendar=)` notes rows on non-sessions and missing sessions when a calendar is given or
  configured, and is unchanged otherwise.

### Fixed

- **`run_backtest` refuses a missing weight.** A NaN or infinite weight made that bar's return and
  turnover NaN, then wrote the whole book off and charged a phantom rebuy on the next rebalance. It now
  raises `ValueError` naming the first bar and asset column, and asks for 0 for no position. Prices and
  weights of different shapes raise a `ValueError` naming both shapes, where numpy's broadcast error did.
- The factsheet's risk measures note says how capture is measured (arithmetic, per bar), so it is not
  read as Morningstar's monthly geometric capture.

## [0.7.0] - 2026-11-19

Released with Quant-Agent-OS 0.8.0.

### Added

- **A standard SQL connection** (`quant_toolbox.data.sql`, the new `sql` extra: SQLAlchemy 2, loaded in the function
  that needs it). `connect(url, credential=, read_only=)` makes an engine, with a credential callable run for every
  new connection so an RDS IAM or Entra token never goes stale, and a best-effort read-only session for SQLite,
  PostgreSQL (psycopg), and a DuckDB file (a warning for any other dialect, never silence). `fetch_rows(engine, sql,
  params)` runs SQL with `:name` binds on any driver and returns `Rows` with `Decimal` as float, dates as ISO text,
  NULL as NaN in a column of numbers, and lower-case column names (Snowflake's upper case reads as everyone's).
  `pivot_long` turns `(index, column, value)` rows wide and refuses two rows for one pair, naming them, unless told
  `duplicates="sum"` or `"last"`: a call and a distribution on one day, netted, is a silent error. `SqlDataset`
  declares a dataset as data (with `index_name` to rename the index column), `shape_rows` shapes its rows,
  and `rows_to_csv` writes them. The database's own driver is the caller's install.

## [0.6.0] - 2026-11-17

The first release as a package of its own. It adds what a fund's PM, risk manager, researcher, and investor
relations team ask of a performance and risk library, chosen from a review of the open-source libraries and
of what funds report, and keeps only numpy required.

### Added

- **One call for a return series.** `performance.analyze` gives the metrics, a benchmark comparison with capture
  ratios, the distribution, Sharpe inference, horizons, drawdowns, data notes, and conventions, as a typed
  `Analysis` whose `to_dict()` is JSON-safe (NaN becomes null, dates ISO).
- **An investor tear sheet.** `report.tear_sheet` turns a series, and optionally a benchmark, into a `Document`
  of headline metrics, horizons, the benchmark comparison, the monthly grid (`report.monthly_table`), the
  deepest drawdowns, the distribution and Sharpe confidence, three charts, and the conventions; it renders to
  HTML (static SVG, no script), Markdown, JSON, or Excel like any document.
- **Performance.**
  - `capture_ratios`: up and down capture, up and down beta, and correlation against a benchmark.
  - Rolling values: `rolling_volatility`, `rolling_sharpe`, `rolling_beta`, and `rolling_correlation`,
    vectorised, NaN until the window fills or over a gap, and annualised with periods per year, never the
    window length.
  - `return_distribution`, `skewness`, `excess_kurtosis`: bias-adjusted moments (scipy's `bias=False`), best
    and worst bars, average gain and loss, gain-loss ratio, and profit factor.
  - `parametric_var` (Gaussian or Cornish-Fisher, `VAR_METHODS`) and `parametric_expected_shortfall`, per bar
    and negative for a loss, like `value_at_risk`.
  - How far to trust a Sharpe ratio: `sharpe_standard_error` (Mertens), `probabilistic_sharpe_ratio`,
    `deflated_sharpe_ratio`, `expected_maximum_sharpe`, and `minimum_track_record` (Bailey and López de
    Prado). A test reproduces the 2014 paper's example, and probabilities stay within [0, 1].
  - `brinson`: single-period Brinson-Fachler attribution by group, whose effects sum exactly to the active
    return. Multi-period linking is not included.
  - `Drawdown.length` and `Drawdown.recovery_bars`, in bars.
- **Risk.**
  - `liquidity`: days to liquidate each position at a share of its average daily value traded (20% by
    default), and the share of gross exposure liquidated within Form PF-style horizons (`LIQUIDITY_BUCKETS`:
    1, 7, 30, 90, 180, 365 days, more, and no ADV).
  - `Exposures.herfindahl`: the sum of squared shares of gross; `effective_positions` is its reciprocal.
  - Historical scenarios: `SCENARIOS`, twelve conventional US equity stress windows from 2007 to 2024, with
    `scenario_shocks` and `historical_stress`, which apply a window's compounded asset returns to today's
    weights. A window needs daily data across it (no gap over `MAX_GAP_DAYS`, five days); otherwise the
    answer is None, never a shorter window under the scenario's name.
  - `factor_risk`: a vendor's factor model as input (loadings, factor covariance, specific variances), giving
    total, factor, and specific volatility, factor exposures, Euler factor shares, and asset contributions.
  - `style_regression`: returns-based alpha and betas against factor returns the caller supplies, with
    Newey-West t-statistics, R squared, and residual volatility.
  - `correlation_summary`, `expected_shortfall_contributions` (they sum exactly to the book's expected
    shortfall), `ewma_covariance` (RiskMetrics decay or a half-life), and `euler_contributions`, Euler
    volatility contributions from any covariance: sample, EWMA, or a vendor's. `MEASURE_CONVENTIONS` states
    the conventions of the new measures.
- **Research.**
  - Purged splits: `walk_forward_splits` takes `purge` and `embargo`, and `purged_kfold_splits` gives k
    contiguous test folds, each trained on every other bar less a purge before it and an embargo after it.
  - Per-asset costs: `run_backtest`'s `cost_bps` takes one rate or one per asset, and `BacktestResult.costs`
    records each bar's charge. `cost_drag` gives gross and net annualised return, the drag, annual turnover,
    the cost per unit of turnover, and the break-even cost in basis points.
  - `quantile_returns`: each signal quantile's mean return per bar; `quantile_spread` is built on it.
  - `run_backtest` refuses a cost rate that is not finite, naming the asset; a negative rate is a rebate.
  - `ic_summary` adds `rank_ic_std` and `rank_ic_ir` (per bar, not annualised).
  - Signal hygiene that never looks ahead: `zscore`, `winsorize`, `demean_by_group`, and `neutralize`.

### Changed

- **Quant Toolbox is its own distribution, `quant-toolbox`**, in `packages/quant-toolbox` of the Quant-Agent-OS
  repository, with its own version, changelog, and tests (decision 0027). It needs only numpy; its extras are
  `charts` (pygal), `interactive` (plotly), `excel` (openpyxl), `pandas`, `empyrical`, and `all`. A missing
  optional library's error names the quant-toolbox extra that brings it.
- **Faster research functions**, measured on a 2,520 by 500 panel: `information_coefficient` 60 to 6 ms
  (Pearson) and 169 to 94 ms (rank), `quantile_spread` 96 to 68 ms, `dollar_neutral_weights` 73 to 36 ms,
  `market_returns` 17 to 10 ms, `rolling_betas` 85 to 74 ms. Each matches the loop it replaced to within
  1e-12. A bar whose values are all equal now always has no information coefficient.

### Fixed

- `annualized_return` is NaN when wealth goes below zero, on both backends: the numpy backend raised on a
  complex number, and empyrical answered a meaningless large number.

## [0.5.0] - 2026-11-17

First release, inside the `quant-agent-os` 0.5.0 wheel. See that release's notes.
