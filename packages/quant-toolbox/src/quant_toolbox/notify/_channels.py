"""Channels that need nothing outside the machine: memory, the log, and a JSON-lines outbox."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from quant_toolbox.notify._notice import Notice, render_text


class MemoryChannel:
    """Keeps every notice in ``sent``; with ``fail_with``, raises it instead. For tests."""

    def __init__(self, name: str = "memory", *, fail_with: Exception | None = None) -> None:
        self._name = name
        self.fail_with = fail_with
        self.sent: list[Notice] = []

    @property
    def name(self) -> str:
        """The channel's name."""
        return self._name

    def send(self, notice: Notice) -> None:
        """Keep ``notice``, or raise ``fail_with``."""
        if self.fail_with is not None:
            raise self.fail_with
        self.sent.append(notice)


class LogChannel:
    """Writes each notice to a `logging` logger, at the level its severity names."""

    def __init__(self, logger: logging.Logger | None = None, name: str = "log") -> None:
        self._name = name
        self.logger = logger or logging.getLogger("quant_toolbox.notify")

    @property
    def name(self) -> str:
        """The channel's name."""
        return self._name

    def send(self, notice: Notice) -> None:
        """Log ``notice`` as text."""
        self.logger.log(int(notice.severity), "%s", render_text(notice))


class FileChannel:
    """Appends each notice as one JSON line to ``path``: an outbox another process can relay."""

    def __init__(self, path: Path, name: str = "file") -> None:
        self._name = name
        self.path = path

    @property
    def name(self) -> str:
        """The channel's name."""
        return self._name

    def send(self, notice: Notice) -> None:
        """Append ``notice`` to the file, creating its folder if needed."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as outbox:
            outbox.write(json.dumps(notice.to_dict(), sort_keys=True) + "\n")
