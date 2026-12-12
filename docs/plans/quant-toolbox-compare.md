# Quant Toolbox: compare two tables, in pandas

**Purpose:** let a data scientist put two tables of the same figures side by side, such as one
vendor's prices against another's, the administrator's NAV against the book's, or yesterday's file
against today's, and see in one call where they agree, where they overlap, and where and why they
differ. Either table may be wide (dates by assets) or long (one row per date and asset). Both become
wide before they are compared. This is a proposal for the owner to decide on. It keeps the toolbox's
rules: numpy is the only required dependency
([decision 0026](../decisions/0026-quant-toolbox.md)), and 1.x only adds names
([decision 0035](../decisions/0035-what-1.0-promises.md)). Like `qf.check`, it never changes the
data it reads.

Status (2026-12-12): proposed.

## Why

Three pieces exist today, and none answers the question a user asks:

| Piece | What it does | What it cannot do |
| --- | --- | --- |
| `quality` check `source_mismatch` | Flags dates where a column differs from a `reference` table by more than one absolute tolerance | Wide tables only; no rows or columns on one side only, no units, no lag, no renamed ids, no summary |
| `data.model.to_wide` | Pivots long rows to a wide `Table`, one field at a time | Shape detection; several fields at once; duplicate handling beyond refusing |
| performance-report's `reconcile` | Monthly returns against the administrator's, in basis points | Any other table; lives in one generated application |

The census shows what vendors' files really differ by: percent against fractions, month-start
against month-end dates, an identifier spelled differently, a day of lag, a restated row, zeros
written for blanks. A comparison that reports each of these as thousands of value breaks buries the
one real break. So the tool looks for these systematic differences first, names them, and only then
counts what still differs.

## One notebook session

```python
from quant_toolbox.quality import frame as qf

ours = pd.read_parquet("bloomberg_close.parquet")   # wide: dates x tickers ("AAPL US Equity")
theirs = pd.read_csv("refinitiv_close.csv")          # long: date, ric, close, volume

qf.shape(theirs)        # Shape(kind="long", date="date", id="ric", values=("close", "volume"))
theirs_close = qf.to_wide(theirs, value="close")     # dates x rics; refuses a repeated (date, ric)

c = qf.compare(ours, theirs_close, ids=qf.ids.strip_suffix(" US Equity"), atol=1e-6, rtol=1e-4)
c                       # headline, overview of both sides, the causes found, the worst columns
c.structure             # columns and dates on one side only; dtypes; frequencies; the overlap
c.causes                # systematic differences: scale x100, sign, lag of 1 period, offset, renames
c.columns               # one row per column: overlap, equal, differ, missing on each side, max diff
c.rows                  # one row per date: the same counts
c.breaks                # long: date, column, left, right, diff, rel_diff, kind
c.left, c.right         # the two frames aligned on the overlap (same index and columns)
c.diff                  # right - left on the overlap
c.mask                  # True where a cell breaks
c.style()               # the left frame with breaking cells coloured, the right value in a tooltip
c.to_notice()           # as a quality report does, for a scheduled job

qf.compare(ours, theirs_close, normalize=True)       # apply the causes found, then compare again
```

## Design

### 1. Shapes: wide, long, and converting both to wide

- `qf.shape(df) -> Shape` says what a frame looks like, without changing it:
  - **wide**: a date index (or a first date column) and numeric columns, one per asset;
  - **long**: a date column, one text column whose values repeat across dates (the id), and one or
    more numeric columns (the values; several means several fields, such as close and volume);
  - **cross_section**: one row per asset and no date (holdings, weights);
  - **unknown**: anything else, with the reason.

  Detection reads column dtypes and repetition only. It names the columns it chose, and each choice
  can be overridden (`qf.shape(df, date="asof", id="ticker")`). When two readings fit, it refuses
  and names both, as `parse_dates` does with day-first and month-first dates.
- `qf.to_wide(df, *, date=None, id=None, value=None, duplicates="refuse") -> DataFrame` pivots a
  long frame to dates by ids for one value column. With several value columns, `value` is
  required, or `qf.to_wide(df, value=None)` returns a dict of frames, one per field. A repeated
  (date, id) is refused, naming the first three; `duplicates="last"` keeps the last row (a
  restatement), and `"first"` keeps the first. The wide frame's `attrs` record the source shape,
  so a report can say "converted from long".
- `qf.compare` accepts either shape on either side and converts a long side itself, given the
  same `value=` as `to_wide`. A wide side passes through unchanged.

### 2. Alignment: which cells are the same cell

The two sides are aligned on dates (rows) and ids (columns). Real vendors disagree on both:

| Option | Default | What it does |
| --- | --- | --- |
| `dates="exact"` | exact | Dates match as dates. `"period"` matches by the data's frequency (month, quarter, week), so 2026-01-01 and 2026-01-31 are one month; a period with two rows on one side is refused by name |
| `ids=None` | none | A mapping `{"AAPL US Equity": "AAPL.O"}` or a function applied to both sides' column names; `qf.ids` offers `strip_suffix`, `upper`, and `chain(...)` |
| `columns=None` | all | Limit the comparison to these columns, after `ids` |
| `start`, `end` | none | Limit the dates |

The time of day and the time zone are dropped from a datetime index (and named in `structure`
when they differ between the sides). An index that is not dates on one side, such as a `Total`
row, is refused with the same advice `qf.check` gives.

### 3. Structure: what is on one side only

`c.structure` is reported before any value is compared:

- the shape of each side, and whether it was converted;
- columns only left, only right, and on both; dtypes that differ;
- dates only left, only right, and on both, with the first and last of each, and each side's
  frequency (`infer_frequency`);
- the overlap: rows by columns of cells both sides have, and the share of each side it covers;
- **probable renames**: a column only on the left whose values on the overlap equal (within the
  tolerance) a column only on the right is named as a probable rename, with the share of dates
  that agree. A vendor's different symbology is the commonest reason two columns fail to meet.
  `ids=` makes the rename; the comparison never renames silently.

### 4. Values: equal, different, or missing on one side

On the overlap, each cell is one of:

- **equal**: both blank, or `abs(right - left) <= atol + rtol * abs(left)` (numpy's `isclose`
  rule, so the tolerance is familiar); `atol` and `rtol` may be a mapping by column;
- **differ**: both have a value and they are not equal;
- **missing_left** or **missing_right**: one side blank. A zero against a blank is
  `missing_*` with the note "a zero against a blank: a vendor writing 0 for missing?", the
  census's `zero_for_missing` habit.

`c.columns` and `c.rows` count these per column and per date, with the largest absolute
difference, the mean absolute difference, and, for numeric columns with 10 or more overlapping
values, the correlation of the two sides. `c.breaks` lists every cell that is not equal, worst
first. Text columns compare as text: equal or differ, nothing else.

### 5. Causes: systematic differences named before they are counted

For each column on the overlap, and then for the frame, `compare` tests, on the values both sides
have:

| Cause | Test | Named as |
| --- | --- | --- |
| Scale | the median ratio right/left is within 1% of 100, 0.01, 10,000, or 0.0001, and the scaled values are equal | "right is left x 100: percent against fractions" |
| Sign | right equals -left | "right is left with the sign flipped" |
| Lag | right shifted by one period, either way, equals left on more dates than unshifted | "right lags left by 1 period: a close against the next morning's print?" |
| Offset | right - left is the same constant on at least 95% of dates | "right is left + 0.0013: a fee, a spread, or a different basis" |
| Levels against returns | one side is near-constant positive with first-order autocorrelation near 1 and the other is centered near zero | "left holds levels, right holds returns" |
| Restatement | the breaks fall on a few dates, all columns at once | "every column differs on 2026-03-31 only: a restated date" |

A cause is reported with the share of cells it explains. `normalize=True` applies the scale, sign,
and lag causes that explain at least 95% of a column's cells, and then compares again. The result
records what it applied. Offsets and restatements are never applied, only named. Each test is
plain numpy on the overlap, so the whole pass is linear in the cells compared.

### 6. Display

The same as a `qf.check` report (shipped with step 2): `print(c)` and a notebook show a headline
("4,812 of 4,860 cells agree; 2 causes; 48 breaks in 3 columns"), the overview of both sides, the
causes, the first and last rows of the aligned frames, and the worst columns and breaks. Long date
lists are shortened to their first and last. `c.style()` colours the breaking cells.

### 7. Where it lives, and what it reuses

- `quant_toolbox.quality.frame` (as `qf.shape`, `qf.to_wide`, `qf.compare`, `Comparison`,
  `Shape`, and `qf.ids`): pandas, loaded inside the functions, under the existing `pandas` extra.
  No new dependency.
- The numpy core (alignment by date and id, the equal rule, the cause tests) sits in
  `quant_toolbox.quality._compare`, so the `source_mismatch` check calls it too. That check keeps
  its name, options, and findings, and gains a cause in its message when one explains the
  mismatch.
- `data.model.to_wide` is unchanged; `qf.to_wide` handles a DataFrame and shares its duplicate
  rule.
- `qf.Rules` gains one key (`[compare]`, with `atol`, `rtol`, `dates`, and an `ids` mapping), so a
  nightly job compares today's vendor file against yesterday's or against a second vendor with the
  same settings the notebook used. A function in `ids` is supplied at run time, as a firm's checks
  are ([decision 0040](../decisions/0040-quality-rules-in-toml.md)).

### 8. Later, not in this plan

- A platform tool, `compare_datasets(left, right, ...)`, read-only and by dataset id (data by
  reference), returning the structure, causes, and counts; for 1.1 or after, with its own
  agent-efficiency measurement.
- The performance-report application's `reconcile` calling `qf.compare` (the pack bumps its
  version).
- A generated project around it: the [data-quality pack](data-quality-pack.md) gives a firm the
  commands, notebooks, reports, and tests to run `qf.check`, `qf.fix`, and `qf.compare` on its
  own sources.
- Keys other than date and id (holdings by account, asset, and date): `compare(..., keys=[...])`
  for any table. The wide case comes first because it is the census's case.

## Steps (one pull request each)

| # | Step | Adds | Done when |
| --- | --- | --- | --- |
| C1 | Shapes | `qf.shape`, `Shape`, `qf.to_wide` | Every census file's shape detected right; each long fixture pivots back to its wide source; repeated (date, id) refused by name; `duplicates="last"` keeps a restatement |
| C2 | Compare | `qf.compare`, `Comparison` (`structure`, `columns`, `rows`, `breaks`, `left`, `right`, `diff`, `mask`, `style`, display), alignment options, `qf.ids` | Known answers on planted frames: every cell classified right; 2,000 dates by 500 ids under one second |
| C3 | Causes | The six cause tests, probable renames, `normalize=True` | Each cause found on a planted pair, and none on a pair that differs only by noise inside the tolerance |
| C4 | Integration | `source_mismatch` on the core, `[compare]` in `qf.Rules`, `to_notice`, a tutorial chapter, README, changelog, API lock | `source_mismatch`'s findings unchanged on every `quality.scenarios` case; the chapter runs |
| C5 | Census vendors | A `vendor_pair` habit: for ten census funds, a second vendor's file in long form with renamed ids, and a mix of percent units, month-start dates, a one-day lag, a restated date, zeros for blanks, and five planted real breaks | A census round: every planted systematic difference named as its cause, all five real breaks found, no other break reported |

C1 to C4 are one worker each, in order; C5 is one census round. They change only Quant Toolbox, so they can ship in a 1.0.x release, as the toolbox's 1.0.x releases have added
names before ([decision 0039](../decisions/0039-tool-versions-follow-the-release.md)).

## Decisions for the owner

1. **Which release.** Recommended: 1.0.7, if C1 to C5 pass the census round before the release
   candidate; otherwise C1 to C4 in 1.0.7 and C5 after.
2. **Applying causes.** Recommended: `normalize=True` applies only scale, sign, and lag, and only at
   95% of a column's cells; offsets and restatements are only named. The alternative is to apply
   nothing and only name causes.
3. **Probable renames.** Recommended: named, never applied. The alternative is to apply a rename
   that agrees on every overlapping date.
