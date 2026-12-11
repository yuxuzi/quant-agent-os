# 1.0.6: what 75 funds' data habits break in 1.0.5

Status: proposed on 2026-12-11, from census round 1.1c. The owner asked for 25 more mock funds, fixes for what
they find, and 1.0.6 before 1.1. This plan does not authorize a release; the tag waits for the owner's word.

## Why a patch before 1.1

The census grew from 50 to 75 funds with seven new data habits: a stale run of zeros, an unadjusted split, a
ticker change, missing values written as 0, NAV dates on the first of the month, percent text (`"0.53%"`), and a
`Total` row ([census README](../../examples/mock-funds/census/README.md)). Four fund-round agents ran the released
tools, Quant Toolbox's `qf`, the generated applications, and loop 2 at the 25 new funds
([findings](../../examples/mock-funds/census/findings-11c/)); each finding is kept true by a test in
`tests/mock_funds/test_census_11c_*.py`.

As for 1.0.5, `release/1.0.6` is cut from the tag `v1.0.5`, so main's unreleased 1.1 work (studies, the ledger,
`qf.check` and `qf.fix`, the legacy loop) does not ship early. 1.0.6 changes no public name.

| Finding | What a 1.0.5 user sees | Fix (PR #175) |
| --- | --- | --- |
| R-4, R-5 | A `Total` row is compounded as one more return when `periods_per_year` is given (edgecote 14.5% for 6.8%) | Refused, naming the line |
| R-14, 1.1b R-20 | Risk reads its frequency from the rows left after blanks: pennard 52 a year from 276 of 1566 daily dates, volatility 3.07% for 6.61% | Frequency from every shared date; a note when under half are used |
| R-8 to R-11 | Missing values written as 0 are silent (norbury, abbotsbury, glenmorris, lindridge) | Named when beyond what the data's rounding gives |
| P-17, P-18 | strategy-backtest runs calendar-day prices on 252 bars; a refusal names a key the app lacks | Refused, naming the frequency the dates show |
| P-4 | fund-dashboard draws percent points as fractions (-1115%) and `check` says ok | Refused below -100% |
| R-1, R-12, P-1, P-8, P-9 | Percent text and split-sized returns are refused or flagged without saying so | Named |

## Steps

| # | Step | Who | Done when |
| --- | --- | --- | --- |
| 1 | Fixes above, on `fix/106-census-75` into `release/1.0.6` | me | #175 merged with CI green |
| 2 | Release candidate: everything at 1.0.6 (qaos, Quant Toolbox, served tools); quant-apps bumps its version; changelogs dated | me, `full-ci` | The full matrix passes |
| 3 | The owner's tag; mirrors and one hub pull request; merge `release/1.0.6` back into main, flipping the 1.1c tests it fixes | owner, then me | As for 1.0.5 |

## Moved to 1.1

Each needs a new name, key, or input: ticker changes read as delistings (R-15, R-16, D-7, P-10, P-11), a mapping
that reads percent text or drops a summary row (R-18), `returns_unit` for fund-dashboard (P-5), a frequency
setting for the applications (P-18's second half), and the Quant Toolbox features in the
[1.1 plan](release-1.1.md#quant-toolbox-at-11-what-75-funds-need).
