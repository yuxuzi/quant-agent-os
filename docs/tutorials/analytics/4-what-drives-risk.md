# 4. What really drives our risk

**The situation.** Harwick Vale's flagship holds ten sleeves: five equity sleeves with 55% of the
capital, and treasuries, credit, gold, and a trend sleeve with the other 45%. The investment team
calls it a balanced book. The risk committee asks the questions that matter. What drives the
risk? How would today's book have done in past crises? What would a change do, before anyone
trades? Answering usually means a request to the risk team and an answer days later.

**What you will see.** The book's risk split into each sleeve's contribution, factor exposures,
tail risk, and historical stress windows, from one question. Then a what-if on proposed weights,
answered before the meeting moves on.

**Before you start:** do [the setup](README.md#setup-once-about-10-minutes).

## Step 1: The question

In Claude Code:

> Risk committee question: our book is 55% equity sleeves and 45% everything else, so we think of
> it as balanced. Is it? What actually drives the risk of today's book (weights in book_weights),
> and how would it have done in past crises? Then show what happens if we move 6 points from
> us_tech into trend.

In our run the client made two calls. The first reads today's book, with every input passed by
reference:

```text
analyze_risk(portfolio_id="book_today",
             weights_ref={"dataset": "book_weights", "column": "weight"},
             asset_returns={"dataset": "book_assets"},
             factor_returns={"dataset": "book_factors", "columns": ["equity", "rates", "credit", "momentum"]})
```

The second uses the weights the client proposed: ten small numbers it typed itself, with the same
returns by reference. The answer opened with one line, then its tables:

> **Short answer: no, it isn't balanced in risk terms. It is balanced in capital only.** […]
> Equity sleeves are 55% of capital but about 93% of risk. us_tech alone carries 37.8% of the risk
> on 16% of the capital. […] The 45% "everything else" adds almost no risk. […] The equity factor
> explains 87.4% of variance.

## Step 2: Read the result

The figures, from `walkthrough risk`:

```text
> analyze_risk(portfolio_id='harwick-flagship', weights_ref=book_weights.weight, asset_returns=book_assets, factor_returns=book_factors)
  Volatility 10.11% a year; 95% one-day VaR -1.03%; expected shortfall -1.28%
  Effective positions 7.63; diversification ratio 1.38
  Sleeve        weight   share of risk
  us_tech       16.00%        37.79%
  us_large      20.00%        29.56%
  europe         8.00%        10.94%
  em             5.00%         8.00%
  japan          6.00%         6.87%
  hy_credit      8.00%         4.28%
  treasuries    17.00%         1.30%
  ig_credit     12.00%         1.14%
  gold           4.00%         0.38%
  trend          4.00%        -0.27%
  Factor exposures: equity 0.60, rates 0.24, credit 0.21, momentum 0.10
  Share of variance: equity 87.39%, rates 1.83%, credit 1.28%, momentum 0.59%, specific 8.90%
  Historical stress, these weights over each window:
    Volmageddon (Feb 2018)           -3.81%
    Q4 2018 selloff                 -12.81%
    COVID crash (2020)              -18.41%
    Rate shock (H1 2022)             -9.69%
    Regional banks (Mar 2023)         0.58%
    Yen carry unwind (Aug 2024)      -2.77%
  6 of 12 scenario windows are not covered by the dates.
  Warnings: none
  Data versions: book_weights 5214fb81ebd1, book_assets df28834b4b57, book_factors aaf0752c554e
```

How to read it:

- **Share of risk** is each sleeve's Euler contribution to volatility. The shares add up to 100%,
  so you can say "tech is 38% of our risk" and mean it. A negative share is a hedge: trend lowers
  the book's volatility.
- **Capital is not risk.** Treasuries and IG credit are 29% of the capital and 2.4% of the risk.
  They make the book look balanced without balancing its risk.
- **Factor exposures** are regression betas of the book on four factors. The **share of variance**
  splits the risk among them, and *specific* is what the factors do not explain. Here one factor,
  equity, is 87% of the book.
- **Historical stress** applies today's weights to each window's compounded sleeve returns. It
  answers *what would today's book have lost?* without assuming any model. The six windows before
  2018 are not in this history. The output says *6 of 12 scenario windows are not covered by the
  dates* instead of making them up.
- **VaR and expected shortfall** are per day, at 95%. The VaR adjusts for skew and fat tails
  (Cornish-Fisher).

## Step 3: The what-if

The second half of the question moved 6 points from `us_tech` to `trend`:

```bash
walkthrough what-if
```

| | Today | 6 points from tech to trend |
| --- | --- | --- |
| Volatility | 10.11% | 8.69% |
| 95% one-day VaR | -1.03% | -0.89% |
| Diversification ratio | 1.38 | 1.50 |
| us_tech share of risk | 37.79% | 26.36% |
| Equity share of variance | 87.39% | 87.00% |
| COVID crash | -18.41% | -15.94% |
| Q4 2018 selloff | -12.81% | -10.66% |
| Yen carry unwind | -2.77% | -2.87% |

From our run's answer:

> Risk falls by about 1.4 vol points. Crisis losses shrink in 5 of the 6 scenarios. […] **Equity
> still drives the book.** Its variance share barely moves (87.4% to 87.0%). The move trims the
> risk but doesn't change what drives it. us_large becomes the biggest contributor at 34.4%. […]
> **Trend's hedge benefit shrinks as it grows.** At 4% it contributed −0.3% of risk. At 10% it
> contributes +0.1%.

Check the model's count against the table. Losses shrink in four of the five windows where the
book lost money, and the yen carry unwind gets slightly worse. The answer's "5 of the 6" is loose,
though it went on to name the yen carry exception. This is why the figures to quote are the
tool's, and why `walkthrough` exists.

That is the useful finding for the committee: the trade lowers risk, but it does not change what
drives it. To change that, the committee has to look at `us_large` too. The next question writes
itself.

## Step 4: Keep going

Follow-ups worth asking in the meeting:

| Ask | What it does |
| --- | --- |
| "What weights would bring equity below 75% of the risk, keeping the bonds as they are? Try a few and show me." | The client proposes weights and checks each with `analyze_risk`. The tool computes, and the search is the model's, so check the final weights |
| "Which sleeves lowered the book's loss in the stress windows?" | The stress figures are for the whole book, not per sleeve, so a good answer says so, and can run the book with and without a sleeve to compare |
| "Is the 87% equity share stable, or a product of 2020?" | The tool uses the whole history. A good answer says that a window needs a dataset cut to it, which a person adds |

> **What this shows:** a book that is balanced in capital can be one bet in risk, and the
> committee sees it in numbers that add up: shares of risk, factor variance, and losses in real
> crisis windows. A what-if costs a question, not a ticket to the risk team. The client proposes,
> the tool computes, and every scenario the committee looked at is in the record with the
> weights it used.

Next: [5. Does the signal pay after costs?](5-does-the-signal-pay.md).
