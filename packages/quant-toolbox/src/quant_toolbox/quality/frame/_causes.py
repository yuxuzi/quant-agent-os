"""The systematic differences `compare` names before it counts (compare plan, section 5), in numpy.

Each test reads only the values both sides have on the overlap, and a cell is equal under the rule
`compare` uses: ``abs(right - left) <= atol + rtol * abs(left)``. A cause is named when it explains
more cells than plain equality does and at least half of a column's cells (an offset needs 95%, as
the plan says). ``normalize=True`` applies only the scale, sign, and lag causes that explain at
least 95% of a column's cells. Offsets, levels against returns, restatements, and probable renames
are named and never applied. Nothing here reads a frame; `compare` passes arrays in.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Sequence

import numpy as np

SCALE_FACTORS = (100.0, 0.01, 10000.0, 0.0001)
SCALE_MEDIAN_TOLERANCE = 0.01  # the median ratio is within 1% of a factor
NAMED_SHARE = 0.5  # a scale, sign, or lag cause must explain half a column's cells to be named
APPLIED_SHARE = 0.95  # and 95% of them for normalize=True to apply it
OFFSET_SHARE = 0.95
LEVELS_MIN = 10  # values a column needs before its shape is read
LEVELS_AUTOCORRELATION = 0.95
RETURNS_CENTRE = 0.5  # |mean| at most half a standard deviation, centred near zero
RESTATED_MIN_COLUMNS = 3  # "every column" is weak evidence for fewer columns than this
RESTATED_MAX_SHARE = 0.05  # a restatement touches at most this share of the dates
RESTATED_BREAK_SHARE = 0.5  # and holds at least this share of the breaks
RENAME_MIN_DATES = 3
RENAME_MIN_VALUES = 3  # distinct left values: agreement on a constant column is no evidence
RENAME_SHARE = 0.95
TRANSFORMABLE = ("scale", "sign", "lag")


@dataclasses.dataclass(frozen=True, eq=False)
class Cause:
    """A systematic difference `compare` named, before its cells were counted.

    ``kind`` is ``scale``, ``sign``, ``lag`` (one period either way), ``offset``, ``levels`` (one
    side holds levels and the other holds returns), or ``restatement`` (every column breaks on a
    few dates). ``column`` is the column it was found in, or None for the whole frame. ``share`` is
    the share of cells it explains: for a column, of the cells that have a value on both sides (for
    ``levels``, the share of those cells that break); for a restatement, the share of the breaks.
    ``applied`` is True when ``normalize=True`` applied it to the comparison.
    """

    kind: str
    column: str | None
    share: float
    text: str
    applied: bool = False


def _close(left: np.ndarray, right: np.ndarray, atol: float, rtol: float) -> np.ndarray:
    """Whether each right value is equal to its left, by numpy's isclose rule; NaN is not equal."""
    with np.errstate(invalid="ignore"):
        return np.asarray(np.abs(right - left) <= atol + rtol * np.abs(left), dtype=bool)


def _scale_text(factor: float) -> str:
    """The name of a scale: percent against fractions for 100, its reverse for 0.01."""
    if factor == 100.0:
        return "right is left x 100: percent against fractions"
    if factor == 0.01:
        return "right is left x 0.01: fractions against percent"
    return f"right is left x {factor:g}: a scale difference"


def _shape(values: np.ndarray) -> str | None:
    """'levels' for a positive, slowly moving series; 'returns' for one centred near zero."""
    if len(values) < LEVELS_MIN:
        return None
    spread = float(values.std())
    if spread == 0:
        return None
    if bool(np.all(values > 0)):
        with np.errstate(all="ignore"):
            autocorrelation = float(np.corrcoef(values[:-1], values[1:])[0, 1])
        if np.isfinite(autocorrelation) and autocorrelation >= LEVELS_AUTOCORRELATION:
            return "levels"
    if abs(float(values.mean())) <= RETURNS_CENTRE * spread:
        return "returns"
    return None


def _column(
    a: np.ndarray,
    b: np.ndarray,
    nxt: np.ndarray,
    prv: np.ndarray,
    atol: float,
    rtol: float,
    name: str,
) -> tuple[list[Cause], tuple[str, np.ndarray] | None]:
    """The causes of one column, and the transformed right values normalize would apply, if any.

    ``a`` and ``b`` are the left and right values on the overlap; ``nxt`` and ``prv`` are the right
    values one date later and earlier in the right side's own dates (NaN where there is none).
    """
    both = ~np.isnan(a) & ~np.isnan(b)
    cells = int(both.sum())
    if cells == 0:
        return [], None
    plain = int((both & _close(a, b, atol, rtol)).sum())
    if plain == cells:
        return [], None
    breaks = cells - plain
    candidates: list[tuple[str, float, str, np.ndarray | None]] = []

    # Scale: the median ratio is near a known factor, and the scaled right values are equal.
    nonzero = both & (a != 0)
    if bool(nonzero.any()):
        ratio = float(np.median(b[nonzero] / a[nonzero]))
        best: tuple[float, int, np.ndarray] | None = None
        for factor in SCALE_FACTORS:
            if abs(ratio / factor - 1) > SCALE_MEDIAN_TOLERANCE:
                continue
            moved = b / factor
            count = int((both & _close(a, moved, atol, rtol)).sum())
            beats = best is None or count > best[1]
            if count > plain and count / cells >= NAMED_SHARE and beats:
                best = (factor, count, moved)
        if best is not None:
            factor, count, moved = best
            candidates.append(("scale", count / cells, _scale_text(factor), moved))

    # Sign: right equals minus left.
    flipped = -b
    count = int((both & _close(a, flipped, atol, rtol)).sum())
    if count > plain and count / cells >= NAMED_SHARE:
        candidates.append(("sign", count / cells, "right is left with the sign flipped", flipped))

    # Lag: right is shifted one period, either way, and matches left on more dates than unshifted.
    lags: list[tuple[int, str, np.ndarray]] = []
    for moved, text in (
        (nxt, "right lags left by 1 period: a close against the next morning's print?"),
        (prv, "right leads left by 1 period"),
    ):
        shifted = ~np.isnan(a) & ~np.isnan(moved)
        count = int((shifted & _close(a, moved, atol, rtol)).sum())
        if count > plain and count / cells >= NAMED_SHARE:
            lags.append((count, text, moved))
    if lags:
        count, text, moved = max(lags, key=lambda item: item[0])
        candidates.append(("lag", count / cells, text, moved))

    # Offset: right minus left is one constant on at least 95% of the dates.
    offset = float(np.median((b - a)[both]))
    with np.errstate(invalid="ignore"):
        fits = both & (np.abs(b - a - offset) <= atol + rtol * np.abs(a))
    count = int(fits.sum())
    if count > plain and count / cells >= OFFSET_SHARE:
        sign = "+" if offset >= 0 else "-"
        text = f"right is left {sign} {abs(offset):g}: a fee, a spread, or a different basis"
        candidates.append(("offset", count / cells, text, None))

    # Levels against returns: one side holds levels, the other holds returns.
    if cells >= LEVELS_MIN:
        left_shape = _shape(a[~np.isnan(a)])
        right_shape = _shape(b[~np.isnan(b)])
        text = ""
        if left_shape == "levels" and right_shape == "returns":
            text = "left holds levels, right holds returns"
        elif left_shape == "returns" and right_shape == "levels":
            text = "right holds levels, left holds returns"
        if text:
            candidates.append(("levels", breaks / cells, text, None))

    causes = [
        Cause(kind=kind, column=name, share=share, text=text)
        for kind, share, text, _moved in candidates
    ]
    movable = [
        (kind, share, moved)
        for kind, share, _text, moved in candidates
        if kind in TRANSFORMABLE and share >= APPLIED_SHARE and moved is not None
    ]
    if not movable:
        return causes, None
    kind, _share, moved = max(movable, key=lambda item: item[1])
    return causes, (kind, moved)


def column_causes(
    left: np.ndarray,
    right: np.ndarray,
    nxt: np.ndarray,
    prv: np.ndarray,
    atol: Sequence[float],
    rtol: Sequence[float],
    names: Sequence[str],
) -> tuple[list[Cause], dict[str, tuple[str, np.ndarray]]]:
    """The causes of every numeric column, and the values normalize would apply, by column name.

    The matrices are dates by columns on the overlap; ``nxt`` and ``prv`` hold the right values one
    date later and earlier in the right side's own dates.
    """
    causes: list[Cause] = []
    moves: dict[str, tuple[str, np.ndarray]] = {}
    for j, name in enumerate(names):
        found, move = _column(left[:, j], right[:, j], nxt[:, j], prv[:, j], atol[j], rtol[j], name)
        causes.extend(found)
        if move is not None:
            moves[name] = move
    return causes, moves


def restatement(breaking: np.ndarray, rows: Sequence[object]) -> Cause | None:
    """A restated date: every column (at least three) breaks on a few dates, and those dates hold
    most breaks.

    ``breaking`` is a dates-by-columns boolean array (True where a cell is not equal); ``rows`` are
    the dates in the same order.
    """
    dates, columns = breaking.shape
    total = int(breaking.sum())
    if columns < RESTATED_MIN_COLUMNS or dates == 0 or total == 0:
        return None
    every = np.flatnonzero(breaking.all(axis=1))
    if not 0 < len(every) <= max(1, math.floor(RESTATED_MAX_SHARE * dates)):
        return None
    share = float(breaking[every].sum() / total)
    if share < RESTATED_BREAK_SHARE:
        return None
    shown = [str(rows[i])[:10] for i in every[:3]]
    listed = ", ".join(shown) + (", and more" if len(every) > len(shown) else "")
    if len(every) == 1:
        text = f"every column differs on {listed}: a restated date"
    else:
        text = f"every column differs on {listed}: restated dates"
    return Cause(kind="restatement", column=None, share=share, text=text)


def renames(
    left: np.ndarray,
    right: np.ndarray,
    left_names: Sequence[str],
    right_names: Sequence[str],
    atol: Sequence[float],
    rtol: Sequence[float],
) -> tuple[tuple[str, str, float, int], ...]:
    """Probable renames: a left-only column whose values equal a right-only column's on most dates.

    The matrices are dates by columns on the overlap. Each result is (left name, right name, the
    share of dates that agree, the dates both have), best first. Nothing is applied.
    """
    found: list[tuple[str, str, float, int]] = []
    if not left_names or not right_names:
        return ()
    for i, name in enumerate(left_names):
        values = left[:, i]
        present = ~np.isnan(values)
        if len(np.unique(values[present])) < RENAME_MIN_VALUES:
            continue
        both = present[:, None] & ~np.isnan(right)
        count = both.sum(axis=0)
        with np.errstate(invalid="ignore"):
            close = both & (
                np.abs(right - values[:, None]) <= atol[i] + rtol[i] * np.abs(values)[:, None]
            )
        agree = close.sum(axis=0)
        for k, other in enumerate(right_names):
            if count[k] >= RENAME_MIN_DATES and agree[k] / count[k] >= RENAME_SHARE:
                found.append((name, other, float(agree[k] / count[k]), int(count[k])))
    found.sort(key=lambda item: (-item[2], item[0], item[1]))
    return tuple(found)
