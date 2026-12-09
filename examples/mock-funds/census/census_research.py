"""The census funds' research files: candidate signals a researcher would search among.

This is the funds' side and imports nothing of the platform. For a built fund it reads
``<slug>_returns.csv`` and writes, beside it, candidate scores with dates by assets:

- ``<slug>_cand_planted.csv``: a real but noisy edge. The score at date t carries ``strength``
  times the standardized return of t + 2, so a backtest at lag 1 earns it;
- ``<slug>_cand_noise<i>.csv``: pure noise, ``noise`` of them;
- ``<slug>_cand_leak.csv``: the return of t + 1 itself, a look-ahead that pays only at lag 0.

It returns, and writes as ``research_answers.json``, which candidate is real and how strong.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

DEFAULT_SEED = 20261208


def write_candidates(
    folder: Path,
    slug: str,
    *,
    strength: float = 0.4,
    noise: int = 4,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Write ``slug``'s candidate signals into ``folder`` and return what they are."""
    returns = pd.read_csv(folder / f"{slug}_returns.csv", index_col="date")
    values = returns.to_numpy(dtype=float)
    rng = np.random.default_rng([seed, sum(map(ord, slug))])
    mean = np.nanmean(values, axis=0)
    std = np.nanstd(values, axis=0)
    std[std == 0] = 1.0  # a cash sleeve: no edge to plant
    z = np.nan_to_num((values - mean) / std)

    def write(name: str, score: np.ndarray) -> str:
        dataset = f"{slug}_cand_{name}"
        frame = pd.DataFrame(score, index=returns.index, columns=returns.columns)
        frame.round(8).to_csv(folder / f"{dataset}.csv")
        return dataset

    planted = np.zeros_like(z)
    planted[:-2] = strength * z[2:]
    planted += rng.standard_normal(z.shape)
    leak = np.zeros_like(z)
    leak[:-1] = np.nan_to_num(values[1:])
    answers: dict[str, Any] = {
        "planted": write("planted", planted),
        "strength": strength,
        "noise": [write(f"noise{i}", rng.standard_normal(z.shape)) for i in range(noise)],
        "leak": write("leak", leak),
        "rows": len(returns),
        "assets": returns.shape[1],
    }
    (folder / "research_answers.json").write_text(
        json.dumps(answers, indent=2, sort_keys=True), encoding="utf-8"
    )
    return answers


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python census_research.py FUND_DIR SLUG")
    print(json.dumps(write_candidates(Path(sys.argv[1]), sys.argv[2]), indent=2))
