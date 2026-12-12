# Group T (toolbox): Quant Toolbox data quality on pandas, 50 census funds

Test file: `tests/mock_funds/test_census_11b_toolbox.py` (78 tests pass).

| # | Fund | Scenario | What happened | Evidence | Kind | Severity | Release |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T-1 | calloway, farrowgate, moorcroft, penhallow, redhill, rosscarbery, yelverton | gaps (blanks between first and last value) | Named as `missing_values`; the count equals the interior blanks | `test_gaps_are_named_as_missing_values` (7 of 7 pass); calloway 679 cells named = interior | holds | none | - |
| T-2 | fenwick, upwood, rosscarbery | early end (blanks after an asset's last value) | Silent. `missing_values` counts only blanks between first and last value ("between its first and last value"). fenwick: 835 blanks, 0 named; upwood: 166 blanks, 0 named; rosscarbery: 24 and 40 trailing blanks not counted Fixed in 1.1 step 2 (`early_end`).| `test_early_end_blanks_are_named` (3 pass) | gap | medium | 1.1 |
| T-3 | northam, inglewood | stale last asset (final period blank) | Silent. One trailing blank (NOR007, ING021) gives no finding Fixed in 1.1 step 2 (`early_end`).| `test_stale_last_asset_is_named` (2 pass) | gap | low | 1.1 |
| T-4 | brackenridge, oakhanger, elmstead, inglewood | late asset (blank before its start) | Silent under default `check`. The `late` check named nothing with a `late_periods` mapping in six forms tried (column to 0, 522, date string, 1.0, 0.5). Leading blanks: BRA019 522, OAK011 84, ELM014 18 Fixed in 1.1 step 2 (`late_start`).| `test_late_asset_is_named_as_a_late_start` (4 pass); `test_late_periods_option_does_not_name_the_late_asset_today` | gap | medium | 1.1 |
| T-5 | dunmore, quarrington, varley, zetland | cash asset (zero or constant returns) | Named as `constant_column` on the cash column | `test_cash_asset_is_named_as_constant` (4 pass) | holds | none | - |
| T-6 | dovercourt, hartsdown, redhill | planted outlier (100 times too large) | Named: the largest robust-z cell is flagged on its date. hartsdown HAR040: -0.495, robust z 50.1 | `test_planted_outlier_is_named` (3 pass) | holds | none | - |
| T-7 | ulverston (daily NAV) | percent units (daily) | Silent: no finding. The NAV fund's std times sqrt(252) is 2.6485; `known_answers.json` gives annualized volatility 0.02648, so the file is 100 times too large | `test_percent_units_on_daily_nav_is_silent_today` | gap | high | 1.0.5 |
| T-8 | penhallow (monthly NAV) | percent units (monthly) | Named: "fund's returns look like percentages (typical size 0.428432)" | `test_percent_units_on_monthly_nav_is_named` | holds | none | - |
| T-9 | vellacott, yarrowby (NAV) | repeated date | Named `duplicate_dates`: "keep one row per date" | `test_repeated_date_is_named` (2 pass) | holds | none | - |
| T-10 | juniper (NAV, day-first dates) | day-first dates | 754 of 2087 dates read month first by pandas' default parse. `check` reports 169 `unordered_dates`, "dates run backwards ... sort the rows by date". The name and the advice are wrong, and the other 585 misreads are silent. Quote: "sort the rows by date" | `test_day_first_dates_are_named_as_unordered_today` (754 counted) | bug | high | 1.0.5 |
| T-11 | selworthy (NAV, day-first month ends) | day-first dates, all days above 12 | No misread (0 of 181 rows differ from the day-first reading); no finding | command: pandas month-first vs `%d/%m/%Y` on the index, 0 differ; `check` returns nothing | holds | none | - |
| T-12 | langridge, zetland | duplicate column (first asset repeated at the end) | Silent. `LAN000.1` equals `LAN000` cell for cell; no finding on it. `ZET000.1` likewise Fixed in 1.1 step 2 (`duplicate_column`).| `test_duplicate_column_is_named` (2 pass) | gap | medium | 1.1 |
| T-13 | zennor, yelverton (holdings) | text column (`sector`) | Refused: "check reads numbers, but a column is not numeric (could not convert string to float: 'Energy')". The column is not named | `test_text_column_refusal_does_not_name_the_column_today` (2 pass) | gap | low | 1.0.5 |
| T-14 | whitlock, trevose (weights filed as a column) | weights as a column | Refused: "the index must hold dates; 'WHI000' is not one". The message blames the index and does not say the weights are a column | `test_weights_as_a_column_are_refused_as_a_bad_index_today` (2 pass) | gap | low | 1.0.5 |
| T-15 | kelsall, moorcroft | delisting (last asset loses 100%) | The -100% is named as an outlier with "check for a mistyped value". A real total loss is not a typo (kelsall KEL029 min -1.0) | `test_delisting_loss_is_named_as_a_mistyped_value_today` (2 pass) | bug | medium | 1.0.5 |
| T-16 | kelsall, moorcroft | delisting (blanks after the loss) | Silent: 6 (kelsall) and 27 (moorcroft) blank periods after the loss, none named Fixed in 1.1 step 2 (`early_end`).| `test_delisted_blanks_after_the_loss_are_named` (2 pass) | gap | medium | 1.1 |
| T-17 | marlowe, saltash, and 9 more with no data fault or tail (eskerfield, harrowby, ivelmoor, lowther, pellingham, quenby, whitlock, zennor, cranleigh) | false alarms on clean data | Zero findings on all 11 | `test_clean_funds_have_no_findings` (11 pass) | holds | none | - |
| T-18 | tidewater 26, orrington 19, jessamine 18, westleigh 16, ashcombe 16, kittering 11, netherby 8, thornbury 6, trevose 2, glenhollow 2 (bellmoor and gorsebrook have none) | fat tails, jumps, crash: no data fault | 124 outlier findings (384 cells) on real extreme returns, each saying "check for a mistyped value". Judged by the brief's rule (any finding on data with no planted fault is a bug) | `test_real_tails_are_flagged_as_mistyped_today` (12 pass) | bug | low | 1.0.5 |
| T-19 | gorsebrook (positive skew) | constant asset | `constant_column` on GOR000 and two others: GOR000 has one value (-1/48) in all 97 rows. The data is constant, so the flag is right | command: GOR000 unique values = 1 | holds | none | - |
| T-20 | lowther (400 assets), langridge (301) | timing of `check` | 0.25 s and 0.20 s, under 2 s | `test_check_takes_under_two_seconds_on_wide_funds` (2 pass) | holds | none | - |
| T-21 | dovercourt | fix `drop_flagged_rows` on `on=` | 8 rows dropped; 480 changes = 8 x 60 columns; input unchanged | `test_drop_flagged_rows_logs_every_removed_cell` | holds | none | - |
| T-22 | dovercourt, calloway, penhallow (NAV) | lossy and semantic fixes without `allow` | Refused: "off until allowed" for `drop_flagged_rows`, `ffill`, `percent_to_decimal` | `test_lossy_or_semantic_fix_is_refused_without_allow` (4 pass) | holds | none | - |
| T-23 | calloway | fix `ffill` (lossy, allowed) | 663 changes = 682 blanks minus 19 left (runs of 2 or more); input unchanged | `test_ffill_changes_one_entry_per_filled_blank` | holds | none | - |
| T-24 | penhallow (NAV) | fix `percent_to_decimal` on the check report | 146 changes = all 146 cells the check flagged (whole columns) | `test_percent_to_decimal_on_the_report_changes_every_flagged_cell` | holds | none | - |
| T-25 | ulverston (daily NAV) | fix `percent_to_decimal` on the check report | 0 changes. The check does not flag the file (T-7), so the fix the user allowed does nothing and says nothing | `test_percent_fix_on_daily_nav_changes_nothing_because_check_misses_it_today` | gap | high | 1.0.5 |
| T-26 | yarrowby, vellacott (NAV) | fix `drop_repeated_rows` | Drops each identical repeat, one row each; a repeat with different values stays | `test_drop_repeated_rows_removes_each_identical_repeat` (2 pass) | holds | none | - |
| T-27 | juniper (NAV, day-first) | fix `sort_dates` | Moves all 2087 rows, and the result is not in date order: the text labels sort by day. Silent | `test_sort_dates_on_day_first_text_scrambles_the_rows_today` (moved 2087) | bug | high | 1.0.5 |
| T-28 | dovercourt | fix `clip` (lossy, -0.5 to 0.5) | 3 changes = the 3 cells beyond the bounds | `test_clip_changes_only_the_cells_beyond_the_bounds` | holds | none | - |

Generic fixes, most important first:
1. `quality/frame/_check.py` `_day`: stop reading text dates with pandas' default month-first parse; parse with a format or refuse an index that is ambiguous (T-10, 1.0.5).
2. `quality/frame/_fix.py` `_sort_rows`: sort by the parsed dates, not the text labels (T-27, 1.0.5).
3. The `percent_units` check in `quality/_checks.py`: catch daily percent series, not only monthly ones (T-7, T-25 follows, 1.0.5).
4. The `outliers` check in `quality/_checks.py`: stop saying "check for a mistyped value" for a -100% loss or a fat-tailed column (T-15, T-18, 1.0.5).
5. The `missing_values` check in `quality/_checks.py`: count blanks after an asset's last value as an early end, including a single trailing blank (T-2, T-3, T-16, 1.1: a new name).
6. A new `late` input in `quality/_checks.py` `late`: the expected start, so a late asset is named by default (T-4, 1.1).
7. A new duplicate-column check in `quality/_checks.py` (T-12, 1.1).
8. `quality/frame/_check.py` `check`: name the column in the "not numeric" error, and say when a file looks like weights filed as a column (T-13, T-14, 1.0.5).
9. `quality/frame/_fix.py` `fix`: warn when `on=` flags no cell, so a fix that changes nothing says so (T-25, 1.0.5).
10. Rerun `tests/mock_funds/test_census_11b_toolbox.py` after each change; the `_is_silent_today` and `_named_as_*_today` tests will fail where the fix lands, and their names then change.

**Fixed for 1.1 (plan step 1):** 1, 2, 3, 4, 8, and 9 above. T-7, T-10, T-13, T-14, T-15, T-25, and T-27 hold
now, and their tests are renamed. For T-18, the tail funds' outliers are still flagged, at the same threshold, but
as real moves to confirm; only a jump further out than 40 robust standard deviations (thornbury's trial
readouts, up to 55) also names a mistyped value, since distance alone cannot tell the two apart.
