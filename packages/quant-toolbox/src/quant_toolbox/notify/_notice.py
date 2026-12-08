"""A notice: what happened, how serious it is, and the facts behind it, ready for any channel."""

from __future__ import annotations

import datetime as dt
import enum
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any


class NoticeError(ValueError):
    """Raised when a notice or a channel's settings cannot be used; the message says why."""


class Severity(enum.IntEnum):
    """How serious a notice is. The values are the `logging` levels, so they order and log."""

    INFO = 20
    WARNING = 30
    ERROR = 40
    CRITICAL = 50

    @property
    def label(self) -> str:
        """The name in lower case, as a notice shows it: "warning"."""
        return self.name.lower()


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


@dataclass(frozen=True)
class Notice:
    """One message for people: a one-line subject, a summary, and label-value facts.

    ``key`` names what the notice is about, so a `Notifier` can mute a repeat; it defaults to the
    subject. ``source`` names what raised it, such as a job or a dataset.
    """

    subject: str
    summary: str = ""
    severity: Severity = Severity.WARNING
    source: str = ""
    facts: tuple[tuple[str, str], ...] = ()
    link: str = ""
    key: str = ""
    created: dt.datetime = field(default_factory=_now)

    def __post_init__(self) -> None:
        if not self.subject.strip() or "\n" in self.subject:
            raise NoticeError("A notice needs a subject of one non-empty line.")
        if not isinstance(self.severity, Severity):
            raise NoticeError(
                f"A notice's severity must be a Severity, such as Severity.WARNING; "
                f"got {self.severity!r}."
            )
        if self.created.tzinfo is None:
            raise NoticeError("A notice's created time needs a time zone, such as datetime.UTC.")

    @property
    def dedup_key(self) -> str:
        """The key repeats are muted by: ``key``, or the subject when it is empty."""
        return self.key or self.subject

    def to_dict(self) -> dict[str, Any]:
        """The notice as JSON-safe values."""
        return {
            "subject": self.subject,
            "summary": self.summary,
            "severity": self.severity.label,
            "source": self.source,
            "facts": [[label, value] for label, value in self.facts],
            "link": self.link,
            "key": self.dedup_key,
            "created": self.created.isoformat(),
        }


def render_text(notice: Notice) -> str:
    """The notice as plain text: the severity and subject, the summary, the facts, the link."""
    lines = [f"[{notice.severity.name}] {notice.subject}"]
    if notice.summary:
        lines += ["", notice.summary]
    if notice.facts:
        lines += [""] + [f"{label}: {value}" for label, value in notice.facts]
    if notice.link:
        lines += ["", notice.link]
    origin = f"{notice.source} at " if notice.source else ""
    lines += ["", f"Sent by {origin}{notice.created.isoformat(timespec='seconds')}."]
    return "\n".join(lines)


_MARKDOWN_SPECIAL = re.compile(r"([\\`*_\[\]<>#|~])")


def _escape(text: str) -> str:
    """``text`` with Markdown's special characters escaped, so it shows as written.

    A notice's text can come from an exception or from data, and must not add links or
    formatting of its own.
    """
    return _MARKDOWN_SPECIAL.sub(r"\\\1", text)


def render_markdown(notice: Notice) -> str:
    """The notice as Markdown: the bold severity and subject, the summary, facts as a list.

    Every text field is escaped, so it shows as written; the link is shown as given.
    """
    lines = [f"**[{notice.severity.name}] {_escape(notice.subject)}**"]
    if notice.summary:
        lines += ["", _escape(notice.summary)]
    if notice.facts:
        lines += [""] + [
            f"- **{_escape(label)}**: {_escape(value)}" for label, value in notice.facts
        ]
    if notice.link:
        lines += ["", notice.link]
    origin = f"{_escape(notice.source)} at " if notice.source else ""
    lines += ["", f"Sent by {origin}{notice.created.isoformat(timespec='seconds')}."]
    return "\n".join(lines)


def redact(text: str, secrets: Sequence[str]) -> str:
    """``text`` with every non-empty secret replaced by ``***``, longest first."""
    for secret in sorted((s for s in secrets if s), key=len, reverse=True):
        text = text.replace(secret, "***")
    return text
