"""One asset under two ids: the pairing rule shared by `data` and `quality`.

A column ends where another starts, within a few periods, or the two overlap a little with equal
values. Positions are period numbers (row numbers, or the index of each date), so the rule counts
periods the same way in both layers. A private module of the package root, as `_splits.py` is.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

ID_GAP = 3  # the default periods a column may start after another ends (`QualityConfig`)
ID_OVERLAP = 3  # periods two columns may share, with equal values, and still be one asset
SAME_VALUE = 1e-12  # the tolerance `data.join_successors` joins equal values within


def id_pairs(
    spans: Mapping[str, tuple[int, int]],
    gap: int,
    agree: Callable[[str, str, int, int], bool],
) -> list[tuple[str, str, int, int]]:
    """Columns that are one asset under two ids: (old, new, old's last position, new's first).

    ``spans`` gives each column's first and last position with a value. The old column ends and
    the new one starts within ``gap`` periods of it, or they overlap by at most `ID_OVERLAP`
    periods where ``agree(old, new, first, last)`` says both have equal values. A column pairs at
    most once as an old and once as a new, the closest starts first.
    """
    candidates = []
    for old, (old_first, old_last) in spans.items():
        for new, (new_first, new_last) in spans.items():
            if new == old or not (old_first < new_first and old_last < new_last):
                continue
            lag = new_first - old_last  # 1 for the next period; 0 or less overlaps
            if not 1 - ID_OVERLAP <= lag <= gap:
                continue
            if lag <= 0 and not agree(old, new, new_first, old_last):
                continue
            candidates.append((abs(lag - 1), old, new, old_last, new_first))
    pairs: list[tuple[str, str, int, int]] = []
    olds: set[str] = set()
    news: set[str] = set()
    for _, old, new, last, first in sorted(candidates):
        if old not in olds and new not in news:
            olds.add(old)
            news.add(new)
            pairs.append((old, new, last, first))
    return pairs
