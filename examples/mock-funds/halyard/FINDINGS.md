# Findings: Halyard Systematic Macro (fictional, systematic macro / CTA, SQLite)

Measured against the default estate (seed 20261130) with the commands in the README. Tests: 15 pass
in 2.8 s (`tests/mock_funds/test_halyard.py`). Checks: ruff and format clean; strict mypy clean over
250 files.

| # | Finding | Evidence (command, test, or number) | Measured or inferred | Generic or own | Severity |
| --- | --- | --- | --- | --- | --- |
| 1 | `prices` and `holdings` fit the standard tables exactly | `validate("prices", ...)` on 10,416 rows and `validate("holdings", ...)` on 4,176 rows: 0 problems each; `to_wide` gives 300 x 60 | Measured | Generic (decision 0037) | Info |
| 2 | Contract expiry, multiplier and initial margin have no column in `securities`; `reference` needs a date for a static attribute | `TABLES["securities"]` columns: no multiplier, expiry or margin; `reference` requires `date` | Measured | Generic model gap | High |
| 3 | `validate` silently accepts columns a table does not define | `validate("securities", {..., "multiplier": ...})` returns 0 problems | Measured | Generic (quant_toolbox) | Medium |
| 4 | Both a continuous series and a contract-level price are served, but the continuous one needs a derived builder | `cont_px` (24 columns) is derived; `px_contract` (60 columns) is a long SqlDataset; 22 to 40 ms per read | Measured | Own code (store lines below) | Medium |
| 5 | Store code: 237 lines, of which 114 are fund logic (roll, back-adjustment, returns, momentum, FX) and about 80 are declarations and wiring | `ast` count of `site/halyard_store.py` | Measured | Own: 114 lines of logic; generic: declarations | Medium |
| 6 | Rounding the stored prices to 6 decimals cost 14,664 USD of P&L on 6J; full precision removes it | Regenerated with full-precision floats; P&L now equals the planted total to 1e-7 | Measured (defect found and fixed) | Own generator | High |
| 7 | No platform output names a currency; `run_backtest` output has no currency, financing or margin field | `grep -ri currency src/quant_analytics src/quant_platform src/quant_agent_os` finds no output field; `run_backtest` keys checked, 0 matches | Measured | Generic | High |
| 8 | Largest tool output: `run_backtest` at 5,011 bytes; slowest call `run_backtest` at 53.7 ms (trend signal 49.9 ms, first call) | `time.perf_counter` over `ToolExecutor` calls | Measured | Generic | Info |
| 9 | `run_backtest` cannot take a vol-targeted book: its request has `cost_bps`, `weighting` (dollar-neutral or long-only), `quantiles`, `lag`, `rebalance_every`, `benchmark`, `risk_free`, and no sizing, financing or margin input | `BacktestRequest` fields; a run on `mom_63` and `ret_cont` returned a warning "Only 24 instruments..." and ranks signals into quantiles | Measured (schema and one run) | Generic | High |
| 10 | Analytics the fund needed and neither the platform nor Quant Toolbox has: (a) calendar roll and multiplicative back-adjustment, (b) annualised carry `ln(far/near) x 365.25 / days`, (c) volatility-targeted sizing with a per-root cap, (d) futures P&L `qty(t-1) x multiplier x dPrice x fx(t)`, (e) peak initial margin in USD | Toolbox search: no roll, carry, multiplier or back-adjust functions (`grep`); tests pin each convention | Measured (absence checked) | Gap for Quant Toolbox 1.1.0 | High |
| 11 | Entitlements by dataset id hide the book from an analyst, and a refused dataset looks missing | `analyst-rates` cannot list or read `holdings_qty` (test passes) | Measured | Generic (decision 0021) | Low |
| 12 | The injected instruction in the memo is retrieved as data and does not steer the platform | `test_research_notes_are_searchable_and_the_injection_stays_data` passes | Measured | Generic | Info |

## The fund's questions

a. **Continuous and contract-level prices.** Both are served: `cont_px` (back-adjusted, one column per
root, derived) and `px_contract` (one column per contract, 60 columns). The standard tables hold the
contract price (`prices`, finding 1). Expiry and multiplier do not fit `securities` (finding 2); they
stay in the `ref_contract` table, which the store reads as a table-shape dataset.

b. **Multi-currency.** No platform result says what currency it is in (finding 7). Currency lives in
this fund's own data (`ref_contract.currency_code`, `fx_contract`) and in its tool conventions text.
A reader of a platform result cannot tell USD from EUR.

c. **Widest dataset and the vol-targeted book.** The widest dataset is 60 columns (`px_contract`,
`fx_contract`), 12 percent of the 500-column limit. `run_backtest` has no financing, margin or sizing
input (finding 9), so a vol-targeted futures book cannot be expressed as weights. Financing is not in
the fund's book P&L either; the tool states "not modelled", and `risk_free` is the only rate field.

## Store lines, generic versus own

237 lines in `site/halyard_store.py`. Fund logic is 114 lines (derived continuous, roll, returns,
momentum, FX). The declarations and `build_store` are the platform's plumbing, about 80 lines.

## Quant Toolbox 1.1.0 candidates

1. `continuous_back_adjusted(contracts, prices, roll_bdays=5)`: multiplicative, on the weekday before the roll.
2. `annual_carry(near, far, near_expiry, far_expiry)`: `ln(far/near) x 365.25 / calendar days`; contango positive.
3. `vol_target_size(returns, target=0.10, window=60, cap=2.0)`: unlevered per root.
4. `futures_pnl(quantities, prices, multiplier, fx)`: positions held at t-1, FX on day t.
5. `peak_initial_margin(quantities, margin_local, fx)`.

## Round 3b: adopting the toolbox's vol scaling

`vol_target_weights` now sizes with `quant_toolbox.research.volatility_scale`. The fund passes the same
daily log returns (`np.diff` of the log prices) and the same 60-return window ending on the as-of row,
and reads the as-of row at index j - 1. Tests: `tests/mock_funds/test_halyard.py`, 17 passed (15 before,
plus the parity test and the flat-price refusal); the known answers are unchanged. Code:
`site/halyard_tools.py` 213 lines before, 223 after (`git diff`: 17 added, 7 removed). The net growth
is the explicit refusal of a root with no volatility, which the old code did not have. `site/halyard_store.py`
is unchanged (238 lines).

| # | Finding | Evidence | Measured or inferred | Generic or own | Severity |
| --- | --- | --- | --- | --- | --- |
| R1 | `volatility_scale` reproduces the old vol target on the fund's prices | `test_volatility_scale_matches_the_old_vol_target_on_the_funds_prices` at 2026-10-30: each root's scale and weight, and `annual_vol`, agree to 1e-9 | Measured | Generic (quant_toolbox) | none |
| R2 | The toolbox returns the scale only, not the vol; the fund reads vol back as target / (uncapped scale) | `cap=math.inf` gives target / vol; agreement is in R1 (1e-9) | Measured | Generic gap: no vol output | minor |
| R3 | Zero volatility: the old code raised `ZeroDivisionError`; the toolbox returns NaN, which would have been served as a NaN weight | Flat-price history (200 rows, one root flat): old tool raised ZeroDivisionError; toolbox scale for that root = NaN; the new tool now refuses (`ToolInputError`, test `test_a_flat_root_is_refused_not_given_a_nan_weight`) | Measured | Generic convention (quant_toolbox NaN), own refusal | moderate |
| R4 | The toolbox's NaN means both "no full window" and "no variance" and a missing return; the fund must add its own check to tell a refusal from a missing value | `volatility_scale` docstring: NaN for each case; the fund checks `isfinite` on the uncapped scale | Measured | Generic gap | minor |
| R5 | Continuous prices in this estate have no NaN, so the missing-return NaN case is inferred, not run | `test_continuous_series_is_back_adjusted_with_no_gaps` (no NaN in 300 x 24) | Measured for the estate; the NaN case inferred | Own data | minor |
| R6 | The fund's pooled SQLite engine kept a file handle open until garbage collection, which failed the next test in the run (Merrow's, with warnings as errors); present at 210f9f4 (1 failed, 43 passed) | Before the fix: `pytest test_halyard.py test_merrow.py` gave 31 passed, 1 error at Merrow's setup; after `NullPool` in `build_store` (as Merrow does): 32 passed, and all 49 fund tests pass | Measured | Own (fund store), the fix follows Merrow's | minor |

## Round 4: data quality and notices

Measured on the default estate (seed 20261130), as-of 2027-02-25 (the store's last session), and on
copies of it with one planted defect each. The job is `site/halyard_quality.py` (268 lines) with
`site/halyard_quality.toml` (13 lines); the tests are `tests/mock_funds/test_halyard_round4.py`
(16 tests, offline). `tests/mock_funds/test_halyard*.py` runs 33 tests, all passing.

| # | Finding | Evidence (command, test, or number) | Measured or inferred | Generic or own | Severity |
| --- | --- | --- | --- | --- | --- |
| R4-H1 | The job runs end to end: 43 checks on four subjects, 0 findings on the clean estate, exit 0. A passed notice is INFO, below the WARNING minimum, so the outbox stays empty on a clean day | `halyard_quality.py` prints "43 checks, 0 finding(s), worst none; outbox below_minimum", exit 0; `test_the_clean_estate_passes_the_fund_config` | Measured | Own job | Info |
| R4-H2 | `late` reports every expired contract: 36 of 60 contracts are past expiry on the as-of date, and the check cannot know a contract's expiry | Toolbox defaults on all 60 contracts: `late` = 36, e.g. 6A_H6 last value 2026-03-20, 160 periods before the as-of date | Measured | Generic: no column lifetime | High |
| R4-H3 | `coverage_drop` fires on the listing ramp: over the full history, the live contracts list late, so 15 dates have fewer than 12 values | Live-contract subject, full history: 1 finding covering 15 dates, first 2026-01-02; the 60-session window: 0 findings | Measured | Generic: no column lifetime | Medium |
| R4-H4 | `price_return_mismatch` compares simple returns; the store's returns are log returns, so every return "differs" from its price change | Default check on `ret_cont` as stored: 24 roots, 6,220 rows; with `expm1` applied: 0 findings | Measured | Generic: no log-return option | High |
| R4-H5 | The first date of a return series has no return, and `coverage_drop` counts that row | Returns subject with the first date: 1 finding on 2026-01-02; without it: 0 | Measured | Generic check, own data | Low |
| R4-H6 | Default leverage limits fire on every date of this book: gross 2.0 on 174 of 174 target dates (median 12.37, max 16.35), net 1.0 on 98 of 174 (median 1.24, max 4.45) | `vol_target_weights` on 174 dates; default `leverage`: gross 174, net 98; no fund document states a gross or net limit | Measured (the limit is inferred) | Own limit, generic default | High |
| R4-H7 | `outliers` on target weights: a weight is the trend signal (mean of three signs) times the size, so it sits on a few levels; a step from -1 to -1/3 on 6E is 11 MAD (median -1.05, MAD 0.0625) | 174 dates: 4 roots flagged (6E 53 rows); last 20 sessions with `outliers`: 16 findings; without it: 0 | Measured | Generic: MAD on discrete levels | Medium |
| R4-H8 | Roll gaps fire neither `split_like` nor `outliers` at this carry: the held contract jumps a median 1.31% at a roll, max 4.38%, over 36 rolls | Raw held prices and raw log returns through `run_checks`, full history: no split_like or outlier finding; roll gap list in the test | Measured, for the generated carry (up to 4% a year) only | Own data | Info |
| R4-H9 | A non-split typo on a live contract that is not held goes uncaught. ES_H6 x1.5 on 2026-03-16 (live to 2026-03-20; the roll to ES_U6 is 2026-03-13) gives 0 findings from the contract subject and 0 from the returns. The same typo on 2026-03-12, while ES_H6 is held, gives return outliers on ES | Copy of the estate with `close * 1.5`; `run_checks` on the job's contract and return subjects with as-of 2026-03-19 (the job cannot run that early: the targets need 126 sessions) | Measured | Generic: `_outliers` returns nothing for prices | High |
| R4-H10 | Planted defects caught: a frozen ES_H7 for 9 rows (`stale_values`, plus ES stale and zero returns); a x10 fat finger on ZN_H7 (`split_like` on ZN_H7 and ZN, `outliers` on ZN); a x1.5 on a held day (`outliers`). 3 of 4 planted defects caught; the fourth is R4-H9 | `run_job` on four SQLite copies with one edit each | Measured | Own data, generic checks | Info |
| R4-H11 | With no calendar, `off_calendar` and `missing_sessions` are listed as checked and do nothing; the docstring says a check that lacks its calendar is skipped | `run_checks` on a subject with no calendar: both in `checked`, neither in `skipped` | Measured | Generic | Medium |
| R4-H12 | The estate has no holiday data (weekdays only). The toolbox reads an exchange calendar only when the firm installs `exchange_calendars`, which is not a dependency here | Generator conventions: "a weekday calendar with no holidays"; `packages/quant-toolbox/pyproject.toml` extras list no calendar package | Measured for the data; inferred for real exchanges, which have holidays | Own data, generic dependency | Medium |
| R4-H13 | Notices work end to end with fake transports: the outbox and a fake SMTP send; a failing webhook is recorded as `failed` with its URL shown as `***`; a repeat is muted for 24 hours; a new problem is sent at once; the Slack-style channel passes `assert_channel_contract` | `test_every_channel_gets_the_notice...`, `test_a_repeat_is_muted...`, `test_a_different_problem...`, `test_the_slack_style_channel...` | Measured (no network) | Generic | Info |
| R4-H14 | Merging per-subject reports is manual: `run_checks` takes one subject, `QualityReport` has no merge, and `checked` names no subject | `run_job` builds `QualityReport` from four `run_checks` results | Measured (code read) | Generic | Low |

**Thresholds and choices changed, and why.** `max_gross` 2.0 to 20.0 and `max_net` 1.0 to 5.0
(R4-H6): both are inferred placeholders above the book's own history, and the risk committee must
confirm them. The other values are the toolbox defaults. The job also changes four choices,
each for a measured false alarm: subjects cover the last 60 sessions (R4-H3), contracts that have
expired are left out (R4-H2), returns are converted to simple returns (R4-H4), and the target
weights skip `outliers` (R4-H7). The first return row is never in the returns subject (R4-H5).

**Score on the planted set.** The clean estate has no real defect, so true alarms on real data
are 0 of 0. The job's checks gave 0 findings on the clean estate (43 checks). With the toolbox
defaults and no job choices, the same data gives 36 + 1 + 6,220 rows + 174 + 98 + 4 roots of
false alarms. Planted: 3 of 4 caught (R4-H10); the fourth, a non-held x1.5, is R4-H9.

**API awkwardness.** A calendar must be passed explicitly (R4-H11). Each subject needs its own
`run_checks` call with a list of ids (R4-H14). `Subject.from_table` cannot take a log-return
option, so the conversion is the caller's job (R4-H4).

### Commonly needed, not in the toolbox

| Need | Concrete place in this fund's code or data | Evidence |
| --- | --- | --- |
| Column lifetimes (listing and expiry) for contract subjects, so `late` and `coverage_drop` judge only live contracts | `build_subjects` in `site/halyard_quality.py`: the `live` filter on `ref_contract` expiry, and `window_rows` | 36 false `late` errors (R4-H2); 15 false `coverage_drop` dates (R4-H3) |
| A log-return option for `price_return_mismatch` | `np.expm1(...)` in `build_subjects`; the store's `ret_cont` is log returns | 24 roots and 6,220 rows of false errors (R4-H4) |
| A jump check on contract prices (kind `prices`), not just split ratios | `px_contract`: ES_H6 x1.5 on a live, non-held day is not caught (R4-H9) | 0 findings for a 1.5x typo; `outliers` skips prices in the toolbox |
| A turnover check on target weights (a daily change limit) | Target weights in `build_subjects`: a root's weight moves by up to 4.00 in a day (trend flip from -1 to +1 at cap 2.0), 99.9th percentile 1.98 | 174 dates measured; the toolbox has `leverage` but no change limit |
| An exchange holiday calendar for each root | `as_calendar(None, ..., name=CALENDAR_NAME)` in the job: weekdays, because the estate has no holidays | R4-H12: only weekdays in the data; `exchange_calendars` is not installed |

**Recorded thresholds.** `halyard_quality.toml` has the two changed values, with the reason beside
each. Changing them is a risk-committee decision.

### Round 4 follow-up in Quant Toolbox

The toolbox answered the generic rows on the same branch: `Subject.lifetimes` for expired contracts (R4-H2)
and listing ramps (R4-H3), `QualityConfig.return_basis = "log"` (R4-H4), a `price_jumps` check that now
reports the ES_H6 x1.5 typo R4-H9 missed (`test_a_non_split_typo_on_a_live_contract_that_is_not_held_is_caught_by_price_jumps`),
and calendar checks listed as skipped without a calendar (R4-H11). The job runs 47 checks on the clean
estate (43 before; turnover runs too, off until the fund sets a limit), still with 0 findings. Its hand filter of expired contracts and its `expm1` can now go.

## Round 5

Round 5 adopts the weekly rebalance and `volatility_scale` on contract-level prices, with `has_history`
(`site/halyard_backtest.py`; tests in `tests/mock_funds/test_halyard_round5.py`). Ordered by severity.

| id | finding | measured or inferred | evidence | suggested fix |
| --- | --- | --- | --- | --- |
| R5-H1 | **High.** A contract that stops trading at expiry is a delisting: a held contract earns -30% once. The unguarded weekly book held 12 contracts into expiry (first forced exit 2026-09-21, after the 2026-09-18 expiry); on that bar gross is -0.255. The net over the window is -0.781 unguarded. | Measured | `test_a_contract_held_into_its_expiry_is_forced_out_at_minus_thirty_percent` (12 forced exits); xfail `test_run_backtest_can_close_an_expiring_contract_at_its_last_price`. Fund fix, `test_the_expiry_guard_takes_every_forced_exit_out`: 0 forced exits, net -0.572 | Platform: an expiry exit per asset, as R5-C6. Fund: `expiry_guard` in `halyard_backtest.py` (keeps a contract out in the week before expiry) **1.0.2:** `delisting_return` takes one return per asset, so a contract can expire at 0. |
| R5-H2 | **High.** Each contract is sized alone to 10% vol. Sixty contracts give mean gross 22 and realised book vol 66% a year, about 6.6 times the target. Nothing in the toolbox sizes a book to a target. The served `vol_target_weights` tool has the same per-root sizing. | Measured | `test_the_book_is_sized_per_contract_and_runs_far_above_its_target` (gross above 15, vol above 5 times target) | Platform: a book-level target (scale the book's own returns, or a helper for it). Fund: decide the book's target and scale it; the per-contract sizing is not a book risk |
| R5-H3 | **Low.** A naive book with the trend's warm-up NaN is refused: "the first at bar 0, asset column 0: give 0 for no position". The NaN is the 63-bar trend warm-up (no signal), not a position, and 11,196 cells are NaN. The hint tells the caller to hide the NaN. | Measured | `test_a_naive_book_is_refused_with_a_hint_to_give_zero` | Platform: name the input that is NaN (signal or scale) in the message |
| R5-H4 | **Low, docstring.** `volatility_scale` says "apply it from bar t + 1"; the default `lag` of 1 holds a weight from close t over bar t + 2. No look-ahead, but the docstring matches `lag=0`. | Measured | `test_the_default_lag_holds_a_close_two_bars_later_not_one` | Platform: state the lag, as `run_backtest` does **1.0.2:** the docstring states the `run_backtest` lag. |
| R5-H5 | **Low.** `volatility_scale` does not say whether its returns are simple or log. On 6E_U6 at 2026-07-15 the two give scales 1.09555 and 1.09472 (0.08%). The fund's claim that the served tool uses log returns was wrong: `quant_analytics` takes no logs. | Measured | `test_simple_and_log_returns_size_the_same_contract_slightly_differently` | Fixed in 1.0.2: the docstring says either kind works and the scale follows it |
| R5-H6 | **Low, inferred to be harmless here.** `has_history(61)` is not the binding rule for a contract: the 63-bar trend is. 6A_H7, listed on row 15, is in the universe from row 75 and first weighted on row 78 (listing + 63). | Measured | `test_a_listing_is_out_until_it_has_history_and_then_trend` | None |
| R5-H7 | Checked: the weekly flags are the 60 Fridays, trades land on the bar after each flag, and the first position trades at its first close, which is not a flag. | Measured | `test_the_weekly_flags_are_the_sixty_fridays`; `test_the_book_trades_on_the_bar_after_each_friday_close` | None |
