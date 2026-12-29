# Census findings

Measured on 2026-12-05 against `release/1.0.3`, which carries Quant Toolbox reports R1. Run the
census with `census_run.py`. "Measured" means a test or the census table shows the finding.

## What held

- **Figures.** At every fund whose NAV file is readable and in fractions, `analyze_performance`
  matched the numpy-only known answers to within 1e-14 relative: annualized return, volatility, and
  maximum drawdown. `analyze_risk` matched portfolio volatility and gross exposure wherever the returns
  were complete. That covers daily, calendar-day, weekly, monthly, and quarterly data, leverage, and
  long/short books.
- **Frequency.** `list_datasets` inferred every fund's periods per year: 252, 365 (Kittering's crypto),
  52, 12, and 4. It also read Pellingham's Tokyo calendar as daily.
- **Missing data.** Assets with short history (Brackenridge, Oakhanger, Rosscarbery) were left out of
  risk, and the warning named them with their weight. Gaps and a late private sleeve (Northam) were
  stated row by row.
- **Speed.** The census makes 89 tool calls at 25 funds in 2.3 seconds of tool time, and writes 25 tear
  sheets in under a second more.
- **Generator bug found by the platform.** The census's own first drawdown answer left out the starting
  capital. The platform's figure was right.

## What changed because of it (in 1.0.3)

| # | Finding | Funds | Evidence | Change |
| --- | --- | --- | --- | --- |
| C1 | One unreadable file failed the whole `list_datasets`, so a client saw no dataset at all | yarrowby (repeated date), zennor (text column) | Listing returned `error` at both funds; the other datasets served fine | The listing leaves the file out and names it with its error; a tool reading it still refuses |
| C2 | Daily returns filed in percent passed silently: 543% annualized return, -99% drawdown, no warning, in the tool or the tear sheet | ulverston | Relative error 99; zero warnings | The percent check flags a typical return above what 200% annualized volatility shows (about 0.085 daily; 0.2 monthly, as before) in Quant Toolbox's `data.percent_like`, `quality`, and `tear_sheet`; every analytics tool passes the frequency, and `analyze_performance` checks the benchmark too |
| C3 | `analyze_risk` on 400 names returned 167 KB, of which 70 KB was 405 evidence statements that repeated the contributions table | lowther | Output size by key | Evidence states the ten largest contributors and the rest in one line: 95 KB |
| C4 | A cash sleeve, zero on every date, was reported only as a carried-forward price | dunmore, varley | The risk warning | Named as "a cash sleeve, or a price that never updates" |
| C5 | Quant Toolbox `risk.volatility_contributions` raised a numpy or `KeyError` message on empty, one-row, mismatched, or missing inputs, and gave a constant book a volatility of 1e-17 with percent contributions | boundary audit started by the census | Audit script, before and after | Each case refuses with what to pass; a constant book has zero volatility and undefined contributions |

## Left for later, with evidence

| # | Finding | Funds | Evidence | Next step |
| --- | --- | --- | --- | --- |
| L1 | Datasets are numeric only. A holdings file with a sector column cannot be served | zennor | C1's listing warning | String columns in table-shaped datasets (the 1.1 plan's mapped tables) |
| L2 | **Fixed for 1.1:** `analyze_risk` reports `excluded_weight`. Once an asset is left out, `gross_exposure` is the gross of the assets kept (0.92 at Brackenridge, not 1.00). The warning states the weight left out, but the field's meaning shifts | brackenridge, oakhanger, rosscarbery | Census figures | An explicit `excluded_weight` field, an additive output, in 1.1 |
| L3 | Nothing compares the last observation with an as-of date. Northam's private sleeve, a quarter late, is dropped from the last row of risk with a row warning, but not called stale | northam | Risk warning | The 1.1 plan's C4 (stale data) |
| L4 | Daily tear sheets are 110 to 225 KB of HTML, mostly SVG points for 1,000 to 2,000 days | whitlock, jessamine, tidewater | Census sizes | Measure first; downsample only if a fund finds the page slow |
| L5 | `ReportOptions(toc=False)` cannot turn off the contents list of an HTML page with more than six blocks (documented behaviour) | every daily fund | The tear sheets | A design note for reports R2: leave it as is unless a fund asks |
| L6 | The Quant Toolbox audit's open questions: `present_value` reads NaN cash flows as 0 (documented, though the toolbox otherwise never imputes); a constant return series reports a volatility of 6e-17; one return is annualized with only a note | audit | Audit script | Owner decisions; each would change documented behaviour |

## Round 1.1: studies and the selection gate at 25 funds

Measured on 2026-12-08 against `main` (b9bfa31, which carries 1.1's H1, H3, H4, H5, C1, C2, and C10).
Each fund ran one scenario of the 1.1 plan's loop 2 through `census_study.StudyBench`, with
candidate signals from `census_research.py` (one planted edge, four noise, one look-ahead leak).
Five groups, 74 rows in all; each group's table is in [`findings-11/`](findings-11/), and its tests
in `tests/mock_funds/test_census_11_<group>.py` keep every row true.

| Group | Funds | Table |
| --- | --- | --- |
| Gate statistics: PSR at N = 1, a 36-point sweep, power, costs | tidewater, jessamine, harrowby, thornbury, quenby | [gate](findings-11/gate.md) |
| Integrity: leakage, the holdout, the window, revised data | kittering, calloway, dunmore, pellingham, yarrowby | [integrity](findings-11/integrity.md) |
| Frequency and shape: quarterly, monthly, weekly, a stale row, 400 names | ivelmoor, eskerfield, northam, saltash, lowther | [frequency](findings-11/frequency.md) |
| Attribution: trace ids, export, team server, stdio, lower bounds, percent | whitlock, varley, zennor, rosscarbery, ulverston | [attribution](findings-11/attribution.md) |
| Contracts: changed contracts, the commands, errors, persistence, why a gate fails | farrowgate, glenhollow, marlowe, oakhanger, brackenridge | [contracts](findings-11/contracts.md) |

### What held

PSR at one trial and DSR and PBO at many match Quant Toolbox on the stored series; a 36-point sweep
on noise counts 36 trials from 72 calls and fails (best DSR 7.7e-18, PBO 0.84); the doubled-cost
check rebuilds from the stored series to 1e-12; annualization at 12 and 52 matches numpy; a tagged
lag-0 call and a window past the in-sample end are refused; a peek at the holdout window fails the
gate with a statement scoped to this server; the holdout opens once, by a 12-character prefix, and
an unknown candidate spends nothing; team-server and stdio counting, trace ids, `qaos runs export`,
a pruned store, and a reopened SQLite store all behave as the plan says; the `qaos study` commands
run end to end. At 400 names a report is 6.4 KB and a backtest 0.22 s.

### Fixed in this round

| # | Finding | Change |
| --- | --- | --- |
| B-3 | An untagged lag-0 call on the leak counted as a trial, and the gate selected it (Sharpe 48.8 at Kittering), while a tagged one is refused | Each candidate has a `lag_at_least_contract` check: a call traded sooner than the contract's `min_lag` still counts, and never passes |
| C-2, E-15 | A gate could fail with `failed_checks == []` and no reason (Ivelmoor, Brackenridge): the failing checks were per candidate | The statements name the best candidate's failed checks; "not distinguishable from luck" only when its PSR or DSR is the reason |
| C-4 | `gate_bars` left out the CSCV blocks | `gate_bars.blocks` |
| E-5 | "Study 's1''s holdout was spent" | "The holdout of study 's1' was spent" |

### Left for later, most important first

| # | Finding | Funds | Evidence | Next step |
| --- | --- | --- | --- | --- |
| C-1, C-6 | **Warned for 1.1:** `run_backtest` and the candidate say the returns are autocorrelated; a Lo-adjusted Sharpe is the owner's decision. Smoothed returns are autocorrelated (0.62 at lag 1), so the leak and plain momentum pay at lag 1; the gate selected the leak at three funds, and nothing mentions autocorrelation | ivelmoor, eskerfield, northam | `test_census_11_frequency.py` | A report statement and warning on the candidate's autocorrelation; consider a Lo-adjusted Sharpe in the gate (owner decision: it changes the statistic) |
| C-8 | **Fixed for 1.1:** a blank last date alone is a late report, held flat with a warning. A blank final row (a late private sleeve) is backtested as a delisting at -30%, in the holdout run too | northam | Last bar's gross -6.88% | Tell a late report from a delisting, with 1.0.4's stale-data rule; never charge a delisting on the last row |
| D-12, A-5 | **Fixed for 1.1:** the candidate carries its warnings, fails `returns_are_fractions`, and names a different cost. A record's warnings (percent units) and its own `cost_bps` do not reach the gate: returns x100 pass (Sharpe 3.05) and a 5 bps call under a 60 bps contract is silently re-costed | varley, quenby | `test_census_11_attribution.py`, `test_census_11_gate.py` | The report carries each candidate's warnings, and fails a candidate whose returns look like percent; warn when a tagged call's cost differs from the contract's |
| E-2, E-3 | **Fixed for 1.1:** the report lists related studies and says an untagged call counts in each. A changed contract's new study neither counts nor mentions the old one's trials, though the plan says related studies are reported together; an untagged call counts in every study on its signal, unflagged | farrowgate | `test_census_11_contracts.py` | Related studies (same signals and returns) listed in the report, with their trials |
| B-21 | **Fixed for 1.1:** the candidate names a dataset whose versions differ between its calls. A revised file gives a new fingerprint, but the report counts one candidate and says nothing | yarrowby | n = 1 from 2 calls | Name candidates whose data fingerprints differ between calls |
| E-17 | **Fixed for 1.1:** a backtest names an instrument with returns on fewer than half the dates. An asset blank on 67% of in-sample rows draws no warning in a backtest | brackenridge | 522 of 783 rows | A coverage warning, as risk has |
| B-10, C-7, E-6 | The holdout's bars are fewer than its rows (lag and horizon), unexplained | dunmore, northam, glenhollow | 194 of 196; 13 of 15; 23 of 24 | Say how many bars the lag uses |
| A-2 | The planted edge at strength 0.4 has an annual Sharpe of 16.5; 0.15 still passes and 0.05 does not | thornbury, tidewater | `test_census_11_gate.py` | Lower the census default to 0.15 when the pinned numbers are next rebaselined |

## Round 1.1b: 1.1 as a milestone at 50 funds (2026-12-10)

The census grew to 50 funds with four new habits: a fat-finger outlier, day-first dates, a -100%
delisting, and a duplicated column. Four fund-round agents ran the released tools (R), Quant Toolbox's
`qf` (T), the generated applications (P), and loop 2 (L) at them; 168 tests in
`tests/mock_funds/test_census_11b_*.py` keep their findings true. Each finding is tagged for
[1.0.5](../../../docs/plans/release-1.0.5.md) (no public name changes) or
[1.1](../../../docs/plans/release-1.1.md), whose step lists carry them.

| Group | Findings | Highest |
| --- | --- | --- |
| [Released tools](findings-11b/released.md) | 24 | Calendar-day and day-first dates, outliers refused as "give them as fractions", a tear-sheet crash on percent returns |
| [Quant Toolbox `qf`](findings-11b/toolbox.md) | 28 | Day-first dates read month-first, then scrambled by `sort_dates`; daily percent returns passed silently |
| [Applications](findings-11b/apps.md) | 20 | Calendar-day data annualized at 252 (kittering's volatility 6.13 points low); "Net Sharpe nan" on monthly prices |
| [Loop 2](findings-11b/loop.md) | 16 | Outliers refuse every backtest; a failing gate with no failed check named |

What held: the plain funds match their known answers to 1e-9; `qf.check` finds nothing on 11 clean funds;
the gate passes the planted edge and fails noise and the leak at ashcombe, juniper, and netherby; the
holdout opens once; the ledger keeps each call's study, window, and fingerprint.


## Scenarios: 20 scenarios at 125 funds (2026-12-28)

A seed redraws a fund's values; it never changes what the fund goes through. An external review of the
"120 funds over 25 seeds" run said so: the counts barely moved between seeds, and nothing varied the
shape of the data. [`census_scenarios.py`](census_scenarios.py) adds that axis: ten market scenarios
change the true returns (the known answers, numpy only, are the changed market's) and ten delivery
scenarios change only how the files arrive. Each runs at all 125 funds, on top of each fund's own habits,
and [`scenarios.toml`](scenarios.toml) says what the platform must do. `census_eval.py --scenarios all`
judges every call; `tests/mock_funds/test_census_scenarios.py` runs every scenario at six funds chosen for
their habits.

Measured on the candidate (main after v1.3.2 with the fixes below), seeds 2026 and 20261225 to 20261229:
90,908 verdicts (6 seeds x 21 runs, the run without a scenario and the 20, x 125 funds), 68,834 exact and
22,074 classified, none unclassified and no defect. About 5 minutes a seed on one core.

| Scenario | Exact | Classified | Unclassified |
| --- | ---: | ---: | ---: |
| (none) | 4,449 | 712 | 0 |
| gfc_drawdown, vol_spike, flash_crash, real_squeeze, near_wipeout | 22,164 | 3,586 | 0 |
| market_halt, bear_market, tbill_scale, crypto_scale | 17,793 | 2,842 | 0 |
| short_history | 4,286 | 876 | 0 |
| bom_crlf, padded_cells, datetime_stamps, na_tokens, weights_reordered (invariant) | 17,100 | 0 | 0 |
| newest_first, truncated_transfer, header_only, european_csv (refused) | 360 | 13,320 | 0 |
| weights_extra_asset (refused by risk) | 2,682 | 738 | 0 |

Before the fixes below, seed 2026 alone left 445 calls unclassified in the delivery scenarios, and the
first five seeds 6 more in the market scenarios.

### What held

- **Market shocks are served exactly.** A 2008 drawdown, a flash crash, volatility four times over, a 95%
  loss, a steady bear market, a money-market and a crypto scale, and a 40-bar history give the changed
  market's known answers at every fund whose files are readable, with only the habits `expected.toml`
  already classifies. A real +400% bar is served, not refused as a typo; only a loss past -100% is.
- **An exchange halt's true zeros are served as data**, not filled or dropped.
- **A bad delivery never gives a different number.** A newest-first, truncated, header-only, or European
  file, and weights naming an asset the returns lack, are refused at every fund, naming the cause. A file
  with a byte-order mark and Windows line ends, padded cells, or weights in another order answers exactly as
  without the scenario.

### Fixed in this round

| # | Finding | Scenario | Evidence | Change |
| --- | --- | --- | --- | --- |
| SC-01 | pandas' `2026-11-30 00:00:00` dates were served by every tool but refused by the tear sheet ("not an ISO date") | datetime_stamps | 98 of 125 tear sheets refused | Quant Toolbox's `parse_date` reads a midnight timestamp as its date; another time of day is refused |
| SC-02 | Excel's `#N/A` blank was refused as "not a number or a missing value", though Quant Toolbox's cleaning reads it as missing | na_tokens | 112 calls refused | Datasets read `#N/A`, `#NA`, `#N/A N/A` as missing; the refusal lists the missing-value forms |
| SC-03 | A European export was refused with "line 2 has 3 cells, not 1" | european_csv | Every call; four funds with title lines said "line 4 has 3 cells, not 1" | The refusal names the semicolons and the fix, title lines or not |
| SC-04 | A newest-first file was refused as "not in date order; sort it" | newest_first | Every call | The refusal says the file is newest first and to reverse it |
| SC-05 | The "left out rows" warning listed tied series in the weights file's order, so one delivery gave two warnings | weights_reordered | 51 risk calls | Ties are listed by name |
| SC-07 | A constant series (a tail hedge with no payoff in 40 bars) was called smoothed, "autocorrelation of 1.00": numpy's std of a constant rounds to 6.5e-19 | short_history | quarrington, seed 20261225 | Quant Toolbox tests a constant by its range, not its std |
| SC-12 | The served `strategy_backtest` (through `walk_forward`) booked a return below -100% with no warning; the 1.0.9 store round served redhill, polperro, and dovercourt as clean funds while their returns held the planted fat-finger loss (-153% at polperro) | Brackwater's negative_price, then the store test | `findings-109/store.md`'s 95 clean funds | `walk_forward` refuses it, naming the asset and date; the fat-finger funds have their own test (served, or refused naming the typo) |
| SC-08 | The census compared a zero volatility with a known answer of 9e-18 relatively (error 1.0) | short_history | quarrington | `census_run.compare` compares absolutely below 1e-12 |

### Left for later, most important first

| # | Finding | Evidence | Next step |
| --- | --- | --- | --- |
| SC-06 | **Decided (decision 0047).** Returns in percent at a money-market fund's size look like an ordinary fund's fractions: no check can tell, and the figures were 100 times off with no warning | tbill_scale, ulverston | Return units are now declared, never inferred: a dataset read as returns declares decimal or percent, and is refused without. The census declares ulverston's and penhallow's NAV percent at adoption; both are now exact on every scenario, and penhallow is no longer refused |
| SC-09 | **Decided (decision 0047).** A time of day was dropped by the platform's datasets but refused by Quant Toolbox | Measured directly | Both refuse any time but midnight (UTC or no offset), naming the line and the date to write; `tests/contract/test_input_rules.py` runs the same labels through both |
| SC-10 | **Fixed.** Three lists of missing-value text: the datasets, Quant Toolbox's `load_csv` (blank only: `N/A` was refused), and its cleaning | Measured directly | `load_csv` reads the datasets' list; `tests/contract/test_missing_cells.py` keeps the two equal and the cleaning list a superset; `-` stays refused |
| SC-11 | **Decided (decision 0047).** A newest-first file is refused, not reversed | newest_first | Kept; Quant Toolbox's `Table` now says "newest first" too, and the contract test pins both |

The fund count: the review's run used the first 119 census funds and Brackwater ("120 funds"). The
scenarios run at all 125 census funds, by the file's order, with no selection; Brackwater's parity is its
own harness (`tests/mock_funds/test_brackwater.py`) and is not put through these scenarios yet.
