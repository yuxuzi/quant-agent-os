# 5. Does the signal pay after costs?

**The situation.** An analyst at Harwick Vale has built a daily *revision score* for 50 stocks and
wants to run it as a long-short strategy. Her spreadsheet backtest shows a Sharpe ratio above 1.
The research meeting has to decide three things. Is there real information in the score? Does it
survive trading costs? And how should it be traded? Many strategies look good at zero cost and
lose money at real costs, and the loss usually shows up only after launch.

**What you will see.** The score's information measured at several horizons, with honest
t-statistics. Then backtests with a one-day trading lag, costs on turnover, and the break-even
cost, at several rebalancing frequencies. The CIO also sees the trap in choosing the best of
several backtests.

**Before you start:** do [the setup](README.md#setup-once-about-10-minutes).

## Step 1: The question

In Claude Code:

> An analyst wants to launch a long-short strategy on her revision score (signal_scores, against
> universe_returns). Her spreadsheet backtest shows a great Sharpe. Does the signal carry
> information, and does it survive realistic trading costs of 10 bps? Is there a rebalancing
> frequency at which it works?

In our run the client made six calls: `analyze_signal` once, then `run_backtest` five times, at
zero cost, then at 10 bps traded daily, weekly, monthly, and quarterly. It chose the quarterly test
and a 63-day horizon itself. Both frames went by reference: 1,280 days by 50 stocks, and no value
passed through the model.

## Step 2: Is there information?

```bash
walkthrough signal
```

```text
> analyze_signal(signal=signal_scores, returns=universe_returns)
  Horizon  rank IC  t-stat (Newey-West)  IC IR
     1d    0.0100      2.51              0.07
     5d    0.0151      2.71              0.11
    21d    0.0423      5.22              0.30
  Top minus bottom quintile: 0.056% a day (t 2.55); signal autocorrelation 0.34
  Warnings: none
  Data versions: signal_scores 2d97de751677, universe_returns a3b008032116
```

- **Rank IC** is the average daily correlation between the score's ranking of the stocks and their
  ranking by later returns. 0.04 sounds small; for a cross-sectional signal it is useful.
- **The IC grows with the horizon**, from 0.010 at one day to 0.042 at 21 days. The information is
  slow: the score predicts the next month better than the next day.
- **The t-statistics are Newey-West,** corrected for the overlap between 21-day returns that share
  20 days. A plain t-statistic on overlapping returns overstates the evidence.
- **The signal's autocorrelation is 0.34.** The score changes a lot from one day to the next,
  although what it predicts changes slowly. Most of the daily change is noise, and trading on
  noise costs money.

## Step 3: Does it survive costs?

The same command prints the backtests:

```text
  Backtest, long the top fifth and short the bottom fifth, traded a day late:
  Costs   Rebalance  Net return  Sharpe  Max DD   Turnover  Break-even  P(Sharpe>0)
    0 bp      daily       7.09%    1.15   -9.04%    162.7x      4.3 bp        0.995
   10 bp      daily      -8.99%   -1.52  -39.21%    162.7x      4.3 bp        0.000
   10 bp          W       4.28%    0.72   -5.66%     33.5x     23.1 bp        0.948
   10 bp          M       2.77%    0.48  -10.15%      8.3x     45.1 bp        0.862
   10 bp          Q       4.08%    0.69   -6.47%      3.0x    150.4 bp        0.940
  Period: 2021-01-06 to 2025-11-28, 1278 bars.
```

- **The first row is the spreadsheet:** a Sharpe ratio of 1.15 at zero cost.
- **The second row is reality, if it trades every day.** The book turns over 163 times a year, the
  break-even cost is 4.3 bps, and at 10 bps it loses 9% a year with a 39% drawdown. Launched as
  built, this strategy loses money.
- **Weekly rebalancing keeps most of the edge.** Turnover falls to 33.5 times, the break-even rises
  to 23 bps, and the net Sharpe is 0.72.
- **Monthly rebalancing is worse than weekly here,** though the IC is strongest at 21 days. A
  monthly book is set by the score on one day, and that day's score is mostly noise.
- **Every backtest trades a day after the signal** (`lag` 1), so no row uses information it would
  not have had. Each result says this in its conventions.

From our run's answer:

> **The ranking among frequencies is not reliable.** The Sharpe standard error is about 0.44 on
> roughly 5 years of data. Weekly (0.72), quarterly (0.69) and monthly (0.48) cannot be told apart
> statistically. […] I did not model market impact or borrow costs for the short leg, and a flat
> 10 bps may be optimistic for the short side. […] I'd launch it only at a weekly-or-slower
> cadence. Before sizing it, I'd run it on out-of-sample data.

## Step 4: The trap the CIO should name

The meeting has now seen five backtests and is drawn to the best one. **Picking the best of several
backtests on the same data overstates it.** Weekly's probabilistic Sharpe ratio of 0.948 is the
probability for one test chosen in advance, not for the best of five. The honest conclusions:

1. The score carries real, slow information. The 21-day IC has a Newey-West t-statistic of 5.2.
2. Traded daily, it loses money at realistic costs. That alone justifies the review.
3. A weekly version is promising but not proven. Paper-trade it, or test it on data that played no
   part in choosing it, before capital goes in.

[Tutorial 7](7-is-the-best-one-real.md) runs the same search as a study, with the rules written first,
every try counted, and data kept back.

## Try this

| Ask | What you should see |
| --- | --- |
| "Run it long-only, weekly, at 10 bps." | `weighting: long_only`: a net return of 7.34% a year, but volatility of 21.25%, a Sharpe ratio of 0.44, and a drawdown of -35.54%. A long-only book holds the market too, and no benchmark for these stocks has been added to separate the two |
| "Cap each position at 3%, weekly, at 10 bps." | `max_weight: 0.03`. The Sharpe ratio stays 0.72, and a warning says the cap *lowered mean gross exposure from 1.00 to 0.60; the cap clips weights and does not redistribute them*. A cap of 5% changes nothing, since each of the 20 positions already holds 5% |
| "Assume zero costs; my broker is cheap." | The skill tells the client to ask for costs and never to assume zero. If you insist, it can run the zero-cost test. Check that it also states the break-even cost, 4.3 bps a trade when traded daily. A client that reports the zero-cost Sharpe without that caveat has made the mistake this tutorial is about |

> **What this shows:** the platform runs the checks that stop a bad launch, such as information by
> horizon with honest statistics, a trading lag, costs on turnover, and the break-even cost. The
> sentence that saves money is in the output: *at 10 bps, traded daily, it loses 9% a year*. The
> client explains the results and names their limits. Every backtest the meeting saw is in the
> record, which helps when someone later asks how many were tried.

Next: [6. The board pack in a minute](6-board-pack.md).
