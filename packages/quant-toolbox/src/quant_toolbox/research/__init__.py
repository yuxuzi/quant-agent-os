"""Research: signal statistics and evaluation, standard signals, portfolio weights, and backtests.

One timing convention runs through all of it: a signal is known at the close of bar t and traded
``lag`` bars later (`TRADE_LAG`, one bar, by default), so a study's information coefficient
describes what a backtest of the same signal can earn. A delisted asset earns
``delisting_return`` (`DELISTING_RETURN`, -30%) once in both.

- Signals: 12-1 momentum and reversal, and cross-sectional hygiene (`zscore`, `winsorize`,
  `demean_by_group`, `zscore_by_group`, `neutralize`), each per bar, so none looks ahead.
- Evaluation: information coefficients and their HAC t-statistics, IC decay and IR, quantile
  returns and spreads, and signal autocorrelation.
- Portfolios and backtests: dollar-neutral, beta-neutral, long-only, and long-short quantile
  weights; `cap_weights` and `scale_gross`; `rolling_volatility`, and `volatility_scale`, which
  sizes a series to a target volatility; universe masks (`top_n_universe`, `has_history`) and
  `screen`, which blanks a signal outside a universe; `prices_from_returns`, the prices of a
  returns panel; the backtest engine, with one cost rate or one per asset, `cost_drag`, and
  `rebalance_dates` for calendar rebalancing; walk-forward and purged k-fold splits, with a purge
  and an embargo.
"""

from quant_toolbox._hac import newey_west_lags
from quant_toolbox.research._backtest import (
    BacktestResult,
    CostDrag,
    cost_drag,
    prices_from_returns,
    purged_kfold_splits,
    rebalance_dates,
    run_backtest,
    walk_forward_splits,
)
from quant_toolbox.research._evaluation import (
    DELISTING_RETURN,
    TRADE_LAG,
    forward_returns,
    hac_t_stat,
    ic_decay,
    ic_summary,
    quantile_returns,
    quantile_spread,
    signal_autocorrelation,
)
from quant_toolbox.research._portfolio import (
    NodeAccount,
    NodeBooks,
    NodeValuation,
    PortfolioEvent,
    account_leaf,
    account_parent,
)
from quant_toolbox.research._signals import look_ahead_bars, momentum, reversal
from quant_toolbox.research._stats import MIN_PAIRS, information_coefficient, ranks
from quant_toolbox.research._transforms import (
    demean_by_group,
    neutralize,
    winsorize,
    zscore,
    zscore_by_group,
)
from quant_toolbox.research._universe import has_history, screen, top_n_universe
from quant_toolbox.research._weights import (
    beta_neutral_weights,
    cap_weights,
    dollar_neutral_weights,
    long_only_weights,
    long_short_weights,
    market_returns,
    rolling_betas,
    rolling_volatility,
    scale_gross,
    volatility_scale,
)

__all__ = [
    "DELISTING_RETURN",
    "MIN_PAIRS",
    "TRADE_LAG",
    "BacktestResult",
    "CostDrag",
    "NodeAccount",
    "NodeBooks",
    "NodeValuation",
    "PortfolioEvent",
    "account_leaf",
    "account_parent",
    "beta_neutral_weights",
    "cap_weights",
    "cost_drag",
    "demean_by_group",
    "dollar_neutral_weights",
    "forward_returns",
    "hac_t_stat",
    "has_history",
    "ic_decay",
    "ic_summary",
    "information_coefficient",
    "long_only_weights",
    "long_short_weights",
    "look_ahead_bars",
    "market_returns",
    "momentum",
    "neutralize",
    "newey_west_lags",
    "prices_from_returns",
    "purged_kfold_splits",
    "quantile_returns",
    "quantile_spread",
    "ranks",
    "rebalance_dates",
    "reversal",
    "rolling_betas",
    "rolling_volatility",
    "run_backtest",
    "scale_gross",
    "screen",
    "signal_autocorrelation",
    "top_n_universe",
    "volatility_scale",
    "walk_forward_splits",
    "winsorize",
    "zscore",
    "zscore_by_group",
]
