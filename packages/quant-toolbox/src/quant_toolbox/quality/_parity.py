"""Parity of a rebuild against a reference, stage by stage, with candidate patterns when it fails.

A firm moving a model compares its stages (signal, target, applied weights or holdings, P&L)
with the legacy model's saved run, in that order: the first stage that differs is where to
look first. Each stage is an array of bars by assets (or one series), compared cell by cell with
numpy's rule, ``abs(result - reference) <= atol + rtol * abs(reference)``, with its own
tolerance when it needs one. An absolute tolerance alone cannot hold on dollar values near 1e8
(finding BA-101), so the default tolerance has a relative part too.

When a stage differs, its report names the first differing row and column with both values,
the largest absolute and relative gaps, the rows around the first difference, and the candidate
patterns it fits, as `quality.frame.compare` finds them: a constant scale, a sign flip, a lag or
lead of one row, a constant offset, or none of these (finding BA-44). A candidate pattern is a
description with its evidence (the share of the column's cells it explains), not an established
cause: when several fit, none is established, and a pattern that fits can still be a coincidence.
Trades and other events are compared as sets with `assert_same_events`, not as numbers.

The reference is never rewritten here: a reference changes only when a person regenerates it.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from quant_toolbox.quality._causes import column_causes
from quant_toolbox.quality._compare import close

MISSING = ("match", "ignore")
DEFAULT_RTOL = 1e-12
DEFAULT_ATOL = 1e-12
_SHOWN = 5  # events listed when two event sets differ


@dataclass(frozen=True)
class Tolerance:
    """How one stage is compared: ``abs(result - reference) <= atol + rtol * abs(reference)``.

    ``missing="match"`` counts a value blank on one side only as a difference (two blanks are
    equal); ``missing="ignore"`` leaves out every cell blank on either side.
    """

    rtol: float = DEFAULT_RTOL
    atol: float = DEFAULT_ATOL
    missing: str = "match"

    def __post_init__(self) -> None:
        if self.missing not in MISSING:
            raise ValueError(f"missing must be one of {', '.join(MISSING)}, not {self.missing!r}.")
        if not (self.rtol >= 0 and self.atol >= 0):
            raise ValueError("rtol and atol must be zero or more.")


@dataclass(frozen=True)
class StageParity:
    """One stage's comparison. ``first`` is the first differing cell as (row, column) labels, with
    ``reference_value`` and ``result_value`` there; ``max_abs`` and ``max_rel`` are the largest gaps
    over cells both sides have; ``causes`` hold the candidate patterns the difference fits, each
    with its evidence (the field keeps its name; a pattern is not an established cause);
    ``window`` shows the rows around the first difference, in that column;
    ``problem`` is set when the stage could not be compared at all
    (a different shape, or a stage missing on one side)."""

    stage: str
    ok: bool
    cells: int
    differing: int
    first: tuple[Hashable, Hashable] | None = None
    reference_value: float = math.nan
    result_value: float = math.nan
    max_abs: float = 0.0
    max_rel: float = 0.0
    causes: tuple[str, ...] = ()
    window: tuple[tuple[Hashable, float, float], ...] = ()
    problem: str = ""

    def text(self) -> str:
        """The stage's result in a few lines, for a test failure or a log."""
        if self.problem:
            return f"{self.stage}: {self.problem}"
        if self.ok:
            return f"{self.stage}: equal ({self.cells} cells, largest gap {self.max_abs:.3g})"
        row, column = self.first if self.first is not None else ("?", "?")
        lines = [
            f"{self.stage}: {self.differing} of {self.cells} cells differ; first at row {row}, "
            f"column {column}: reference {self.reference_value!r}, result {self.result_value!r}",
            f"  largest gap: {self.max_abs:.6g} absolute, {self.max_rel:.6g} relative",
        ]
        lines += [f"  candidate pattern: {cause}" for cause in self.causes] or [
            "  no candidate pattern explains it: no constant scale, sign, lag, or offset fits"
        ]
        if len(self.causes) > 1:
            lines.append("  several candidate patterns fit; none is established as the cause")
        if self.window:
            lines.append(f"  rows around it (column {column}): row, reference, result")
            lines += [f"    {label}: {ref!r}, {res!r}" for label, ref, res in self.window]
        return "\n".join(lines)


@dataclass(frozen=True)
class Parity:
    """Every stage's comparison, in the order given. ``first_failure`` is where to look first."""

    stages: tuple[StageParity, ...]

    @property
    def ok(self) -> bool:
        """True when every stage is equal within its tolerance."""
        return all(stage.ok for stage in self.stages)

    @property
    def first_failure(self) -> StageParity | None:
        """The first stage that differs, or None."""
        return next((stage for stage in self.stages if not stage.ok), None)

    def text(self) -> str:
        """Every stage, one block each; stages after the first failure are marked as downstream."""
        failure = self.first_failure
        blocks: list[str] = []
        after = False
        for stage in self.stages:
            block = stage.text()
            if after and not stage.ok:
                block += "\n  (downstream of the first failing stage)"
            blocks.append(block)
            after = after or stage is failure
        return "\n".join(blocks)


def _labels(value: Any, axis: str, size: int) -> list[Hashable]:
    """A pandas object's index or columns, or positions, without importing pandas."""
    labels = getattr(value, axis, None)
    if labels is not None and len(labels) == size:
        return list(labels)
    return list(range(size))


def _matrix(value: Any) -> tuple[np.ndarray, list[Hashable], list[Hashable]]:
    """A stage as a float matrix of rows by columns, with its row and column labels."""
    array = np.asarray(value, dtype=float)
    if array.ndim == 0:
        array = array.reshape(1, 1)
    if array.ndim == 1:
        name = getattr(value, "name", None)
        return array.reshape(-1, 1), _labels(value, "index", array.size), [name or 0]
    if array.ndim != 2:
        raise ValueError(f"a stage must be one series or a matrix, not {array.ndim} dimensions")
    return array, _labels(value, "index", array.shape[0]), _labels(value, "columns", array.shape[1])


_SIDE = re.compile(r"\b(right|left)\b")


def _reworded(text: str) -> str:
    """A compare cause's text with its sides named for parity: the result against the reference."""
    return _SIDE.sub(lambda match: "result" if match.group(1) == "right" else "reference", text)


def _stage(
    name: str, result: Any, reference: Any, tolerance: Tolerance, window: int
) -> StageParity:
    try:
        ref, rows, columns = _matrix(reference)
        res, _, _ = _matrix(result)
    except (TypeError, ValueError) as error:
        return StageParity(name, False, 0, 0, problem=f"cannot be compared: {error}")
    if ref.shape != res.shape:
        return StageParity(
            name,
            False,
            0,
            0,
            problem=f"shape {res.shape} differs from the reference's {ref.shape}",
        )
    blank_ref, blank_res = np.isnan(ref), np.isnan(res)
    both = ~blank_ref & ~blank_res
    equal = close(ref, res, tolerance.atol, tolerance.rtol) | (blank_ref & blank_res)
    compared = both if tolerance.missing == "ignore" else np.ones(ref.shape, dtype=bool)
    differ = compared & ~equal
    with np.errstate(invalid="ignore", divide="ignore"):
        gaps = np.where(both, np.abs(res - ref), 0.0)
        rel = np.where(both & (ref != 0), gaps / np.abs(np.where(ref == 0, 1.0, ref)), 0.0)
    max_abs = float(np.nanmax(gaps)) if gaps.size else 0.0
    max_rel = float(np.nanmax(rel)) if rel.size else 0.0
    cells, count = int(compared.sum()), int(differ.sum())
    if count == 0:
        return StageParity(name, True, cells, 0, max_abs=max_abs, max_rel=max_rel)

    i, j = (int(index) for index in np.argwhere(differ)[0])
    lo, hi = max(0, i - window), min(ref.shape[0], i + window + 1)
    shown = tuple((rows[k], float(ref[k, j]), float(res[k, j])) for k in range(lo, hi))
    later = np.full(res.shape, np.nan)
    earlier = np.full(res.shape, np.nan)
    later[:-1], earlier[1:] = res[1:], res[:-1]
    width = ref.shape[1]
    found, _ = column_causes(
        ref,
        res,
        later,
        earlier,
        [tolerance.atol] * width,
        [tolerance.rtol] * width,
        [str(column) for column in columns],
    )
    causes = tuple(
        f"{_reworded(cause.text)} (column {cause.column}, {cause.share:.0%} of its cells)"
        for cause in found
    )
    return StageParity(
        name,
        False,
        cells,
        count,
        first=(rows[i], columns[j]),
        reference_value=float(ref[i, j]),
        result_value=float(res[i, j]),
        max_abs=max_abs,
        max_rel=max_rel,
        causes=causes,
        window=shown,
    )


def parity_report(
    stages: Mapping[str, Any],
    reference: Mapping[str, Any],
    *,
    rtol: float = DEFAULT_RTOL,
    atol: float = DEFAULT_ATOL,
    missing: str = "match",
    tolerances: Mapping[str, Tolerance] | None = None,
    window: int = 2,
) -> Parity:
    """Compare each stage of a rebuild with the reference's stage of the same name, in order.

    ``stages`` and ``reference`` map stage names (such as signal, target, weights, pnl) to arrays of
    bars by assets, or one series; pandas objects work, and their labels name the rows and columns
    in the report. ``rtol``, ``atol``, and ``missing`` apply to every stage that ``tolerances`` does
    not name. A stage on one side only fails. Nothing is raised for a difference: read ``ok`` and
    ``text()``, or call `assert_parity`.

    Args:
        stages: The rebuild's stages, in the order they are computed.
        reference: The reference run's stages by the same names.
        rtol: Relative tolerance against the reference value.
        atol: Absolute tolerance.
        missing: ``"match"`` (a blank on one side only differs) or ``"ignore"``.
        tolerances: A `Tolerance` for any stage that needs its own.
        window: Rows shown on each side of a stage's first difference.
    """
    default = Tolerance(rtol=rtol, atol=atol, missing=missing)
    own = dict(tolerances or {})
    unknown = sorted(set(own) - set(stages) - set(reference))
    if unknown:
        raise ValueError(f"tolerances name stages that are not compared: {', '.join(unknown)}")
    if window < 0:
        raise ValueError("window must be zero or more.")
    results: list[StageParity] = []
    for name in [*stages, *(name for name in reference if name not in stages)]:
        if name not in reference:
            results.append(StageParity(name, False, 0, 0, problem="not in the reference"))
        elif name not in stages:
            results.append(StageParity(name, False, 0, 0, problem="missing from the result"))
        else:
            tolerance = own.get(name, default)
            results.append(_stage(name, stages[name], reference[name], tolerance, window))
    return Parity(tuple(results))


def assert_parity(
    stages: Mapping[str, Any],
    reference: Mapping[str, Any],
    *,
    rtol: float = DEFAULT_RTOL,
    atol: float = DEFAULT_ATOL,
    missing: str = "match",
    tolerances: Mapping[str, Tolerance] | None = None,
    window: int = 2,
) -> Parity:
    """Assert every stage matches the reference; on failure, say where and name candidate patterns.

    The arguments are `parity_report`'s. The ``AssertionError`` names the first stage that differs,
    its first differing row and column with both values, the largest gaps, the rows around it, and
    any candidate pattern (a constant scale, sign, lag, or offset) that fits it, with the share of
    cells it explains, none established as the cause; later stages are listed after it.
    Returns the `Parity` when every stage passes.
    """
    report = parity_report(
        stages,
        reference,
        rtol=rtol,
        atol=atol,
        missing=missing,
        tolerances=tolerances,
        window=window,
    )
    failure = report.first_failure
    assert failure is None, (
        f"Parity fails first at stage {failure.stage!r}.\n{report.text()}" if failure else ""
    )
    return report


def assert_same_events(
    events: Iterable[Hashable], reference: Iterable[Hashable], *, name: str = "events"
) -> None:
    """Assert two collections of events (trades, rebalances, entries) hold the same events.

    Events are compared as multisets of hashable values, such as ``(date, asset, side)`` tuples, so
    their order does not matter and a repeated event counts twice. Round any quantity in an event to
    the precision that matters first, or compare the quantities as a stage with `assert_parity`.
    The ``AssertionError`` lists the first events missing from the result and the first extra ones.
    """
    have, want = Counter(events), Counter(reference)
    if have == want:
        return
    missing = sorted((want - have).elements(), key=repr)
    extra = sorted((have - want).elements(), key=repr)
    lines = [f"{name}: {len(missing)} missing from the result, {len(extra)} extra in it"]
    for label, items in (("missing", missing), ("extra", extra)):
        if items:
            more = f" (and {len(items) - _SHOWN} more)" if len(items) > _SHOWN else ""
            lines.append(f"  {label}: {', '.join(repr(item) for item in items[:_SHOWN])}{more}")
    raise AssertionError("\n".join(lines))


__all__ = [
    "Parity",
    "StageParity",
    "Tolerance",
    "assert_parity",
    "assert_same_events",
    "parity_report",
]
