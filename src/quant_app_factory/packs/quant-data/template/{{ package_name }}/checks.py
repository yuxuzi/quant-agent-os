"""The firm's own checks, registered by name.

Each takes the frame and returns True where a value is flagged.

A check named in a source's rules file is run from here. Add one by writing the function and
adding it to CHECKS; a rule the file names but CHECKS lacks is refused by name when it runs.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


def no_zero_prices(frame: Any) -> Any:
    """Flag a price of exactly zero: a vendor's blank, written as 0. For prices only."""
    return frame == 0


CHECKS: dict[str, Callable[[Any], Any]] = {"no_zero_prices": no_zero_prices}
