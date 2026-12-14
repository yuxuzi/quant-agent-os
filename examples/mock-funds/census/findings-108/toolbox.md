# Census 1.0.8, round K5, group T: qf.compare on the 35 vendor pairs

Scope: `quant_toolbox.quality.frame.compare` called directly, as a notebook user does. Best call
(what the user reaches with the docs): `ids=` (a suffix rule, or a dict for the V prefix),
`qf.to_wide(..., duplicates="last")` where a date is restated, `dates="period"` where monthly,
`normalize=True`. Tests: `tests/mock_funds/test_census_108_toolbox.py` (54 pass, about 36 s).
Score of the best call: 72 planted causes, 15 named as causes; 169 of 175 planted breaks found;
205,435 other break cells (most of them from the zeros and combined-cause pairs below).

| # | Funds | Scenario | What happened | Evidence | Kind | Severity | Release |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T-1 | alderbury, ashwell, calloway, chillington, dalbury, fairlight, gatcombe, ilkley, ivelmoor, kirkby, marlowe, meldreth, northcote, pickering, quenby, quorndon, saltash, sawley, tidewater, tollerton, varley, vobster, wrington, zouch (24) | First call on a pair with a restated date | Refused. The user must pass the vendor file through `qf.to_wide(vendor, value="value", duplicates="last")` first; no message suggests it. `compare` takes no `duplicates=` | `test_restated_pairs_need_to_wide_before_compare_correction`: plain compare raises `QualityError` at 24 of 24 | correction | medium | 1.1 (a `duplicates=` input on compare) |
| T-2 | the same 24 pairs | Refusal text | The message says "Keep the last row (a restatement) with duplicates='last'". `compare` has no `duplicates` parameter (`inspect.signature`); only `to_wide` does. Quoted from `quality/frame/_shape.py`: "Keep the last row (a restatement) with duplicates='last', or the first with duplicates='first'" | `test_restated_refusal_names_an_argument_compare_does_not_take_is_missed_today` (calloway) | bug | medium | 1.0.8 (message text only) |
| T-3 | bramhope, calloway, dalbury, fairlight, hendon, ivelmoor, kirkby, meldreth, oakhanger, orby, quorndon, saltash, sawley, uplyme, varley, wrington, zouch (17 code pairs) | `ids=` with the V prefix | The user writes a dict. `IdRules` has `strip_suffix`, `upper`, `chain` only; there is no prefix rule | `test_user_corrections_across_the_pairs_correction`; `IdRules` in `quality/frame/_compare.py` | correction | medium | 1.1 (a new `ids.strip_prefix` name) |
| T-4 | alderbury, ashwell, chillington, easthorpe, eskerfield, gatcombe, ilkley, langthwaite, marlowe, northcote, pickering, quenby, riddlesden, tidewater, tollerton, ulverston, vobster, yealmpton (18 suffix pairs) | `ids=` with " US Equity" | `ids.strip_suffix(" US Equity")` works, but the user had to know the suffix: no rename is suggested (T-7) | `test_suffix_pairs_get_no_probable_rename_is_missed_today` | correction | medium | 1.0.8 |
| T-5 | bramhope, eskerfield, kirkby, langthwaite, marlowe, oakhanger, orby, pickering, sawley (9 monthly pairs) | Default `dates=` | Zero dates overlap; the first call says "dates: 0 on both sides, 121 only left, 121 only right" and no line mentions `period`. With `dates="period"` the planted breaks are found (9 of 9 pairs, 5 of 5 each). `month_start_dates` is named as no cause | `test_monthly_pairs_need_dates_period_and_the_first_call_says_nothing_correction` | correction | high | 1.0.8 (name it in the structure line) |
| T-6 | the 20 pairs with percent units or a lag | `normalize=True` | The cause line reads "(100% explained; named, not applied)" and gives no way to apply it. Measured on yealmpton's offset line; the same text is the `cause_lines()` default for every cause | `test_best_call_scores_each_pair_as_measured_today`; `Comparison.cause_lines` text | correction | medium | 1.0.8 |
| T-7 | the 18 suffix pairs | Probable renames | No rename is suggested at any suffix pair (`structure.renames == ()`). All 18 also plant percent units, and the rename test compares raw values, so a 100x vendor never matches. The code pairs get their renames | `test_suffix_pairs_get_no_probable_rename_is_missed_today` (18 of 18 have percent) | gap | medium | 1.0.8 |
| T-8 | fairlight (255 of 270 suggestions wrong), varley (20 of 25) | Probable renames on positive-skew funds | Columns that repeat one steady return match each other: fairlight suggests `VFAI012` for FAI003, FAI004, FAI007, FAI013 and others (share 0.99). The true rename is among them | `test_code_pairs_get_their_true_rename_and_false_ones_on_constant_returns_is_missed_today` | gap | medium | 1.0.8 |
| T-9 | all 35 pairs | First call, no argument | No pair gets a comparison. 24 refuse (T-1); 11 say "no cells on both sides: nothing to compare". The hendon lines name neither the one-day lag nor the rename (no "probable rename", no "ids="), and nothing says what to do next | `test_first_call_gives_no_comparison_at_any_pair_is_missed_today`; `test_hendon_first_call_names_neither_the_lag_nor_the_renames_is_missed_today` | gap | high | 1.0.8 |
| T-10 | tidewater, quenby, chillington, tollerton, northcote | Percent units and a one-day lag together | Neither cause is named (`causes == ()`), and no cell agrees: tidewater "0 of 46,950 cells agree; 46,950 breaks in 30 columns"; northcote 67,860 breaks. Each cause alone is named when it is the only one | `test_percent_and_lag_together_name_no_cause_is_missed_today` | gap | high | 1.0.8 |
| T-11 | yealmpton | Percent units and a one-day lag | A false cause is named: "right is left - 0.0982143: a fee, a spread, or a different basis" on 6 columns (not applied). The lag is not named. None of the 5 planted breaks is found on our date; each sits on the vendor's date, one day late | `test_yealmpton_names_a_fee_offset_and_its_breaks_land_a_day_late_is_missed_today` | gap | medium | 1.0.8 |
| T-12 | alderbury, marlowe, pickering, gatcombe, ilkley, vobster (percent and restated), and chillington, quenby, tidewater, tollerton, northcote (percent, lag and restated) | Restated date with percent units | No restatement is named, even with the first posting kept. The restatement is judged before normalize, when percent units break every cell, so the restated date's share of breaks is too small. Alderbury: the restated date breaks on all 16 columns and no restatement is named. Docstring of `compare`: "The causes are named on the values both sides have: ... and a restated date" | `test_restated_date_is_not_named_under_percent_units_is_missed_today`; `test_restated_date_named_only_when_first_is_kept_and_nothing_dilutes_is_missed_today` | bug | high | 1.0.8 |
| T-13 | calloway, zouch | Restated date with zeros for blanks | Under `duplicates="first"` no restatement is named: calloway has 25 restated-date breaks among 712, and 682 zero breaks make the restatement's share of breaks about 4% against the 50% rule | `test_zeros_dilute_the_restatement_at_calloway_is_missed_today` | gap | medium | 1.0.8 |
| T-14 | the 24 restated pairs | `duplicates="last"` (the truth) | The first posting is dropped with no note on the frame, and no restatement is named at any of the 24 pairs | `test_restated_date_named_only_when_first_is_kept_and_nothing_dilutes_is_missed_today` (`last_named` is empty) | gap | medium | 1.0.8 (a note in `to_wide`'s `attrs`) |
| T-15 | calloway, easthorpe, gatcombe, ilkley, langthwaite, northcote, oakhanger, orby, pickering, uplyme, vobster, zouch, ashwell (13 pairs) | Zeros for blanks | Never named as a cause and not normalized. Each vendor zero for an our-blank shows as a break (`missing_left`) with a question note only. uplyme: 653 breaks, 648 of them zeros; zouch 783; calloway 682; ashwell 16; northcote's note appears on 23 of its 1,385 zeros | `test_zero_for_blank_cells_show_as_breaks_with_a_note_only_is_missed_today` | gap | high | 1.1 (applying it needs a new option) |
| T-16 | hendon, eskerfield, riddlesden | One cause per column | The same cause is listed once per column: hendon has 60 "lag" causes for one lag, so the headline reads "60 causes" and the notice title "60 cause(s), 60 column(s) with breaks"; eskerfield "15 causes" for one scale | `test_notice_repeats_one_cause_per_column_and_crowds_out_the_breaks_is_missed_today` | gap | medium | 1.0.8 |
| T-17 | hendon, eskerfield, riddlesden | `to_notice()` at a daily, monthly, quarterly pair | The notice keeps 10 facts and fills them with repeated causes: hendon 10 of 10 lag facts, no break; eskerfield 10 of 10 scale facts, no break; riddlesden 9 scale facts and 1 break of 5. The summary says "9 more are in the comparison" | same test as T-16 | gap | high | 1.0.8 |
| T-18 | hendon (60 breaks), tidewater (30), chillington (35), northcote (45), quenby (15), tollerton (12), varley (5) | Normalize with a lag | After the vendor's values move back one date, each lagged column's last date is blank on the vendor side. These show as breaks (`missing_right`): hendon "78,175 of 78,240 cells agree; 60 causes; 65 breaks in 60 columns", of which 60 are these edge cells. The tutorial calls one such edge "not a new difference", but the count is per column | `test_normalize_leaves_a_break_on_the_last_date_of_each_lagged_column_is_missed_today` | gap | medium | 1.0.8 |
| T-19 | varley | Lag on a zero column | The cash column (VAR005) is exactly zero, so the lag is not named for it. Its planted break is reported on the vendor's date (2022-12-06), one day late, and so is not found after the lag: 4 of 5 | `test_a_flat_lagged_column_keeps_its_planted_break_a_day_late_is_missed_today` | gap | low | 1.0.8 |
| T-20 | all 35 pairs | Planted breaks, best call | 169 of 175 found after the rename and lag. The 6 missed: yealmpton 5 (T-11), varley 1 (T-19) | `test_planted_causes_named_and_breaks_found_totals_today` | holds | none | - |
| T-21 | hendon (60 ids), zouch (60 ids) | Time the best-call compare on the widest pair | 0.06 s for hendon (under 1 s) | `test_compare_on_the_widest_pair_under_a_second_holds` | holds | none | - |
| T-22 | the 13 pairs with a named percent cause, and hendon and varley for the lag | Named and applied causes | Each named percent or lag cause is applied by `normalize=True` (100% explained, or 98%-100%), and the planted breaks at those pairs are found | `test_best_call_scores_each_pair_as_measured_today` | holds | none | - |
| T-23 | the 9 monthly pairs | Monthly with `dates="period"` | Month-start dates match their month-end dates; all 45 planted breaks are found once the period is named | `test_monthly_pairs_need_dates_period_and_the_first_call_says_nothing_correction` | holds | none | - |

## Summary, one row per pair

Planted: P percent units, L one-day lag, R restated date, Z zeros for blanks, M month-start dates.
Named: the causes `compare` lists under normalize (`offset` is a false cause). Found: planted breaks
found of 5 after the rename and lag. Other: break cells that are not planted (best call, duplicates
kept last). Corrections: what the user added to reach the best call.

| Slug | Planted | Named | Found | Other breaks | Corrections needed |
| --- | --- | --- | --- | --- | --- |
| alderbury | P,R | P | 5 of 5 | 0 | ids:strip_suffix, to_wide, normalize |
| ashwell | P,R,Z | P | 5 of 5 | 16 | ids:strip_suffix, to_wide, normalize |
| bramhope | M | none | 5 of 5 | 0 | ids:dict, dates=period |
| calloway | R,Z | none | 5 of 5 | 682 | ids:dict, to_wide |
| chillington | P,L,R | none | 5 of 5 | 54770 | ids:strip_suffix, to_wide, normalize (fails: T-10) |
| dalbury | R | none | 5 of 5 | 0 | ids:dict, to_wide |
| easthorpe | P,Z | P | 5 of 5 | 20 | ids:strip_suffix, normalize |
| eskerfield | P,M | P | 5 of 5 | 0 | ids:strip_suffix, dates=period, normalize |
| fairlight | R | none | 5 of 5 | 0 | ids:dict, to_wide |
| gatcombe | P,R,Z | P | 5 of 5 | 222 | ids:strip_suffix, to_wide, normalize |
| hendon | L | L | 5 of 5 | 60 (edge) | ids:dict, normalize |
| ilkley | P,R,Z | P | 5 of 5 | 25 | ids:strip_suffix, to_wide, normalize |
| ivelmoor | R | none | 5 of 5 | 0 | ids:dict, to_wide |
| kirkby | M,R | none | 5 of 5 | 0 | ids:dict, to_wide, dates=period |
| langthwaite | P,M,Z | P | 5 of 5 | 1 | ids:strip_suffix, dates=period, normalize |
| marlowe | P,M,R | P | 5 of 5 | 0 | ids:strip_suffix, to_wide, dates=period, normalize |
| meldreth | R | none | 5 of 5 | 0 | ids:dict, to_wide |
| northcote | P,L,R,Z | none | 5 of 5 | 67855 | ids:strip_suffix, to_wide, normalize (fails: T-10) |
| oakhanger | M,Z | none | 5 of 5 | 84 | ids:dict, dates=period |
| orby | M,Z | none | 5 of 5 | 14 | ids:dict, dates=period |
| pickering | P,M,R,Z | P | 5 of 5 | 38 | ids:strip_suffix, to_wide, dates=period, normalize |
| quenby | P,L,R | none | 5 of 5 | 15640 | ids:strip_suffix, to_wide, normalize (fails: T-10) |
| quorndon | R | none | 5 of 5 | 0 | ids:dict, to_wide |
| riddlesden | P | P | 5 of 5 | 0 | ids:strip_suffix, normalize |
| saltash | R | none | 5 of 5 | 0 | ids:dict, to_wide |
| sawley | M,R | none | 5 of 5 | 0 | ids:dict, to_wide, dates=period |
| tidewater | P,L,R | none | 5 of 5 | 46945 | ids:strip_suffix, to_wide, normalize (fails: T-10) |
| tollerton | P,L,R | none | 5 of 5 | 17527 | ids:strip_suffix, to_wide, normalize (fails: T-10) |
| ulverston | P | P | 5 of 5 | 0 | ids:strip_suffix, normalize |
| uplyme | Z | none | 5 of 5 | 648 | ids:dict |
| varley | L,R | L | 4 of 5 | 6 | ids:dict, to_wide, normalize |
| vobster | P,R,Z | P | 5 of 5 | 18 | ids:strip_suffix, to_wide, normalize |
| wrington | R | none | 5 of 5 | 0 | ids:dict, to_wide |
| yealmpton | P,L | P, offset (false) | 0 of 5 | 81 | ids:strip_suffix, normalize (fails: T-11) |
| zouch | R,Z | none | 5 of 5 | 783 | ids:dict, to_wide |

Totals: causes named of planted, 15 of 72 (percent 13 of 18, lag 2 of 8, restated 0 of 24, zeros 0
of 13 as causes, month-start 0 of 9 as causes, all 9 handled by `dates="period"`). Breaks found, 169
of 175. Other break cells, 205,435: 202,737 at the five percent-and-lag pairs (T-10, T-11); 2,551 zero-for-blank
cells at the other zero pairs (2,574 zero notes in all, 23 of them at northcote); and 147 edge and
other cells (hendon 60, yealmpton 81, varley 6).

## Recommended fixes, most important first

1. `quality/frame/_compare.py` `compare`: call `restatement(...)` after the normalize pass, so it sees the normalized breaks (T-12).
2. `quality/_causes.py` `column_causes`: test the lag on scale-corrected values, so a percent-and-lag pair names both causes and normalize applies both (T-10, T-11).
3. `quality/frame/_compare.py` `_renames`: test renames after the scale is applied, and drop matches on constant columns (T-7, T-8).
4. `quality/frame/_compare.py` `compare`, the zero-overlap path: name `dates="period"` in `Structure.lines` when the sides differ by month start and month end (T-5).
5. `quality/frame/_compare.py` `Comparison.to_notice`: one fact per distinct cause with its column count, and the breaks before the causes (T-16, T-17).
6. `quality/frame/_shape.py` (the duplicate-pair refusal): recommend `qf.to_wide(vendor, value=..., duplicates="last")`, not `compare(duplicates=...)` (T-2, 1.0.8 text only); add a note to `to_wide`'s `attrs` on dropped postings (T-14).
7. `quality/frame/_compare.py` `compare` with `normalize=True`: report the last-date edge of each lagged column as one line, not as breaks (T-18); name the apply step in `cause_lines` (T-6).
8. `quality/frame/_compare.py` `IdRules`: add `strip_prefix` (1.1), and a restated-date cause that survives a zeros-dominated break count (T-3, T-13).
9. `quality/frame/_compare.py` `compare`: a zeros-for-blanks cause, applied by `normalize` (1.1; T-15).
10. `quality/frame/_compare.py` `compare` first call: say in the headline which of the three is missing (rename, lag, period), not only "nothing to compare" (T-9).

## After the compare fix round (2026-12-14)

The fix round (branch `fix/108-compare-round`) changed `quality/_causes.py`, `quality/frame/_compare.py`,
and `to_wide`'s `attrs`, with no new parameter and the API lock unchanged. The tests named
`*_is_missed_today` above are renamed `*_holds` and assert the fixed behaviour.

Score of the best call: **72 of 72 planted causes named, 175 of 175 planted breaks found, 0 other break
cells**, both with `qf.to_wide(..., duplicates="last")` and with the vendor's long file passed as it
arrives.

| # | Now |
| --- | --- |
| T-1, T-2, T-14 | `compare` reads a long side with a date posted twice: it keeps the last posting and names the restatement (applied). `to_wide` records dropped postings in `attrs["restated"]`, and `compare` names them too. `to_wide`'s own refusal still names its `duplicates=` |
| T-5 | In exact mode, a structure line says `dates='period'` matches the dates; with `dates="period"`, the month-start dating is named as a `dates` cause (applied) |
| T-6 | A cause normalize would apply reads "named; normalize=True applies it" |
| T-7, T-8 | Renames are tested under a scale and a one-period lag, leaving out the dates a column's most common value fills, best match only: every suffix pair gets its true renames, and no pair gets a wrong one (dalbury 1, fairlight 5, varley 1 columns hold one value and get none) |
| T-9 | An empty comparison's headline says what is missing: the probable renames and `ids=`, or `dates='period'` |
| T-10, T-11 | Scale, sign, and lag are tested together: the six percent-and-lag pairs name both, and the false offset at yealmpton is gone |
| T-12, T-13 | A restatement is judged after normalize, on the cells both sides fill |
| T-15 | A `zeros` cause: the right writes 0 where the left is blank; normalize blanks them at 95% |
| T-16, T-17 | One cause found in many columns is one cause in the headline, `cause_lines`, and the notice title; the notice lists the breaking columns first |
| T-18 | The date a lag moves the right's values past is left out with a structure note |
| T-19 | Once half the columns move the same way, the move is applied to each other column it makes no worse: varley's zero column takes the lag, 5 of 5 breaks found |

Left for 1.1, unchanged: T-3 (`ids.strip_prefix`).
