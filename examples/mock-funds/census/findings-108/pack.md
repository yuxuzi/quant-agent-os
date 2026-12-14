# Census 1.0.8, group P: the quant-data pack (data-quality, compare) on 35 vendor pairs

Test: `tests/mock_funds/test_census_108_pack.py` (352 passed in 82 s). The project is rendered once
from this checkout; each pair is adopted in its own folder with the project's `ingest`, `promote`,
`compare`, and `run`. Scores come from the pack's `--json` and `--html`, checked against a direct
`qf.compare` on the same files and settings (the same dedupe, the same ids, the same dates).
"Found" means a planted cell is in the comparison's break mask (date or vendor stamp, and column).
"On page" means the planted cell is among the first 20 rows of the page's break table.

| # | Funds | Scenario | What happened | Evidence | Kind | Severity | Release |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P-1 | 24 restated pairs | A vendor file with a repeated (date, id) is ingested and compared | `compare` exits 2: "30 (date, id) pair(s) repeat ... Keep the last row (a restatement) with duplicates='last'". The config has no such key, so the pack cannot take the suggested setting. LIMITATIONS.md says the causes include "restatement" | `test_restated_vendor_file_is_refused_with_a_hint_the_pack_cannot_take_is_missed_today` (24 pass); tidewater first line, exit 2 | bug | high | 1.1 |
| P-2 | 24 restated pairs | The user dedupes the vendor file by hand (keep last), ingests it as a new delivery, promotes it | Works, but outside the pack: the restated first posting is dropped and no cause is named for it. After dedupe the compare runs with no error (no ids yet, so no cells) | `test_restated_pair_compares_only_after_the_user_dedupes_the_file_by_hand` (24 pass); `test_a_restated_date_is_not_a_break_after_the_dedupe_and_is_never_named` (19 pass: no break at the restated date, no restated cause) | correction | high | 1.1 |
| P-3 | all 35 | `ids` must name every vendor id in config.toml | No rule can be given, so the user lists each id (from 5 to 60 entries; hendon has 60). Without them the first compare compares 0 cells (see P-4) | `test_no_shared_ids_before_the_rename_exits_zero_with_nothing_compared_is_missed_today` (11 pass); config.toml sample has only a comment for `ids` | correction | medium | 1.1 |
| P-4 | 11 pairs with no restatement | First compare with no `ids`: nothing shares an id | Exit 0, status "warnings", first line "ours-vendor: warnings; no cells on both sides: nothing to compare". No rename is suggested in the first line or the JSON, and nightly `run` treats it as a pass with a warning | `test_no_shared_ids_before_the_rename_exits_zero_with_nothing_compared_is_missed_today` (11 pass); the JSON has `cells: 0`, `columns_left_only: 30` | gap | high | 1.0.8 |
| P-5 | 9 monthly pairs (vendor dates on the 1st) | `dates` left at the default, "exact" | Exit 0, `cells: 0`, status "warnings", the dates only on one side. Nothing says the dates need "period" | `test_a_monthly_pair_with_exact_dates_compares_no_cells_and_exits_zero_is_missed_today` (bramhope: 0 cells, dates_left_only > 0) | gap | medium | 1.0.8 |
| P-6 | 9 monthly pairs | The user sets `dates = "period"` | Required for the month-start pairs. config.toml says only `dates = "exact"  # or "period"`, with no word on when, and the pack does not suggest it (P-5) | `test_a_monthly_pair_with_exact_dates_...` (exact: 0 cells) against the period run of the same pair: bramhope 5 of 5 found, 0 other breaks; the other monthly pairs' other breaks are their zeros (oakhanger 84, orby 14) | correction | medium | 1.0.8 |
| P-7 | tidewater, chillington, tollerton, yealmpton | The page lists the first 20 of 46,950, 54,775, 17,527 and 81 breaks. The 5 planted breaks are not among them | 0 of 5 planted breaks on the page for each of the four. The JSON gives only `breaks: N`, so a user cannot find the planted cells from the JSON | `test_planted_breaks_past_the_first_twenty_rows_are_missed_on_the_page_is_missed_today` (set equals the four); `test_the_page_lists_all_five_planted_breaks_when_there_are_at_most_twenty` (31 of 35 pairs show 5 of 5 on the page) | gap | high | 1.1 |
| P-8 | tidewater, quenby, chillington, northcote, tollerton | A percent-units pair with a one-day lag (the two causes together) | Under `--normalize` no cause is named (`causes: []`), and most cells are breaks: 46,950; 15,645; 54,775; 67,860; 17,532. The pack equals qf.compare called directly, so the cause detection is in qf | `test_percent_units_with_a_lag_names_no_cause_and_breaks_most_cells_is_missed_today` (5 pass); `test_the_pack_gives_the_same_counts_and_causes_as_qf_compare_directly` (35 pass) | gap | high | 1.1 |
| P-9 | yealmpton | Percent units with a one-day lag | Scale is named and applied. The lag is not named; instead "offset" is named, not applied, and worded "right is left - 0.0982143: a fee, a spread, or a different basis" | `test_the_yealmpton_offset_cause_is_named_but_never_planted_is_missed_today` (pass); norm.json causes | gap | low | 1.1 |
| P-10 | 13 pairs with zeros for blanks | The vendor writes 0.0 where the fund's return is blank | Never named as a cause. Each zero is a break of kind `missing_left`: calloway 682 other breaks, uplyme 648, zouch 783, gatcombe 222 | `test_zeros_for_blanks_show_as_breaks_and_are_never_named_is_missed_today` (13 pass) | gap | high | 1.1 |
| P-11 | hendon (60 columns), varley (5 columns) | A one-day lag: the last date has no vendor row | The last date is one break per column: hendon has 65 breaks, 60 of them at 2026-11-30; status "errors", exit 1. LIMITATIONS.md documents the edge ("A lag shows at the edge of the overlap") | `test_the_lag_edge_adds_one_break_per_column_at_the_last_date_is_missed_today` (hendon: 65, 60 columns, exit 1) | gap | medium | 1.1 |
| P-12 | varley | A break on a lagged pair | Shown at the vendor's stamp: planted at 2022-12-05 for VAR005, on the page at 2022-12-06 | `test_a_lagged_break_is_dated_by_the_vendor_stamp_on_the_page_is_missed_today` (pass) | gap | low | 1.1 |
| P-13 | all 35 | Nightly `run` with both sources and the pair declared, no `normalize` in config.toml | The pair's breaks in `summary.json` are the uncorrected ones: ulverston 39,150 breaks, against 5 normalized. The exit code is 1 for every pair | `test_the_nightly_run_counts_the_uncorrected_breaks_is_missed_today` (pass); `test_the_run_summary_and_exit_code_reflect_the_pair` (35 pass) | gap | medium | 1.0.8 |
| P-14 | all 35 | The README is the first thing a user reads | No compare command, no `[[compare]]` table, no `ids`. The only documentation is the commented block in config.toml | `test_the_readme_teaches_no_compare_command_is_missed_today` (pass) | gap | medium | 1.0.8 |
| P-15 | all 35 | A vendor file declared as a source | `shape = "long"` needs `date`, `id`, `value` keys; config.toml shows none of them | `test_the_config_template_names_no_long_source_keys_is_missed_today` (pass) | gap | low | 1.0.8 |
| P-16 | all 35 | `compare` before the sources are promoted | Refused, exit 2, with the next command: "ours has no current version yet; promote one with promote ours N, or name a --delivery and a --version." | `test_the_compare_before_promote_names_the_promote_command` (35 pass) | holds | none | - |
| P-17 | all 35 | Whether the pack changes the answer | Counts, break cells and cause kinds equal a direct `qf.compare` with the same settings | `test_the_pack_gives_the_same_counts_and_causes_as_qf_compare_directly` (35 pass) | holds | none | - |
| P-18 | all 35 | Are the planted breaks in the comparison | 175 of 175 planted cells are breaks (5 per pair) | `test_each_planted_break_is_a_break_in_the_comparison` (35 pass) | holds | none | - |
| P-19 | All 35 pairs | Is every planted break on the page, where the page lists every break (at most 20) | 5 of 5 on the page, and the caption states "First N of N breaks" | `test_the_page_lists_all_five_planted_breaks_when_there_are_at_most_twenty` (35 pass) | holds | none | - |
| P-20 | 13 pairs with a scale alone; 2 with a lag alone | Planted causes named and applied under `--normalize` | Scale named and applied for 13 pairs, lag for hendon and varley. 15 of 72 planted causes named (the rest are restatement, zeros, month-start dates, and the percent-plus-lag pairs) | `test_named_causes_are_the_ones_qf_can_name_when_applied` (35 pass) | holds | none | - |
| P-21 | all 35 | Every command on every pair | Exit 0, 1 or 2 as documented; no traceback; `run` summary exit code equals the process exit | `test_every_command_of_every_pair_exits_as_documented_with_no_traceback` (35 pass) | holds | none | - |
| P-22 | any | Error paths: an unknown source name, a vendor inbox with no file | One line, exit 2: "Refused: No source 'nope' in config.toml; it declares ours, vendor." and "Refused: The inbox of vendor ... matches no file" | `test_error_paths_are_one_line_refusals_with_exit_two` (2 pass) | holds | none | - |

## Summary, one row per pair

Causes named: the causes the pack names and applies under `--normalize` (scale = percent units, lag = one-day lag). "Other breaks" is the pack's break count minus the five planted cells. Corrections: R = restated file dedupe by hand (P-2), I = ids listed by hand (P-3), P = dates "period" (P-6).

| Slug | Planted causes | Causes named | Breaks found of 5 (on page) | Other breaks | Corrections needed |
| --- | --- | --- | --- | --- | --- |
| tidewater | pct, lag, restated | - | 5 (0) | 46,945 | R, I |
| calloway | restated, zeros | - | 5 (5) | 682 | R, I |
| eskerfield | pct, month | pct | 5 (5) | 0 | I, P |
| ivelmoor | restated | - | 5 (5) | 0 | R, I |
| marlowe | pct, month, restated | pct | 5 (5) | 0 | R, I, P |
| oakhanger | month, zeros | - | 5 (5) | 84 | I, P |
| quenby | pct, lag, restated | - | 5 (5) | 15,640 | R, I |
| saltash | restated | - | 5 (5) | 0 | R, I |
| ulverston | pct | pct | 5 (5) | 0 | I |
| varley | lag, restated | lag | 5 (5) | 5 | R, I |
| alderbury | pct, restated | pct | 5 (5) | 0 | R, I |
| bramhope | month | - | 5 (5) | 0 | I, P |
| chillington | pct, lag, restated | - | 5 (0) | 54,770 | R, I |
| dalbury | restated | - | 5 (5) | 0 | R, I |
| easthorpe | pct, zeros | pct | 5 (5) | 20 | I |
| fairlight | restated | - | 5 (5) | 0 | R, I |
| gatcombe | pct, restated, zeros | pct | 5 (5) | 222 | R, I |
| hendon | lag | lag | 5 (5) | 60 | I |
| ilkley | pct, restated, zeros | pct | 5 (5) | 25 | R, I |
| kirkby | month, restated | - | 5 (5) | 0 | R, I, P |
| langthwaite | pct, month, zeros | pct | 5 (5) | 1 | I, P |
| meldreth | restated | - | 5 (5) | 0 | R, I |
| northcote | pct, lag, restated, zeros | - | 5 (5) | 67,855 | R, I |
| orby | month, zeros | - | 5 (5) | 14 | I, P |
| pickering | pct, month, restated, zeros | pct | 5 (5) | 38 | R, I, P |
| quorndon | restated | - | 5 (5) | 0 | R, I |
| riddlesden | pct | pct | 5 (5) | 0 | I |
| sawley | month, restated | - | 5 (5) | 0 | R, I, P |
| tollerton | pct, lag, restated | - | 5 (0) | 17,527 | R, I |
| uplyme | zeros | - | 5 (5) | 648 | I |
| vobster | pct, restated, zeros | pct | 5 (5) | 18 | R, I |
| wrington | restated | - | 5 (5) | 0 | R, I |
| yealmpton | pct, lag | pct (offset named, not applied) | 5 (0) | 76 | I |
| zouch | restated, zeros | - | 5 (5) | 783 | R, I |
| ashwell | pct, restated, zeros | pct | 5 (5) | 16 | R, I |

Totals over 35 pairs: causes named 15 of 72 planted; breaks found 175 of 175 (on page: 155); other breaks 205,429.

## Recommended fixes, most important first

1. `packages/quant-toolbox/src/quant_toolbox/quality/frame/_compare.py` (`compare`): name zeros-for-blanks as a cause, and name percent units and a one-day lag together (P-8, P-10). Both are 1.1.
2. `acme_dq/sources.py` (`_from_long`) and `acme_dq/config.py` (`SOURCE_KEYS`, `_pairs`): add a `duplicates` key for a `[[source]]` (`refuse`, `last`, `first`) and pass it to `qf.to_wide` (P-1, P-2). 1.1.
3. `acme_dq/reports.py` (`pair_summary`, `pair_document`): write the break cells to the JSON, planted-first or with the count, not only `breaks: N` (P-7). 1.1.
4. `acme_dq/pipeline.py` (`compare_frames`) and `acme_dq/cli.py` (`compare`): refuse or warn when the two sides share no ids, and name the rename, instead of exit 0 with nothing compared (P-4). 1.0.8.
5. `acme_dq/cli.py` (`compare`): when `dates_left_only` or `dates_right_only` is most of a side, say `dates = "period"` (P-5, P-6). 1.0.8.
6. `acme_dq/config.py` comments and the project README: a compare section, the `ids` and `dates` rules, `shape = "long"` keys, and `normalize` for `run` (P-13, P-14, P-15). 1.0.8.
7. `acme_dq/pipeline.py` (`compare_frames`) and `acme_dq/reports.py` (`pair_document`): name the lag edge as a lag edge, not 60 breaks (P-11). 1.1.
8. `packages/quant-toolbox/src/quant_toolbox/quality/frame/_compare.py`: name the lag residual as a lag, not "offset" (P-9). 1.1.
9. The planted-cell date for a lagged break: date the break at the firm's date or label both (P-12). 1.1.
10. `acme_dq/reports.py` (`pair_document`): sort the break table so that breaks no cause explains come first (P-7). 1.0.8.

## After the compare fix round (2026-12-14)

The pack calls `qf.compare`, so the fix round (see `toolbox.md`) changed these findings with no
change to the pack. Their tests are renamed `*_holds` and assert the new behaviour:

- P-4: the first compare with no `ids` still exits 0, and its headline now says `ids=` renames the columns.
- P-7: no planted break is hidden past the page's first 20 rows; each pair has 5 breaks after `--normalize`.
- P-8, P-9: percent units with a lag are both named and applied; yealmpton names no offset.
- P-10: zeros written for blanks are a named `zeros` cause, blanked by `--normalize`.
- P-11: the lag's last date is left out with a note, not counted as a break per column (hendon: 5 breaks, was 65).
- P-12: varley's zero column takes the file's lag, so its break is dated by our date.
- P-20: every planted scale, lag, zeros, and month-start dating is named and applied under `--normalize`.

Unchanged and still the pack's to fix: P-1 and P-2 (the pack refuses a restated vendor file before
`compare` sees it, though `compare` now reads one), P-13 to P-15, and P-5 (exact dates on a monthly
pair still exit 0 with nothing compared, though the structure now names `dates='period'`).
