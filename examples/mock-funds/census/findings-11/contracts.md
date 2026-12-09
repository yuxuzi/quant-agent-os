# Census 1.1, group E (contracts): studies, commands, persistence, mapping

| # | Fund | Scenario | What happened | Evidence | Kind | Severity |
| --- | --- | --- | --- | --- | --- | --- |
| E-1 | farrowgate | E1: changed contract | Re-registering s1 with cost_bps 10 is refused: "A changed contract is a new study: give it a new id." | test_a_changed_contract_is_refused_as_a_new_study; contract sha 8b161483df89 in the message | holds | none |
| E-2 | farrowgate | E1: s2 next to s1 | s2 counts only its own two calls and neither report mentions the other. The plan says "trials of related studies are reported together" (release-1.1.md line 74). | test_related_study_trials_are_not_reported_together_is_silent_today; s2 raw_calls 2, n 2, no "s1" in statements or scope | bug | medium |
| E-3 | farrowgate | E1: untagged call | An untagged in-sample planted call counts in both s1 and s2 (raw_calls 3 each). Neither report flags that one call is a trial of two studies. | test_an_untagged_call_counts_in_every_study_on_its_signal_is_silent_today; raw 3 / 3, s2 n stays 2 | gap | medium |
| E-4 | glenhollow | E2: CLI end to end | new exit 0; show exit 0; holdout on 12-char prefix 75bbb9bf0366 exit 0 (Sharpe 1.40, 23 bars, receipt by pm); second holdout exit 1 "opens once". | test_the_study_commands_run_end_to_end | holds | none |
| E-5 | glenhollow | E2: second holdout text | The refusal reads "Study 's1''s holdout was spent": a doubled quote. | test_the_second_holdout_refusal_doubles_a_quote_around_the_id_today; 1 extra quote character | gap | low |
| E-6 | glenhollow | E2: holdout window | Holdout window 2024-11-30 to 2026-11-30 (24 months) gives 23 bars starting 2025-01-31. Lag 1 drops the first month, and nothing says so. | test_the_study_commands_run_end_to_end (bars == 23); holdout statement "2025-01-31 to 2026-11-30, 23 bars" | gap | low |
| E-7 | marlowe | E3: holdout before in-sample end | Refused, and the message gives the rule and the date: "the holdout must start after the in-sample window ends (2024-07-31)". | test_a_contract_error_is_named_in_the_message[holdout_before_insample_end] | holds | none |
| E-8 | marlowe | E3: blocks 7 | "gate.blocks: Input should be a multiple of 2." Names field and rule. | test_a_contract_error_is_named_in_the_message[blocks_7] | holds | none |
| E-9 | marlowe | E3: empty signals | "signals: List should have at least 1 item after validation, not 0." | test_a_contract_error_is_named_in_the_message[empty_signals] | holds | none |
| E-10 | marlowe | E3: unknown key | "cost: Extra inputs are not permitted." Names the key but does not suggest cost_bps. | test_a_contract_error_is_named_in_the_message[unknown_key] | gap | low |
| E-11 | marlowe | E3: negative cost | "cost_bps: Input should be greater than or equal to 0." | test_a_contract_error_is_named_in_the_message[negative_cost] | holds | none |
| E-12 | marlowe | E3: min_lag 0 | "min_lag: Input should be greater than or equal to 1." Gives no reason. Lag 0 is look-ahead, and the message does not say so. | test_a_contract_error_is_named_in_the_message[min_lag_0] | gap | low |
| E-13 | marlowe | E3: tagged call off the contract's signals | Refused ("does not name the signal ... names marlowe_cand_planted"). It counts as a failed call outside n: raw 1, failed 1, n 0. The gate fails with failed_checks []. | test_a_tagged_call_outside_the_contract_signals_is_refused_and_fails_the_gate; trials (0, 1, 1) | gap | low |
| E-14 | oakhanger | E4: persistence | After close and reopen, the report is identical: contract sha 7b99bd2a7dc3, n 3, confidences 0.999926 / 0.002011 / 0.0, model_dump equal. | test_a_sqlite_study_reads_back_identically_after_reopen | holds | none |
| E-15 | brackenridge | E5: smoke gate fails silently | Gate fail, selected None, PBO 0.0, failed_checks []. The cause is a per-candidate check: planted dsr_at_bar False (confidence 0.7596 < 0.95). The study-wide list does not show it. | test_the_smoke_gate_fails_with_no_failed_check_is_silent_today; years_needed 0.84 | gap | medium |
| E-16 | brackenridge | E5: why it fails | The jumps cause it, not the late asset. Planted Sharpe 14.34 with no quirks, 6.35 with jumps. Gate pass with no jumps and with late_asset alone; fail with jumps. | test_the_jumps_fail_the_gate_and_the_late_asset_does_not (ablation over quirks, 4 runs) | holds | none |
| E-17 | brackenridge | E5: late asset, in-sample backtest | No warning. The last asset has blank returns on 522 of 783 in-sample rows (66.7%). The two warnings are the instrument count and the high Sharpe. The 90% coverage rule applies to weighted books, not signal backtests. signals.py: "a missing return is no move and no trade". | test_a_tagged_backtest_does_not_warn_about_the_late_asset_is_silent_today; warnings count 2 | gap | medium |

## Recommended generic fixes

1. Let a study's report count, or name, the tagged calls of other studies in the same store, as the plan says; flag an untagged call that two studies both count.
2. Put every failing candidate check (dsr_at_bar, pbo_below_bar) in the report's failed list or the gate reason, so a fail with no failed check is explained.
3. Warn on a backtest when an asset's blank share in the window is large, naming the asset and its coverage.
4. Name the cause when a tagged call is refused for a signal outside the contract; the gate should say why it failed.
5. Add a hint to contract errors for common keys (cost -> cost_bps) and for min_lag 0 (look-ahead).
6. Fix the doubled quote in "Study 's1''s holdout" (src/quant_platform/studies.py).
7. State the first bar lost to the lag in the holdout statement, with the window it actually covers.
