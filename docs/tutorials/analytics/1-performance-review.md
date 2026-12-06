# 1. Monday performance review

**The situation.** It is Monday at Harwick Vale Capital, a fictional multi-asset fund. Before the
weekly meeting, the CIO wants to know how the flagship fund has done against its 60/40 benchmark
since 2018, and whether its edge is skill or a lucky run. In many funds an analyst pulls the
returns into a spreadsheet, and each person who does it gets a slightly different Sharpe ratio,
because nobody wrote down the convention.

**What you will see.** One question gets a full performance review computed from the fund's file:
the benchmark comparison, the shape of the returns, and how far to trust the Sharpe ratio. The
answer is checked against the same calls made with no model, and you see the record the call left.

**Before you start:** do [the setup](README.md#setup-once-about-10-minutes). You need Claude Code
running in `$DESK`, and a second terminal where you have run the `source` line from `env.sh`.

## Step 1: What can the client reach?

In Claude Code, ask:

> What datasets can you see, and what is in each?

Expect it to call `list_datasets`. It should list eight datasets: the flagship and its benchmark,
the book's sleeves, factors and weights, two managers' monthly returns, and a signal study. For
each, it gives the rows, dates, and columns. It sees names and shapes, not the values.

## Step 2: The question

> It's Monday. How did our flagship fund do against its benchmark over its whole history? Is the
> outperformance skill or luck — how much should I trust the Sharpe ratio?

Expect one call, with references rather than numbers:

```text
analyze_performance(returns={"dataset": "flagship", "column": "flagship"},
                    benchmark={"dataset": "flagship", "column": "benchmark"})
```

The answer should contain these figures. They are the tool's, so they are the same on every run:

| Figure | Value | What it means |
| --- | --- | --- |
| Annualized return | 10.48% | Geometric, over 2,064 daily returns from 2018-01-02 to 2025-11-28 |
| Annualized volatility | 10.30% | Sample standard deviation times √252 |
| Sharpe ratio | 1.02 | At a 0% risk-free rate, the default |
| Max drawdown | -24.24% | Peak to trough, through the COVID crash |
| Alpha, beta | 2.76%, 1.02 | The fund carries the benchmark's market risk and adds about 2.8% a year |
| Information ratio | 0.80 | Active return over tracking error (3.59%) |
| Up and down capture | 1.04 and 0.99 | It gains a little more than the benchmark on up days and loses slightly less on down days |
| Probabilistic Sharpe ratio | 0.998 | The probability that the true Sharpe ratio is above zero |
| Minimum track record | 669 days | The history needed for that probability to reach 95%. The fund has 2,064 days |

One run's answer, abridged:

> **Short answer:** the flagship beat its benchmark by about 2.9% a year. That is moderate evidence
> of skill, not proof. The Sharpe ratio of 1.02 is real, but it is imprecise. […]
> The standard error of the Sharpe is 0.35, using the Mertens (2002) formula, which adjusts for skew
> and kurtosis. A rough ±2 standard errors puts the true Sharpe somewhere from about 0.3 to 1.7.
> That interval is my own arithmetic, not a tool output. […]
> It assumes a 0% risk-free rate. Subtracting a realistic cash rate over 2018–2025 would lower it,
> so rerun it with the rate you prefer.

Two things to notice. The client separated what the tool computed from what it worked out
itself, as the skill tells it to. It also raised the risk-free rate without being asked.

## Step 3: Ask the follow-ups a CIO asks

> What did the benchmark return on its own? And what exactly is your Sharpe convention?

Expect a second `analyze_performance` call on the benchmark column: 7.42% a year, a Sharpe ratio of
0.80, and a maximum drawdown of -23.85%. The convention is quoted from the tool's output, not
recalled by the model: *mean excess over sample deviation, times sqrt(periods per year); the annual
risk-free rate is divided by periods per year.*

> Recompute the flagship's Sharpe with a 4% risk-free rate.

Expect the same call with `risk_free: 0.04`. The Sharpe ratio falls to 0.63.

> Explain the probabilistic Sharpe ratio and the minimum track record in two sentences I can say to
> the board.

This one needs no tool. It is the model explaining a statistic the tool computed. Expect
something like: *the probability that the fund's true Sharpe ratio is above zero, allowing for the
fat tails and skew in its returns; and how long a record you need before you can say that with 95%
confidence.* Tutorial 3 shows why these two figures matter when you choose a manager.

## Step 4: Check it with no model

In your second terminal:

```bash
walkthrough performance
```

```text
> analyze_performance(returns=flagship.flagship, benchmark=flagship.benchmark)
  flagship.flagship: 2064 daily returns
  Annualized return        10.48%
  Annualized volatility    10.30%
  Sharpe ratio               1.02
  Max drawdown            -24.24%
  Alpha (a year)            2.76%
  Beta                       1.02
  Information ratio          0.80
  Up capture                 1.04
  Down capture               0.99
  Skewness                  -0.19
  Excess kurtosis            1.11
  Worst period             -3.02%
  Probabilistic Sharpe      0.998
  Min track record         669 daily periods (2.7 years) for 95%
  Warnings: none
  Data versions: flagship 4378f0117b74

> analyze_performance(returns=flagship.benchmark)
  Benchmark alone: return 7.42%, Sharpe 0.80, max drawdown -23.85%
  Conventions: sharpe_ratio = mean excess over sample deviation, times sqrt(periods per year); the annual risk-free rate is divided by periods per year

> analyze_performance(returns=flagship.flagship, risk_free=0.04)
  Sharpe ratio at a 4% risk-free rate: 0.63
```

Every figure the client quoted should be here. If one differs, the model changed it, and the
record shows which is right.

## Step 5: The record

Every call is recorded, the client's calls and `walkthrough`'s alike:

```bash
qaos runs show
```

```text
...
a4d1915f2b64420b85bf77e6812ff7df  2026-12-06 15:27:33  mcp       -                 completed  -  analyze_performance
```

`mcp` rows are the client's calls and `sdk` rows are `walkthrough`'s. Show one by its id, the
first column of your own list:

```bash
qaos runs show RUN_ID     # one id from the list above
```

```text
Run a4d1915f2b64420b85bf77e6812ff7df (call, completed) by mcp: analyze_performance
Platform 1.0.3, registry 5973d18a7f97eb04, data {'dataset:flagship': '4378f0117b74e97b70540969ef2b139e73adb266bbede8a81b2b70c32dc59a1e'}.
  call 03df5cc0374045c6a01d49af6c8ea425  analyze_performance  ok  input 4960b452ff71909c  11.3 ms
```

It records the platform's version, a digest of the tools that were served, the fingerprint of
the exact file, and a hash of the input. Change one return in `flagship.csv`, add it again, and the
fingerprint changes. Your ids and times will differ.

## Try this

| Ask | What you should see |
| --- | --- |
| "Show the same review on the monthly series, flagship_monthly." | 95 monthly returns: a Sharpe ratio of 0.83 and volatility of 13.53%. Different sampling gives different figures, and the tool says which frequency it used |
| "What was the flagship's return year to date?" | The tool analyzes the whole series it is given and has no date window. A good answer says so and does not invent a figure. The year's return, 21.48% against the benchmark's 20.69%, is in tutorial 6's tear sheet |
| In Claude Desktop, ask the step 2 question | A client that supports MCP Apps can draw the result as a page with headline figures, groups of metrics, and the conventions. It has been tested by protocol tests and in a headless browser, but not yet in a real client, so check it before you show it |

> **What this shows:** the review a CIO wants on Monday morning takes one question and a few
> seconds. Every figure is computed by the fund's tools from the fund's file, with its convention
> stated, and is the same on every run. The client adds what a good analyst adds, such as the
> statistical confidence, the caveats, and the next question to ask. It labels its own arithmetic
> as its own. The record shows exactly which data and which code produced each figure.

Next: [2. The file from the manager](2-the-managers-file.md).
