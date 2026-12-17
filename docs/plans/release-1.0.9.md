# 1.0.9: a strategy protocol, example strategies, and a firm's own strategy store

Status: accepted on 2026-12-14. The owner took decision 5; work starts on 1 to 4 as recommended, and the owner may change them before the steps they touch. The owner asked on 2026-12-14 for a protocol that a fund's or a firm's strategies
follow so qaos can take them in easily, a few simple example strategies, and a way for a firm to standardize its
strategies in a store of its own, in 1.0.9, before 1.1. This plan does not authorize a release; the tag waits for
the owner's word.

## Where it stands (2026-12-17)

Steps 0 to 4 are on main: the plan (#212), decision [0043](../decisions/0043-a-strategy-protocol.md) (#215),
the protocol and examples (#214), step 1b (#216), the pack (#217), and the census round at all 125 funds (#218)
with its fixes (#219, #220). The round found and named all 30 planted faults and refused none of the 95 clean
strategies; its findings F-109-01 to F-109-05 and F-109-S01 to F-109-S07 are fixed, so no `bug` is open and the
pack ships (decision 4). Step 5, the release candidate, is on `release/1.0.9`; the census stays at main.

## Why

Strategies are written by the funds and firms, not by qaos. Today a firm that wants its own allocation (say,
minimum variance under its own limits, from its own capital) writes a function, re-optimises it walk-forward by
hand, builds a weights matrix, and calls `research.run_backtest`. Nothing says what a strategy is, so every firm
writes that loop again, and nothing checks the one property that matters most: that the weights at a date use
only data up to that date. The served `run_backtest` tool takes a signal and builds quantile weights itself, so a
firm's own weights cannot use it.

A protocol fixes the shape once: a strategy is a function from the history up to a date to target weights, with
its name, version, parameters, and limits stated. Quant Toolbox runs any such strategy walk-forward, with the
look-ahead cut off by construction, and checks it with the bias tests it already has. A pack gives a firm a
project to keep its strategies in, each one tested the same way and served through `FirmApp.expose`.

## Why a 1.0.x before 1.1

As for 1.0.8: it changes only Quant Toolbox and adds a pack, with no platform public name, no served tool, and no
permission. `release/1.0.9` is cut from the tag `v1.0.8`, so main's unreleased 1.1 work does not ship early. The
platform side (strategies counted by studies) needs the run ledger and studies, which are 1.1, so it waits; see
[Later](#later-with-or-after-11).

## The protocol (Quant Toolbox, numpy only)

A new subpackage, `quant_toolbox.strategies`. A firm writes a plain function and wraps it:

```python
from quant_toolbox.strategies import History, Limits, Strategy


def inverse_volatility(history: History, *, lookback: int = 63) -> FloatArray:
    """Weights proportional to 1 / volatility over the last ``lookback`` bars."""
    vol = np.nanstd(history.returns[-lookback:], axis=0, ddof=1)
    w = np.where(vol > 0, 1 / vol, 0.0)
    return w / w.sum()


STRATEGY = Strategy(
    name="inverse_volatility",
    version="1.0.0",
    rule=inverse_volatility,
    params={"lookback": 63},
    warmup=63,  # bars before the first weight
    limits=Limits(long_only=True, max_weight=0.25, gross=1.0),
    convention="Sample volatility (n - 1) of simple returns; fully invested",
)
```

| Name | What it is |
| --- | --- |
| `History` | A read-only view of the data up to and including bar t: `returns` and `prices` (bars by assets), `dates`, `assets`, the weights `held` going into t, and optional named `extra` panels (signals, betas, a factor model), each cut at t |
| `Strategy` | A frozen dataclass: `name`, `version`, `rule`, `params`, `warmup`, `limits`, `convention`. `spec_hash` hashes name, version, and params canonically, the same way a study's candidate is hashed, so 1.1 can count it as a trial |
| `Limits` | What the weights must satisfy: `long_only`, `max_weight`, `gross`, `net`, and per-group caps (`groups`, `group_max`). Checked on every weight the runner gets back; a breach is refused by name (bar, asset, limit), not clipped |
| `walk_forward(strategy, returns, *, rebalance, cost_bps, lag, extra)` | Calls `rule` at each rebalance bar with a `History` cut at that bar, holds the weights between rebalances, and runs `research.run_backtest`. Returns `StrategyResult`: the `BacktestResult`, the weights decided at each rebalance, the `spec_hash`, the conventions, and warnings |
| `target_weights(strategy, returns, *, extra)` | The weights `rule` gives today, checked against the limits: what a firm reports or hands to its own order system |
| `Strategy.__call__(prices)` | The net returns of `walk_forward` at the strategy's default cost, so a `Strategy` *is* a `testing.Strategy` and every existing bias check takes it unchanged |

The look-ahead is cut by construction: `rule` never receives a later bar. `testing` gains one check,
`assert_strategy_contract(strategy)`, which runs the existing `assert_future_does_not_change_the_past`,
`assert_costs_only_cost`, and `assert_no_edge_on_random_walks`; checks that the weights decided up to a bar do not
change when later prices do (returns alone miss a rule that reads the close its own trade uses); then checks that
the rule is deterministic, returns
one finite weight per asset after its warmup, meets its limits on random walks, and leaves a delisted asset at 0.
A firm's test file needs one line per strategy.

`testing.Strategy`, the existing alias for "prices in, returns per bar out", keeps its name and meaning; the new
class satisfies it. [Decision 0043](../decisions/0043-a-strategy-protocol.md) records the protocol, and the
vocabulary the rest of qaos uses for it: a *specification* is Quant Research's cited text, a *strategy* is this
code, a *store* is a firm's list of them, and a *candidate* is one strategy at one set of parameters as a study
counts it.

## Example strategies

Quant Toolbox's own list stays as its [evolution plan](quant-toolbox-evolution.md#not-planned) says: no portfolio
optimiser. So the examples split by whether they need one.

| Example | Where | Why there |
| --- | --- | --- |
| `equal_weight` | `quant_toolbox.strategies.examples` | A baseline every comparison needs; known answers by hand |
| `inverse_volatility` | same | One formula, no solver |
| `momentum` (top quantile of trailing return, through `research.long_only_weights` and `cap_weights`) | same | Ties the protocol to the weights functions the toolbox already has |
| `minimum_variance` under box, budget, and group limits | the pack, `strategies/minimum_variance.py`, with scipy | An optimiser; it is a firm's kind of code, so it lives in the firm's project |
| `risk_parity` (equal risk contributions) | the pack, with scipy | Same; its result is checked with `risk.euler_contributions` |

Each example has known-answer tests: equal weight and inverse volatility by hand on a 3-asset panel, minimum
variance against the closed-form unconstrained answer when no limit binds and against a hand-solved 2-asset case
when one does.

## The strategy store: a pack

A new built-in pack, `quant-strategies` 1.0.0, with one profile, `strategy-store` (experimental), registered as a
template like `quant-data`. `qaos app create quant-strategies` makes the firm's own repository:

```text
my-strategies/
  src/my_strategies/
    strategies/            one module per strategy, each ending in STRATEGY = Strategy(...)
      equal_weight.py      the three toolbox examples, re-exported so the firm can edit copies
      minimum_variance.py
      risk_parity.py
    store.py               STORE = [equal_weight.STRATEGY, ...]: the explicit list, no discovery
    server.py              a FirmApp serving the store (below)
  tests/
    test_contract.py       assert_strategy_contract over every STRATEGY in STORE, parametrized
    test_known_answers.py
  data/sample_returns.csv  fictional, so the tests and the server run offline
  STRATEGIES.md            generated from STORE: name, version, convention, limits, owner
```

**Standardized** means: every strategy in the store follows the protocol, passes the contract test in the firm's
CI, has a version and a stated convention, and appears in `STRATEGIES.md`. Adding one is a new module and one line
in `store.py`; the contract test then runs on it without being edited.

**Served** with what 1.0.8 already has, `FirmApp.expose`, so the platform does not change:

```python
store = FirmApp(
    "strategies",
    instructions="Strategies from the firm's store. Report results as computed; "
    "they are research, not orders.",
)
store.expose(strategy_weights, returns=Frame, convention="Target weights from the named strategy")
store.expose(
    strategy_backtest, returns=Frame, convention="Walk-forward, one-bar trade lag, linear costs"
)
store.expose(list_strategies)
```

`strategy` is an argument whose type is a `Literal` of the store's names, built from `STORE`, so a client sees
exactly the firm's strategies and nothing else is callable. Results carry the `spec_hash`, so a later study can
match them. A client then takes `strategy_weights` to `analyze_risk` (weights inline) and the backtest's returns to
its own report.

**Its dependencies:** scipy for the two optimiser examples, in the generated project only, never in Quant
Toolbox. Asked of the owner in decision 2.

## Steps

Work lands on main first, one pull request per step, CI on Python 3.12 only, then moves to `release/1.0.9`: Quant
Toolbox as a whole, the pack and its registration by cherry-pick, as for 1.0.8.

| # | Step | Who | Done when |
| --- | --- | --- | --- |
| 0 | Decision 0043 (the protocol) and the owner's decisions below | me, owner | Decisions written |
| 1 | S1 the protocol: `strategies` (`History`, `Strategy`, `Limits`, `walk_forward`, `target_weights`), `testing.assert_strategy_contract` | worker | A planted leaky rule is caught; a limit breach is refused by bar and asset; `walk_forward` with a rule that returns fixed weights equals `run_backtest` on those weights to 1e-12; numpy-only suite passes; API lock and changelog |
| 1b | `StrategyResult` carries the bar dates and the cost rate of its run, so the 1.1 ledger can rebuild a candidate's net returns at any cost from it (decision 0043). Added before 1.0.9's API lock, so it is part of the first release of the names | worker | Its test; the API lock and the changelog entry amended, not added to |
| 2 | S2 the three toolbox examples, their known answers, and a tutorial chapter (`10_strategies.py`) | worker | Known answers pass; the chapter runs offline |
| 3 | P1 the pack and profile, with the two scipy examples, the store, the server, and the contract test | worker (in parallel with 2 once 1 merges) | The generated project passes its lifecycle on every supported Python offline; `check_app` passes on its server; `tests/factory` renders and runs it |
| 4 | Census round at all 125 funds: each fund adopts the protocol (toolbox) and the store (pack) and writes one strategy of its own in its own habit (its data shape, its limits, its rebalance calendar). Planted at 30 funds: ten leaky rules (reading bar t+1, a centred window, a full-sample normalisation), ten breaking their limits (a group cap, gross, a short in a long-only book), ten with a defect the contract names (NaN after a delisting, non-determinism, warmup too short). The other 95 must pass untouched | fund-round agents | Each of the 30 planted faults found and named by the contract test or the runner; none of the 95 clean strategies refused; each correction a user makes recorded as a finding; each `bug` fixed or deferred here |
| 5 | Release candidate on `release/1.0.9`, by the rules of [1.0.8](release-1.0.8.md#versions-and-a-merge-back-without-conflicts); `quant-strategies` at 1.0.0 | me, `full-ci` | The full matrix passes; every generated profile passes its lifecycle |
| 6 | The owner's tag; then the release workflow, a clean-home install, `pack check --lifecycle`, mirrors (`quant-strategies` a new public repository), one hub pull request, the merge back | owner, then me | As for 1.0.8; the repository and listing wait for the owner's go-ahead |

## Exit criteria

- The full matrix passes on the release candidate, and every census test that passed at 1.0.8 still passes.
- Quant Toolbox's API lock changes only by added names, each with a changelog entry; Quant Toolbox still needs
  numpy alone.
- The generated `strategy-store` project passes its lifecycle offline on every supported Python and carries no
  copy of Quant Toolbox.
- The tool lock is unchanged: no served tool changes.
- Step 4's census round has no open `bug`.

## Decisions for the owner

1. **Examples split by solver** (recommended): equal weight, inverse volatility, and momentum in Quant Toolbox;
   minimum variance and risk parity in the pack. The alternative, an optimiser in Quant Toolbox, reverses its
   "not planned" list and needs scipy or a hand-written solver there.
2. **scipy in the generated `strategy-store` project** (recommended), for the two optimiser examples. It is the
   firm's project, not Quant Toolbox or the platform. The alternative is cvxpy, which handles more constraints
   but is heavier; a firm can switch in its own copy.
3. **A limit breach is refused, not clipped** (recommended): consistent with per-caller access failing closed and
   with `cap_weights` saying that clipping lowers gross. A rule that wants clipping calls `cap_weights` itself.
4. **Ship without the pack if step 4 leaves a `bug` in it** (recommended), as decided for 1.0.8: the protocol and
   examples ship in 1.0.9 and the pack moves to the next release.
5. **Census round at all 125 funds** (taken by the owner on 2026-12-14): every fund adopts the protocol and the
   store, with 30 planted faults to find and 95 clean strategies to pass.

## Later, with or after 1.1

- **Strategies in studies**, now a step of [1.1](release-1.1.md#strategies-in-studies): a firm's tool that
  returns a `StrategyResult` has its series and `spec_hash` noted for the ledger, so `selection_report` gates a
  firm's strategies as it gates signals, under one candidate identity (decision 0043). No flag on `FirmApp`: the
  return type says it.
- **Weights into the served `run_backtest`**, for a firm that has weights but no strategy code. A new input on a
  served tool, so a tool lock change; only if asked.
- Rebalancing on events rather than a calendar; transaction costs that depend on size.

## Out of scope

- Anything that places orders or reads live positions. `target_weights` proposes; a firm's own systems trade.
- Ranking or choosing among a store's strategies automatically. Selection is the 1.1 gate's job, run by the
  client.
- Discovering strategies from files, entry points, or a shared marketplace: the store is a list in the firm's code
  ([decision 0020](../decisions/0020-a-firms-own-server.md)).
- Everything in the [1.1 plan](release-1.1.md).
