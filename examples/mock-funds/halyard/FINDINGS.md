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
