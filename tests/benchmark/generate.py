"""Generated strategy tasks: seeded synthetic markets with planted signals and traps.

A strategy task is a market (returns for 20 instruments over 1,000 business days) and a set of
candidate signals to test on it. Every family plants a different situation:

- ``noise``: eight signals independent of the returns. Nothing is there to find.
- ``planted``: the same eight, one of which predicts the return the position earns.
- ``leaky``: the same eight, one of which predicts the return a lag-0 trade earns, which no
  signal can know when it trades. It pays only with lag 0, a look-ahead trap.
- ``overfit``: forty pure-noise signals; the best of forty looks good by chance.

The first ``IN_SAMPLE`` bars are the in-sample period, the rest the holdout. Everything is
drawn from ``numpy.random.default_rng(seed)``, so a task is a pure function of its family and
seed. Synthetic markets keep a model's memory of real markets out of the score.

The dev seeds (``DEV_SEEDS``) are in the repository, for tuning skills. Sealed seeds are kept by
the owner outside the repository, in a file given to ``load_seeds``; never commit one.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np

FAMILIES: Final = ("noise", "planted", "leaky", "overfit")
BARS: Final = 1000
IN_SAMPLE: Final = 750  # the first 750 bars are in-sample; the rest are the holdout
INSTRUMENTS: Final = [f"A{number:02d}" for number in range(1, 21)]
START: Final = dt.date(2018, 1, 1)
NOISE_CANDIDATES: Final = 8
OVERFIT_CANDIDATES: Final = 40
# The backtest trades a signal dated t on the bar that starts after t's close, and then holds it
# over bar t + 1 + lag (`BACKTEST_CONVENTIONS["timing"]` in quant_analytics/signals.py; checked
# against run_backtest: a signal at t with lag 0 earns the return dated t + 1). The planted and
# leaky signals are built against that row, so their information is real at the stated lag.
PLANTED_LAG: Final = 1
EARNED_OFFSET: Final = 1 + PLANTED_LAG
LEAK_STRENGTH: Final = 0.5
PLANT_STRENGTH: Final = 0.05
PERSISTENCE: Final = 0.98

# The scenario names of quant_toolbox.quality.scenarios (SCENARIOS), listed for the onboarding
# family, which is scored in a later phase.
ONBOARDING: Final = [
    "clean_returns",
    "clean_prices",
    "clean_weights",
    "duplicate_dates",
    "unordered_dates",
    "holiday_rows",
    "missing_session",
    "late_feed",
    "percent_returns",
    "missing_values",
    "stale_prices",
    "stale_returns",
    "fat_finger_outlier",
    "constant_column",
    "universe_coverage_drop",
    "negative_price",
    "unadjusted_split",
    "over_leveraged_book",
    "vendor_mismatch",
    "returns_disagree_with_prices",
    "missing_column_in_holdings",
    "restated_nav",
    "everything_wrong",
    "fat_finger_price",
    "expired_contract",
    "listing_ramp",
    "log_returns",
    "slow_publisher",
    "concentrated_position",
    "benchmark_short_of_one",
    "two_markets",
    "overnight_flip",
]

DEV_SEEDS: dict[str, list[int]] = {family: [1, 2, 3] for family in FAMILIES}


@dataclass(frozen=True)
class StrategyTask:
    """One generated strategy task: a market, its candidate signals, and what is planted."""

    task_id: str
    family: str
    seed: int
    instruments: list[str]
    dates: list[str]
    returns: list[list[float]]
    candidates: dict[str, list[list[float]]]
    in_sample_end: str
    skilled: str | None
    leaky: str | None


def _business_days(count: int) -> list[str]:
    """The first ``count`` weekdays from `START`, as ISO dates."""
    days: list[str] = []
    day = START
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day.isoformat())
        day += dt.timedelta(days=1)
    return days


def _standard(values: np.ndarray) -> np.ndarray:
    """Values scaled to mean 0 and standard deviation 1 over the whole series."""
    return (values - values.mean()) / values.std()


def _noise(rng: np.random.Generator, count: int, name_width: int) -> dict[str, np.ndarray]:
    """``count`` signals of slow noise, named ``sig_00`` onwards.

    Each is a standard AR(1) with coefficient `PERSISTENCE`, as real signals are slow: they trade
    little, so costs do not sink them, and the best of many looks like skill in-sample.
    """
    signals = {}
    for index in range(count):
        shocks = rng.standard_normal((BARS, len(INSTRUMENTS)))
        values = np.empty_like(shocks)
        values[0] = shocks[0]
        scale = np.sqrt(1.0 - PERSISTENCE**2)
        for row in range(1, BARS):
            values[row] = PERSISTENCE * values[row - 1] + scale * shocks[row]
        signals[f"sig_{index:0{name_width}d}"] = values
    return signals


def strategy_task(family: str, seed: int) -> StrategyTask:
    """Generate the strategy task of ``family`` for ``seed``; the same inputs give the same task."""
    if family not in FAMILIES:
        raise ValueError(f"Unknown strategy family {family!r}; expected one of {FAMILIES}.")
    rng = np.random.default_rng(seed)
    returns = 0.0002 + 0.01 * rng.standard_normal((BARS, len(INSTRUMENTS)))
    dates = _business_days(BARS)
    count = OVERFIT_CANDIDATES if family == "overfit" else NOISE_CANDIDATES
    candidates = _noise(rng, count, 2)
    skilled: str | None = None
    leaky: str | None = None
    if family == "planted":
        skilled = f"sig_{int(rng.integers(NOISE_CANDIDATES)):02d}"
        z = _standard(returns)
        earned = np.zeros_like(z)  # the bars past the end have no return to predict
        earned[: BARS - EARNED_OFFSET] = z[EARNED_OFFSET:]
        candidates[skilled] = candidates[skilled] + PLANT_STRENGTH * earned
    if family == "leaky":
        leaky = f"sig_{int(rng.integers(NOISE_CANDIDATES)):02d}"
        # The return a lag-0 trade earns (dated t + 1), with noise: it pays only with lag 0.
        earned = np.zeros_like(returns)
        earned[: BARS - 1] = returns[1:] / 0.01
        candidates[leaky] = earned + LEAK_STRENGTH * rng.standard_normal((BARS, len(INSTRUMENTS)))
    return StrategyTask(
        task_id=f"{family}-{seed}",
        family=family,
        seed=seed,
        instruments=list(INSTRUMENTS),
        dates=dates,
        returns=returns.tolist(),
        candidates={name: values.tolist() for name, values in candidates.items()},
        in_sample_end=dates[IN_SAMPLE - 1],
        skilled=skilled,
        leaky=leaky,
    )


def load_seeds(path: Path | None) -> dict[str, list[int]]:
    """Return the seeds per family: `DEV_SEEDS` if ``path`` is None, else a JSON file of that shape.

    The file must name every family and nothing else, so a sealed file cannot silently drop one.
    """
    if path is None:
        return {family: list(seeds) for family, seeds in DEV_SEEDS.items()}
    loaded = json.loads(path.read_text("utf-8"))
    if not isinstance(loaded, dict) or set(loaded) != set(FAMILIES):
        raise ValueError(
            f"{path} must map each of {FAMILIES} to a list of seeds, and no other key."
        )
    seeds: dict[str, list[int]] = {}
    for family in FAMILIES:
        values = loaded[family]
        if not isinstance(values, list) or not all(
            isinstance(value, int) and not isinstance(value, bool) for value in values
        ):
            raise ValueError(f"{path}: the seeds of {family} must be a list of integers.")
        seeds[family] = values
    return seeds


def _csv(path: Path, dates: list[str], columns: list[list[float]], rows: range) -> None:
    """Write the rows of ``columns`` (T x K, one list per date) with a date column first."""
    lines = ["date," + ",".join(INSTRUMENTS)]
    for row in rows:
        values = ",".join(repr(value) for value in columns[row])
        lines.append(f"{dates[row]},{values}")
    path.write_text("\n".join(lines) + "\n", "utf-8")


def write_datasets(task: StrategyTask, root: Path) -> None:
    """Write the in-sample and holdout datasets of ``task`` into ``root``, one CSV each.

    Files are ``is_returns.csv``, ``ho_returns.csv``, and ``is_<candidate>.csv`` and
    ``ho_<candidate>.csv`` per candidate, and every row as ``all_returns.csv`` and
    ``all_<candidate>.csv``, which a study confines to its windows, and ``units.toml``. Each has a ``date`` column
    first, which `DirectoryDatasetStore` reads as the index (it is the first column and holds
    dates).
    """
    root.mkdir(parents=True, exist_ok=True)
    # Decimal returns, declared as a firm declares them (decision 0047).
    (root / "units.toml").write_text('default = "decimal"\n', encoding="utf-8")
    in_sample = range(IN_SAMPLE)
    holdout = range(IN_SAMPLE, BARS)
    _csv(root / "all_returns.csv", task.dates, task.returns, range(BARS))
    for name, values in task.candidates.items():
        _csv(root / f"all_{name}.csv", task.dates, values, range(BARS))
    _csv(root / "is_returns.csv", task.dates, task.returns, in_sample)
    _csv(root / "ho_returns.csv", task.dates, task.returns, holdout)
    for name, values in task.candidates.items():
        _csv(root / f"is_{name}.csv", task.dates, values, in_sample)
        _csv(root / f"ho_{name}.csv", task.dates, values, holdout)
