# 3. Two managers, one sleeve

**The situation.** The allocation committee meets on Thursday to fill a 5% sleeve. Two managers
are on the shortlist:

- **Orrin Volatility Partners** sells index options. It reports a Sharpe ratio near 2 over two and
  a half years, and its pitch book says *consistent*.
- **Calder Systematic** is a trend follower, with ten years of returns, cleaned in
  [tutorial 2](2-the-managers-file.md). Its Sharpe ratio is about 0.5.

On the headline number, Orrin wins easily. The committee needs to know which record it can trust,
and which manager would actually diversify the flagship.

**What you will see.** The statistics that separate a good record from a short lucky one: the
standard error of a Sharpe ratio, the probabilistic Sharpe ratio, the minimum track record, the
skew and fat tails, and the correlation with the fund's own returns. All of it comes from one
question.

**Before you start:** do [the setup](README.md#setup-once-about-10-minutes) and
[tutorial 2](2-the-managers-file.md), which adds the `calder` dataset.

## Step 1: The question

In Claude Code:

> The allocation committee meets Thursday. We're choosing between two managers for a 5% sleeve:
> Orrin (orrin_returns) and Calder (calder). Orrin's Sharpe looks far better. Which one has the
> more trustworthy track record, and which one actually diversifies our flagship? Be specific about
> what the numbers can and cannot tell us.

In our run, the client called `analyze_performance` three times: each manager against
`flagship_monthly` as the benchmark, then the flagship's months alone. Its answer opened with a
table like this one:

| | Orrin | Calder | Flagship |
| --- | --- | --- | --- |
| Months used | 30 | 94 (those shared with the flagship) | 95 |
| Sharpe ratio | 1.96 | 0.61 | 0.83 |
| Sharpe standard error | 1.39 | 0.36 | 0.39 |
| Max drawdown | -7.10% | -25.05% | -23.58% |
| Skew, excess kurtosis | -4.20, 18.92 | -0.06, -0.63 | -0.56, 0.87 |
| Probabilistic Sharpe ratio | 0.921 | 0.953 | 0.984 |
| Minimum track record, months | 41 | 91 | 56 |
| Correlation, beta to the flagship | 0.10, 0.06 | -0.02, -0.02 | |

Here is the rest of that run's answer, abridged:

> **Orrin's history is too short to support the Sharpe.** The track record is 30 months, and the
> metric's own minimum is about 41. The Sharpe standard error is 1.39, which is large next to a
> Sharpe of 1.96. […] The hit rate is 93%, the best month is +1.98%, and the worst is -7.10%.
> That looks like many small gains with one large loss, which can be a short-volatility or carry
> profile. This is my reading of the shape, not something the data proves. […]
> **Calder's record is long enough, but only just.** Its 94 usable months clear the 91-month
> minimum. […] One month is missing, and the tool dropped it without filling anything in. Ask Calder
> for that month before Thursday. […]
> **Recommendation:** Calder is the stronger choice for a Thursday decision. It earns its place on
> diversification, not return. Orrin looks better only because the sample is short, and its tail
> shape argues for a watch-list rather than an allocation.

The figures are the tool's. The reading of Orrin's shape, and the recommendation, are the model's.
It said which was which.

## Step 2: Understand why

These are the ideas to take into the committee room. The figures are the ones above.

- **A Sharpe ratio is an estimate, and its error depends on the shape of the returns.** Orrin's
  returns have a skew of -4.2 and an excess kurtosis of 18.9, so its Sharpe standard error is 1.39.
  That is four times Calder's 0.36, on a third of the history. With the same mean and volatility,
  a strategy that earns a little most months and loses a lot rarely is far less certain than one
  whose gains and losses are symmetric.
- **The probabilistic Sharpe ratio asks how likely it is that the true Sharpe is above zero.** It
  allows for the skew and fat tails. Orrin's 0.921 is under the usual 95%, despite the higher
  Sharpe. Calder's 0.953 is just over it.
- **The minimum track record turns that into time.** Orrin needs 41 months to reach 95% and has
  30. Calder needs 91 of its 94 months shared with the flagship, and 117 of its 118 on its whole
  history: either way, only just. Ask for the minimum track record
  whenever a manager's pitch leads with its Sharpe ratio.
- **The sample may not contain the risk.** Orrin's worst month, -7.10% (August 2024 in its file),
  is its only large loss in 30 months. The statistics measure the history that exists; a strategy that sells
  insurance can look safe until the event it insures. The client said this unprompted. Your
  committee should hear it too.
- **Diversification is measured against your fund, not against an index.** Both managers have
  correlations near zero with the flagship. Calder's rests on 94 months and Orrin's on 30, so
  Orrin's is far less certain.

## Step 3: Check it with no model

```bash
walkthrough managers
```

```text
> analyze_performance(returns=orrin_returns.orrin)
  orrin_returns.orrin: 30 monthly returns
  Annualized return        11.94%
  Annualized volatility     5.88%
  Sharpe ratio               1.96
  Max drawdown             -7.10%
  Skewness                  -4.20
  Excess kurtosis           18.92
  Worst period             -7.10%
  Probabilistic Sharpe      0.921
  Min track record          41 monthly periods (3.4 years) for 95%
  Warnings: none
  Data versions: orrin_returns e8d820f41812

> analyze_performance(returns=calder.calder)
  calder.calder: 118 monthly returns
  Annualized return         6.15%
  Annualized volatility    12.59%
  Sharpe ratio               0.54
  Max drawdown            -25.05%
  Skewness                  -0.14
  Excess kurtosis           -0.14
  Worst period            -10.43%
  Probabilistic Sharpe      0.951
  Min track record         117 monthly periods (9.8 years) for 95%
  Warnings: Left out 1 rows where calder.calder is missing; nothing was filled in.
  Data versions: calder c98af20e1482

> analyze_performance(returns=orrin_returns.orrin, benchmark=flagship_monthly.flagship)
  30 months: Sharpe 1.96 (standard error 1.39), max drawdown -7.10%, skew -4.20, excess kurtosis 18.92
  Probabilistic Sharpe 0.921, minimum track record 41 months
  Against the flagship: correlation 0.10, beta 0.06, down capture -0.18
  Warnings: Aligned on 30 shared dates; left out 65 rows of 'flagship_monthly'.

> analyze_performance(returns=calder.calder, benchmark=flagship_monthly.flagship)
  94 months: Sharpe 0.61 (standard error 0.36), max drawdown -25.05%, skew -0.06, excess kurtosis -0.63
  Probabilistic Sharpe 0.953, minimum track record 91 months
  Against the flagship: correlation -0.02, beta -0.02, down capture -0.26
  Warnings: Aligned on 95 shared dates; left out 24 rows of 'calder'.; Left out 1 rows where calder.calder is missing; nothing was filled in.

> analyze_performance(returns=flagship_monthly.flagship)
  95 months: Sharpe 0.83 (standard error 0.39), max drawdown -23.58%, skew -0.56, excess kurtosis 0.87
  Probabilistic Sharpe 0.984, minimum track record 56 months
  Volatility 13.53%
```

`walkthrough` makes five calls where the client made three. The first two, which the client did
not make, use each manager's whole history. The next two use only the months each
manager shares with the flagship, which is what the client compared, so the table in step 1 is
these blocks. Calder's Sharpe ratio is 0.54 over its ten years and 0.61 over the 94 months it
shares with the flagship. Each result says how many periods it used, and the alignment is a
warning in the output. When two analysts disagree on a figure, the window is the first thing to
check.

## Try this

| Ask | What you should see |
| --- | --- |
| "Show each manager on its own full history, not just the months it shares with the flagship." | The figures in the first two blocks above, with Calder's 118 months |
| "Which months did the tool leave out, and why?" | The warnings in the blocks above: 65 of the flagship's months before Orrin started, 24 of Calder's before the flagship's, and Calder's missing month |
| "What would a 5% sleeve of each do to the flagship's volatility?" | No tool combines a fund with a manager here. A good answer says what it would need, such as a combined series added as a dataset, rather than estimating it |

> **What this shows:** the question a committee should ask, *is this record long enough to
> trust?*, has a quantitative answer, and here it takes one question. The tool computes the
> statistics, and the client explains them and flags the risk the data cannot show. A manager's
> headline Sharpe ratio is one number among many. This view shows the whole picture.

Next: [4. What really drives our risk](4-what-drives-risk.md).
