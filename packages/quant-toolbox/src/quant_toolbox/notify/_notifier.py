"""The channel protocol, and the notifier that fans one notice out to channels and never raises."""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol, runtime_checkable

from quant_toolbox.notify._notice import Notice, NoticeError, Severity, redact
from quant_toolbox.notify._watch import heartbeat as record_heartbeat

Status = Literal["sent", "failed", "muted", "below_minimum"]


@runtime_checkable
class Channel(Protocol):
    """Where notices go. A firm writes one per service (Slack, Teams, a pager) in its own code.

    ``send`` delivers one notice or raises; it never needs to catch its own errors, because the
    `Notifier` records them. It should time out rather than block a job.
    """

    @property
    def name(self) -> str:
        """A short name for the channel, shown in each delivery."""
        ...

    def send(self, notice: Notice) -> None:
        """Deliver ``notice``, or raise an exception saying why it could not be delivered."""
        ...


@dataclass(frozen=True)
class Delivery:
    """What happened to one notice at one channel. ``error`` is redacted text, or empty."""

    channel: str
    status: Status
    error: str = ""

    @property
    def sent(self) -> bool:
        """Whether the channel accepted the notice."""
        return self.status == "sent"


class Notifier:
    """Send each notice to every channel, at or above ``minimum``, muting repeats.

    A repeat is a notice with the same key sent to the same channel within ``mute_repeats_for``;
    a failed send is not a send, so the next notice tries again. With ``state`` (a JSON file),
    the times of the last sends survive between runs, so a job run every hour does not alert
    every hour. Errors are returned as deliveries, with every value in ``secrets`` removed.
    """

    def __init__(
        self,
        channels: Sequence[Channel],
        *,
        minimum: Severity = Severity.WARNING,
        mute_repeats_for: dt.timedelta | None = None,
        state: Path | None = None,
        secrets: Sequence[str] = (),
        clock: Callable[[], dt.datetime] | None = None,
    ) -> None:
        names = [channel.name for channel in channels]
        if len(set(names)) != len(names):
            raise NoticeError(f"Channel names must be unique; got {', '.join(names)}.")
        self.channels = list(channels)
        self.minimum = minimum
        self.mute_repeats_for = mute_repeats_for
        self.state = state
        self._secrets = tuple(secrets)
        self._clock = clock or (lambda: dt.datetime.now(dt.UTC))
        self._last_sent = self._read_state()

    def notify(self, notice: Notice) -> list[Delivery]:
        """Send ``notice`` to each channel and return one delivery per channel, in order."""
        if notice.severity < self.minimum:
            return [Delivery(channel.name, "below_minimum") for channel in self.channels]
        now = self._clock()
        deliveries = []
        for channel in self.channels:
            slot = f"{channel.name}\x00{notice.dedup_key}"
            last = self._last_sent.get(slot)
            muting = self.mute_repeats_for is not None and last is not None
            if muting and now - last < self.mute_repeats_for:  # type: ignore[operator]
                deliveries.append(Delivery(channel.name, "muted"))
                continue
            try:
                channel.send(notice)
            except Exception as error:  # a channel's failure is recorded, never raised
                text = redact(f"{type(error).__name__}: {error}", self._secrets)
                deliveries.append(Delivery(channel.name, "failed", text))
                continue
            self._last_sent[slot] = now
            deliveries.append(Delivery(channel.name, "sent"))
        self._write_state()
        return deliveries

    @contextmanager
    def guard(self, source: str, *, heartbeat: Path | None = None) -> Iterator[None]:
        """Run a job's block: a failure sends a critical notice and is raised again.

        With ``heartbeat``, a block that finishes records a good run there, which `overdue`
        reads. The notice's text has every value in ``secrets`` removed.
        """
        try:
            yield
        except Exception as error:
            text = redact(f"{type(error).__name__}: {error}", self._secrets)
            self.notify(
                Notice(
                    f"{source} failed",
                    text,
                    Severity.CRITICAL,
                    source,
                    key=f"failed:{source}",
                    created=self._clock(),
                )
            )
            raise
        if heartbeat is not None:
            record_heartbeat(heartbeat, source=source, now=self._clock())

    def _read_state(self) -> dict[str, dt.datetime]:
        if self.state is None or not self.state.exists():
            return {}
        try:
            data = json.loads(self.state.read_text("utf-8"))
            return {slot: dt.datetime.fromisoformat(when) for slot, when in data.items()}
        except (OSError, ValueError, AttributeError) as problem:
            raise NoticeError(f"Cannot read the notifier state {self.state}: {problem}") from None

    def _write_state(self) -> None:
        if self.state is None:
            return
        data = {slot: when.isoformat() for slot, when in sorted(self._last_sent.items())}
        self.state.parent.mkdir(parents=True, exist_ok=True)
        partial = self.state.with_name(self.state.name + ".tmp")
        partial.write_text(json.dumps(data, indent=1), "utf-8")
        partial.replace(self.state)
