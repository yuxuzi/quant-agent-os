"""Notify: one notice, sent to the channels a firm chooses, never raising into the job.

A `Notice` says what happened (a subject, a summary, label-value facts, a link) and how serious
it is (`Severity`). A `Channel` is anything with a ``name`` and a ``send(notice)`` method. A
`Notifier` sends a notice to every channel at or above a minimum severity, mutes repeats of the
same key for a while (in memory, or in a state file between runs), and returns one `Delivery`
per channel: a channel that fails is recorded, with secrets removed, and never stops the job.

Channels here need nothing outside the machine, apart from email: `MemoryChannel` (tests),
`LogChannel` (the `logging` module), `FileChannel` (a JSON-lines outbox), and `EmailChannel`
(SMTP, with the standard library). Slack, Microsoft Teams, Discord, and pagers are not
implemented: each firm's channel is a short class in its own code, rendering with `render_text`
or `render_markdown`, and `quant_toolbox.testing.assert_channel_contract` checks it.

Standard library only. Nothing here is an agent tool: sending is the job's own action.
"""

from quant_toolbox.notify._channels import FileChannel, LogChannel, MemoryChannel
from quant_toolbox.notify._email import EmailChannel
from quant_toolbox.notify._notice import (
    Notice,
    NoticeError,
    Severity,
    redact,
    render_markdown,
    render_text,
)
from quant_toolbox.notify._notifier import Channel, Delivery, Notifier, Status

__all__ = [
    "Channel",
    "Delivery",
    "EmailChannel",
    "FileChannel",
    "LogChannel",
    "MemoryChannel",
    "Notice",
    "NoticeError",
    "Notifier",
    "Severity",
    "Status",
    "redact",
    "render_markdown",
    "render_text",
]
