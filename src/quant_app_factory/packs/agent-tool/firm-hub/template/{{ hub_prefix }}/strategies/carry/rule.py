"""An example carry rule: long high carry, short low carry, from a series the warehouse holds.

The carry reaches the rule through the store, never from a file or a query in the rule: the store
holds the warehouse's carry as a series, `carry_panels` (the builder) turns it into a z-score across
instruments, and the rule reads it as ``history.extra["carry_z"]``, cut at its bar. The contract
perturbs the series after each cut, so a builder that read a later row is refused as a look-ahead.
"""

from __future__ import annotations

import numpy as np
from quant_strategies import BuilderInput, History, Limits, Strategy


def carry_panels(data: BuilderInput) -> dict[str, np.ndarray]:
    """The carry z-score across instruments, one row per bar: row b uses the carry known at b."""
    carry = np.asarray(data.series["carry"], dtype=float)[1:]  # drop the start row
    carry = np.where(np.isfinite(data.prices[1:]), carry, np.nan)  # no carry for what has no price
    with np.errstate(invalid="ignore", divide="ignore"):
        centre = np.nanmean(carry, axis=1, keepdims=True)
        spread = np.nanstd(carry, axis=1, keepdims=True)
        z = (carry - centre) / np.where(spread > 0.0, spread, np.nan)
    return {"carry_z": z}


def carry_rule(history: History, *, gross: float) -> np.ndarray:
    """Weights proportional to the carry z-score, scaled to ``gross``; zero where none is known."""
    z = np.nan_to_num(history.extra["carry_z"][-1])
    if history.listed is not None:
        z = np.where(history.listed[-1], z, 0.0)
    total = float(np.abs(z).sum())
    weights: np.ndarray = z * (gross / total) if total > 0.0 else np.zeros_like(z)
    return weights


STRATEGY = Strategy(
    name="carry.example",
    version="1.0.0",
    rule=carry_rule,
    params={"gross": 1.0},
    limits=Limits(long_only=False, gross=1.0 + 1e-9, max_weight=0.5),
    convention=(
        "Daily close to close, traded one bar later. Weights proportional to the cross-sectional "
        "z-score of each instrument's annualised carry known at the close, gross 1."
    ),
    warmup=1,
    cost_bps=2.0,
)
