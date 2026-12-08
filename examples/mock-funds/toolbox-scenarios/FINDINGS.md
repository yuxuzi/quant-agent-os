# Toolbox scenario findings

Measured on 2026-12-07 against main after 1.0.3 (96aeee7), with every extra installed. Five agents wrote
five scenarios each from [`scenarios.toml`](scenarios.toml); each finding below was checked against the
source before it was acted on. 554 checks at 25 scenarios run in about 3 seconds.

## What held

- **Figures.** Every figure checked against numpy alone agreed to 1e-10 relative or better: annualized
  return, volatility, drawdown, and Sharpe at monthly, weekly, and daily frequency; beta, alpha, capture,
  and rolling beta; the probabilistic and deflated Sharpe ratio, its expected maximum, and the minimum
  track record (Bailey and López de Prado); Euler volatility and expected-shortfall contributions;
  historical VaR and ES; EWMA covariance; present value and PV01 under both compoundings; factor betas;
  Spearman IC and the Newey-West t-statistic; backtest net returns; quantile buckets; cap weights.
- **Files.** Tear sheets in HTML, Markdown, and Quarto; a factsheet and a risk report as PDF; a custom
  document with nested groups; an Excel round trip (values to about 1e-16, dates exact); a comparison
  of three managers with provenance; cleaning versions that never overwrite the original.
- **Data.** The Tokyo calendar's Golden Week gaps, a stale run, restated vintages through `as_of`, a SQLite
  warehouse with NULLs and a repeated row, a config round trip, and notices that redact what they are told.

## What changed because of it (Quant Toolbox, Unreleased)

| # | Finding | Scenario | Before | Now |
| --- | --- | --- | --- | --- |
| F1 | A tail cutoff outside 0 to 1 | s07 | `value_at_risk(r, 1.5)`: numpy's "Percentiles must be in the range [0, 100]" | `value_at_risk`, `expected_shortfall`, and `expected_shortfall_contributions` refuse it by name |
| F2 | `ewma_covariance(halflife=20, decay=0.5)` | s07 | `decay` silently ignored | Refused: pass one or the other |
| F3 | Three shocks for four weights | s08 | numpy's matmul error | `stress_return` names both counts |
| F4 | An annual rate of -200% | s09 | Discount factor -1.0 (and NaN at -150%) | Refused, asking whether the rates are in percent |
| F5 | Factor returns three bars short | s10 | `LinAlgError: Incompatible dimensions` | `factor_exposures` names both period counts |
| F6 | A purge or embargo that leaves a fold no training bars | s13 | An empty training set | `purged_kfold_splits` refuses it, naming the fold |
| F7 | `fix()` with an unknown step | s21 | "tuple.index(x): x not in tuple" | `CleaningError` "Unknown step", as documented |
| F8 | `to_wide` with two rows for one date and name | s23 | `SqlError` advising to aggregate in SQL | `TableError`, as documented, pointing at `as_of` for restated vintages |
| F9 | `Notice(severity="urgent")` | s25 | Accepted; `notify` failed later with a `TypeError` | `NoticeError` naming `Severity` |
| F10 | `probabilistic_sharpe_ratio(r, 252, nan)` | s05 | 0.0 (the clamp read NaN as 0) | NaN, as every undefined metric is |
| F11 | `periods_per_year="fortnightly"` | s04 | "'>' not supported between 'str' and 'int'" | `TypeError` naming `periods_per_year` |
| F12 | Unequal series | s02 | "The two series need one value per bar each." | The message gives both lengths |
| F13 | `read_workbook`'s header message | s19 | Pointed only at a config file the toolbox does not read | Names the `header_row` argument first |
| F14 | Docstrings | s11, s12, s14, s07 | Silent | `information_coefficient` states `MIN_PAIRS`; `run_backtest` says a negative cost is a rebate; `assert_future_does_not_change_the_past` says it catches two or more bars of look-ahead and points at `assert_no_look_ahead`; `market_returns` says row 0 is 0; `ewma_covariance` explains `halflife` |

Each change has a test in `packages/quant-toolbox/tests/test_toolbox_scenario_fixes.py`. No public name or
signature changed, so the API lock is unchanged.

## Checked and kept, as documented

- A NaN return is left out of every performance figure (s01); `return_notes`, the tear sheet's quality
  warning, and the platform's warnings name it.
- A rolling window is NaN until it is full, so a window longer than the series is all NaN (s02).
- Prices may be negative (spreads, futures), so `simple_returns` does not refuse them (s03).
- Risk counts a missing asset return as 0 in that bar: `risk_shares`, stresses (s06, s08).
- A flow at or before today is left out of present value; times may come in any order (s09).
- A negative trading cost is a rebate (s12). `quantiles=1` is one bucket (s15).
- A cutoff of 0.95 is the upper tail, a valid quantile (s07).

## Left for later, with evidence

| # | Finding | Scenario | Evidence | Next step |
| --- | --- | --- | --- | --- |
| L1 | `Notifier(secrets=...)` scrubs delivery errors and `guard()` notices, not the text of a plain `notify()` | s25 | A password in a notice's summary reaches the memory channel | **Owner decision**: scrubbing every notice widens a security default |
| L2 | `write_workbook` guards formula-like text with a visible apostrophe | s19 | Cell holds `'=1+1 …`, `quotePrefix` off | Set the cell as text with `quotePrefix` instead; a change to a security guard, so with the owner |
| L3 | No helper drops bars where any asset is missing, or looks a table up by title, or walks a document's groups | s06, s16-s20 | 8, 7, and 20 hand-written lines | New toolbox names if a second fund asks |
| L4 | `comparison_document` shows no frequency, accepts one run, and reads only the `data_fingerprint` key | s20 | "Comparison of 1 runs"; Data "?" with another key | A frequency row and a refusal, in 1.1 (output changes) |
| L5 | Silent where a refusal could help: an empty book's exposures, a negative ADV counted as "no ADV", `walk_forward_splits` returning `[]`, `historical_stress` returning None with no reason, `short_sample`'s minimum of 12 at any frequency, `return_notes` not naming percent scale | s04, s06, s08, s10, s13 | Each scenario's findings | Each would change documented behaviour: 1.1 |
| L6 | `walk_forward_splits` documents that `embargo` has no effect | s13 | 7 splits at 0 and at 50 | Refuse a nonzero embargo in 1.1 |
| L7 | Naming: `risk.FLAT` reads as a flat curve; VaR's interpolation rule is only in a module docstring | s07, s09 | | Docs |
