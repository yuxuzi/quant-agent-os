# 7. Is the best backtest real?

**The situation.** Tutorial 5 ended with a trap. The research meeting saw five backtests of the
revision score, on all five years of data, and was drawn to the best one. Before any capital goes
in, the CIO asks for the test to be run properly: rules written down first, every attempt counted,
and some data kept back that nobody has looked at.

New in 1.1, a **study** does that. The person writes a contract before the search, the client
searches inside it, the server's **gate** decides whether the result counts, and a **holdout**
window opens once. The rule is: *the model proposes, code decides, the person approves.*

**What you will see.** A contract in eight lines. A call that tries to read the kept-back years,
refused. Four backtests counted from the record, not from what anyone remembers. A gate that says
"not proven" and why. A holdout opened once, then refused. And the record of tutorial 5 showing
that its five backtests had already looked at the kept-back years.

**Before you start:** do [the setup](README.md#setup-once-about-10-minutes). This tutorial uses a
fresh home of its own, for a reason step 6 shows.

## Step 1: Write the contract before looking

A study is a TOML file the person writes and owns. This one is
[`studies/revision-score.toml`](../../../examples/analytics-tutorials/studies/revision-score.toml):

```toml
study = "revision-score"
hypothesis = "The revision score ranks next month's returns; a long-short book on it pays after 10 bps."
signals = ["signal_scores"]
returns = "universe_returns"
cost_bps = 10
space = { rebalance = ["D", "W", "M", "Q"] }

[in_sample]
start = 2021-01-04
end = 2024-06-28

[holdout]
start = 2024-07-01
end = 2025-11-28
```

- **`in_sample`** is the only window the search may read: three and a half years.
- **`holdout`** is the last 17 months. No study call may read it. It opens once, by a person's
  command, for one chosen candidate.
- **`cost_bps`** is the cost the gate judges at. The gate also asks for a positive return at twice
  this cost.
- **`space`** records what you intend to try. It is shown in the report. A call outside it still
  counts: the record decides what was tried, not the plan.
- **What is not written is a default:** the gate wants 95% confidence in the Sharpe ratio, a
  probability of backtest overfitting below 0.2, and a trade at least one day after the signal.
  `qaos study new` refuses a contract with a mistake and names the field.

## Step 2: Register it in a fresh home

In a terminal, after the `source` line of the setup:

```bash
export QUANT_AGENT_OS_HOME="$QAOS_TUT/study-home"
export DESK="$QAOS_TUT/study-desk"
qaos data add "$DATA/signal_scores.csv" --units decimal
qaos data add "$DATA/universe_returns.csv" --units decimal
qaos study new "$REPO/examples/analytics-tutorials/studies/revision-score.toml"
```

```text
Registered study revision-score, contract sha256 16f3372076e420e7. Tag its calls with study="revision-score", start, and end inside 2021-01-04 to 2024-06-28.
```

The contract's hash goes into the run store. The contract cannot change: a changed contract is a
new study, with a new hash. Registering is a person's command; no AI client can call it.

To ask the questions in Claude Code, give the new desk the server and two skills, and start it
there:

```bash
mkdir -p "$DESK/.claude/skills"
cp -R "$REPO/skills/quant-analytics" "$REPO/skills/quant-strategy" "$DESK/.claude/skills/"
qaos connect claude --write --project "$DESK"
cd "$DESK" && claude
```

The `quant-strategy` skill teaches the client the study loop: tag each call, ask for the gate,
and leave the holdout to the person.

## Step 3: The search, counted

In Claude Code:

> I registered the study revision-score (qaos study new). Search it: is there a rebalancing
> frequency at which the long-short revision-score strategy (signal_scores against
> universe_returns) works at 10 bps? Then tell me whether the gate passes and whether I should
> open the holdout.

The same calls with no model, in a second terminal (with the two `export` lines of step 2):

```bash
walkthrough study
```

It first tries a backtest on the whole history, as tutorial 5 did. Inside a study, that is
refused:

```text
> run_backtest(signal=signal_scores, returns=universe_returns, weighting='long_short', cost_bps=10, study='revision-score', start='2021-01-04', end='2025-11-28')
  error: Study 'revision-score' reads only its in-sample window, 2021-01-04 to 2024-06-28; 2021-01-04 to 2025-11-28 is outside it.
```

Then the four rebalancing frequencies, in the in-sample window only:

```text
  Backtests in study revision-score, 2021-01-04 to 2024-06-28, at 10 bp:
  Rebalance  Net return  Sharpe  Max DD
      daily     -10.53%   -1.79  -34.16%
          W       4.29%    0.72   -5.66%
          M       4.73%    0.79   -7.15%
          Q       4.89%    0.83   -6.47%
```

Quarterly looks best. In tutorial 5 the meeting would have stopped here.

## Step 4: The gate decides

```text
> selection_report(study='revision-score')
  Gate: fail. Trials counted from the records: 4 (5 calls, 1 failed)
  Variance of the trials' Sharpe ratios: 1.66
  PBO: 0.92 (CSCV over 4 candidates on 908 shared bars, 12870 splits of 16 blocks.)
  Candidate     Rebalance  Sharpe  DSR    Passes  Fails
  c1b4e9ff2ac4          Q    0.83  0.159      no  dsr_at_bar, pbo_below_bar
  d989c264b199          M    0.79  0.143      no  dsr_at_bar, pbo_below_bar
  31a3c7284f50          W    0.72  0.114      no  dsr_at_bar, pbo_below_bar
  b4ae3dd1ff43      daily   -1.79  0.000      no  dsr_at_bar, positive_net_at_costs, positive_net_at_multiple, pbo_below_bar
  Study 'revision-score' counted 4 distinct trials from 5 calls, 1 of them failed.
  The probability of backtest overfitting is 0.92.
  No candidate passes the gate. The best by Sharpe ratio, c1b4e9ff2ac4 on 'signal_scores', fails: dsr_at_bar, pbo_below_bar.
  Its results are not distinguishable from luck at the contract's bars.
  The best candidate's Sharpe ratio would need about 3.9 years of data to pass the contract's bar.
  A study's report is research on simulated returns, not a recommendation to trade.
```

Read it from the top:

- **The trials are counted from the record,** not from the client's account of what it did. Five
  calls were tagged with the study. The refused one is listed but is not a trial. Each candidate
  is named by the hash of its exact arguments, so the same backtest run twice is one trial.
- **DSR, the deflated Sharpe ratio,** is the probability that the best Sharpe ratio beats what the
  best of *N* tries on pure noise would show. It needs *N*, the trials, and *V*, how spread out
  their Sharpe ratios are. A Sharpe ratio of 0.83 on three and a half years, as the best of four,
  gets 0.16 against a bar of 0.95. With one trial chosen in advance, the gate would use the
  probabilistic Sharpe ratio instead.
- **PBO, the probability of backtest overfitting,** cuts the in-sample bars into 16 blocks and
  tries every way of splitting them into two halves. In 92% of the splits, the frequency that
  looked best in one half was at or below the median in the other. Weekly, monthly, and quarterly
  are too close to tell apart: which one wins depends on which years you look at.
- **What passed:** each candidate traded at least a day after the signal, every call could be
  attributed, and nothing read the holdout. Quarterly stays positive at twice the cost.
- **"Fail" means not proven, not "bad".** At this Sharpe ratio, the quarterly candidate would need
  about 3.9 years of data to pass. The study has 3.5.

**Every try counts, even the ones you knew would fail.** The daily backtest was a known loser
from tutorial 5. Trying it again widened the spread of the Sharpe ratios to 1.66, and DSR then
expects more from the best of four by luck. In our run, the client tried only weekly, monthly, and
quarterly. Its gate also failed, but less badly: DSR 0.93 for quarterly, and PBO 0.997. The bar
errs strict on purpose; the [research notes](../../plans/agent-harness-research.md) explain why.

From our run's answer:

> **The gate fails, so don't open the holdout.** […] The gate is how the study decides whether a
> candidate has earned the holdout. Opening it now would spend your one out-of-sample test on a
> signal that is statistically indistinguishable from luck. […] I would not add trials such as
> other quantiles, lags or weightings just to push the Sharpe up. Each extra trial raises the
> deflated-Sharpe penalty, and the report would count them.

## Step 5: The holdout opens once

Suppose the committee decides to spend the holdout anyway, on the quarterly candidate, to see one
honest number. Only a person can do it, with the candidate's full hash from the report:

```bash
qaos study holdout revision-score --candidate c1b4e9ff2ac41e92f1ec6ee95c30e8549e0afac90251f4b420da1ce028085636 --by cio
```

```text
On the holdout of study 'revision-score' (2024-07-03 to 2025-11-28, 368 bars), the candidate's simulated Sharpe ratio is 0.68, net of the contract's costs. A study's report is research on simulated returns, not a recommendation to trade.
```

The receipt (who, when, which candidate) is written before any holdout data is read, so a crash
still spends it. Run the same command again:

```text
error: The holdout of study 'revision-score' was spent on … by cio, on candidate c1b4e9ff2ac4. It opens once.
```

A Sharpe ratio of 0.68 on 17 months that played no part in the choice is encouraging, and it is
one number. It does not undo the gate: the in-sample evidence was too short to separate skill from
luck, and 17 months more does not change that by much.

## Step 6: The record remembers what you saw

Why a fresh home? Go back to the tutorials' main home, where tutorial 5 ran, and register the same
contract there:

```bash
export QUANT_AGENT_OS_HOME="$QAOS_TUT/home"
qaos study new "$REPO/examples/analytics-tutorials/studies/revision-score.toml"
qaos study show revision-score
```

`study show` prints the contract, the gate, and the holdout as JSON. Its holdout part says:

```text
"statement": "6 calls through this server read the holdout window before it was opened (checked from …"
```

and its `failed_checks` include `holdout_unread_before_receipt`. Tutorial 5's backtests read all
five years, so the "kept-back" months were seen before the study existed. The gate cannot pass in
this home, whatever the search finds. The count depends on what your client did in tutorial 5;
with `walkthrough signal` alone it is 6. Untagged calls on the study's signal and returns count as
trials too, so registering a study after the search does not hide the search.

## What it can and cannot see

Be exact about this, because a careful audience will ask:

- **It counts calls made through this server, in this run store.** A notebook, a shell command, or
  another tool that reads the same file is not seen. The report's `scope` says so, every time.
- **The holdout is closed to the server's tools, not to your disk.** A firm that needs real
  isolation runs studies on its team server, with holdout data the researcher's machine cannot
  read. The contract's `operator_statement` records that, and the report shows it as a statement,
  not a measurement.
- **DSR and PBO measure the selection, not leakage.** Leakage is stopped by structure: the
  window, the minimum lag, and the record of the dates each call read.
- **The gate's bars are assumptions,** written in the contract where everyone can see them.

## Try this

| Ask or run | What you should see |
| --- | --- |
| "Now try quintiles of 10 and a 2-day lag too." | More candidates in the next `selection_report`, and a stricter DSR. The client should say that each try is counted |
| Write a contract with one candidate in `space`, register it under a new `study` id, and run only that backtest | One trial, so the gate uses the probabilistic Sharpe ratio. Weekly alone gets 0.914: closer, still under 0.95 |
| Edit one line of the contract and run `qaos study new` again with the same id | Refused: a changed contract is a new study, with a new id |
| `qaos runs export` | One JSON line per call: its `study` tag, and in `reads` each dataset it read with its fingerprint, rows, and first and last date |

> **What this shows:** the platform keeps the score of a search, so the person does not have to
> trust anyone's memory of it, including a model's. The rules are written first, every attempt
> is counted from the record, the kept-back data opens once, and "not proven" is a result the
> committee hears before capital goes in, not after.

Back to [the series](README.md).
