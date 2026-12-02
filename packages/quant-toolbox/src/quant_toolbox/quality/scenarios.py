"""Seeded datasets, each with one known problem planted, and the findings the checks must report.

They describe no real fund. A firm runs them to see what each check catches, and to test its own
checks the same way: `run` returns the report, and `expected` holds the (check, column) pairs it
must contain and nothing else.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from quant_toolbox.quality._model import QualityConfig, QualityReport


@dataclass(frozen=True)
class Scenario:
    """A named dataset with a planted problem, and the (check, column) pairs it must produce."""

    name: str
    description: str
    run: Callable[[QualityConfig], QualityReport]
    expected: frozenset[tuple[str, str]]


SCENARIOS: dict[str, Scenario] = {}
