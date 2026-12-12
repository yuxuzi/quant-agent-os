# Quant Toolbox data quality on pandas, for notebooks

**Purpose:** let a data scientist explore, check, and fix a dataset in a notebook with pandas, then save
what they decided as the rules a scheduled job runs. Checks and fixes in practice are ad hoc, so they are
configurable, and a firm's own ones are plain pandas functions. This is an addition to
`quant_toolbox.quality` for [1.0.4](release-1.0.4.md), which may add toolbox names (decision
[0039](../decisions/0039-tool-versions-follow-the-release.md)).

Status (2026-12-12): step 4 done (rules).

## One notebook session

```python
from quant_toolbox.quality import frame as qf

prices = pd.read_parquet("prices.parquet")  # rows = dates, columns = assets

# 1. Look: no verdicts, just what the data is
qf.explore(prices)  # describe(), info(), missing values, repeated dates, frequency

# 2. Check: a built-in check, your own function, or a pandera schema
r = qf.check(prices, "outliers", outlier_mads=8)
r.findings  # DataFrame: check, severity, column, dates, message
prices[r.mask["AAPL"]]  # the flagged rows
r.style(prices)  # the table with flagged cells highlighted

qf.check(prices, lambda df: df.pct_change().abs() > 0.3)  # an ad hoc idea
qf.check(prices, MyPositionsSchema)  # pandera

# 3. Fix: returns a new DataFrame, the original never changes
f = qf.fix(prices, "ffill", on=r, limit=2, allow=("lossy",))
f.frame  # the fixed data
f.changes  # DataFrame: date, column, before, after

# 4. Save what you decided; the nightly job runs the same rules
rules = qf.Rules().check("outliers", outlier_mads=8).fix("ffill", limit=2)
rules.to_toml("quality.toml")
report = qf.run(prices, qf.Rules.from_toml("quality.toml"))  # .to_notice() works as today
```

**Pandera** is one more kind of check, and its failures land in the same `findings` table. It covers column
rules (types, missing values, ranges, allowed values); the built-in checks cover what it does not (stale
prices, splits, late data, calendar gaps, leverage).

## What does not change

- The numpy checks (`Subject`, `run_checks`) stay as they are: the 1.0 lock keeps them, and the tear sheet in
  `report` uses them. A test holds the pandas checks to the same findings on every `quality.scenarios` case.
- No other submodule changes. `qf` needs the existing `pandas` extra, loaded inside the functions that use
  it, so `import quant_toolbox` still works with numpy alone; pandera stays optional. No new dependency.
- A check never changes data. A fix is its own step and returns a new frame
  ([decision 0038](../decisions/0038-data-quality-and-notices.md) holds).

## Steps (one pull request each)

| # | Step | Adds |
| --- | --- | --- |
| 1 | Explore | `qf.explore` and `Profile`, with its notebook display |
| 2 | Check | `qf.check` and `FrameReport` (`findings`, `mask`, `style`); the 20 built-in checks in pandas; parity with the numpy checks |
| 3 | Fix | `qf.fix` and `Fixed` (`frame`, `changes`); a fix that loses information (filling, clipping) is off until turned on |
| 4 | Rules | `qf.Rules` to and from TOML, `qf.run`, pandera schemas in the same report |
| 5 | Docs | A `# %%` tutorial chapter that opens as a notebook; README, changelog, API lock |

Defaults: fixes live in `qf`, not `cleaning` (which works on raw text before it is parsed); no `df.quality`
accessor for now.
