"""The systematic differences `compare` names before it counts (compare plan, section 5), in numpy.

Each test reads only the values both sides have on the overlap, and a cell is equal under the rule
`compare` uses: ``abs(right - left) <= atol + rtol * abs(left)``. A column's scale, sign, and lag
are tested together, so a vendor in percent and one period late is named as both. A cause is named
when it explains more cells than plain equality does and at least half of a column's cells (an
offset needs 95%, as the plan says, and must explain more than the best scale, sign, and lag).
``normalize=True`` applies only the scale, sign, and lag causes that explain at least 95% of a
column's cells, and zeros written for blanks when they are 95% of the cells only the right side
fills. Once most columns move the same way, the same move is applied to every other column it does
not make worse, since a vendor's lag or units belong to its file. Offsets, levels against returns,
restatements, and probable renames are named and never applied. Nothing here reads a frame;
`compare` passes arrays in.
"""

from __future__ import annotations

import dataclasses
import math
from collections import Counter
from collections.abc import Sequence

import numpy as np

from quant_toolbox.quality._compare import close

SCALE_FACTORS = (100.0, 0.01, 10000.0, 0.0001)
SCALE_MEDIAN_TOLERANCE = 0.01  # the median ratio is within 1% of a factor
NAMED_SHARE = 0.5  # a scale, sign, or lag cause must explain half a column's cells to be named
APPLIED_SHARE = 0.95  # and 95% of them for normalize=True to apply it
OFFSET_SHARE = 0.95
FRAME_SHARE = 0.5  # the share of columns that must move the same way for the move to be the file's
LEVELS_MIN = 10  # values a column needs before its shape is read
LEVELS_AUTOCORRELATION = 0.95
RETURNS_CENTRE = 0.5  # |mean| at most half a standard deviation, centred near zero
RESTATED_MIN_COLUMNS = 3  # "every column" is weak evidence for fewer columns than this
RESTATED_MAX_SHARE = 0.05  # a restatement touches at most this share of the dates
RESTATED_BREAK_SHARE = 0.5  # and holds at least this share of the differing cells
RENAME_MIN_DATES = 3
RENAME_MIN_VALUES = 3  # distinct left values: agreement on a constant column is no evidence
RENAME_SHARE = 0.95
TRANSFORMABLE = ("scale", "sign", "lag")
LAG_TEXT = "right lags left by 1 period: a close against the next morning's print?"
LEAD_TEXT = "right leads left by 1 period"
ZEROS_TEXT = "right writes 0 where left is blank: a vendor's 0 for missing"
SHIFTS = ("none", "lag", "lead")


@dataclasses.dataclass(frozen=True, eq=False)
class Cause:
    """A systematic difference `compare` named, before its cells were counted.

    ``kind`` is ``scale``, ``sign``, ``lag`` (one period either way), ``offset``, ``levels`` (one
    side holds levels and the other holds returns), ``zeros`` (the right side writes 0 where the
    left is blank), ``dates`` (the sides date the same period differently, as ``dates="period"``
    matched them), or ``restatement`` (a date posted twice, or every column breaking on a few
    dates). ``column`` is the column it was found in, or None for the whole frame. ``share`` is the
    share of cells it explains: for a column, of the cells that have a value on both sides (for
    ``levels``, the share of those cells that break); for ``zeros``, of the cells only the right
    side fills; for ``dates``, of the matched periods whose dates differ; for a restatement, of the
    differing cells, or of a restated date's ids whose postings differ. ``applied`` is True when
    ``normalize=True`` (or, for ``dates`` and a posted restatement, `compare` itself) applied it.
    """

    kind: str
    column: str | None
    share: float
    text: str
    applied: bool = False


@dataclasses.dataclass(frozen=True)
class Move:
    """How a column's right values move to meet the left: a shift and a factor, and their kinds."""

    shift: str  # "none", "lag" (the right value one date later), or "lead"
    factor: float  # the right values are divided by it: 100 for percent, -1 for a sign flip
    kinds: tuple[str, ...]


def _scale_text(factor: float) -> str:
    """The name of a scale: percent against fractions for 100, its reverse for 0.01."""
    if factor == 100.0:
        return "right is left x 100: percent against fractions"
    if factor == 0.01:
        return "right is left x 0.01: fractions against percent"
    return f"right is left x {factor:g}: a scale difference"


def _texts(move: Move) -> list[tuple[str, str]]:
    """Each kind of a move with its text, in the order scale, sign, lag."""
    out = []
    size = abs(move.factor)
    if size != 1.0:
        out.append(("scale", _scale_text(size)))
    if move.factor < 0:
        out.append(("sign", "right is left with the sign flipped"))
    if move.shift == "lag":
        out.append(("lag", LAG_TEXT))
    elif move.shift == "lead":
        out.append(("lag", LEAD_TEXT))
    return out


def _kinds(shift: str, factor: float) -> tuple[str, ...]:
    """The cause kinds a shift and a factor make."""
    return tuple(kind for kind, _text in _texts(Move(shift, factor, ())))


def _factors(a: np.ndarray, moved: np.ndarray, valid: np.ndarray) -> list[float]:
    """The factors worth testing: 1, -1, and each scale (with its sign) near the median ratio."""
    found = [1.0, -1.0]
    nonzero = valid & (a != 0)
    if not bool(nonzero.any()):
        return found
    ratio = float(np.median(moved[nonzero] / a[nonzero]))
    for factor in SCALE_FACTORS:
        if ratio != 0 and abs(abs(ratio) / factor - 1) <= SCALE_MEDIAN_TOLERANCE:
            found.append(math.copysign(factor, ratio))
    return found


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


def _shifted(b: np.ndarray, nxt: np.ndarray, prv: np.ndarray, shift: str) -> np.ndarray:
    """The right values for a shift: as they are, one date later (a lag), or one earlier."""
    return {"none": b, "lag": nxt, "lead": prv}[shift]


def _differ(a: np.ndarray, moved: np.ndarray, atol: float, rtol: float) -> int:
    """The cells both have where the moved right value differs from the left."""
    valid = ~np.isnan(a) & ~np.isnan(moved)
    return int((valid & ~close(a, moved, atol, rtol)).sum())


def _column(
    a: np.ndarray,
    b: np.ndarray,
    nxt: np.ndarray,
    prv: np.ndarray,
    atol: float,
    rtol: float,
    name: str,
) -> tuple[list[Cause], tuple[Move, np.ndarray] | None]:
    """The causes of one column, and the move normalize would apply with its values, if any.

    ``a`` and ``b`` are the left and right values on the overlap; ``nxt`` and ``prv`` are the right
    values one date later and earlier in the right side's own dates (NaN where there is none).
    """
    both = ~np.isnan(a) & ~np.isnan(b)
    cells = int(both.sum())
    if cells == 0:
        return [], None
    plain = int((both & close(a, b, atol, rtol)).sum())
    if plain == cells:
        return [], None
    breaks = cells - plain

    # Scale, sign, and lag together: the move that makes the most cells equal, simplest first.
    best: tuple[int, Move, np.ndarray] = (plain, Move("none", 1.0, ()), b)
    for shift in SHIFTS:
        values = _shifted(b, nxt, prv, shift)
        valid = ~np.isnan(a) & ~np.isnan(values)
        for factor in _factors(a, values, valid):
            if shift == "none" and factor == 1.0:
                continue
            moved = values / factor
            count = int((valid & close(a, moved, atol, rtol)).sum())
            if count > best[0]:
                best = (count, Move(shift, factor, _kinds(shift, factor)), moved)
    count, move, moved = best
    share = min(1.0, count / cells)
    named = bool(move.kinds) and share >= NAMED_SHARE
    causes = [Cause(kind, name, share, text) for kind, text in _texts(move)] if named else []

    # Offset: right minus left is one constant on at least 95% of the dates, and explains more.
    offset = float(np.median((b - a)[both]))
    with np.errstate(invalid="ignore"):
        fits = both & (np.abs(b - a - offset) <= atol + rtol * np.abs(a))
    fitted = int(fits.sum())
    if fitted > max(plain, count if named else plain) and fitted / cells >= OFFSET_SHARE:
        sign = "+" if offset >= 0 else "-"
        text = f"right is left {sign} {abs(offset):g}: a fee, a spread, or a different basis"
        causes.append(Cause("offset", name, fitted / cells, text))

    # Levels against returns: one side holds levels, the other returns, and no move explains it.
    if cells >= LEVELS_MIN and not (named and share >= APPLIED_SHARE):
        left_shape = _shape(a[~np.isnan(a)])
        right_shape = _shape(b[~np.isnan(b)])
        text = ""
        if left_shape == "levels" and right_shape == "returns":
            text = "left holds levels, right holds returns"
        elif left_shape == "returns" and right_shape == "levels":
            text = "right holds levels, left holds returns"
        if text:
            causes.append(Cause("levels", name, breaks / cells, text))

    if named and share >= APPLIED_SHARE:
        return causes, (move, moved)
    return causes, None


def column_causes(
    left: np.ndarray,
    right: np.ndarray,
    nxt: np.ndarray,
    prv: np.ndarray,
    atol: Sequence[float],
    rtol: Sequence[float],
    names: Sequence[str],
) -> tuple[list[Cause], dict[str, tuple[Move, np.ndarray]]]:
    """The causes of every numeric column, and the moves normalize would apply, by column name.

    The matrices are dates by columns on the overlap; ``nxt`` and ``prv`` hold the right values one
    date later and earlier in the right side's own dates. When at least half the columns move the
    same way, that move is the file's: it is applied to each other column it leaves no worse (such
    as a column of zeros, which a lag cannot show), without naming a cause there.
    """
    causes: list[Cause] = []
    moves: dict[str, tuple[Move, np.ndarray]] = {}
    for j, name in enumerate(names):
        found, move = _column(left[:, j], right[:, j], nxt[:, j], prv[:, j], atol[j], rtol[j], name)
        causes.extend(found)
        if move is not None:
            moves[name] = move
    if not moves:
        return causes, moves
    common, used = Counter((move.shift, move.factor) for move, _ in moves.values()).most_common(1)[
        0
    ]
    if used < FRAME_SHARE * len(names):
        return causes, moves
    shift, factor = common
    named = {cause.column for cause in causes}
    for j, name in enumerate(names):
        if name in moves or name in named:
            continue
        a = left[:, j]
        moved = _shifted(right[:, j], nxt[:, j], prv[:, j], shift) / factor
        if _differ(a, moved, atol[j], rtol[j]) <= _differ(a, right[:, j], atol[j], rtol[j]):
            moves[name] = (Move(shift, factor, ()), moved)
    return causes, moves


def zeros(left: np.ndarray, right: np.ndarray) -> tuple[Cause | None, np.ndarray]:
    """Zeros written for blanks: the right side's exact zeros where the left is blank.

    Named when they are at least half of the cells only the right side fills; the mask of those
    cells is returned for normalize to blank, when they are 95% of them.
    """
    only_right = np.isnan(left) & ~np.isnan(right)
    zero = only_right & (right == 0)
    filled, count = int(only_right.sum()), int(zero.sum())
    if count == 0 or count / filled < NAMED_SHARE:
        return None, np.zeros(left.shape, dtype=bool)
    return Cause("zeros", None, count / filled, f"{ZEROS_TEXT} ({count:,} cells)"), zero


def restatement(
    breaking: np.ndarray, rows: Sequence[object], both: np.ndarray | None = None
) -> Cause | None:
    """A restated date: on a few dates, every column both sides fill (at least three) differs, and
    those dates hold most of the differing cells.

    ``breaking`` is a dates-by-columns boolean array (True where a cell differs); ``rows`` are the
    dates in the same order; ``both`` is True where both sides have a value (every cell if None).
    """
    filled = np.ones(breaking.shape, dtype=bool) if both is None else both
    breaking = breaking & filled
    dates, _columns = breaking.shape
    total = int(breaking.sum())
    if dates == 0 or total == 0:
        return None
    counted = filled.sum(axis=1)
    every = np.flatnonzero((counted >= RESTATED_MIN_COLUMNS) & (breaking.sum(axis=1) == counted))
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
    nxt: np.ndarray | None = None,
    prv: np.ndarray | None = None,
) -> tuple[tuple[str, str, float, int], ...]:
    """Probable renames: a left-only column whose values equal a right-only column's on most dates,
    as they are, or scaled, or one period apart (``nxt`` and ``prv`` hold the right-only values one
    date later and earlier).

    Agreement on a left column's most common value is no evidence (a steady return repeats), so
    the dates that value fills are left out, and at least ``RENAME_MIN_DATES`` others must agree.
    Each left column keeps its best match, and each right column its best left. Each result is
    (left name, right name, the share of dates that agree, the dates both have), best first.
    Nothing is applied.
    """
    if not left_names or not right_names:
        return ()
    shifted = {"none": right, "lag": nxt, "lead": prv}
    best: dict[str, tuple[float, int, str]] = {}
    for i, name in enumerate(left_names):
        values = left[:, i]
        present = ~np.isnan(values)
        distinct, counts = np.unique(values[present], return_counts=True)
        if len(distinct) < RENAME_MIN_VALUES:
            continue
        informative = present & (values != distinct[np.argmax(counts)])
        for other in shifted.values():
            if other is None:
                continue
            valid = informative[:, None] & ~np.isnan(other)
            count = valid.sum(axis=0)
            nonzero = valid & (values[:, None] != 0)
            with np.errstate(divide="ignore", invalid="ignore"):
                ratios = np.where(nonzero, other / values[:, None], np.nan)
            factors = [1.0]
            if bool(nonzero.any()):
                with np.errstate(all="ignore"):
                    median = np.nanmedian(ratios[:, nonzero.any(axis=0)], axis=0)
                for factor in SCALE_FACTORS:
                    if bool((np.abs(median / factor - 1) <= SCALE_MEDIAN_TOLERANCE).any()):
                        factors.append(factor)
            for factor in factors:
                moved = other / factor
                with np.errstate(invalid="ignore"):
                    agree = (
                        valid
                        & (
                            np.abs(moved - values[:, None])
                            <= atol[i] + rtol[i] * np.abs(values)[:, None]
                        )
                    ).sum(axis=0)
                for k, right_name in enumerate(right_names):
                    if count[k] < RENAME_MIN_DATES or agree[k] < RENAME_MIN_DATES:
                        continue
                    share = float(agree[k] / count[k])
                    if share >= RENAME_SHARE and share > best.get(name, (0.0, 0, ""))[0]:
                        total = int((present & ~np.isnan(other[:, k])).sum())
                        best[name] = (share, total, right_name)
    chosen: dict[str, tuple[str, float, int]] = {}
    for name, (share, total, right_name) in best.items():
        if right_name not in chosen or share > chosen[right_name][1]:
            chosen[right_name] = (name, share, total)
    found = [
        (name, right_name, share, total) for right_name, (name, share, total) in chosen.items()
    ]
    found.sort(key=lambda item: (-item[2], item[0], item[1]))
    return tuple(found)
