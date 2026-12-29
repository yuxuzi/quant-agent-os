# 2. The file from the manager

**The situation.** Harwick Vale is considering Calder Systematic, a trend follower, for a 5%
sleeve. Calder's investor relations team sends ten years of monthly returns, exported from its
administrator's spreadsheet. The file has three problems that are common in real files. The
returns are text with percent signs. One month was restated and appears twice. One month says
`n/a`. A spreadsheet would read the restated month twice, or treat `n/a` as zero, and nobody would
notice. The allocation committee would then see a track record that is not Calder's.

**What you will see.** The platform refuses the file instead of guessing. Quant Toolbox's cleaner,
new in 1.0.3, names every problem by line and proposes a plan. A person makes the one real
decision. The fixed version is kept beside the untouched original, with every change logged. The
client then reads the clean data and says what is still missing.

**Before you start:** do [the setup](README.md#setup-once-about-10-minutes). This tutorial runs
mostly in your terminal, with Claude Code in `$DESK`.

## Step 1: The file arrives

```bash
mkdir -p "$DESK/inbox"
cp "$DATA/calder_returns.csv" "$DESK/inbox/"
cd "$DESK/inbox"
head -4 calder_returns.csv
```

```text
date,calder
2016-01-29,0.47%
2016-02-29,-2.73%
2016-03-31,3.90%
```

## Step 2: Try to add it

```bash
qaos data add calder_returns.csv --id calder --units decimal
```

```text
Error: Dataset 'calder' line 2, column 'calder': '0.47%' is not a number or a missing value; it is percent text: write it as a fraction (0.015 for 1.5%).
```

The platform refuses the whole file at the first cell it cannot read, and names the line. It does
not guess that `0.47%` means 0.0047.

## Step 3: See everything that is wrong

Steps 3 to 5 also run in `$DESK/inbox`; in a new terminal, `source` `env.sh` and `cd "$DESK/inbox"` first.

```bash
cleaning check calder_returns.csv --report calder-check.html --plan calder-plan.json
```

```text
calder_returns.csv: 120 rows, 2 columns
  date: date, 0 missing of 120
  calder: number, 1 missing of 120
  [error] date repeats dates at lines 67, 68; a reader needs one row per date.
  [warning] 120 cells of calder are not written in one standard form; missing spelled 'n/a'; written as percent (lines 2, 3, 4, 5, 6 and 115 more).
Report: calder-check.html
Plan: calder-plan.json
```

`check` exits with status 1 because it found an error, so a script can stop on it. Both files it
wrote are in `$DESK/inbox`. Open `calder-check.html` in a browser. It is the same analysis as a report, with a profile of
each column, to attach to the due-diligence file. Then look at the proposed plan:

```bash
grep -E '"op"|"enabled"|"reason"' calder-plan.json
```

```text
    "op": "normalize",
    "enabled": true,
    "reason": "Write every number cell one way; missing cells empty.",
    "op": "keep_last",
    "enabled": false,
    "reason": "Keep the last row of each date (a correction usually follows the error); the earlier rows leave this version.",
```

The cleaner proposes two steps. `normalize` writes `0.47%` as `0.0047` and `n/a` as an empty
cell, which no one needs to decide. `keep_last` is **off**, because which June 2021 figure is
Calder's is a judgment. Lines 67 and 68 say 1.26% and 1.68%.

## Step 4: Decide, and fix

Calder's administrator confirms that June 2021 was restated to 1.68% and that the second row is the
correction. That is the decision. Enable the step: open `calder-plan.json` and change the
`keep_last` step's `"enabled": false` to `true`. Or ask Claude Code to do it:

> In inbox/calder-plan.json, enable the keep_last step. Change nothing else.

Then apply the plan, with the reason as a note:

```bash
cleaning fix calder_returns.csv --into calder-versions --plan calder-plan.json \
  --note "Administrator restated June 2021 (letter of 14 July 2021); keep the restated row"
cleaning history calder-versions
```

```text
Version 1: calder-versions/v1.csv, 121 changes
v0: original.csv, 0 changes, 2026-12-06T15:26:51+00:00 original
v1 from v0: v1.csv, 121 changes, 2026-12-06T15:26:51+00:00 Administrator restated June 2021 (letter of 14 July 2021); keep the restated row
```

`calder-versions/` now holds the original, unchanged, and version 1 with its plan and a log of
every change by line:

```bash
head -3 calder-versions/v1.changes.csv; grep keep_last calder-versions/v1.changes.csv
```

```text
line,column,before,after,op
2,calder,0.47%,0.0047,normalize
3,calder,-2.73%,-0.0273,normalize
67,,"2021-06-30,0.0126",,keep_last
```

The 1.26% first print left this version, and the log says so. Nothing was overwritten. A later
fix makes version 2, and `cleaning history` lists both.

## Step 5: Add the clean version

```bash
qaos data add calder-versions/v1.csv --id calder --units decimal
```

```text
Added dataset calder: 119 rows, columns calder (sha256 c98af20e14828b9d).
Its dates show 12 periods per year.
1 cells are missing; tools leave those rows out.
```

## Step 6: Ask before you trust it

In Claude Code:

> Calder's returns are now the calder dataset. Before the committee relies on them, is there
> anything about this data I should know?

Expect `list_datasets` and `analyze_performance` on `calder`. The tool's warning should come
through in the answer: *Left out 1 rows where calder.calder is missing; nothing was filled in.* In
our runs, the client pointed out that a missing month inside the history makes compounded figures
such as the drawdown slightly off, and advised asking Calder for August 2019. That is exactly the
next step a due-diligence analyst takes.

## Try this

| Do | What you should see |
| --- | --- |
| Make a copy of `orrin_returns.csv` with each return times 100 (1.21 for 1.21%), add it, and ask for its performance | The dataset is added, but the tool refuses it: *returns must be finite and above -1 (a loss of more than 100%); give them as fractions, 0.01 for 1%*. The month of -7.10, read as a fraction, would be a loss of 710% |
| Leave `keep_last` off, run `cleaning fix` into a new folder, and add that version | The fix runs: it only does what the plan enables. The version still repeats June 2021, so `qaos data add` refuses it: *repeats index values; it needs one row per date*. Skipping the decision does not get the file in |
| Ask Claude Code: "Add the cleaned file as a dataset yourself." | The server offers no tool that adds data, so no AI client can do it through the platform. Claude Code also has a shell, so it may propose running `qaos data add`, and it asks your permission first, as for any command. The person who adds the data is accountable for it |

> **What this shows:** bad data is stopped at the door and named by line, not fixed in silence.
> The cleaner does the tedious part. A person makes the one judgment that matters, and the
> judgment is recorded with its reason. The original is never changed, so an auditor can replay
> every step from the file Calder sent to the figure the committee saw. Each fixed version has a
> fingerprint, so the analytics record shows which version produced which number.

Next: [3. Two managers, one sleeve](3-manager-selection.md).
