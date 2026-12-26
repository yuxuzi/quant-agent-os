"""Single-period Brinson-Fachler attribution of active return to groups.

Conventions:
- Inputs are mappings from group (sector, country, strategy) to weight or return over one
  period. A group missing from one side has weight 0 there, and return 0 if never given.
- Total returns are ``R = sum(w_g r_g)`` on each side. Each side's weights must sum to the same
  total (normally 1, with cash as a group), or the effects would not add up; otherwise ValueError.
- Brinson-Fachler effects for group g: allocation ``(wp - wb) (rb_g - Rb)``, selection
  ``wb (rp_g - rb_g)``, and interaction ``(wp - wb) (rp_g - rb_g)``. Their sum over groups is
  exactly the active return ``Rp - Rb``, checked by a test.
- Brinson is one period. Summing single-period effects across periods does not give the compounded
  return, so `link_carino` links per-period effects of any sources (Carino, 1999): its effects sum
  to the compounded total return. Menchero's linking is not done.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from quant_toolbox._types import FloatArray

WEIGHT_TOLERANCE = 1e-9
LINK_TOLERANCE = 1e-9  # how far a period's effects may stray from its return


@dataclass(frozen=True)
class GroupAttribution:
    """One group's allocation, selection, and interaction effects, and their sum."""

    allocation: float
    selection: float
    interaction: float
    total: float


@dataclass(frozen=True)
class Attribution:
    """Active return split into effects by group; the totals sum to ``active_return``."""

    groups: dict[str, GroupAttribution]
    allocation: float
    selection: float
    interaction: float
    portfolio_return: float
    benchmark_return: float
    active_return: float


def brinson(
    groups: Sequence[str],
    portfolio_weights: Mapping[str, float],
    portfolio_returns: Mapping[str, float],
    benchmark_weights: Mapping[str, float],
    benchmark_returns: Mapping[str, float],
) -> Attribution:
    """Brinson-Fachler effects for each of ``groups``; a key outside ``groups`` is an error."""
    known = set(groups)
    if len(known) != len(groups):
        repeated = sorted({g for g in groups if list(groups).count(g) > 1})
        raise ValueError(f"Each group is named once; repeated: {', '.join(repeated)}.")
    for name, mapping in (
        ("portfolio_weights", portfolio_weights),
        ("portfolio_returns", portfolio_returns),
        ("benchmark_weights", benchmark_weights),
        ("benchmark_returns", benchmark_returns),
    ):
        unknown = sorted(set(mapping) - known)
        if unknown:
            raise ValueError(f"{name} names groups not in groups: {', '.join(unknown)}.")
    wp = {g: float(portfolio_weights.get(g, 0.0)) for g in groups}
    wb = {g: float(benchmark_weights.get(g, 0.0)) for g in groups}
    rp = {g: float(portfolio_returns.get(g, 0.0)) for g in groups}
    rb = {g: float(benchmark_returns.get(g, 0.0)) for g in groups}
    if abs(sum(wp.values()) - sum(wb.values())) > WEIGHT_TOLERANCE:
        raise ValueError(
            f"Portfolio weights sum to {sum(wp.values()):g} and benchmark weights to "
            f"{sum(wb.values()):g}; they must match, so add cash as a group."
        )
    total_p = sum(wp[g] * rp[g] for g in groups)
    total_b = sum(wb[g] * rb[g] for g in groups)
    effects = {}
    for g in groups:
        allocation = (wp[g] - wb[g]) * (rb[g] - total_b)
        selection = wb[g] * (rp[g] - rb[g])
        interaction = (wp[g] - wb[g]) * (rp[g] - rb[g])
        effects[g] = GroupAttribution(
            allocation, selection, interaction, allocation + selection + interaction
        )
    return Attribution(
        groups=effects,
        allocation=sum(e.allocation for e in effects.values()),
        selection=sum(e.selection for e in effects.values()),
        interaction=sum(e.interaction for e in effects.values()),
        portfolio_return=total_p,
        benchmark_return=total_b,
        active_return=total_p - total_b,
    )


def link_carino(period_effects: FloatArray, period_returns: FloatArray) -> FloatArray:
    """Link per-period effects of several sources into effects that sum to the compounded return.

    ``period_effects`` has one row per period and one column per source, and ``period_returns``
    one return per period. Each row must sum to its period's return (a source list that leaves
    nothing out), so the linked effects are complete. With ``R_t`` the period returns and ``R`` the
    compounded return, Carino (1999) scales each effect by ``k_t / k``, where ``k_t = ln(1 + R_t) /
    R_t`` (1 when ``R_t`` is zero) and ``k = ln(1 + R) / R``. The linked effects sum to ``R``,
    because the logs of the periods sum to the log of the compounded return.

    A period return of -100% or less is refused, as the log of wealth is undefined there.
    """
    effects = np.asarray(period_effects, dtype=np.float64)
    returns = np.asarray(period_returns, dtype=np.float64)
    if effects.ndim != 2 or effects.shape[0] < 1 or effects.shape[1] < 1:
        raise ValueError(
            "period_effects need one row per period and one column per source; "
            f"got {effects.shape}."
        )
    if returns.shape != (effects.shape[0],):
        raise ValueError(
            f"period_returns need one return per period ({effects.shape[0]}); got {returns.shape}."
        )
    if not (np.isfinite(effects).all() and np.isfinite(returns).all()):
        raise ValueError("period effects and returns must be finite numbers.")
    if (returns <= -1.0).any():
        raise ValueError("a period return of -100% or less cannot be linked: its log is undefined.")
    gap = np.abs(effects.sum(axis=1) - returns).max()
    if gap > LINK_TOLERANCE:
        raise ValueError(
            "each period's effects must sum to its return, so that the linked effects add up to "
            f"the compounded return; they differ by {gap:g}."
        )
    compounded = math.prod(1.0 + returns) - 1.0
    scale = _log_ratio(returns) / _log_ratio(np.array([compounded]))[0]
    linked: FloatArray = (scale[:, None] * effects).sum(axis=0)
    return linked


def link_carino_share(effects: FloatArray, total_returns: FloatArray) -> FloatArray | float:
    """Link one leaf's per-period effects with the TOTAL's Carino coefficients.

    ``link_carino`` scales each source by the coefficients of the returns its rows sum to. A
    leaf's effects do not sum to the total's return, so linked on their own they would not add up
    with the other leaves'. Here ``total_returns`` is the total's return each period, and each
    effect is scaled by ``k_t / k`` of that total (as in `link_carino`), so the linked shares of
    leaves whose period effects sum to the total's add up to the total's linked effect (and to
    its compounded return, when the effects sum to it).

    ``effects`` is one value per period (a leaf's effect), giving a number, or one row per period
    and one column per source, giving one number per source. A period return of -100% or less, or
    a non-finite number, raises `ValueError`.
    """
    values = np.asarray(effects, dtype=np.float64)
    returns = np.asarray(total_returns, dtype=np.float64)
    if values.ndim not in (1, 2) or values.shape[0] < 1 or returns.shape != (values.shape[0],):
        raise ValueError(
            "effects need one value (or one row) per period and total_returns one return per "
            f"period; got {values.shape} and {returns.shape}."
        )
    if not (np.isfinite(values).all() and np.isfinite(returns).all()):
        raise ValueError("period effects and returns must be finite numbers.")
    if (returns <= -1.0).any():
        raise ValueError("a period return of -100% or less cannot be linked: its log is undefined.")
    compounded = math.prod(1.0 + returns) - 1.0
    scale = _log_ratio(returns) / _log_ratio(np.array([compounded]))[0]
    if values.ndim == 1:
        return float((scale * values).sum())
    linked: FloatArray = (scale[:, None] * values).sum(axis=0)
    return linked


def _log_ratio(returns: FloatArray) -> FloatArray:
    """``ln(1 + r) / r`` elementwise, which is 1 at zero."""
    small = np.abs(returns) < 1e-12
    safe = np.where(small, 1.0, returns)
    ratio: FloatArray = np.where(small, 1.0, np.log1p(returns) / safe)
    return ratio
