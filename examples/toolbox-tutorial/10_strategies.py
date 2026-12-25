# %% [markdown]
# # Chapter 10: a strategy written as a rule, checked, and run walk-forward
#
# A strategy is a plain function from the history up to a bar to target weights, with its name,
# version, parameters, warmup, and limits stated. Quant Strategies gives the rule a history cut at
# the bar it is called on, so it cannot read later data; runs it at each rebalance; holds the
# weights until the next; and checks them against the limits. Run it as a script from the
# repository root (see docs/tutorials/toolbox/README.md), or open it in VS Code or Jupyter, where
# each `# %%` cell runs on its own:
#
#     uv run python examples/toolbox-tutorial/10_strategies.py
#
# It needs no folder and writes no files. The data is generated with a fixed seed.

# %%
from __future__ import annotations

import numpy as np
import numpy.typing as npt

from quant_strategies import (
    History,
    Limits,
    Strategy,
    StrategyError,
    target_weights,
    walk_forward,
)
from quant_strategies.testing import assert_strategy_contract

FloatArray = npt.NDArray[np.float64]

# %%
# Four fictional assets over 500 bars: stocks are more volatile than bonds, and the drifts differ.
ASSETS = ("us_large", "europe", "treasuries", "credit")
rng = np.random.default_rng(2026)
returns = rng.normal(
    np.array([0.0004, 0.0003, 0.0001, 0.0002]),
    np.array([0.011, 0.012, 0.004, 0.006]),
    size=(500, 4),
)
print(f"returns: {returns.shape[0]} bars, {returns.shape[1]} assets")


# %%
# The rule. It sees only the history up to the bar it is called on: `history.returns` ends there.
# It holds the assets whose return over the last `lookback` bars is positive, equally, each at
# most half the book; the rest stays in cash.
def trend_filter(history: History, *, lookback: int = 40) -> FloatArray:
    """Equal weight on the assets up over the last ``lookback`` bars, each at most half the book."""
    window = history.returns[-lookback:]
    trailing = np.prod(1.0 + window, axis=0) - 1.0
    up = np.isfinite(trailing) & (trailing > 0.0)
    weights: FloatArray = np.zeros(up.shape)
    count = int(up.sum())
    if count:
        weights[up] = min(1.0 / count, 0.5)
    return weights


# %%
# Wrap the rule with its limits and its convention. The warmup is the lookback: no weights before
# the rule has that many bars, and the backtest holds nothing until then.
TREND = Strategy(
    name="trend_filter",
    version="1.0.0",
    rule=trend_filter,
    params={"lookback": 40},
    limits=Limits(long_only=True, max_weight=0.5, gross=1.0),
    convention=(
        "Equal weight on assets up over 40 bars, each at most 0.5; the rest in cash; "
        "traded one bar after the close."
    ),
    warmup=40,
    cost_bps=5.0,
)
print(f"strategy: {TREND.name} {TREND.version}, spec hash {TREND.spec_hash[:12]}")

# %%
# The contract check. A project runs this in its tests, one line per strategy. It establishes level
# 1, the mechanics, on generated data: the bias checks, a deterministic rule, one finite weight per
# asset after its warmup, its limits met, its first weighted bar equal to the declared warmup, a
# delisted asset held at 0, and a closed bar held through. A store's `contract(name)` adds level 2,
# the same checks on the series the store declares. Level 3, the economics, is your own
# known-answer tests. A failure raises AssertionError, starting `level N (name), property:`.
assert_strategy_contract(TREND)
print("contract: passed")

# %%
# Walk-forward: the rule is called at every bar from the warmup on, with the history up to that
# bar, and the weights are backtested with a one-bar lag and 5 bps a unit of turnover.
result = walk_forward(TREND, returns, assets=ASSETS)
growth = float(np.prod(1.0 + result.backtest.net) - 1.0)
print(f"decisions: {len(result.decisions)} bars, the first at bar {min(result.decisions)}")
print(f"net return over the run: {growth:+.2%}")
print(f"warnings: {result.warnings or 'none'}")

# %%
# The weights the rule gives today, on the last bar, checked against the limits: what a firm
# reports, or hands to its own order system.
today = target_weights(TREND, returns, assets=ASSETS)
print("weights today:")
for name, weight in today.items():
    print(f"  {name:<12} {weight:6.1%}")

# %%
# A sector cap keyed by the asset names. The limit names each asset's sector by the name the data
# uses, so the contract checks it on those names: with no `assets=`, its random walks are named by
# the keys of `groups`. Here each name is held at most a quarter, so a sector of two holds half.
SECTOR_OF = {"us_large": "equity", "europe": "equity", "treasuries": "bonds", "credit": "bonds"}


def capped_trend(history: History, *, lookback: int = 40) -> FloatArray:
    """Equal weight on the assets up over the last ``lookback`` bars, each at most a quarter."""
    window = history.returns[-lookback:]
    trailing = np.prod(1.0 + window, axis=0) - 1.0
    up = np.isfinite(trailing) & (trailing > 0.0)
    weights: FloatArray = np.zeros(up.shape)
    count = int(up.sum())
    if count:
        weights[up] = min(1.0 / count, 0.25)
    return weights


SECTOR_TREND = Strategy(
    name="sector_trend",
    version="1.0.0",
    rule=capped_trend,
    params={"lookback": 40},
    limits=Limits(
        long_only=True,
        gross=1.0,
        groups=SECTOR_OF,
        group_max={"equity": 0.5, "bonds": 0.5},
    ),
    convention=(
        "Equal weight on assets up over 40 bars, each at most a quarter; a sector at most half."
    ),
    warmup=40,
)
assert_strategy_contract(SECTOR_TREND)
print("sector cap: contract passed, checked on the asset names")
result = walk_forward(SECTOR_TREND, returns, assets=ASSETS)
capped_growth = float(np.prod(1.0 + result.backtest.net) - 1.0)
print(f"sector cap: {len(result.decisions)} decisions, net return {capped_growth:+.2%}")

# %%
# A cap keyed by names the data does not carry is refused by the contract, naming the asset with no
# group, before any walk-forward runs on the data.
WRONG_NAMES = {"ASSET0": "equity", "ASSET1": "equity", "ASSET2": "bonds", "ASSET3": "bonds"}
MISNAMED = Strategy(
    name="misnamed_sector_trend",
    version="1.0.0",
    rule=capped_trend,
    params={"lookback": 40},
    limits=Limits(
        long_only=True, gross=1.0, groups=WRONG_NAMES, group_max={"equity": 0.5, "bonds": 0.5}
    ),
    convention="The same rule, with a cap keyed by names the data does not carry.",
    warmup=40,
)
try:
    assert_strategy_contract(MISNAMED, assets=ASSETS)
except AssertionError as error:
    print(f"refused: {error}")

# %%
# A history shorter than the warmup is refused, not guessed at.
try:
    target_weights(TREND, returns[:30], assets=ASSETS)
except StrategyError as error:
    print(f"refused: {error}")


# %%
# A planted leak, to show the check. A rule cannot read past its bar: History holds copies of the
# bars up to it. A leak comes from data prepared outside the rule, here a signal panel built from
# all the prices at once, where the row for bar b holds bar b + 1's return. Give the contract the
# builder, and it rebuilds the panel from every price panel it tries, so it sees the leak.
def next_bar_signal(prices: FloatArray) -> dict[str, FloatArray]:
    returns = prices[1:] / prices[:-1] - 1.0  # one row per bar
    ahead: FloatArray = np.zeros_like(returns)
    ahead[:-1] = returns[1:]  # the row for bar b holds bar b + 1: a price it would not have had
    return {"signal": ahead}


def peeking_trend(history: History) -> FloatArray:
    signal = history.extra["signal"][-1]
    weights: FloatArray = np.where(signal > 0.0, 1.0, 0.0)
    return weights / max(float(weights.sum()), 1.0)


PEEKING = Strategy(
    name="peeking_trend",
    version="1.0.0",
    rule=peeking_trend,
    params={},
    limits=Limits(long_only=True, gross=1.0),
    convention="A rule on a signal that reads the next bar: refused by the contract.",
    warmup=0,
)
try:
    assert_strategy_contract(PEEKING, extra=next_bar_signal)
except AssertionError as error:
    print(f"refused: {error}")
