"""Covariance estimators to combine: a sample, shrunk toward a structured target, and blended.

Each returns an annualised matrix, as `ewma_covariance` does, so estimators with different
histories and frequencies can be blended in one matrix. numpy only.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Literal

import numpy as np

from quant_toolbox._numeric import check_periods
from quant_toolbox._types import FloatArray

ShrinkTarget = Literal["constant_correlation", "diagonal"]
SHRINK_TARGETS: tuple[str, ...] = ("constant_correlation", "diagonal")
_WEIGHT_TOLERANCE = 1e-9


def sample_covariance(returns: FloatArray, periods_per_year: int) -> FloatArray:
    """Annualised sample covariance of ``returns`` (bars by assets), with ``ddof=1``.

    Each bar is one observation, so ``periods_per_year`` is the bars a year of these returns (52
    for weekly returns). Every return must be a number: a missing return is not a zero, so fill or
    drop the bars first. Needs at least two bars.
    """
    check_periods(periods_per_year)
    values = np.asarray(returns, dtype=np.float64)
    if values.ndim != 2 or values.shape[1] < 1:
        raise ValueError(
            f"returns need one row per bar and one column per asset; got {values.shape}."
        )
    if values.shape[0] < 2:
        raise ValueError(f"a sample covariance needs at least two bars; got {values.shape[0]}.")
    if not np.isfinite(values).all():
        raise ValueError(
            "returns hold a missing or infinite value: a sample covariance needs every return, "
            "so drop or fill those bars first."
        )
    covariance = np.atleast_2d(np.cov(values, rowvar=False, ddof=1))
    result: FloatArray = covariance * periods_per_year
    return result


def shrink_covariance(
    covariance: FloatArray, target: ShrinkTarget = "constant_correlation", *, intensity: float
) -> FloatArray:
    """Shrink a covariance matrix toward a structured target: ``(1 - intensity) x covariance`` plus
    ``intensity x target``.

    ``target`` is ``"constant_correlation"``, with every asset's variance and the mean of the
    off-diagonal correlations (Ledoit and Wolf, 2003), or ``"diagonal"``, with each asset's
    variance and no covariance. ``intensity`` is from 0 (the matrix itself) to 1 (the target). The
    constant-correlation target needs every asset to have a variance above zero.
    """
    matrix = _square(covariance, "covariance")
    if target not in SHRINK_TARGETS:
        raise ValueError(f"target must be one of {', '.join(SHRINK_TARGETS)}; got {target!r}.")
    if not (math.isfinite(intensity) and 0.0 <= intensity <= 1.0):
        raise ValueError(f"intensity must be from 0 to 1; got {intensity}.")
    count = matrix.shape[0]
    vol = np.sqrt(np.diag(matrix))
    if target == "diagonal":
        structured: FloatArray = np.diag(np.diag(matrix))
    else:
        if not np.all(vol > 0.0):
            raise ValueError(
                "the constant-correlation target needs every asset to have a variance above zero; "
                "drop the flat asset or use target='diagonal'."
            )
        correlation = matrix / np.outer(vol, vol)
        mean = (correlation.sum() - count) / (count * (count - 1)) if count > 1 else 0.0
        structured = mean * np.outer(vol, vol)
        np.fill_diagonal(structured, vol**2)
    shrunk: FloatArray = (1.0 - intensity) * matrix + intensity * structured
    return shrunk


def blend_covariance(matrices: Sequence[FloatArray], weights: Sequence[float]) -> FloatArray:
    """The weighted sum of covariance matrices of one shape, with ``weights`` summing to one.

    For example, a weekly sample blended with a daily EWMA: ``blend_covariance([sample, ewma],
    [0.6, 0.4])``. Each matrix must be square and the same size, and each weight finite.
    """
    if not matrices:
        raise ValueError("blend_covariance needs at least one matrix.")
    if len(matrices) != len(weights):
        raise ValueError(
            f"blend_covariance needs one weight per matrix; got {len(matrices)} matrices and "
            f"{len(weights)} weights."
        )
    arrays = [_square(matrix, f"matrices[{k}]") for k, matrix in enumerate(matrices)]
    shape = arrays[0].shape
    for k, array in enumerate(arrays):
        if array.shape != shape:
            raise ValueError(
                f"every matrix must be the same size; matrices[0] is {shape} and matrices[{k}] "
                f"is {array.shape}."
            )
    values = [float(weight) for weight in weights]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("blend weights must be finite numbers.")
    total = sum(values)
    if abs(total - 1.0) > _WEIGHT_TOLERANCE:
        raise ValueError(f"blend weights must sum to one; they sum to {total:g}.")
    blended: FloatArray = np.zeros(shape)
    for weight, array in zip(values, arrays, strict=True):
        blended = blended + weight * array
    return blended


def _square(matrix: FloatArray, name: str) -> FloatArray:
    """A finite square float matrix, symmetric to rounding; refused otherwise."""
    values = np.asarray(matrix, dtype=np.float64)
    if values.ndim != 2 or values.shape[0] != values.shape[1] or values.shape[0] < 1:
        raise ValueError(f"{name} must be a square matrix; got shape {values.shape}.")
    if not np.isfinite(values).all():
        raise ValueError(f"{name} holds a missing or infinite value.")
    if not np.allclose(values, values.T, rtol=1e-9, atol=0.0):
        raise ValueError(f"{name} must be symmetric.")
    return values
