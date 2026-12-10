# 1.0.5: what 50 funds' data habits break in 1.0.4

Status: proposed on 2026-12-10, from census round 1.1b. The owner asked to treat 1.1 as a milestone, test it
at 50 mock funds, and release 1.0.5 first if the tests call for it. They do: round 1.1b found wrong figures
and misleading refusals in tools 1.0.4 users already have. This plan does not authorize a release; the
version bump, the tag, and publication wait for the owner's word.

**Progress 2026-12-10.** Step 1 is on `release/1.0.5`. Steps 2-4 are in pull request #170: platform messages and
locks, Quant Toolbox's `unusual_returns`, `parse_dates`, and `load_cross_section`, the calendar-day frequency, and the
applications' frequency check. The census's open findings fell from 22 to 12 (released tools) and 12 to 2
(applications). Moved out of 1.0.5 after review: the -30% delisting on a one-date gap (R-22) changes a documented
backtest convention, so it goes to the owner in 1.1; refusing ambiguous date columns would refuse first-of-month
files 1.0.4 serves, so they stay without dates; the stale lock's owner and expiry stay in 1.1, as 1.0.4 decided.

## Why a patch before 1.1

The census grew from 25 to 50 funds with four new data habits: a fat-finger outlier, NAV dates written day
first, a -100% delisting, and a duplicated column
([census README](../../examples/mock-funds/census/README.md)). Four fund-round agents ran the released tools,
Quant Toolbox, the generated applications, and 1.1's loop 2 at them; their findings are in
[`findings-11b/`](../../examples/mock-funds/census/findings-11b/) and each is kept true by a test in
`tests/mock_funds/test_census_11b_*.py`. The 7 estate funds' suites pass unchanged on main (718 tests).

What 1.0.4 users hit today, with no new name needed to fix it:

| Finding | What a user sees | Fix |
| --- | --- | --- |
| P-2 | Quant Toolbox reads every-calendar-day dates (crypto) as 252 a year: kittering's annualized return is 1.80 points too high, its volatility 6.13 points too low | `infer_frequency` infers 365 for calendar-day spacing |
| L-5, L-6, R-8 | One return 100 times too large makes every signal and backtest call refuse with "give them as fractions", with no asset or date; the file is already in fractions | The refusal names the asset and date and says the value may be mistyped |
| R-16, R-17 | Monthly returns filed in percent are refused as "a loss of more than 100%"; the tear sheet crashes with "Unknown format code '%' for object of type 'complex'" | Both say the returns look like percentages, as the daily case already does |
| R-11 to R-13, P-13 | A real -100% loss is left out as missing data, or refused with no explanation; an application says only "Prices must be positive." | Name the total loss, its asset and date |
| R-1, R-2, R-20, R-3, T-14, P-11 | Day-first or non-date text is refused as "no frequency" or "Invalid isoformat string"; weights filed as a column are refused as "not an ISO date" | Say the dates are not YYYY-MM-DD, or that the file is one asset per row |
| R-14 | A duplicated column is refused without its name, and the dataset vanishes from `list_datasets` | Name the column; list the dataset with its problem |
| R-18, R-22 | A real four-period crash is called "check for a mistyped value"; a blank final date is charged as a -30% delisting (census C-8) | Word the note as a large move; a delisting needs more than one blank date |
| R-9, R-10, L-4, L-10, P-8, P-5 | A 49.5% outlier, 331 blank cells, and appraisal smoothing pass with no warning | Warnings name them (warnings are output content, not a new name) |
| P-12 | An application runs a 252-bar lookback on monthly prices and prints "Net Sharpe nan" with exit 0 | Warn, or scale the lookback to the frequency |

1.0.4's own leftovers that are fixes also fit: an unlocked `DirectoryDatasetStore.get` and the mapping cache
lock held during a source read.

## What 1.0.5 does not carry

- **`qf.check` and `qf.fix`.** They are on main, not in 1.0.4, and round 1.1b found two high bugs in them: a
  month-first misreading of day-first dates that `fix` then scrambles (T-10, T-27), and daily percent returns
  passed silently (T-7, T-25). Decision 0039 would allow new Quant Toolbox names in a patch; recommend they
  ship in 1.1, fixed, with the rules file.
- **Studies, the ledger, and the gate** (L-7, L-8, L-15): 1.1 surfaces, fixed there.
- **Anything that needs a new name, input, or key:** a mapping date-format key and a weights table (R-4, R-5),
  a fill or pairwise option for risk (R-21), applications taking a returns file or weights as a column
  (P-6, P-10, P-14), and new `qf` checks (T-2, T-3, T-4, T-12, T-16). All go to 1.1.

## Steps

One pull request each, into `release/1.0.5`, cut from the `v1.0.4` tag (main carries 1.1's new commands, so
main cannot be a patch). CI on Python 3.12, the last pull request labelled `full-ci`.

| # | Step | Who | Done when |
| --- | --- | --- | --- |
| 1 | Branch `release/1.0.5` from `v1.0.4`; bring the 50-fund census, its findings, and `test_census_11b_released.py` and `_apps.py` (examples and tests may change in any release) | me | The census runs on the branch; its `_today` tests pass on 1.0.4's behavior |
| 2 | Analytics and data: refusals and warnings that name the cell (rows L-5 to R-14 above), the crash and delisting wording, the three lock fixes | worker | Each `_today` test it answers is renamed and flipped to the fixed behavior; known answers still exact at the plain funds |
| 3 | Quant Toolbox: calendar-day frequency, the tear sheet's percent message, the asset-per-row and non-positive-price messages, outlier and smoothing notes | worker | kittering matches its known answers with no `periods_per_year`; API lock unchanged |
| 4 | quant-apps and quant-baseline: the monthly lookback (P-12) and the messages of step 3 reaching each application | worker | Each generated application's own tests pass; `test_census_11b_apps.py` flipped where fixed |
| 5 | Release candidate: everything at 1.0.5 in lockstep ([decision 0039](../decisions/0039-tool-versions-follow-the-release.md)); changelogs; changed packs bump their own versions; tools changelog | me, `full-ci` | Full suite, lint, format, mypy; the census at 50 funds; clean-home install from the branch |
| 6 | The owner's tag; mirrors and one hub pull request; merge `release/1.0.5` back into main | owner, then me | As for 1.0.4 |

Every changed message keeps its old leading words where a test or a client may match on them, and adds the
asset, the date, and the likely cause after them.

## Decisions for the owner

1. **Cut 1.0.5 from the 1.0.4 tag** (recommended), not from main.
2. **`qf` waits for 1.1** (recommended), fixed first; see above.
3. **A -100% return.** Recommend 1.0.5 only names it, and 1.1 decides whether a total loss is accepted as
   data (most metrics take `log(1 + r)` and would need a stated convention).
4. **The version bump and the tag**, as always.
