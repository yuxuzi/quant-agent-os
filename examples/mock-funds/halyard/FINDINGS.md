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
