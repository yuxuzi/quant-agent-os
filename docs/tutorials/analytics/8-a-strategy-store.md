# 8. A strategy store: one rule, tested and served

**The situation.** Tutorial 7 asked whether the best backtest is real. The desk's next question is
where a strategy lives once it is real: a firm keeps its rules in one place, every rule is tested the
same way before anyone uses it, and a client can ask the firm's own tools for a rule's weights and its
backtest, with the spec hash and the conventions the figures rest on. The store is that place. It is
the `quant-strategies` project, on Quant Toolbox's strategy protocol, and it is new in 1.0.9.

**What you will see.** A rendered project with five strategies. A sixth, one that reads prepared data,
added in three edits. Its contract test passing, its `STRATEGIES.md` card written, and the store's tools
asked for its weights and backtest on the fund demo's returns, with the warnings the figures carry.

**Before you start:** do [the setup](README.md#setup-once-about-10-minutes). Run the steps in the
clone you set up, from any folder, after `source env.sh`. Every command here runs offline, with the
clone's own Python: nothing is installed, and no network is needed.

## Step 1: Render the store

```bash
export STORE="$QAOS_TUT/strategy-store/desk-strategies"
uv run --project "$REPO" python "$REPO/examples/analytics-tutorials/strategy_store.py" render "$QAOS_TUT/strategy-store"
```

```text
Rendered desk-strategies into /Users/you/qaos-analytics/strategy-store/desk-strategies
```

The project is a folder of its own. Its `store.py` lists the strategies: equal weight, inverse
volatility, momentum, minimum variance, and risk parity. Each is a module in `strategies/` with a
`STRATEGY`. Nothing is discovered: a strategy that is not listed is not checked, carded, or served.

## Step 2: Add a strategy that reads prepared data

A strategy that reads a signal panel built from the prices needs a builder as well. This one holds the
assets with a positive 20-bar trailing return. Its module is
[`strategies/signal_trend_strategy.py`](../../../examples/analytics-tutorials/strategies/signal_trend_strategy.py);
copy it into the project:

```bash
cp "$REPO/examples/analytics-tutorials/strategies/signal_trend_strategy.py" "$STORE/desk_strategies/strategies/"
```

Then make three edits to `desk_strategies/store.py`, the README's steps 2 and 3. Add the import below the
`from .strategies import ...` line, the strategy to `STORE`, and its builder to `BUILDERS`:

```python
from .strategies import signal_trend_strategy   # the import
    risk_parity.STRATEGY,
    signal_trend_strategy.STRATEGY,             # in STORE, after risk_parity
BUILDERS: Mapping[str, Builder] = {
    "signal_trend": signal_trend_strategy.signals,
}
```

The builder takes the price panel and returns its signal, one row per bar. Row `b` may use prices up to
row `b + 1`, and no later. The contract test passes the builder to the rule, and the served tools build
the signal from the returns they are given, so the rule is checked and served the same way.

## Step 3: Run the contract test

```bash
uv run --project "$REPO" python "$REPO/examples/analytics-tutorials/strategy_store.py" contract "$STORE"
```

```text
6 passed in 17.29s
```

The test runs once for each strategy in the store: the bias checks, determinism, one finite weight per
asset after the warmup, the limits on random walks, and a delisted asset held at 0. A strategy that
reads a later close is refused by name, as chapter 10 of the Quant Toolbox tutorial shows.

## Step 4: Write the card

```bash
uv run --project "$REPO" python "$REPO/examples/analytics-tutorials/strategy_store.py" card "$STORE"
```

```text
Wrote STRATEGIES.md
```

`STRATEGIES.md` lists each strategy's name, version, convention, limits, and spec hash, from the store.
It is generated, and a test in the project fails when it is out of date.

## Step 5: Serve it, and ask for weights and a backtest

The store's tools are `list_strategies`, `strategy_weights`, and `strategy_backtest`. The check below runs
them through the platform's own check for a served app, on the fund demo's universe returns (50 assets,
daily, dates first), exactly as a client's call would reach them:

```bash
uv run --project "$REPO" python "$REPO/examples/analytics-tutorials/strategy_store.py" serve "$STORE" "$DATA/universe_returns.csv" signal_trend
```

```text
strategies: equal_weight, inverse_volatility, momentum, minimum_variance, risk_parity, signal_trend
weights today (signal_trend, spec 27597a4acf8a): 30 of 50 assets held
  HV05 3.3%, HV06 3.3%, HV08 3.3%, HV09 3.3%, HV11 3.3%, ...
backtest (signal_trend, 1280 bars, 1260 decisions, rebalance D): total return -0.92% net of costs
```

The weights are the rule's answer on the last bar; the backtest walks the rule forward, rebalancing on
each bar, with a one-bar trade lag and 5 basis points of cost per unit traded. The backtest's rebalance
code is the store's calendar: `D` for a daily file, `W`, `M`, or `Q` for a coarser one. The rule's own
20-bar cadence runs inside that calendar. Pass the code that matches the file: with `M` on this daily
file the backtest says that it decided on 58 month ends of 1280 bars and names `D`.

**Ask a client.** Once the firm's server is registered with your client, as tutorial 5 shows, ask in
plain English:

> Which strategies does the store hold? For signal_trend, what are the weights today, and what would a
> daily backtest have returned on the universe returns? Quote the spec hash and any warnings.

The client calls the same three tools. Its wording will differ; the numbers should match the output
above. A missing return in a file is passed as NaN, never as zero, and each result says how many cells
are missing and in which assets. Refusals reach the client as refusals, with the reason, and are not
internal errors.

## What this shows

- **A strategy is code with its limits and its convention in one place.** The spec hash identifies the
  rule and its parameters, so a result says exactly what produced it.
- **Nothing is checked by hand.** The contract test runs on every strategy, and a strategy that reads
  prepared data is checked with its builder, so a leak in the builder is refused by name.
- **The served figures carry their conventions.** Weights and backtests say how they were computed,
  what they rest on, and what is missing.

## What it does not do

- **It does not trade.** Results are research: the weights a rule gives today, and how it would have
  done. Nothing here reads positions or sends orders.
- **The data is fictional.** The universe returns are generated, so the figures show what the store
  computes, not how any real strategy performs.
- **A served call does not run the contract.** The contract test runs in the project, before a strategy
  is served. A firm runs it in CI.

## Try this

| Ask or run | What you should see |
| --- | --- |
| Ask the client for the backtest with the monthly code, `M`, the store's default | The same weights, a backtest on month ends, and the calendar warning about 58 month ends |
| Write a strategy whose builder reads the next bar's return, add it, and run `contract` | Refused: "would not have had", named for the strategy |
| Add the signal's name to `BUILDERS` under a strategy that is not in `STORE` | An import error: `BUILDERS names strategies that are not in STORE` |
