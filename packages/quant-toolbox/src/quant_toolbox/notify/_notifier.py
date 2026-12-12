"""The channel protocol, and the notifier that fans one notice out to channels and never raises."""

from __future__ import annotations

import datetime as dt
import json
import logging
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal, Protocol, runtime_checkable

from quant_toolbox.notify._notice import Notice, NoticeError, Severity, redact
from quant_toolbox.notify._watch import heartbeat as record_heartbeat
from quant_toolbox.notify._watch import write_atomically

_log = logging.getLogger("quant_toolbox.notify")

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
        notice = self._redact_notice(notice)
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
        try:
            self._write_state()
        except OSError as error:  # the notices went out; only the muting is lost
            _log.warning("Cannot save the notifier state %s: %s", self.state, error)
        return deliveries

    def _redact_notice(self, notice: Notice) -> Notice:
        """Remove configured secret values from every text field before it leaves this process."""
        return replace(
            notice,
            subject=redact(notice.subject, self._secrets),
            summary=redact(notice.summary, self._secrets),
            source=redact(notice.source, self._secrets),
            facts=tuple(
                (redact(label, self._secrets), redact(value, self._secrets))
                for label, value in notice.facts
            ),
            link=redact(notice.link, self._secrets),
            key=redact(notice.key, self._secrets),
        )

    @contextmanager
    def guard(self, source: str, *, heartbeat: Path | None = None) -> Iterator[None]:
        """Run a job's block: a failure sends a critical notice and is raised again, unchanged.

        With ``heartbeat``, a block that finishes records a good run there, which `overdue`
        reads; a heartbeat that cannot be written sends an error notice rather than raising,
        because the job's work is done. The notice's text has every value in ``secrets``
        removed, and a notice no channel accepted is logged to ``quant_toolbox.notify``.
        """
        try:
            yield
        except Exception as error:
            text = redact(f"{type(error).__name__}: {error}", self._secrets)
            self._report(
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
        if heartbeat is None:
            return
        try:
            record_heartbeat(heartbeat, source=source, now=self._clock())
        except OSError as error:
            self._report(
                Notice(
                    f"{source} finished, but its heartbeat was not recorded",
                    redact(f"{type(error).__name__}: {error}", self._secrets),
                    Severity.ERROR,
                    source,
                    facts=(("Heartbeat", str(heartbeat)),),
                    key=f"heartbeat:{source}",
                    created=self._clock(),
                )
            )

    def _report(self, notice: Notice) -> None:
        """Notify, and log when no channel accepted the notice; never raise."""
        notice = self._redact_notice(notice)
        try:
            deliveries = self.notify(notice)
        except Exception as error:  # a guard must not replace the job's own outcome
            _log.error("Cannot send %r: %s", notice.subject, redact(str(error), self._secrets))
            return
        if not any(d.status != "failed" for d in deliveries):
            reasons = "; ".join(f"{d.channel}: {d.error or d.status}" for d in deliveries)
            _log.error("No channel accepted %r (%s)", notice.subject, reasons or "no channels")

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
        write_atomically(self.state, json.dumps(data, indent=1))
