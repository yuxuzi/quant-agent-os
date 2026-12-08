"""ML researcher at Marsden AI Capital: walk-forward and purged k-fold splits for a model.

Quirks: an embargo of 5 bars and a purge of 3 bars, a sample of 103 bars that 5 folds do not
divide, an embargo on walk-forward splits (which the docstring says has no effect), and a signal
that reads one bar ahead. Every name and number is generated.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from _harness import Outcome
from numpy.typing import NDArray

from quant_toolbox.research import (
    look_ahead_bars,
    purged_kfold_splits,
    reversal,
    walk_forward_splits,
)

FloatArray = NDArray[np.float64]
WF_BARS, TRAIN, TEST, PURGE, EMBARGO = 200, 50, 20, 3, 5
KF_BARS, FOLDS = 103, 5


def np_kfold(n: int, folds: int, purge: int, embargo: int) -> list[tuple[NDArray[np.int64], range]]:
    """Contiguous test folds; train is every other bar less purge before and embargo after."""
    sizes = [n // folds + (1 if k < n % folds else 0) for k in range(folds)]
    starts = np.concatenate([[0], np.cumsum(sizes)[:-1]])
    out: list[tuple[NDArray[np.int64], range]] = []
    for start, size in zip(starts, sizes, strict=True):
        stop = int(start) + size
        keep = np.ones(n, dtype=bool)
        keep[max(0, int(start) - purge) : min(n, stop + embargo)] = False
        out.append((np.flatnonzero(keep), range(int(start), stop)))
    return out


def run(out: Path) -> Outcome:
    """Walk-forward and purged k-fold splits, with the embargo and purge checked bar by bar."""
    rng = np.random.default_rng(13)  # seed = scenario number
    o = Outcome()

    wf = walk_forward_splits(WF_BARS, TRAIN, TEST, purge=PURGE, embargo=EMBARGO)
    starts = list(range(0, WF_BARS - TRAIN - TEST + 1, TEST))  # step defaults to the test length
    o.close("walk-forward split count", float(len(wf)), float(len(starts)))
    for k, s in enumerate(starts):
        wf_train = range(s, s + TRAIN - PURGE)
        wf_test = range(s + TRAIN, s + TRAIN + TEST)
        got_train, got_test = wf[k]
        o.true(
            f"walk-forward split {k} train bars",
            list(got_train) == list(wf_train),
            f"{got_train} vs {wf_train}",
        )
        o.true(f"walk-forward split {k} test bars", got_test == wf_test, f"{got_test} vs {wf_test}")
    o.true(
        "embargo has no effect on walk-forward (as documented)",
        walk_forward_splits(WF_BARS, TRAIN, TEST, purge=PURGE, embargo=0) == wf,
    )
    o.true(
        "walk-forward train window longer than the data gives no splits",
        walk_forward_splits(10, 20, 5) == [],
    )
    o.finding(
        "walk_forward_splits(10, 20, 5) returns an empty list, no error (a 20-bar train on 10 bars)"
    )
    o.finding(
        "walk_forward_splits silently ignores embargo=50: "
        f"{len(walk_forward_splits(WF_BARS, TRAIN, TEST, embargo=50))} splits, as for embargo=0 "
        "(documented as 'no effect'); AGENTS.md says an ignored configuration is refused or "
        "warned about"
    )

    kf = purged_kfold_splits(KF_BARS, FOLDS, purge=PURGE, embargo=EMBARGO)
    want = np_kfold(KF_BARS, FOLDS, PURGE, EMBARGO)
    o.close("purged k-fold split count", float(len(kf)), float(FOLDS))
    o.close("test folds cover every bar once", float(sum(len(t) for _, t in kf)), float(KF_BARS))
    o.true(
        "first n % folds folds are one bar longer",
        [len(t) for _, t in kf] == [21, 21, 21, 20, 20],
        str([len(t) for _, t in kf]),
    )
    for k, ((train, test), (want_train, want_test)) in enumerate(zip(kf, want, strict=True)):
        o.true(f"fold {k} test range", test == want_test, f"{test} vs {want_test}")
        o.true(
            f"fold {k} train bars",
            np.array_equal(np.sort(train), want_train),
            f"{len(train)} vs {len(want_train)} bars",
        )
        lo, hi = test.start - PURGE, test.stop + EMBARGO
        near = [int(i) for i in train if lo <= i < hi]
        o.true(f"fold {k}: no train bar within purge or embargo", not near, f"bars {near[:5]}")

    prices = np.exp(np.cumsum(rng.normal(0.0, 0.01, (60, 4)), axis=0))

    def peek(p: FloatArray) -> FloatArray:
        """Reads one bar ahead: the signal at bar t uses the price of bar t + 1."""
        sig = np.full(p.shape, np.nan)
        sig[:-1] = p[1:] / p[:-1] - 1.0
        return sig

    o.true(
        "honest reversal has no look-ahead bars",
        look_ahead_bars(lambda p: reversal(p, 3), prices) == [],
    )
    bad = look_ahead_bars(peek, prices)
    o.true("look_ahead_bars flags the one-bar peek", len(bad) > 0, f"{len(bad)} bars")

    o.refuses("folds=1", lambda: purged_kfold_splits(KF_BARS, 1), (ValueError,), mentions="folds")
    o.refuses(
        "embargo longer than the data",
        lambda: purged_kfold_splits(100, 4, embargo=200),
        (ValueError,),
        mentions="embargo",
    )
    return o
