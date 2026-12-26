# Quant Toolbox in ten chapters

Quant Toolbox is the Python library under every figure Quant-Agent-OS computes. The
[analytics tutorials](../analytics/README.md) ask an AI client for those figures. This tutorial puts
the client aside and works in Python, the way a fund's quant or developer would: in a notebook, a
script, a nightly job, or a generated application.

It follows one fictional fund, Harwick Vale Capital, through a normal week. Each chapter is a
script you run. The tutorial shows the key lines of each script and what it prints, and explains
what the output means.

| # | Chapter | What you will see | Subpackages |
| --- | --- | --- | --- |
| 1 | [Data you can trust](#1-data-you-can-trust) | A file refused at the line it cannot read, cleaned by a plan you can read, then checked for planted errors | `data`, `cleaning`, `quality` |
| 2 | [Performance, and whether to believe it](#2-performance-and-whether-to-believe-it) | Every measure in one call, each with its convention, and the statistics that say whether a Sharpe ratio is skill | `performance` |
| 3 | [What drives the risk](#3-what-drives-the-risk) | 55% of the capital carrying 93% of the risk, factors, crises, and a what-if | `risk` |
| 4 | [Does the signal pay?](#4-does-the-signal-pay) | A backtest with a Sharpe of 1.15 that loses 9% a year at 10 bps, and an honest out-of-sample choice | `research` |
| 5 | [Catching the bugs that flatter a backtest](#5-catching-the-bugs-that-flatter-a-backtest) | Four common bugs, each caught by a one-line test | `testing` |
| 6 | [Reports as data](#6-reports-as-data) | One document written as HTML, PDF, Markdown, JSON, Excel, and slides, in a house style | `report` |
| 7 | [A nightly job](#7-a-nightly-job) | Check, compute, record, and notify, with a record no one has to write up | `audit`, `notify` |
| 8 | [Data quality on pandas, in a notebook](#8-data-quality-on-pandas-in-a-notebook) | A DataFrame explored, checked, and fixed, with every changed cell listed and the risky fixes off until you allow them (new in 1.1) | `quality.frame` |
| 10 | [A strategy as a rule, checked](#10-a-strategy-as-a-rule-checked) | A rule written in a few lines, wrapped with its limits, refused by the contract check when it reads the next bar, and run walk-forward | `strategies`, `testing` |

Allow about 100 minutes in all. Each chapter stands alone, so you can run them in any order.

## What makes it different

Most analytics libraries compute a number. Quant Toolbox is built so that you can defend the
number. You will see each of these in the chapters:

- **Every convention is stated.** Each result carries how it was computed, for example how the
  Sharpe ratio annualizes or which percentile the value at risk takes.
- **An undefined number is NaN, with a note, never a guess.** A file it cannot read is refused,
  and the error names the line.
- **The statistics a careful analyst would use, and often skips,** are one call each: the
  probabilistic and deflated Sharpe ratios, minimum track record, Euler risk contributions,
  Newey-West t-statistics, break-even costs, and walk-forward splits.
- **Backtests trade a day after the signal by default,** and the `testing` checks catch the usual
  ways that a backtest cheats.
- **A report is data.** One document is written to every format, and the numbers in it are the
  computed ones.
- **Every run can be recorded,** with the input's fingerprint and the code's version.
- **Only numpy is required.** Charts, PDF, Excel, and pandas are optional extras. The library
  imports nothing of the platform, and it is MIT licensed.

## Setup (once, about 5 minutes)

You need [uv](https://docs.astral.sh/uv/) and a macOS or Linux terminal (on Windows, use WSL).
Nothing needs an account or a key, and nothing uses the network after the install.

```bash
git clone https://github.com/yuxuzi/quant-agent-os.git
cd quant-agent-os
uv sync --locked --extra analytics --extra pdf --extra excel
```

The extras add charts, PDF, and Excel output, and compute the shared metrics through
empyrical-reloaded. Without that extra the toolbox computes them with numpy alone. The two are
tested to agree, and this tutorial prints the same figures with either.

Run every script from the repository root. The scripts that write files write them into
`./toolbox-tutorial-out`, or into the folder you name as the first argument. The data is the
analytics tutorials' generated data, in
[`examples/analytics-tutorials/data/`](../../../examples/analytics-tutorials/README.md). The fund,
its managers, its stocks, and every figure are fictional. The markets have the shape of 2018 to
2025, so real stress windows have something to find. Nothing here is a track record or advice.

To use the toolbox in a project of your own, outside this repository:

```bash
uv add "quant-toolbox[charts,pdf] @ git+https://github.com/yuxuzi/quant-agent-os@v1.2.1#subdirectory=packages/quant-toolbox"
```

## 1. Data you can trust

**The situation.** Harwick Vale's daily file for its flagship fund arrives clean. A manager's
monthly export does not: it has percent text, a restated month, and a missing value. Separately,
the operations team wants a feed checked before any figure is computed from it.

```bash
uv run python examples/toolbox-tutorial/1_data.py
```

[`1_data.py`](../../../examples/toolbox-tutorial/1_data.py) does four things.

**Read a clean file.** `load_csv` returns a `Table`: a list of dates, column names, and a numpy
array. `infer_frequency` reads the dates and says how many periods make a year, which every
annualized figure needs.

```python
fund = load_csv(DATA / "flagship.csv")
print(infer_frequency(fund.dates))
```

```text
flagship: 2064 rows, columns ['flagship', 'benchmark'], values (2064, 2)
  2018-01-02 to 2025-11-28, Frequency(name='daily', periods_per_year=252)
  notes: none
```

**Be refused.** The reader stops at the first cell it cannot read and names the line. It does not
guess that `0.47%` means 0.0047:

```text
calder_returns.csv refused: …/calder_returns.csv, line 2: '0.47%' is not a number; it is percent text: write it as a number (1.5 for 1.5%), add a loader for the file, or, in Python, read it with load_csv(path, percent_text=True).
```

**Clean by a plan.** `cleaning.check` reads the file as text and reports every problem at once.
It proposes a plan of fixes. Lossless steps are on by default. A step that drops rows is off until
a person turns it on:

```python
found = cleaning.check(DATA / "calder_returns.csv")
plan = cleaning.enable(found.plan, "keep_last", "date")  # the person's decision
versions = cleaning.Versions(folder)
versions.start(DATA / "calder_returns.csv", note="as received")  # kept read-only
latest = versions.commit(plan, note="fractions, one row per month", author="tutorial")
```

```text
check: 120 rows
  [error] date repeats dates at lines 67, 68; a reader needs one row per date.
  [warning] 120 cells of calder are not written in one standard form; missing spelled 'n/a'; written as percent (lines 2, 3, 4, 5, 6 and 115 more).
plan:
  on  normalize  calder: Write every number cell one way; missing cells empty.
  off keep_last  date: Keep the last row of each date (a correction usually follows the error); the earlier rows leave this version.

versions: [(0, 'as received'), (1, 'fractions, one row per month')]
  line 2 calder: '0.47%' -> '0.0047'
  line 3 calder: '-2.73%' -> '-0.0273'
  line 4 calder: '3.90%' -> '0.039'
  ... 121 changes in v1.csv
cleaned: 119 months, first 0.0047
```

Each change is logged with its line, its old value, and its new value. The script also writes
`calder-check.html`, the check as a report. The same cleaner runs from a shell as
`python -m quant_toolbox.cleaning check calder_returns.csv`.

**Check quality.** `quality.run_checks` runs the data-quality checks that apply to a table as it
arrived. The script plants three problems in a copy of the flagship's returns: a day keyed in
percent, a frozen price, and a missing value. It then checks the copy as of a date two months
after the last row:

```python
values[100, 0] *= 100  # one day keyed in percent
values[200:206, 0] = 0.0  # a frozen price: six zero returns
values[300, 1] = np.nan  # a hole in the benchmark
report = run_checks(
    Subject(
        "flagship feed",
        fund.dates,
        fund.columns,
        values,
        as_of=dt.date(2026, 1, 30),
        periods_per_year=252,
    )
)
```

```text
quality: 15 checks run, 5 findings
  [late] flagship's last value is 2025-11-28, 45 daily period(s) before the as-of date 2026-01-30.
  [late] benchmark's last value is 2025-11-28, 45 daily period(s) before the as-of date 2026-01-30.
  [missing_values] benchmark has 1 missing value(s) between its first and last value, the first on 2019-02-26.
  [stale_values] flagship has 6 zero returns in a row, from 2018-10-09; check whether prices were carried forward.
  [outliers] flagship has 1 value(s) more than 10 median absolute deviations from its median, the first on 2018-05-22; the furthest is 42 robust standard deviations out, further than fat tails usually reach: check whether each is a real move (a jump: a default, a trial readout, a deal) or a mistyped value (a percent among fractions).
```

All three planted problems are found, with dates. The feed is also late against the as-of date.

**Try this.**

- Give the `Subject` a calendar, and the `off_calendar` and `missing_sessions` checks run too.
  With `calendar=as_calendar(None, fund.dates[0], fund.dates[-1], holidays=[dt.date(2025, 7, 4)])`
  (weekdays, with Independence Day closed), the check finds the generated file's row on 4 July.
  An `exchange_calendars` calendar works the same way.
- Pass `reference=` a second source of the same figures, and `source_mismatch` compares them.
- `kind="prices"` turns on the price checks, including splits that look like crashes.
  `kind="weights"` with `target_sum=1.0` checks that a book adds up.
- `quality.CHECKS` lists all twenty-five checks, and `QualityConfig` sets their thresholds.

## 2. Performance, and whether to believe it

**The situation.** The CIO asks whether the flagship beat its benchmark. The allocation committee
must choose between Orrin, a manager with a brilliant 30 months, and a longer, ordinary record.

```bash
uv run python examples/toolbox-tutorial/2_performance.py
```

**One call gives every measure.** `analyze` takes dates, returns, and the periods per year, and
returns one typed result. `result.to_dict()` is JSON-safe: NaN becomes `null`, and dates become
ISO text.

```python
result = analyze(fund.dates, flagship, 252, benchmark=benchmark)
result.metrics["sharpe_ratio"], result.benchmark["up_capture"], result.sharpe_inference
```

```text
as of 2025-11-28, 2064 days
  return 10.48%  volatility 10.30%
  Sharpe 1.02  Sortino 1.48
  max drawdown -24.24%  95% one-day VaR -1.01%
  alpha 2.76%  beta 1.02  information ratio 0.80
  up capture 104%  down capture 99%
  Sharpe standard error 0.35, probability it is above zero 99.8%
```

**Every number says how it was computed.** `result.conventions` holds the rule for each measure,
ready for a report's footnote or a tool's output:

```text
conventions:
  sharpe_ratio: mean excess over sample deviation, times sqrt(periods per year); the annual risk-free rate is divided by periods per year
  max_drawdown: peak-to-trough on compounded wealth, as a negative fraction
  value_at_risk: 5th percentile of per-period returns (historical)
```

`result.backend` says which library computed the shared metrics: `numpy`, or `empyrical` with
that extra.

**The episodes behind the numbers.** The maximum drawdown is one figure. `result.drawdowns` gives
the five deepest episodes, each with its peak, its trough, and its recovery:

```text
worst drawdowns:
  -24.2% from 2019-12-26 to 2020-03-23, recovered 2020-07-14
  -16.5% from 2018-09-21 to 2019-02-22, recovered 2019-09-30
  -12.6% from 2021-12-03 to 2022-03-07, recovered 2022-10-31
years: 2018 -11.5%, 2019 +28.2%, 2020 +22.7%, 2021 -0.0%, 2022 -2.5%, 2023 +30.3%, 2024 +5.2%, 2025 +21.5%
rolling one-year Sharpe: from -1.12 to 4.47
Sharpe of three flat days: nan
```

The rolling Sharpe ratio runs from -1.12 to 4.47 over the same eight years. A single year's figure
says little. The last line shows the rule for undefined numbers: a Sharpe ratio with no
volatility is NaN, not zero and not infinity.

**Skill or luck?** Orrin's Sharpe ratio is more than twice the flagship's. The question is how
much a record that short proves:

```python
probabilistic_sharpe_ratio(series, 12)  # P(true Sharpe > 0), given length, skew, and tails
minimum_track_record(series, 12, benchmark_sharpe=0.5)  # months needed to beat 0.5 at 95%
deflated_sharpe_ratio(orrin, 12, trials=10, trial_sharpe_variance=0.25)  # best of 10 tried
```

```text
manager   months  Sharpe  P(SR>0)  months needed  max drawdown
Orrin         30    1.96    92.1%             72         -7.1%
Flagship      95    0.83    98.4%            345        -23.6%
Orrin, best of   2 tried strategies: deflated Sharpe probability 88.9%
Orrin, best of  10 tried strategies: deflated Sharpe probability 80.0%
Orrin, best of 100 tried strategies: deflated Sharpe probability 69.1%
```

- **The long, ordinary record is the better evidence of skill:** 98.4% against Orrin's 92.1%,
  because 95 months are more evidence than 30.
- **Orrin needs 72 months** to show, at 95% confidence, a Sharpe ratio above 0.5. Orrin has 30.
  The flagship's lower Sharpe ratio would need 345 months to prove the same.
- **The deflated Sharpe ratio asks what the committee rarely asks:** how many managers or
  strategies were looked at before this one was chosen? If Orrin is the best of 100, the evidence
  falls to 69%. `deflated_sharpe_ratio` refuses `trials=1` and says to use the probabilistic
  Sharpe ratio, which is the same test for a single trial.

**Try this.**

- `performance.conventions()` lists every rule. Read it once: it is the methods section of every
  report you will write.
- `brinson(...)` attributes a period's active return to allocation, selection, and interaction.
- `parametric_var(returns, method="cornish_fisher")` adjusts value at risk for skew and fat tails.
- `QUANT_TOOLBOX_BACKEND=numpy` computes the shared metrics without empyrical. This tutorial prints
  the same figures either way.

## 3. What drives the risk

**The situation.** Harwick Vale's book is 55% equity sleeves and 45% treasuries, credit, gold, and
trend. The investment team calls it balanced. The risk committee asks what drives the risk, how
the book would have done in past crises, and what a change would do before anyone trades.

```bash
uv run python examples/toolbox-tutorial/3_risk.py
```

**Euler contributions.** `volatility_contributions` splits the book's volatility into each
sleeve's part. The parts add up to the total, so the shares add up to 100%:

```python
risk = volatility_contributions(weights, history, 252)  # weights and returns by sleeve name
risk.contributions["us_tech"].percent
```

```text
gross 100%, 10 sleeves, effective 7.6
volatility 10.11%, diversification ratio 1.38
equity sleeves: 55% of capital, 93% of risk
sleeve       weight  share of risk
  us_tech       16%         37.8%
  us_large      20%         29.6%
  europe         8%         10.9%
  em             5%          8.0%
  japan          6%          6.9%
  hy_credit      8%          4.3%
  treasuries    17%          1.3%
  ig_credit     12%          1.1%
  gold           4%          0.4%
  trend          4%         -0.3%
```

The book is balanced in capital, not in risk. `us_tech` carries 38% of the risk on 16% of the
capital. Trend's share is negative, so it is a hedge: adding to it lowers the book's volatility.

**The same question, asked three ways.** The sample covariance weights 2018 as much as last month.
`ewma_covariance` weights recent days more, and `expected_shortfall_contributions` measures each
sleeve's share of the losses in the worst 5% of days, not of the variance:

```text
EWMA volatility 10.57%; us_tech: 35.9% of EWMA risk, 36.8% of expected shortfall
```

All three methods give `us_tech` about the same share, so the answer does not depend on the
method.

**Factors.** `factor_exposures` regresses the book on the factors, and `style_regression` does the
same for the fund's own returns, with Newey-West t-statistics:

```text
factor exposures: equity +0.60, rates +0.24, credit +0.21, momentum +0.10
  factors explain 91.1% of the book's variance
flagship style: alpha 2.01% a year (t 1.58), R2 0.87
  betas: equity +0.59 (t 121.2), rates +0.25 (t 17.7), credit +0.22 (t 9.3), momentum +0.10 (t 11.6)
```

The flagship's alpha of 2% a year has a t-statistic of 1.58, which is not significant. Four
factors explain 87% of its returns.

**Crises and a what-if.** `historical_stress` applies today's weights to the sleeves' returns in
named windows from 2007 to 2024. It shows the windows the data covers and returns `None` for the
others. A what-if is the same call with other weights:

```python
proposed = dict(weights, us_tech=weights["us_tech"] - 0.06, trend=weights["trend"] + 0.06)
after = volatility_contributions(proposed, history, 252)
```

```text
historical stress:
  Volmageddon (Feb 2018)     -3.81%
  Q4 2018 selloff            -12.81%
  COVID crash (2020)         -18.41%
  Rate shock (H1 2022)       -9.69%
  Regional banks (Mar 2023)  +0.58%
  Yen carry unwind (Aug 2024) -2.77%
what-if: volatility 10.11% -> 8.69%, COVID crash -18.41% -> -15.94%
```

**The rest of the committee's questions:** correlation, liquidity, and rates.

```text
average correlation 0.23; highest us_large/europe 0.81; lowest us_large/trend -0.15
liquidity: 1 day or less 93%, 2-7 days 7%
a two-year 4% bond per 100 face: PV01 -0.0195
```

`liquidity` gives days to sell each position at 20% of its average daily volume, in buckets like
those of Form PF. The fund's size and the volumes are made up for the example. `pv01` values cash
flows on a zero curve and bumps it by one basis point. The figure is negative because a long bond
loses value when rates rise.

**Try this.**

- `factor_risk(...)` takes a vendor model's exposures, factor covariance, and specific variance,
  in place of a regression on history.
- `net_books({...})` nets several books by instrument, to show the firm's real exposure.
- Pass `scenarios={"My window": (start, end)}` to `historical_stress` for a firm's own windows.

## 4. Does the signal pay?

**The situation.** An analyst wants to launch a long-short strategy on a daily revision score for
50 stocks. Her spreadsheet shows a great Sharpe ratio. Before any money goes in, the questions
are whether the score carries information, whether it survives trading costs, and whether the
chosen setup holds up on data that played no part in choosing it.

```bash
uv run python examples/toolbox-tutorial/4_research.py
```

**Line the data up.** Research functions take a panel of prices, bars by assets.
`prices_from_returns` builds one with an extra first row, the close before the first day. The
signal gets a matching empty first row, so that row *i* of each is known at the same close:

```python
prices = prices_from_returns(universe.values)
signal = np.vstack([np.full((1, len(scores.columns)), np.nan), scores.values])
```

**Information.** `ic_summary` gives the rank information coefficient at a horizon. Its t-statistic
is Newey-West, because 21-day returns that overlap by 20 days are not 21 independent pieces of
evidence:

```text
50 stocks, 1280 days, prices (1281, 50)
horizon  rank IC  t-stat  IC IR
    1d   0.0100    2.51   0.07
    5d   0.0151    2.71   0.11
   21d   0.0423    5.22   0.30
   63d   0.0633    6.02   0.46
quintile returns a year, low to high: -8.0%  +6.7%  +1.2%  +11.7%  +6.1%
signal autocorrelation 0.34: most daily change is noise
```

The score carries real information, and slowly: it predicts the next quarter better than the next
day. But it changes a lot from one day to the next, and trading on that change costs money.

**Costs.** `run_backtest` trades one bar after the signal by default (`lag=1`), charges a cost on
every unit traded, and gives gross and net returns. `cost_drag` gives the annual turnover and the
break-even cost:

```python
weights = long_short_weights(signal)  # long the top fifth, short the bottom fifth
result = run_backtest(prices, weights, cost_bps=10.0, rebalance_on=weekly)
cost_drag(result, 252).break_even_bps
```

```text
run                  net/yr  Sharpe  max DD  turnover  break-even
  0 bp daily            7.1%    1.15   -9.0%    162.3x      4.3 bp
  10 bp daily          -9.0%   -1.51  -39.2%    162.4x      4.3 bp
  10 bp W               4.3%    0.72   -5.7%     33.4x     23.1 bp
  10 bp M               2.8%    0.48  -10.2%      8.3x     45.1 bp
  10 bp Q               4.1%    0.69   -6.5%      3.0x    150.5 bp
  10 bp every 63 bars  11.7%    1.87   -8.9%      3.0x    385.5 bp
```

- **The first row is the spreadsheet.** The second is the launch: traded daily, the book turns over
  162 times a year, breaks even at 4.3 bps, and loses 9% a year at 10 bps.
- **Weekly rebalancing keeps most of the edge,** with a break-even of 23 bps.
- **The last two rows are the same strategy,** rebalanced about once a quarter: on calendar
  quarter-ends (`rebalance_dates(dates, "Q")`), and every 63 bars from the first day. The Sharpe
  ratio is 0.69 in one and 1.87 in the other. The difference comes from which days the book
  happens to trade on, which is luck. A result that changes this much with the rebalance day is
  not yet a result.

**The honest test.** After six backtests, the best one looks better than it is.
`walk_forward_splits` gives training and test windows that move forward through time. The script
chooses a frequency on two years, trades it for the next six months, and moves on:

```python
for train, test in walk_forward_splits(len(prices), train=504, test=126):
    chosen = max(candidates, key=lambda name: sharpe_ratio(candidates[name][train], 252))
    unseen.extend(candidates[chosen][test])
```

```text
walk-forward: choose on two years, trade the next six months
out-of-sample Sharpe of the chosen rule: 0.54
```

A Sharpe ratio of 0.54 on data the choice never saw is the honest figure to take to the CIO. It is
not the 1.15 from the spreadsheet, nor the 1.87 from the luckiest rebalance day.

**Try this.**

- `zscore`, `winsorize`, `demean_by_group`, and `neutralize` clean a raw score before it is
  ranked.
- `volatility_scale` sizes the book to a target volatility, and `cap_weights` caps each position.
- `purged_kfold_splits(..., purge=21, embargo=5)` cross-validates without letting overlapping
  labels leak between folds.
- `top_n_universe` and `has_history` restrict the universe on each date to what was knowable then.

## 5. Catching the bugs that flatter a backtest

**The situation.** A backtest's worst bugs make it look better, so nobody goes looking for them.
The `testing` subpackage turns each common bug into a one-line test for a project's own code.

```bash
uv run python examples/toolbox-tutorial/5_bias_checks.py
```

The script runs each check on an honest version and on a version with a bug planted:

| Check | What it does | The planted bug |
| --- | --- | --- |
| `assert_no_look_ahead(signal)` | Cuts off later prices; the signal's past values must not change | A signal that reads tomorrow's return |
| `assert_future_does_not_change_the_past(strategy)` | Changes prices after a bar; returns before it must not change | Scores scaled by the whole history's mean and spread |
| `assert_no_edge_on_random_walks(strategy)` | Runs on 40 random walks; the mean return must be within 3 standard errors of 0 | A strategy that trades on tomorrow's winners |
| `assert_costs_only_cost(strategy_at_cost)` | Raises the cost; the return must not rise | A cost with the wrong sign |

```text
pass  honest signal: no look-ahead
FAIL  peeking signal: no look-ahead
      The signal looks ahead: its value at bar 75 changes when later prices are removed.
pass  honest strategy: the future does not change the past
FAIL  full-sample scaling: the future does not change the past
      Returns before bar 150 change when later prices change, first at bar 22: the strategy uses data it would not have had.
pass  honest strategy: no edge on random walks
FAIL  peeking strategy: no edge on random walks
      Mean return 1.33e-02 on random walks is more than three standard errors (1.43e-05) from zero: the strategy finds an edge where none can exist.
pass  honest costs: costs only cost
FAIL  rebate bug: costs only cost
      Raising costs from 0.0 to 5.0 bps raised returns.
```

The full-sample scaling bug is the subtle one. Scaling by the mean and spread of the whole history
looks like ordinary normalization. A trader on the first day could not have known those numbers,
so the test catches it.

Two points from writing the script:

- **Run the random-walk check at zero cost.** On a random walk, costs make a strategy's mean
  return negative, and the check reports that as an edge, which it is: a reliable negative one.
- **`run_backtest` refuses missing weights** and says to give 0 for no position. A strategy that
  leaves NaN where it holds nothing is told so at once, not given a silent zero.

In a project, each check is one line in a pytest test:

```python
from quant_toolbox.testing import assert_no_look_ahead


def test_my_signal_does_not_look_ahead() -> None:
    assert_no_look_ahead(my_signal)
```

## 6. Reports as data

**The situation.** It is the end of the quarter. The board wants the flagship's tear sheet, the
book's risk report, and a short memo on the proposed change, in the firm's house style.

```bash
uv run python examples/toolbox-tutorial/6_reports.py
```

A report is a `Document`: a title, an as-of date, sources, and a list of blocks (tables, charts,
text, callouts, and groups of them). The numbers are in the blocks, so the same document can be
written to every format. `write_report` chooses the format from the file name:

```python
house = ReportOptions.load(EXAMPLES / "brand" / "report.toml")  # colours, font, logo
sheet = tear_sheet(
    fund.dates,
    fund.column("flagship"),
    252,
    name="Harwick Vale Flagship",
    benchmark=fund.column("benchmark"),
    benchmark_name="60/40 benchmark",
)
write_report(sheet, out / "tear_sheet.html", options=house)
write_report(sheet, out / "tear_sheet.pdf", options=house)
write_report(sheet, out / "tear_sheet.json")  # the data; options do not change it
```

There are three ready-made reports, and each is built from sections that you can choose and
reorder with `sections=(...)`:

- `tear_sheet`: the investor one-pager.
- `factsheet`: the monthly factsheet, with facts, holdings, and a breakdown by group.
- `risk_report`: exposure, tail risk, contributions, stress, liquidity, factors, and correlation.

**A report of your own** is a `Document` of the blocks you want. Each section of the ready-made
reports is also a function of its own. The memo puts its interpretation in a callout, labelled as
interpretation, above the computed tables:

```python
Document(
    "Proposal: six points from us_tech to trend",
    as_of=assets.dates[-1],
    sources=("book_assets.csv", "book_weights.csv"),
    blocks=[
        CalloutBlock("Interpretation", [...], level="info"),
        equity_curve(assets.dates, {"Today": ..., "Proposed": ...}),
        GroupBlock(
            "Risk today and proposed",
            [
                contribution_table(now, top=5, title="Today"),
                contribution_table(after, top=5, title="Proposed"),
            ],
            arrange="columns",
        ),
        stress_table(historical_stress(...), title="Proposed book in past crises"),
        TextBlock("Not modelled", ["Trading costs of the change, and the sleeves' own fees."]),
    ],
)
```

**A deck is the same document** with `layout="slides"`: a title slide, then one 16:9 slide per
block or group.

```python
deck = dataclasses.replace(house, layout="slides")
write_report(memo, out / "memo_deck.pdf", options=deck)
```

```text
wrote tear_sheet.html, tear_sheet.pdf, tear_sheet.json
wrote factsheet.html
wrote risk_report.html, risk_report.xlsx
wrote memo.html, memo.md, memo_deck.html, memo_deck.pdf
tear sheet sections: Headline metrics, Returns by horizon, Against 60/40 benchmark, Monthly returns, Deepest drawdowns, Distribution and Sharpe confidence, Growth of 1, Drawdown from peak, Rolling one-year Sharpe, Data notes and conventions
```

Open `toolbox-tutorial-out/tear_sheet.html` and `memo_deck.html` in a browser, and `memo.md` in
an editor. Each HTML report is one file, with the charts and the logo inside it, so it can be sent
by email as it is.

**Try this.**

- `write_report(document, "out/fund.qmd", options=house)` writes Quarto Markdown, so that a
  firm's own Quarto install can render it as Typst PDF or a reveal.js deck.
- `write_report(..., charts="interactive")` draws the charts with plotly (the `interactive`
  extra).
- Change `accent` in a copy of the `report.toml` and rerun: every report follows.

## 7. A nightly job

**The situation.** Everything above, every night, with nobody watching. The job has to check the
data before it computes, keep each run's output where it cannot be overwritten, record what it
ran on, tell people when something is wrong, and say so if it fails or never runs.

```bash
uv run python examples/toolbox-tutorial/7_nightly_job.py
```

The job's business date is 2025-12-05, a week after the file's last row, so the vendor's file is
late. The job runs in four steps:

```python
with notifier.guard("nightly flagship", heartbeat=beat):  # a critical notice if it raises
    run = new_run_folder(out / "runs", run_name("flagship"))  # never reused
    checks = run_checks(Subject("flagship", ..., as_of=AS_OF, periods_per_year=252))
    notifier.notify(checks.to_notice(source="nightly flagship", link=str(run)))
    sheet.blocks.insert(0, quality_block(checks))  # the warning goes above the numbers
    write_json(
        run / "results.json",
        {
            "analysis": ...,
            "quality": ...,
            "provenance": provenance(
                version=quant_toolbox.__version__, where=..., fingerprints={"flagship.csv": ...}
            ),
        },
    )
```

```text
[ERROR] Data quality: 2 problem(s) in flagship

2 finding(s) from 15 checks.

error late: flagship's last value is 2025-11-28, 5 daily period(s) before the as-of date 2025-12-05.
error late: benchmark's last value is 2025-11-28, 5 daily period(s) before the as-of date 2025-12-05.
files: ['results.json', 'tear_sheet.html']
notices in the outbox: 1
overdue: no, the job ran
the job failed and raised TableError; a critical notice went out
```

- **The notice went to two channels:** the log, printed above, and a JSON-lines outbox file. The
  library also ships an SMTP email channel. A Slack, Teams, or Discord channel is a short class
  that a firm writes and owns, and `assert_channel_contract` tests it. The
  [toolbox README](../../../packages/quant-toolbox/README.md#notices) has examples.
- **`results.json` records the run:** the full analysis, the quality findings, the sha256 of the
  input, and the code's version (the package and `git describe`). Anyone can later tell what a
  figure was computed from.
- **Run the job a second time.** It gets a new folder, and nothing is printed for the late file:
  the same problem within six hours is muted (`mute_repeats_for`). A new problem would be sent at
  once.
- **The last line is a failure:** the job reads the manager's raw file, which chapter 1 showed is
  refused. `guard` sends a critical notice and raises again, so the scheduler sees the failure too.
- **`overdue` is the check for a job that never runs.** It reads the heartbeat file and alerts when
  the last good run is older than a day. It runs from a separate schedule, because a job that has
  stopped cannot report itself.

## 8. Data quality on pandas, in a notebook

**The situation.** A data scientist at Harwick Vale gets a year of three sleeves' returns as a
pandas DataFrame and wants to know, in a notebook, whether it can be trusted, and to fix what can
be fixed safely. Chapter 1's checks work on numpy arrays. New in 1.1, `quality.frame` (imported as
`qf`) does the same on a DataFrame, in three steps: look, check, fix.

```bash
uv run python examples/toolbox-tutorial/8_quality_frame.py
```

Or open [`8_quality_frame.py`](../../../examples/toolbox-tutorial/8_quality_frame.py) in VS Code or
Jupyter: it is written in `# %%` cells, so each step runs on its own and its result displays as a
table. The script plants five problems in a copy of the data: a day keyed in percent, a frozen
price, a hole, a date sent twice, and two rows out of order.

**Look.** `qf.explore` judges nothing and changes nothing. It is `describe()` and `info()` with
what they leave out: missing cells by date, repeated dates, and the dates' frequency.

```python
profile = qf.explore(sleeves, name="sleeves")
```

```text
sleeves: 263 rows x 3 columns, daily dates, not sorted, 1 repeated date(s), 1 missing value(s)
            values  missing      first       last      mean       min       max
us_large       263        0 2024-01-01 2024-12-31 -0.002191 -0.676000  0.025926
```

A minimum of -0.676 for US large caps, a 67.6% loss in a day, is the first thing an analyst would
notice. Nothing has said it is wrong yet.

**Check.** `qf.check` runs the same checks as chapter 1, through the same engine, so a notebook
and the nightly job find the same things. The findings are a DataFrame you can filter, and
`report.mask` is a boolean DataFrame of the flagged cells:

```python
report = qf.check(sleeves, periods_per_year=252)
report.findings  # check, severity, column, dates, count, message
report.style(sleeves)  # in a notebook: the table, with the flagged cells coloured
```

```text
6 findings from 14 checks
0  duplicate_dates  error                1      sleeves has 1 date(s) on more than one row, the firs
1  unordered_dates  error                1      sleeves's dates run backwards 1 time(s), first at 20
2  missing_values   warning  treasuries  1      treasuries has 1 missing value(s) between its first
3  stale_values     warning  gold        6      gold has 6 zero returns in a row, from 2024-05-20; c
4  outliers         warning  us_large    1      us_large has 1 value(s) more than 10 median absolute
5  split_like       warning  us_large    1      us_large on 2024-02-26: -67.6%, the size of an unadj
```

All five planted problems are found, with dates. The day keyed in percent is found twice: as an
outlier, and as `split_like`, since -67.6% is the size of an unadjusted 3-for-1 split. Only the
corporate actions can tell the two apart, so both are named. **Your own check is a plain function** that
returns a boolean frame of the same shape, True where a value is suspect. Its findings land in the
same table:

```python
def big_moves(frame):
    return frame.abs() > 0.2


qf.check(sleeves, big_moves)
```

```text
0  big_moves  us_large  [2024-02-26]  1 value flagged by big_moves
```

A pandera schema is passed the same way, as `qf.check(sleeves, schema)`.

**Fix.** `qf.fix` returns a new frame and a table of every cell it changed. The original is never
touched. Each fix has a class, and the class decides whether it runs:

| Class | Fixes | Runs |
| --- | --- | --- |
| structural | `sort_dates`, `drop_repeated_rows` | Always: they follow from the table's shape alone |
| semantic | `percent_to_decimal`, `flip_sign`, `scale` | Only with `allow=("semantic",)`: they change what a number means |
| lossy | `ffill`, `clip`, `drop_flagged_rows` | Only with `allow=("lossy",)`: they invent or remove information |

```python
tidy = qf.fix(sleeves, "sort_dates", "drop_repeated_rows")
typo = qf.check(tidy.frame, "outliers")
units = qf.fix(tidy.frame, "percent_to_decimal", on=typo, allow=("semantic",))
qf.fix(units.frame, "ffill", on=qf.check(units.frame, "missing_values"))
```

```text
('sort_dates', 'drop_repeated_rows'): 2 rows moved, 1 dropped
original still has 263 rows; the fixed frame has 262
0  percent_to_decimal 2024-02-26  us_large  -0.676 -0.00676    False
refused: ffill is a lossy fix, off until allowed; pass allow=('lossy',) to run it.
```

- **`on=` aims a fix.** Given the outlier check's report, `percent_to_decimal` changes the one
  flagged cell, not the column.
- **The refusal is the point.** Filling a missing *return* with yesterday's return invents a
  return. `ffill` is right for a missing price, so it exists, but a person has to ask for it.
- **What is left is for a person:**

```text
after: 2 findings
0  missing_values  treasuries   treasuries has 1 missing value(s) between its first and last value, the first on 2024-07-29.
1    stale_values        gold  gold has 6 zero returns in a row, from 2024-05-20; check whether prices were carried forward.
```

The hole and the frozen price have no safe automatic fix. The right one is a corrected file from
the source, and the findings say exactly what to ask for.

**Try this.**

- `qf.check(sleeves, "outliers", outlier_mads=5)` lowers the threshold; any `QualityConfig` field is
  a keyword, and a misspelt one is refused with the list of the accepted ones.
- `units.changes` is a DataFrame: `units.changes.to_csv("changes.csv")` keeps the record next to
  the data.
- On prices, `qf.fix(prices, "ffill", on=report, limit=2, allow=("lossy",))` fills at most two
  missing days in a row, and lists each one.
- Still to come before 1.1 ships: `qf.Rules`, which saves the checks and fixes you chose as a TOML
  file, and `qf.run`, which runs that file in the nightly job of chapter 7.

## 9. Two sources for the same figures, in a notebook

**The situation.** A risk team takes a fund's returns from its own books and from a second vendor.
The vendor sends them in long form, one row per date and security, under other ids. Each night the
question is whether the two agree and, if not, why. `qf.compare` (imported as `qf`) aligns the two sources, names the systematic differences before it counts any cell, and returns a
`Comparison`.

```bash
uv run python examples/toolbox-tutorial/9_compare.py
```

Or open [`9_compare.py`](../../../examples/toolbox-tutorial/9_compare.py) in VS Code or Jupyter: it
is written in `# %%` cells too. The script plants three differences and nothing else: the vendor
reports `us_large` in percent, `europe` one day late, and `treasuries` wrong on three dates.

**Look.** `qf.shape` says what a frame is before anything is compared, so a long file is read as
long, with its date, id, and value columns named:

```text
Shape(kind='long', date='date', id='security', values=('ret',), reason="dates in 'date', id 'security', and 1 value column(s): 'ret'")
```

**Compare.** `ids` renames the vendor's securities to ours on both sides, so the columns line up.
The headline counts the cells, and the causes are named before the breaks are counted:

```python
comparison = qf.compare(ours, vendor, value="ret", ids=ids)
print(comparison.headline())
print("\n".join(comparison.cause_lines()))
```

```text
117 of 360 cells agree; 2 causes; 243 breaks in 3 columns
Causes:
  'us_large': right is left x 100: percent against fractions (100% explained; named; normalize=True applies it)
  'europe': right lags left by 1 period: a close against the next morning's print? (100% explained; named; normalize=True applies it)
```

Two causes explain 240 of the 243 breaks. A scale that holds on every date is one cause, not 120
breaks, and a one-day lag is named as a lag rather than as a day's disagreement. The three real
breaks in `treasuries` are the only ones left once the causes are set aside.

**Normalize.** `normalize=True` applies only the scale and lag causes that explain at least 95% of a
column's cells (and zeros a vendor writes for blanks), to the vendor's side, and compares again.
Offsets, restatements, and renames are named and never applied:

```python
normalized = qf.compare(ours, vendor, value="ret", ids=ids, normalize=True)
```

```text
354 of 357 cells agree; 2 causes; 3 breaks in 1 column
  'us_large': right is left x 100: percent against fractions (100% explained; applied)
  'europe': right lags left by 1 period: a close against the next morning's print? (100% explained; applied)
The breaks left, worst first:
2024-02-12 treasuries  0.000633  0.020633  0.02 31.580057        differ
2024-03-26 treasuries  0.002237  0.022237  0.02  8.940800        differ
2024-05-06 treasuries -0.002767  0.017233  0.02  7.227134        differ
```

The comparison has 357 cells, not 360: normalize moves the vendor's values back one date, so the
last date has no vendor value to take, and `compare` leaves it out with a note in the structure
rather than count it as a break. The three in `treasuries` are the real breaks to take to the
vendor.

**Save the settings.** A nightly job must compare the same way the notebook did. `Rules` keeps the
settings as a `[compare]` table, with the same save and read as the checks in chapter 7:

```python
rules = qf.Rules().compare(ids=ids, atol=1e-6, rtol=0.0, dates="exact")
rules.to_toml(OUT / "vendor.toml")
nightly = qf.compare(
    ours, vendor, value="ret", **qf.Rules.from_toml(OUT / "vendor.toml").compare_options()
)
```

```text
[compare]
ids = { "europe.vd" = "europe", "treasuries.vd" = "treasuries", "us_large.vd" = "us_large" }
atol = 1e-06
rtol = 0.0
dates = "exact"
read back equal: True
117 of 360 cells agree; 2 causes; 243 breaks in 3 columns
```

`run` does not apply `[compare]`, and it refuses a rules file that has one, so a job cannot quietly
skip the comparison. `compare_options` gives the settings to `qf.compare`. An `ids` function is named
in the file and passed at run time, as a firm's checks are.

**Notify.** `to_notice` turns the comparison into a notice for the team. Its key changes only when
the causes or the breaking columns change, so the job alerts once per new problem, not once per run:

```python
notice = nightly.to_notice(name="vendor-feed", source="nightly job")
```

```text
Comparison of vendor-feed: 2 cause(s), 3 column(s) with breaks
  breaks in us_large: 120 cell(s) differ or are blank
  breaks in europe: 120 cell(s) differ or are blank
  breaks in treasuries: 3 cell(s) differ or are blank
  cause scale: right is left x 100: percent against fractions
  cause lag: right lags left by 1 period: a close against the next morning's print?
```

The breaking columns come first, then each cause once, however many columns it is found in.

**Try this.**

- `comparison.style()` in a notebook colours each breaking cell, with the vendor's value in a tooltip.
- `qf.compare(ours, vendor, value="ret", dates="period")` matches a month-start date to a month-end
  one, when the vendor dates its months differently.
- `Rules().compare(atol={"treasuries": 0.03})` tolerates a difference in one column only; a mapping
  of column to tolerance is saved in the same `[compare]` table.

## 10. A strategy as a rule, checked

**The situation.** Harwick Vale's research desk wants a trend rule that a risk officer can read and
a test can hold to account: no weight from later data, no book past its limits, and no held asset
after its prices stop. The rule is a few lines. The protocol supplies the rest.

```bash
uv run python examples/toolbox-tutorial/10_strategies.py
```

[`10_strategies.py`](../../../examples/toolbox-tutorial/10_strategies.py) does these things, and it
writes no files.

**Write the rule.** A rule takes the `History` up to the bar it is called on. Its `returns` end at
that bar, so the rule cannot read a later one.

```python
def trend_filter(history: History, *, lookback: int = 40) -> FloatArray:
    window = history.returns[-lookback:]
    trailing = np.prod(1.0 + window, axis=0) - 1.0
    ...
```

**Wrap it.** A `Strategy` states the name, version, parameters, warmup, limits, and convention. Its
`spec_hash` identifies the rule and its parameters, so a result can say exactly what produced it.

**Check it.** `assert_strategy_contract` runs the bias checks, then the protocol: the rule is
deterministic, the weights are finite, the limits hold, and a delisted asset is held at 0.

```text
contract: passed
```

**Run it.** `walk_forward` calls the rule at each bar from the warmup on, holds the weights until the
next, and backtests them with a one-bar lag and costs. `target_weights` gives the weights the rule
says today, and refuses a history shorter than its warmup.

```text
returns: 500 bars, 4 assets
strategy: trend_filter 1.0.0, spec hash 0ccd56eb1c6c
decisions: 460 bars, the first at bar 40
net return over the run: -0.47%
warnings: none
weights today:
  credit        50.0%
refused: strategy 'trend_filter' needs at least 41 bars (its warmup is 40) to give target weights; got 30.
```

**Cap a sector by name.** A limit can name each asset's sector by the name the data uses. The contract
checks it on those names: with no `assets=`, its random walks are named by the keys of `groups`, so the
cap is checked on the data's names, not on `asset0`. A cap keyed by names the data does not carry is
refused by the contract, naming the asset with no group, before any walk-forward runs.

```text
sector cap: contract passed, checked on the asset names
sector cap: 460 decisions, net return -0.37%
refused: level 1 (mechanics), limits: strategy 'misnamed_sector_trend' breaks the protocol on the prices: bar 40: asset 'us_large' has no group, but group_max is set, so it is refused. This walk delists asset 0 from bar 165: a delisted asset must be held at 0.
```

**Catch a leak.** A rule cannot read past its bar: `History` holds copies of the bars up to it. A leak
comes from data prepared outside the rule, so the last part builds a signal panel from all the prices at
once, where the row for bar b holds bar b + 1's return, and passes it in as `extra`. Give the contract
the builder (`assert_strategy_contract(PEEKING, extra=next_bar_signal)`): it rebuilds the panel from
every price panel it tries, sees the weights move when later closes change, and refuses the rule.

```text
refused: level 1 (mechanics), look-ahead: strategy 'peeking_trend' decides differently at bar 1 when the closes after bar 1 change: its weights read a price it would not have had.
```

## What it does not do

Be exact about the limits:

- **It does not trade or forecast.** A backtest is a simulation, it says so, and its costs are the
  ones you give it.
- **It models no fees, financing, borrow costs, or market impact** beyond the per-trade cost you
  set, and it does not compute private-market IRR.
- **A clean result is not a correct one.** The checks find the common mistakes, not all of them.
  The conventions are stated so that a person can judge whether they fit.
- **The data here is generated.** The figures show what the library computes, not how any real
  strategy performs.

## Going further

| You want | Look at |
| --- | --- |
| The whole public API, with signatures | [`tests/api.lock.json`](../../../packages/quant-toolbox/tests/api.lock.json) and the [product page](../../products/quant-toolbox.md) |
| pandas in and out | `quant_toolbox.data.frames.to_pandas` and `from_pandas` (the `pandas` extra) |
| Read from SQL or Excel | `quant_toolbox.data.sql` (the `sql` extra) and `quant_toolbox.data.excel.read_workbook` |
| Exchange calendars and holidays | `data.as_calendar`, `joint`, `either`, and `align_to_calendar` |
| A firm's pandera schema as a check | `qf.check(frame, schema)`, or `quant_toolbox.quality.pandera.schema_check` for the numpy checks (the `pandera` extra) |
| Restated figures, as known on a date | `data.model.as_of` and `quality.check_restatements` |
| Configuration files read into a dataclass, with every mistake named | `data.load_config` |
| These figures from an AI client | [the analytics tutorials](../analytics/README.md), which call the same functions through MCP tools |
| Your own functions as tools | [the leadership tutorial, Lab 5](../../tutorial.md#lab-5-make-it-usable-by-an-ai-client) |

Chapters 1 to 7 were run end to end on Quant Toolbox 1.0.3 on 2026-12-06, and chapter 8 on main
before 1.1 on 2026-12-10. Chapter 8 needs a clone at main (or 1.1, once tagged): 1.0.4 has
`qf.explore` but not `qf.check` or `qf.fix`. Chapter 9 needs `qf.compare` and `Rules.compare`, which
the compare plan's step C4 adds; it was run on that branch on 2026-12-13. Chapter 10 needs
the strategy protocol, which the 1.0.9 plan's step S1 added to Quant Toolbox; it was run on that branch on 2026-12-15, and its sector-cap section is checked the same way. From 1.1.0 the protocol is Quant Strategies' (`quant_strategies`), so the chapter imports it from there and needs `quant-agent-os`, not Quant Toolbox alone.
`tests/integration/test_toolbox_tutorial.py` runs each script and checks that every line of output
quoted here is still printed.
