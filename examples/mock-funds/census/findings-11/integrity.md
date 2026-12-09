# Census 1.1, group B (integrity): leakage, the holdout, the window

| # | Fund | Scenario | What happened | Evidence | Kind | Severity |
| --- | --- | --- | --- | --- | --- | --- |
| B-1 | kittering | Leak, tagged at lag 0 | Refused: "trades at least 1 bar(s) after the signal; lag=0 would trade on data not known yet". No series, no reads. | test_b1_leak_tagged_lag0_is_refused | holds | none |
| B-2 | kittering | Leak, tagged at lag 1 | Runs. The gate fails on its own: N=1, PSR 0.31 against 0.95, `positive_net_at_costs` false. | test_b1_leak_tagged_lag1_runs_and_the_gate_fails (confidence 0.3075) | holds | none |
| B-3 | kittering | Leak, untagged, in-sample, lag 0 | Runs. Counted as a trial (n 1 to 2, raw 2). The gate PASSES and selects the lag-0 leak: DSR 1.000, Sharpe 48.80 net. Plan: "the gate must not pass it." | test_b1_untagged_lag0_leak_in_sample_counts_and_passes_the_gate_today (n=2, gate=pass, Sharpe 48.80) | bug | high |
| B-4 | kittering | Leak, untagged lag 0: what the report says | The report never mentions the untagged call. Statements read only "counted 2 distinct trials from 3 calls". A reader cannot see that the winner bypassed `min_lag`. Plan: "Untagged calls keep their behavior but are reconciled against the ledger". | test_b1_untagged_lag0_leak_..._today (no statement contains "untagged") | gap | medium |
| B-5 | kittering | Planted, untagged, lag 0 | Runs, counted (n 2). The gate still passes, on the tagged lag-1 planted candidate. The lag-0 twin has PSR/DSR about 1e-19. | test_b1_untagged_lag0_planted_counts_a_trial_and_the_gate_still_passes | holds | none |
| B-6 | calloway | Tagged planted, then untagged holdout peek | The peek is listed in `holdout.reads_before_receipt`. `holdout_unread_before_receipt` is in `failed_checks`, gate fail. Statement: "2 calls through this server read the holdout window before it was opened". | test_b2_untagged_holdout_peek_is_listed_and_fails_the_gate | holds | none |
| B-7 | calloway | Untagged call with no start or end | Counts as a holdout read. Listed in `reads_before_receipt` (2 ids, call order). Its reads run to 2026-11-30. | test_b2_untagged_whole_history_call_counts_as_a_holdout_read_today (reads_before = 2) | holds | none |
| B-8 | calloway | Untagged holdout peek: trial count | The peek adds no trial. n=1 with raw 3. The report says nothing about the peek being outside N, only that it read the holdout. | test_b2_untagged_holdout_peek_... (n=1, raw_calls=3) | gap | low |
| B-9 | dunmore | Holdout opens once on the selected candidate | Status ok, `holdout.spent` true, receipt candidate equals the selected hash. n stays 1 before and after. Gate still passes. | test_b3_holdout_opens_once_on_the_selected_candidate | holds | none |
| B-10 | dunmore | Holdout bars against window rows | `bars` is 194. The holdout window has 196 rows (2026-03-02 to 2026-11-30). The first two rows are dropped (the in-sample run drops 2 of 587 too). The statement gives the true start, 2026-03-04. Plan silent on warm-up bars. The test pins 194 and 196 rows. | test_b3_holdout_bars_are_two_short_of_the_window_rows_today (194 vs 196) | gap | low |
| B-11 | dunmore | Second open | Raises StudyError "...holdout was spent on ... It opens once." | test_b3_holdout_opens_once_on_the_selected_candidate | holds | none |
| B-12 | dunmore | 12-character hash prefix | Opens (status ok, bars 194). The receipt holds the full hash. | test_b3_prefix_of_12_characters_opens_the_holdout | holds | none |
| B-13 | dunmore | Unknown hash `deadbeef0000` | StudyError "No successful backtest tagged with study 's1' has candidate deadbeef0000". `get_receipt` is None and `holdout.spent` is false. The holdout is not spent. | test_b3_unknown_hash_fails_without_spending_the_holdout | holds | none |
| B-14 | pellingham | End one day past in-sample end | Refused: "reads only its in-sample window, 2021-11-30 to 2025-08-28; ... is outside it." | test_b4_end_one_day_past_in_sample_is_refused | holds | none |
| B-15 | pellingham | Start before first date (2021-10-31) | Refused, same message family. | test_b4_start_before_the_first_date_is_refused | holds | none |
| B-16 | pellingham | Start and end on Tokyo holiday 2021-12-31 (no rows) | Refused: "has no rows from 2021-12-31 to 2021-12-31". The message never says holiday, so a user cannot tell a calendar gap from a typo. | test_b4_start_and_end_on_a_tokyo_holiday_..._without_naming_it_today | gap | low |
| B-17 | pellingham | Holiday start, valid end | Runs, but from 2022-01-04. The requested start is moved silently; only the reads show it. | test_b4_holiday_start_runs_from_the_next_trading_day_today (first read 2022-01-04) | gap | low |
| B-18 | pellingham | Start after end (2024-06-10 > 2024-06-01) | Refused as `invalid_input` ("start 2024-06-10 is after end 2024-06-01"), not `error`. The record has no study tag, so it is not a counted tagged call. | test_b4_start_after_end_is_refused | holds | low |
| B-19 | pellingham | Reads of tagged calls (planted, leak, noise0, lag 2) | Every read's last date is <= in-sample end (2025-08-28). | test_b4_tagged_reads_never_pass_the_in_sample_end | holds | none |
| B-20 | yarrowby | Planted candidate rewritten x1.01, same call | Fingerprint of `yarrowby_cand_planted` changes (bc968ac1 to b76a1fc2). The returns fingerprint is unchanged. The two records are traceable. | test_b5_revised_candidate_has_a_new_fingerprint_and_one_candidate | holds | none |
| B-21 | yarrowby | Same revision: what the report counts | One candidate (same spec hash 92f67e9bc307), n=1, raw 2. Nothing in the report mentions the revision (no "revis" anywhere). Sharpe 9.60 and PSR 1.00, the same numbers as before. | test_b5_... (n=1, raw_calls=2, "revis" absent) | gap | medium |
| B-22 | yarrowby | Caching of the rewritten file | `DirectoryDatasetStore` does not serve a stale copy. The cache is keyed on the file's content hash, so the rewrite is re-parsed. | test_b5_directory_store_reparses_a_rewritten_file | holds | none |

Recommendations, most important first:
1. Refuse an untagged in-sample call whose lag is below the contract's `min_lag`, or make the gate reject any candidate that such a call produced (B-3).
2. Put a line in the report whenever an untagged call was counted, naming its count and its lag (B-4).
3. Report a candidate whose data fingerprint changed between its counted calls, instead of merging them silently (B-21).
4. Name holidays in the no-rows message when the requested dates fall on a fund's known non-trading day (B-16).
5. Say in the holdout statement when the first holdout bars are dropped as warm-up (B-10).
6. Say in the window's start when a holiday start moved to the next trading day (B-17).
7. State in the plan whether a holdout peek that adds no trial should still count toward N (B-8).
