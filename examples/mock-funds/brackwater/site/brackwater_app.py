"""Brackwater's read-only facade: the model's risk calculation, served (rebuild step 5).

Only calculations are served. The backtest, the pipeline, and the trading worksheet stay the firm's
own commands: a worksheet is a file written on the firm's machine, never a tool's output, and it
authorises no trade.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

SITE = Path(__file__).resolve().parent
if str(SITE) not in sys.path:
    sys.path.insert(0, str(SITE))

from brackwater_rebuild import shrink_to_constant_correlation  # noqa: E402

from quant_agent_os.registration import FirmApp, Frame  # noqa: E402
from quant_toolbox.research import rebalance_dates  # noqa: E402
from quant_toolbox.risk import euler_contributions, ewma_covariance  # noqa: E402

INSTRUCTIONS = (
    "Brackwater Multi-Asset's risk tools. Pass daily USD returns by dataset reference (one column "
    "per instrument) and the book's weights of NAV. Report the numbers as computed."
)


class BlendedRisk(BaseModel):
    """Ex-ante volatility of a book and each instrument's share of it."""

    volatility: float = Field(description="Annualised, from the blended, shrunk covariance")
    percent: dict[str, float] = Field(description="Euler contribution as a share of volatility")


def blended_risk(
    returns: pd.DataFrame,
    weights: dict[str, float],
    halflife_days: float = 63.0,
    blend_weekly_sample: float = 0.5,
    shrinkage: float = 0.3,
) -> BlendedRisk:
    """Euler risk contributions under the model's covariance.

    Convention: weekly returns on the last date of each week, sample covariance x 52, blended with
    the daily EWMA x 252 (half-life in days), then shrunk toward constant correlation.
    """
    names = [name for name in returns.columns if name in weights]
    daily = returns[names].to_numpy(dtype=np.float64)
    dates = [stamp.date() for stamp in pd.to_datetime(returns.index)]
    levels = np.cumprod(1.0 + np.nan_to_num(daily), axis=0)
    weekly = levels[rebalance_dates(dates, "W")]
    sample = np.cov(weekly[1:] / weekly[:-1] - 1.0, rowvar=False, ddof=1) * 52
    ewma = ewma_covariance(daily, 252, halflife=halflife_days)
    covariance = shrink_to_constant_correlation(
        blend_weekly_sample * sample + (1.0 - blend_weekly_sample) * ewma, shrinkage
    )
    breakdown = euler_contributions(names, [weights[n] for n in names], covariance)
    return BlendedRisk(
        volatility=breakdown.volatility,
        percent={n: c.percent or 0.0 for n, c in breakdown.contributions.items()},
    )


def build_app() -> FirmApp:
    """Return Brackwater's app: one read-only risk tool with its convention."""
    app = FirmApp("brackwater", instructions=INSTRUCTIONS, prefix=True)
    app.expose(
        blended_risk,
        returns=Frame,
        convention="weekly sample x 52 blended with daily EWMA x 252, shrunk to constant "
        "correlation; Euler contributions",
    )
    return app


def example_store(returns: pd.DataFrame) -> Any:
    """A session store holding the USD returns as ``usd_returns``, for `check_app`."""
    from quant_agent_os.data import MemoryDatasetStore

    store = MemoryDatasetStore()
    store.put("usd_returns", returns)
    return store
