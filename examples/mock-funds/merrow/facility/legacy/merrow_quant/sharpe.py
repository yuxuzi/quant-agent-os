import numpy as np

from . import config


def trailing_sharpe(returns, window=60):
    tail = np.asarray(returns)[-window:]
    return tail.mean() / tail.std() * np.sqrt(config.ANNUAL)
