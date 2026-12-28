# Findings: Brackwater Multi-Asset (fictional, multi-asset research and simulation model)

Measured on main after decision 0044's first merges (`ea29d37`, 2026-12-21), seed 20261221, with
`tests/mock_funds/test_brackwater.py` (23 tests, 0.7 s). Ruff, format, and strict mypy are clean.

Updated for the 1.1 toolbox items B2-B6 and the strategy protocol items A1-A3 and B1 (plan
`docs/plans/release-1.1-multi-asset.md`): each closed finding's status and test are in the table after
the gaps. The remaining gaps wait for C in the plan (BW-17, BW-19 to BW-22).

The rebuild followed the model's own plan: data contracts, then returns and covariance, then a
deterministic sleeve backtest, then strategies, the nested total, and attribution, each compared
with the legacy model's reference run.

## What already fits

| # | Finding | Evidence |
| --- | --- | --- |
| BW-1 | Prices, USD returns, weekly sampling, and the blended covariance reproduce the legacy model exactly | Max difference 0.0 on all four (`test_returns_weekly_sampling_and_the_blended_covariance_match_exactly`). `rebalance_dates(dates, "W")` gives the same 104 week ends, including the open last week. `ewma_covariance` is the legacy EWMA |
| BW-2 | Euler risk contributions under the firm's own covariance match | `euler_contributions` volatility equal to 1e-15. It takes any matrix, so a firm's estimator plugs in |
| BW-3 | The nested total is a backtest over the sleeves' NAVs | `run_backtest` on the three NAVs, policy weights, month-end flags, lag 0: equal to 1e-12 (`test_the_nested_total_is_a_backtest_over_the_sleeves_navs`) |
| BW-4 | Periodic sleeves hold the same book; only drift differs | Weekly FX carry and monthly equity: held weights within 1e-3, gross return per bar within 1e-5 of the legacy price + FX P&L |
| BW-5 | Explicitly registered strategies replace the configuration's `eval` | Three `Strategy` objects with versions and spec hashes; no `eval(` in the rebuild |
| BW-6 | The vendor files fit the standard `prices` and `securities` tables | `validate` gives 0 problems on 7,240 price rows |
| BW-7 | A read-only calculation is served with no change to the platform | `brackwater_blended_risk` passes `check_app`; the worksheet stays a command |

## Gaps, ordered by severity

| # | Finding | Measured or inferred | Evidence | Generic or own | Severity |
| --- | --- | --- | --- | --- | --- |
| BW-8 | **The backtest has no cash or financing.** An unfunded sleeve (futures, FX forwards) earns the cash rate on its collateral; the weights backtest leaves it out | Measured | FX carry: legacy NAV 1.1311, rebuild 1.0257 at zero cost; the cash line is 0.0984 of NAV over two years (`test_cash_on_an_unfunded_sleeve_is_left_out`) | Generic | High |
| BW-9 | **Cash as an extra asset column does not fix it.** The column drifts with the book, while collateral stays one minus the funded weight | Measured | Final NAV 1.1178 against 1.1311, a 1.2% gap (`test_cash_as_an_asset_column_drifts_away_from_the_collateral`) | Generic | High |
| BW-10 | **A rule cannot hold the drifted book.** `History.held` is the last target, not the drifted book, and returning it trades back to it. Tracking-error bands and no-trade zones cannot be written | Measured | Legacy trend sleeve trades 285 times; the rebuild trades on more than 380 bars and ends 0.85% higher (`test_a_tracking_error_band_cannot_be_expressed`). A rule returning `history.held` still trades on more than 100 bars (`test_returning_the_held_weights_still_trades_back_to_them`) | Generic | High |
| BW-11 | **`walk_forward` crashes on per-asset cost rates** that `run_backtest` accepts | Measured | `TypeError: unsupported format string passed to numpy.ndarray.__format__` from the conventions text (`test_walk_forward_cannot_take_a_rate_per_asset_that_run_backtest_takes`) | Generic, bug | High |
| BW-12 | **The turnover fee is half the legacy fee at the same rate.** `cost_bps` is charged per unit of one-way turnover (sum of the absolute trade over 2); the legacy fee is per unit of traded notional | Measured | Ratio 0.500 on both periodic sleeves (`test_the_turnover_fee_is_charged_at_half_the_rate_per_traded_notional`). Documented, but `StrategyResult.conventions` says only "cost N bps per unit of turnover" | Generic, convention | Medium |
| BW-13 | No positioning (holding) fee on gross notional | Measured | 0.0028 of NAV on the trend sleeve. Folding it into returns gives the wrong sign on shorts | Generic | Medium |
| BW-14 | **One market's holiday stays missing.** `align_to_calendar(fill="previous")` fills only a date absent from every column; a EUR holiday on a day USD trades stays NaN | Measured | 40 missing closes stayed NaN, and every USD return of those instruments was NaN until the firm's own `fill_columns` (`test_one_markets_holiday_stays_missing_after_a_previous_fill`) | Generic | Medium |
| BW-15 | No covariance shrinkage or estimator blend | Measured | `shrink_to_constant_correlation` and the blend are firm code (22 lines); the toolbox has sample (only inside `volatility_contributions`) and EWMA | Generic | Medium |
| BW-16 | No multi-period linking of attribution | Measured | The `performance` attribution module says "Linking periods (Carino, Menchero) is not done"; the legacy Carino-linked sources sum to the total return to 1e-9 | Generic | Medium |
| BW-17 | The five-day overlapping convention (252 / 5 = 50.4) is accepted by the metrics but refused as a frequency, and typed `int` | Measured | `annualized_volatility(x, 252 / 5)` runs; `check_frequency(dates, 252 / 5)` raises "about 7.25 days a period, but the dates are a median 1 days apart"; strict mypy needs an ignore | Generic | Low |
| BW-18 | A price-level signal needs one more warmup bar than the legacy model | Measured | `walk_forward` takes returns, so row 0 is gone; at the legacy warmup the rule raises a bare `IndexError` that names neither the bar nor the strategy | Generic | Low |
| BW-19 | FX rates have no standard table, and `validate` accepts a column a table does not define | Measured | FX goes in `prices` as `EURUSD` rows; `funded` on `securities` passes silently (Halyard's F3 again) | Generic | Low |
| BW-20 | `qf.compare` finds a slow gap but names no cause | Measured | 1,557 of 1,560 cells break (the cash accrual); no cause kind fits a gap that grows | Generic | Low |
| BW-21 | No look-through of a nested book, and no per-asset contribution from a backtest | Measured | Both are firm code: `held x asset returns`, and the parent weights times each sleeve's book | Generic | Low |
| BW-22 | The pipeline stays the firm's | Inferred | qaos has no task runner by design (decision 0016); `Platform.report` runs calls its caller names. The 8-task pipeline stays in the firm's code | By design | Info |

## Status after the 1.1 toolbox items

| # | Status | Closed by | Test that now holds |
| --- | --- | --- | --- |
| BW-8 | **Closed in 1.1.0.** `run_backtest` takes `cash_return`, `funded`, and `financing_spread`, and reports `cash` per bar | B2 | `test_cash_on_an_unfunded_sleeve_is_earned_by_run_backtest`; `test_cash_financing_and_fees_meet_the_legacy_nav_for_a_periodic_sleeve` (within 1e-4) |
| BW-9 | **Closed in 1.1.0.** The cash-as-a-column workaround is deleted: the unfunded balance is one minus the funded weight, as the legacy model has it. The test that measured the gap is removed | B2 | the same two tests |
| BW-12 | **Closed in 1.1.0.** `StrategyResult.conventions` states the basis (one-way turnover, half the sum of absolute trades; a fee per traded notional is twice the rate). The firm's sleeves charge twice their one-way rate, the legacy basis, and meet the legacy fee | A2 | `test_the_turnover_fee_at_twice_the_one_way_rate_matches_the_legacy_fee` (ratio to 0.002) |
| BW-13 | **Closed in 1.1.0.** `run_backtest` takes `holding_bps` with `periods_per_year`, on gross notional, accrued per bar | B3 | `test_the_positioning_fee_on_the_trend_sleeves_legacy_book_matches_to_1e9` (0.0028 of NAV, to 1e-9) |
| BW-14 | **Closed in 1.1.0.** `align_to_calendar(fill="each")` fills a column's holiday from that column's previous close | B5 | `test_one_markets_holiday_is_filled_from_its_own_column_with_each`; `test_the_forty_missing_closes_fill_by_column_to_the_legacy_prices` |
| BW-15 | **Closed in 1.1.0.** `risk.sample_covariance`, `shrink_covariance`, and `blend_covariance`; the firm's shrink function is deleted | B4 | `test_returns_weekly_sampling_and_the_blended_shrunk_covariance_match_exactly` (to 0.0) |
| BW-16 | **Closed in 1.1.0.** `performance.link_carino` links per-period effects to the compounded total | B6 | `test_the_toolbox_links_the_five_legacy_sources_to_the_legacy_carino_totals` (to 1e-9) |

| BW-10 | **Closed in 1.1.0.** A rule may return `None` to keep the drifted book, and `History.drifted` gives that book at the close, before any trade. The trend sleeve's 1% tracking-error band is written in its rule (`trend_rule`) and trades 285 times, as the legacy model does | B1 | `test_a_tracking_error_band_holds_the_drifted_book_and_meets_the_legacy_nav` (285 decisions; NAV within 1e-4) |
| BW-11 | **Closed in 1.1.0.** `walk_forward` takes one rate per asset, and its costs equal `run_backtest`'s on the same trades | A1 | `test_walk_forward_takes_a_rate_per_asset_and_charges_what_run_backtest_charges` (to 1e-12) |
| BW-18 | **Closed in 1.1.0, named.** The protocol names the strategy and bar in the error. The trend rule reads the prices of its decision close (the panel is the close before each bar), so it runs at the legacy warmup of 126 bars; one bar earlier it is refused, naming the strategy and bar | A3 | `test_a_price_level_signal_one_bar_early_is_refused_naming_the_strategy_and_bar`; `test_a_rule_indexing_one_bar_too_early_is_named_by_strategy_bar_and_date` |

The firm's sleeves run through `walk_forward` with the cash, financing, and holding keywords (B2),
so `sleeve_book` is deleted. Both periodic sleeves still meet the legacy NAV within 1e-4.
Known difference, not a finding: the legacy book drifts by a total that includes its fee terms, and
the protocol drifts by the gross return with cash. On the equity sleeve that moves the cash line by
about 5e-6 of NAV; the NAV still meets 1e-4.

## Under ten market scenarios (2026-12-28)

`facility/warehouse/brackwater_scenarios.py` changes the generated market before the vendor files are
written, so the legacy model and the rebuild both run on it: a 2008 drawdown, a flash crash, a volatility
spike, AUD falling 30% in a day, EUR and JPY cash at -0.5%, a 3-point USD rate shock, the Nikkei frozen ten
days, natural gas losing 90%, crude settling at -37.63, and six months of history. `build(out, seed,
scenario)` takes one; the tests run every parity check under each of the first nine by default
(`QAOS_BRACKWATER_SCENARIOS=none` for none).

**What held.** Every parity check above holds under the nine, on 20 seeds (20261225 to 20261244; 4,403
tests): the returns, the blended covariance, the Euler volatility, the cash and fee sums, the decisions, the
nested total, and each sleeve's NAV. The financing bound (1.0 to 1.12 of the net financing) holds under
negative rates and the rate shock too. Three tests had assumed the full history (40 holiday closes, more
than 100 trades) and now derive it from the run's dates.

| # | Finding | Scenario | Evidence | Status |
| --- | --- | --- | --- | --- |
| SC-12 | `walk_forward` took an asset return below -100% and booked a negative NAV (-0.13 in a two-asset test) with no error or warning, though the served tools refuse such a return | negative_price | Measured directly | **Fixed:** refused, naming the asset, bar, and date, and saying the price crossed zero or the value is mistyped |
| SC-13 | The legacy model runs through crude at -37.63: its only sign is numpy's warning on a log, and the trend sleeve ends at a NAV of 2.445 | negative_price | `test_a_price_below_zero_is_booked_by_the_legacy_model_and_refused_by_the_rebuild` | The firm's to decide: an instrument whose price can go negative is modelled by its P&L in money, not by returns |

## Firm code the rebuild needed

338 lines in `site/brackwater_rebuild.py`, down from 394 before the 1.1 items. Removed with the
closed findings: the overlay and `composite_nav` (41 lines, BW-8, BW-12, BW-13), the cash column
wrapper and its parameter in `run_sleeve` (37 lines, BW-9), `fill_columns` (15 lines, BW-14), and the
firm's shrink function (18 lines, BW-15); the app's duplicate blend and its `sys.path` block (about 15
lines). In this step: `sleeve_book`, the replay (37 lines, BW-8 to BW-13 through `run_backtest`), is
deleted, and 55 lines changed or went in `brackwater_rebuild.py` in all, so the file is one line
longer net: the band rule (`trend_rule`), the keywords in `run_sleeve`, and the imports from
`quant_strategies` take the place of the replay. The overlay is now `walk_forward` only.

Before calling any rebuild equivalent, the firm still owes what no mock can supply: its production
driver and task order, its authoritative configurations and reference outputs, and its AM/PM
timing, calendars, source precedence, fill rules, fees, and tolerances, confirmed with the
model's owners.
