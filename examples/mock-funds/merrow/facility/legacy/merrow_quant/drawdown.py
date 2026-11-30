import numpy as np


def current_drawdown(returns):
    wealth = np.cumprod(1.0 + np.asarray(returns))
    peak = np.maximum.accumulate(wealth)
    return wealth[-1] / peak[-1] - 1.0


def breached(returns, stop=-0.05):
    return current_drawdown(returns) <= stop
