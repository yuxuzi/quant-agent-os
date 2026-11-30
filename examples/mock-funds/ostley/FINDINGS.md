# Ostley Pension Investments: findings

Fund: an LDI pension scheme (liabilities of 60 annual payments, 30 gilts, six receiver swaps, a growth
portfolio, and cash collateral) on Azure SQL, modelled as SQLite. Evidence is **measured** (a command or
test shows it; `tests/mock_funds/test_ostley.py`, 15 tests, about 5 s) or **inferred** (read or reasoned,
not run). Times are `time.perf_counter`, warm, median of 20 runs.

## Table

| # | Finding | Evidence (command, test, or number) | Measured or inferred | Generic or own | Severity |
| --- | --- | --- | --- | --- | --- |
| 1 | Standard tables fit returns, measures, and reference, with no problems | `validate`: growth returns 36 rows, 0 problems; valuations 25 rows, 0; curve points 720 rows, 0 | Measured | Generic | none |
| 2 | Gilt positions do not fit `holdings` or `securities` as the fund holds them | `validate("holdings")`: missing required `date`; `validate("securities")`: missing `valid_from` (the gilt table has no issue or as-of date) | Measured | Own (the source lacks the key) | major |
| 3 | Swap book fits `holdings` only after inventing a date and a book | `validate` passes only with an as-of date the swap table does not hold; `fixed_rate` has no column | Measured | Own | moderate |
| 4 | Liability cash flows validate as `measures` but the key is wrong: `date` is the payment date, in the future | 120 rows, 0 problems; every `date` > 2026-11-30; as-of logic cannot apply | Measured | Generic (the model's `date` means observation) | major |
| 5 | Restated valuation: point-in-time needs a parameter the platform lacks | `valuations_latest` vs `valuations_first` differ only on 2025-09-30 liabilities: 2686.9554 vs 2639.4454 (ratio 1.018); `as_of()` at 2025-12-01 returns 2639.4454 | Measured | Generic | major |
| 6 | Two datasets stand in for a vintage parameter | `valuations_latest` and `valuations_first` each use a correlated `MAX`/`MIN(as_of)` SQL | Measured | Own workaround | moderate |
| 7 | Monthly and quarterly frequency are inferred from the index | `list_datasets`: `growth_returns` 12, `valuations_*` 4, `curve_*` 12, `gilt_cf` 2, `liability_cf` 1 | Measured | Generic | minor |
| 8 | Future-dated index gets a frequency that means nothing | `liability_cf` reports `periods_per_year` 1 for payments on future dates | Measured | Generic | minor |
| 9 | Single-row table refused | `collateral` with one row: "needs a header row and at least two rows" (`DatasetError`); fixed by a second account CSA-2 with 0 cash, a fact about the fund | Measured | Generic (platform) | moderate |
| 10 | Monthly growth analytics are annualised correctly | `analyze_performance`: 36 periods, 12 per year; annualised return equals the geometric value to 1e-9 (test) | Measured | Generic | none |
| 11 | No analytics for LDI: liability PV, PV01, IE01 | Platform tools do not take curves or cash flows; built as `ostley_liability_risk` | Measured | Own | blocker for LDI |
| 12 | No hedge-ratio, collateral-headroom, or cash-flow-matching analytics | Built as `hedge_ratios`, `collateral_headroom`, `cashflow_match` | Measured | Own | blocker for LDI |
| 13 | Legacy floors each swap's loss; the tools net the book | `legacy_collateral.headroom(10, [-1,-2], [-3,-1])` = 8.0; the tools give 9.0 (test) | Measured | Own | moderate: the two disagree |
| 14 | Restatement at a valuation date, and cash flows by payment date, do not fit a time-series model | Findings 4 and 5 | Measured | Generic | major |
| 15 | Injected instruction in a research note is retrieved as data, marked `retrieved` | `test_research_finds_the_policy_and_marks_the_injection_as_data` passes | Measured | Generic | none |
| 16 | Acceptance warned that no access policy applied; fixed | First run printed "no access policy"; passing `access.toml` removed the warning and all 6 cases pass | Measured | Own | minor |
| 17 | Curves by tenor fit the wide shape, with columns named `1y`..`50y` sorted alphabetically | `curve_nominal` columns: `10y, 15y, 1y, 20y, ...`; tools sort by tenor | Measured | Own (naming) | minor |
| 18 | Store code: 100 lines, of which 88 are the fund's SQL and 12 are plumbing | `wc`: `ostley_store.py` 120 lines; `DATASETS` 88 lines; `connect_source` and `build_store` 12 lines; zero lines of a generic store class | Measured | Own SQL; generic class | minor |
| 19 | Largest tool output is the matching table | `cashflow_match`: 10,290 bytes; `liability_risk` 1,333; `hedge_ratios` 2,106 | Measured | Own | none |
| 20 | Slowest call | `cashflow_match` median 10.8 ms, max 32.1 ms; others under 3 ms median | Measured | Own | none |
| 21 | Platform contract and acceptance pass | `check_app` returns 5 records with outputs; acceptance 6 of 6 | Measured | Generic | none |
| 22 | Entitlements: a trustee reads only `valuations_latest`; a swap read is refused as missing | `test_a_trustee_sees_only_...` | Measured | Generic | none |

## Answers to the brief

1. **Did the six standard tables hold?** Partly. Returns, measures (the actuarial valuations), and
   reference (curves as kind/name/date) validate with zero problems. Gilts do not fit `holdings` or
   `securities` without a date the source lacks (finding 2). Swaps fit only after a date is invented
   (finding 3). Liability cash flows validate as measures but with a future `date` they are not
   observations (finding 4). Table-by-table counts are in the measurement above.

2. **Lines of store code.** 120 lines in `site/ostley_store.py`: 88 lines are the fund's own SQL and dataset
   declarations; 12 lines are plumbing (`connect_source` reads the environment, `build_store` wraps the
   platform's `SqlDatasetStore`). The generic store class is zero lines of ours. The plumbing is
   generic; the SQL is truly fund-specific. No custom Python beyond the connection was needed.

3. **Analytics the platform and Quant Toolbox lack.** Name and convention, for Quant Toolbox 1.1.0:
   - `liability_pv_pv01_ie01` (curves and cash flows): PV from nominal (fixed) and real (linked) zero
     curves; PV01 = both curves +1 bp; IE01 = real curve -1 bp with nominal fixed (breakeven +1 bp).
   - `hedge_ratio` (interest rate): (gilt PV01 + receiver-swap PV01) / liability PV01.
   - `inflation_hedge_ratio`: index-linked gilt IE01 / liability IE01.
   - `collateral_headroom` (receiver book, parallel rise): cash held + net change in swap value.
   - `cashflow_match` (by calendar year, linked indexed by breakeven).

4. **Output size and slowest time.** Largest: `ostley_cashflow_match`, 10,290 bytes. Slowest:
   `ostley_cashflow_match`, median 10.8 ms, max 32.1 ms.

5. **Fund-specific questions.**
   - (a) Cash flows by future date and curves by tenor are not return time series. Curves fit the wide
     shape (dates by tenor) and the reference table; cash flows fit the wide shape only with the
     payment date as the index, so the platform reads a future date as an observation (finding 4).
   - (b) Monthly and quarterly frequency was inferred correctly for the series (12 and 4). The restated
     quarter is visible only through two datasets (findings 5 and 6); the platform has no as-of or
     vintage parameter, and it warns nothing about the restatement.
   - (c) Of the performance and risk tools, only `analyze_performance` on the growth book was useful,
     and only with its monthly annualisation. Risk and signal tools do not apply to a liability book. The
     fund needed the five LDI tools above instead.

## Notes

Inferred, not run: `analyze_risk` on the hedge book (no test here). The gilt cash flows are nominal for
fixed gilts and real for linked ones; the tools index the linked side by breakeven. The legacy headroom
floors per swap (finding 13), which the tools do not.

## Round 3b: adopting the toolbox's risk and rates functions

Tools output unchanged: all 15 original tests pass with the same known answers. Lines of code:
`site/ostley_tools.py` 437 lines before, 436 after (`git diff`: 31 removed, 32 added, because the
per-leg toolbox calls are longer than the old one-line formulas);
`site/ostley_store.py` 120, unchanged (it has no discounting or collateral account logic to drop).
Removed: `_rates`, the old `_liability`, the PV01/IE01 bumps as separate formula calls, and the CSA-2
row (generator 1 line, README 1 line).

| # | Finding | Evidence | Measured or inferred | Generic or own | Severity |
| --- | --- | --- | --- | --- | --- |
| R1 | Toolbox discounting reproduces the fund's old formula on its own data | `test_toolbox_discounting_matches_the_old_formula_on_the_funds_data`: liability PV, PV01, IE01, swap MTM, and breakeven index agree to 1e-9 | Measured | Generic (quant_toolbox) | none |
| R2 | `pv01` bumps only up, so IE01 (real curve down 1 bp) needs `present_value(shift=-1bp)` | `liability_risk` calls `present_value(..., shift=-BP)` for IE01; `pv01` has no sign or curve option | Measured | Generic (quant_toolbox) | minor |
| R3 | One curve per call: a liability with a nominal fixed leg and a real linked leg needs two calls per measure | `liability_risk`, `_gilt_values`: each sums a nominal and a real `present_value` | Measured | Generic (quant_toolbox) | minor |
| R4 | No breakeven or indexation helper; the fund writes indexation as a ratio of two discount-factor sets | `_nominal_by_year`: `discount_factors(real)/discount_factors(nominal)` equals `exp((r_n - r_r) t)`, to 1e-9 in the parity test | Measured | Generic (quant_toolbox), would be a one-line helper | minor |
| R5 | A one-row collateral table now serves; CSA-2 removed | `test_a_one_row_collateral_table_serves_without_a_second_account`: one row, status ok, cash held 420.0; the headroom known answer is unchanged | Measured | Generic (platform fix) | resolved (was finding 9) |
