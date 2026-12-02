"""Email over SMTP, with the standard library: one plain-text message per notice, to a list."""

from __future__ import annotations

import smtplib
import ssl
from collections.abc import Callable, Sequence
from email.message import EmailMessage
from typing import Literal

from quant_toolbox.notify._notice import Notice, NoticeError, render_text

Security = Literal["starttls", "ssl", "none"]
SMTPFactory = Callable[..., smtplib.SMTP]
_SECURITY: tuple[str, ...] = ("starttls", "ssl", "none")


def _check_address(field: str, address: str) -> None:
    if "@" not in address or address.startswith("@") or address.endswith("@"):
        raise NoticeError(f"{field} must be an email address with an @, not {address!r}.")


class EmailChannel:
    """Sends each notice as a plain-text email to ``recipients``, through an SMTP server.

    ``security`` is "starttls" (the default, port 587), "ssl" (implicit TLS, port 465), or
    "none" (plain text, for a relay on a trusted network, with no login). Login happens only
    when ``username`` is given. The password is never shown by ``repr``. Each send opens one
    connection and closes it. ``smtp_factory`` replaces `smtplib.SMTP` for tests.
    """

    def __init__(
        self,
        host: str,
        port: int = 587,
        *,
        sender: str,
        recipients: Sequence[str],
        username: str = "",
        password: str = "",
        security: Security = "starttls",
        timeout: float = 10.0,
        name: str = "email",
        subject_prefix: str = "",
        smtp_factory: SMTPFactory | None = None,
    ) -> None:
        if not host.strip():
            raise NoticeError("host must name the SMTP server, such as smtp.example.com.")
        if not 1 <= port <= 65535:
            raise NoticeError(f"port must be between 1 and 65535, not {port}.")
        if security not in _SECURITY:
            raise NoticeError(f"security must be one of {', '.join(_SECURITY)}, not {security!r}.")
        if security == "none" and username:
            raise NoticeError(
                'security="none" sends the password in plain text; log in only over "starttls" or '
                '"ssl", or leave username empty for a trusted relay.'
            )
        if not sender.strip():
            raise NoticeError("sender must be a non-empty email address.")
        _check_address("sender", sender)
        if not recipients:
            raise NoticeError("recipients must name at least one email address.")
        for address in recipients:
            _check_address("each recipient", address)
        self.host = host
        self.port = port
        self.sender = sender
        self.recipients = tuple(recipients)
        self.username = username
        self.security: Security = security
        self.timeout = timeout
        self.subject_prefix = subject_prefix
        self._name = name
        self._password = password
        if smtp_factory is not None:
            self._factory: SMTPFactory = smtp_factory
        else:
            self._factory = smtplib.SMTP_SSL if security == "ssl" else smtplib.SMTP

    def __repr__(self) -> str:
        return (
            f"EmailChannel(host={self.host!r}, port={self.port}, sender={self.sender!r}, "
            f"recipients={len(self.recipients)})"
        )

    @property
    def name(self) -> str:
        """The channel's name."""
        return self._name

    def send(self, notice: Notice) -> None:
        """Email ``notice`` to every recipient, or raise the SMTP error that stopped it."""
        message = EmailMessage()
        prefix = f"{self.subject_prefix} " if self.subject_prefix else ""
        message["Subject"] = f"{prefix}[{notice.severity.name}] {notice.subject}"
        message["From"] = self.sender
        message["To"] = ", ".join(self.recipients)
        message["X-Notice-Key"] = " ".join(notice.dedup_key.split())
        message.set_content(render_text(notice))
        context = ssl.create_default_context()
        if self.security == "ssl":
            server = self._factory(self.host, self.port, timeout=self.timeout, context=context)
        else:
            server = self._factory(self.host, self.port, timeout=self.timeout)
        with server as smtp:
            if self.security == "starttls":
                smtp.starttls(context=context)
            if self.username:
                smtp.login(self.username, self._password)
            smtp.send_message(message)
