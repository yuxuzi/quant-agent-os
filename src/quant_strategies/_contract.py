"""What a contract run returns, and the refusal for an input it could not build (decision 0046)."""

from __future__ import annotations

from dataclasses import dataclass

LEVEL_NAMES = {1: "mechanics", 2: "declared inputs", 3: "economics"}
"""The three levels of the contract: what each one proves is in decision 0046."""


class InputUnavailableError(Exception):
    """A declared input (a series, a warehouse) that could not be built, so level 2 did not run.

    A firm's series function or builder may raise it to say so. `Store.contract` also raises it,
    carrying what level 1 established (``level_one``), when a declared series cannot be built. It is
    never a pass and never a silent skip, and the command line gives it its own exit code.
    """

    def __init__(self, strategy: str, name: str, reason: str = "", *, level_one: object = None):
        self.strategy = strategy
        self.input = name
        self.reason = reason
        self.level_one = level_one
        detail = f" ({reason})" if reason else ""
        super().__init__(f"level 2 not run: input {name!r} unavailable{detail}")


@dataclass(frozen=True)
class ContractResult:
    """A strategy that passed: the levels the path established, and what that does not prove.

    ``levels`` are the levels established (1 is mechanics on generated data, 2 the checks on the
    store's declared inputs); level 3, economics, is the firm's own and is never established
    here. ``message`` says so in words.
    """

    strategy: str
    levels: tuple[int, ...]
    message: str

    def __str__(self) -> str:
        return self.message
