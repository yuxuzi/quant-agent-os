"""Notices, the notifier, the built-in channels, the email channel, and the channel contract."""

from __future__ import annotations

import datetime as dt
import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from quant_toolbox.notify import (
    EmailChannel,
    FileChannel,
    LogChannel,
    MemoryChannel,
    Notice,
    NoticeError,
    Notifier,
    Severity,
    heartbeat,
    last_beat,
    overdue,
    redact,
    render_markdown,
    render_text,
)
from quant_toolbox.testing import assert_channel_contract

T0 = dt.datetime(2024, 3, 1, 9, 0, tzinfo=dt.UTC)


def notice(subject: str = "Disk low", **options: Any) -> Notice:
    """A warning notice with a fixed time, unless ``options`` say otherwise."""
    options.setdefault("created", T0)
    options.setdefault("severity", Severity.WARNING)
    return Notice(subject, **options)


class FakeSMTP:
    """Records every call; ``fail`` is raised by send_message, as a transport error would be."""

    def __init__(self, log: list[Any], fail: Exception | None) -> None:
        self.log = log
        self.fail = fail

    def __enter__(self) -> FakeSMTP:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.log.append(("quit",))
        self.log.append(("close",))

    def starttls(self, context: object = None) -> None:
        self.log.append(("starttls", context is not None))

    def login(self, user: str, password: str) -> None:
        self.log.append(("login", user, password))

    def send_message(self, message: Any) -> None:
        if self.fail is not None:
            raise self.fail
        self.log.append(("send", message))


def fake_factory(log: list[Any], fail: Exception | None = None) -> Callable[..., FakeSMTP]:
    def factory(host: str, port: int = 0, timeout: float | None = None, **options: Any) -> FakeSMTP:
        log.append(("connect", host, port, timeout, "context" in options))
        return FakeSMTP(log, fail)

    return factory


def email(log: list[Any], **options: Any) -> EmailChannel:
    settings: dict[str, Any] = {
        "sender": "alerts@example.com",
        "recipients": ["desk@example.com", "ops@example.com"],
        "smtp_factory": fake_factory(log),
    }
    settings.update(options)
    return EmailChannel("smtp.example.com", **settings)


# Notices


@pytest.mark.parametrize("subject", ["", "   ", "two\nlines"])
def test_a_subject_must_be_one_non_empty_line(subject: str) -> None:
    with pytest.raises(NoticeError, match="subject"):
        Notice(subject, created=T0)


def test_created_needs_a_time_zone() -> None:
    with pytest.raises(NoticeError, match="time zone"):
        Notice("Late", created=dt.datetime(2024, 3, 1, 9, 0))


def test_to_dict_is_json_safe_and_the_key_defaults_to_the_subject() -> None:
    item = notice(facts=(("Gross", "1.5x"),), source="risk job", link="https://x.test/r")

    data = item.to_dict()

    assert data["severity"] == "warning"
    assert data["key"] == "Disk low"
    assert data["facts"] == [["Gross", "1.5x"]]
    assert json.loads(json.dumps(data)) == data


def test_render_text_has_severity_subject_facts_link_and_origin() -> None:
    item = notice(
        "NAV moved",
        summary="Two funds moved more than 2%.",
        facts=(("Fund", "Macro"), ("Move", "-2.4%")),
        link="https://x.test/run/7",
        source="nav job",
    )

    text = render_text(item)

    assert text.splitlines()[0] == "[WARNING] NAV moved"
    assert "Fund: Macro" in text and "Move: -2.4%" in text
    assert "https://x.test/run/7" in text
    assert text.endswith("Sent by nav job at 2024-03-01T09:00:00+00:00.")


def test_render_markdown_bolds_the_first_line_and_lists_facts() -> None:
    item = notice(
        "NAV moved",
        summary="Two funds moved more than 2%.",
        facts=(("Fund", "Macro"), ("Move", "-2.4%")),
        link="https://x.test/run/7",
        source="nav job",
    )

    markdown = render_markdown(item)

    assert markdown.splitlines()[0] == "**[WARNING] NAV moved**"
    assert "- **Fund**: Macro" in markdown.splitlines()
    assert "- **Move**: -2.4%" in markdown.splitlines()
    assert "https://x.test/run/7" in markdown
    assert markdown.endswith("Sent by nav job at 2024-03-01T09:00:00+00:00.")


def test_render_markdown_without_optional_parts_is_short() -> None:
    markdown = render_markdown(notice("Plain", severity=Severity.INFO))

    assert markdown == "**[INFO] Plain**\n\nSent by 2024-03-01T09:00:00+00:00."


def test_redact_replaces_longest_secrets_first_and_ignores_empty_ones() -> None:
    assert redact("token abcdef and abc", ["abc", "abcdef"]) == "token *** and ***"
    assert redact("plain text", ["", "text"]) == "plain ***"


# Notifier


def test_a_notice_below_the_minimum_is_not_sent() -> None:
    channel = MemoryChannel()

    deliveries = Notifier([channel]).notify(notice(severity=Severity.INFO))

    assert [d.status for d in deliveries] == ["below_minimum"]
    assert channel.sent == []


def test_a_notice_is_sent_to_every_channel_in_order() -> None:
    first, second = MemoryChannel("first"), MemoryChannel("second")

    deliveries = Notifier([first, second]).notify(notice())

    assert [(d.channel, d.status) for d in deliveries] == [("first", "sent"), ("second", "sent")]
    assert deliveries[0].sent and first.sent[0].subject == "Disk low"


def test_configured_secrets_are_redacted_from_every_outbound_notice_field() -> None:
    channel = MemoryChannel()
    item = notice(
        "token-abc123",
        summary="Secret abc123",
        source="job-abc123",
        facts=(("abc123", "value abc123"),),
        link="https://example.test/abc123",
        key="dedup-abc123",
    )

    Notifier([channel], secrets=["abc123"]).notify(item)

    sent = channel.sent[0]
    assert sent.subject == "token-***"
    assert sent.summary == "Secret ***"
    assert sent.source == "job-***"
    assert sent.facts == (("***", "value ***"),)
    assert sent.link == "https://example.test/***"
    assert sent.key == "dedup-***"
    assert item.subject == "token-abc123"  # redaction does not mutate the caller's Notice


def test_a_failing_channel_is_recorded_redacted_and_never_raised() -> None:
    channel = MemoryChannel("hook", fail_with=RuntimeError("token abc123 was rejected"))

    deliveries = Notifier([channel], secrets=["abc123"]).notify(notice())

    assert deliveries[0].status == "failed"
    assert "abc123" not in deliveries[0].error
    assert "***" in deliveries[0].error


def test_a_repeat_within_the_window_is_muted_and_sent_after_it() -> None:
    now = [T0]
    channel = MemoryChannel()
    notifier = Notifier([channel], mute_repeats_for=dt.timedelta(hours=1), clock=lambda: now[0])

    notifier.notify(notice())
    now[0] = T0 + dt.timedelta(minutes=30)
    muted = notifier.notify(notice())
    now[0] = T0 + dt.timedelta(hours=2)
    later = notifier.notify(notice())

    assert [d.status for d in muted] == ["muted"]
    assert [d.status for d in later] == ["sent"]
    assert len(channel.sent) == 2


def test_a_failed_send_does_not_mute_the_next_one() -> None:
    channel = MemoryChannel(fail_with=OSError("down"))
    notifier = Notifier([channel], mute_repeats_for=dt.timedelta(hours=1), clock=lambda: T0)

    first = notifier.notify(notice())
    channel.fail_with = None
    second = notifier.notify(notice())

    assert first[0].status == "failed"
    assert second[0].status == "sent"


def test_duplicate_channel_names_are_refused() -> None:
    with pytest.raises(NoticeError, match="unique"):
        Notifier([MemoryChannel("ops"), MemoryChannel("ops")])


def test_mutes_survive_between_runs_through_the_state_file(tmp_path: Path) -> None:
    state = tmp_path / "state" / "notifier.json"
    options: dict[str, Any] = {
        "mute_repeats_for": dt.timedelta(hours=6),
        "state": state,
        "clock": lambda: T0,
    }
    first = MemoryChannel()
    Notifier([first], **options).notify(notice())

    second_channel = MemoryChannel()
    deliveries = Notifier([second_channel], **options).notify(notice())

    assert state.exists()
    assert [d.status for d in deliveries] == ["muted"]
    assert second_channel.sent == []


def test_corrupt_state_is_refused_with_the_file_named(tmp_path: Path) -> None:
    state = tmp_path / "notifier.json"
    state.write_text("not json at all", "utf-8")

    with pytest.raises(NoticeError, match="Cannot read the notifier state"):
        Notifier([MemoryChannel()], state=state)


# Built-in channels


def test_log_channel_logs_at_the_severity_level(caplog: pytest.LogCaptureFixture) -> None:
    logger = logging.getLogger("test.notify.levels")
    channel = LogChannel(logger=logger, name="log")

    with caplog.at_level(logging.DEBUG, logger="test.notify.levels"):
        channel.send(notice("Quiet", severity=Severity.INFO))
        channel.send(notice("Loud", severity=Severity.CRITICAL))

    assert [r.levelno for r in caplog.records] == [logging.INFO, logging.CRITICAL]
    assert "[CRITICAL] Loud" in caplog.records[1].getMessage()


def test_file_channel_appends_one_json_line_per_notice(tmp_path: Path) -> None:
    path = tmp_path / "outbox" / "notices.jsonl"
    channel = FileChannel(path)

    channel.send(notice("First"))
    channel.send(notice("Second", severity=Severity.ERROR))

    lines = path.read_text("utf-8").splitlines()
    assert [json.loads(line)["subject"] for line in lines] == ["First", "Second"]
    assert json.loads(lines[1])["severity"] == "error"


# Email


def test_email_starttls_logs_in_sends_and_closes() -> None:
    log: list[Any] = []
    channel = email(log, username="alerts", password="hunter2", timeout=4.0)

    channel.send(notice("Disk low"))

    assert log[0] == ("connect", "smtp.example.com", 587, 4.0, False)
    assert log[1] == ("starttls", True)
    assert log[2] == ("login", "alerts", "hunter2")
    assert log[3][0] == "send"
    assert log[-2:] == [("quit",), ("close",)]


def test_email_message_has_prefixed_subject_key_header_and_plain_body() -> None:
    log: list[Any] = []
    channel = email(log, subject_prefix="[Fund ops]", name="ops-mail")
    item = notice("NAV moved", severity=Severity.ERROR, key="nav:macro")

    channel.send(item)

    message = next(entry[1] for entry in log if entry[0] == "send")
    assert channel.name == "ops-mail"
    assert message["Subject"] == "[Fund ops] [ERROR] NAV moved"
    assert message["To"] == "desk@example.com, ops@example.com"
    assert message["From"] == "alerts@example.com"
    assert message["X-Notice-Key"] == "nav:macro"
    assert message.get_content_type() == "text/plain"
    assert "[ERROR] NAV moved" in message.get_content()


def test_email_without_login_skips_starttls_login_only_when_asked() -> None:
    log: list[Any] = []

    email(log, security="none").send(notice())

    assert not [entry for entry in log if entry[0] in {"starttls", "login"}]
    assert log[0] == ("connect", "smtp.example.com", 587, 10.0, False)


def test_email_ssl_connects_with_a_context_and_never_starttls() -> None:
    log: list[Any] = []

    email(log, port=465, security="ssl").send(notice())

    assert log[0] == ("connect", "smtp.example.com", 465, 10.0, True)
    assert not [entry for entry in log if entry[0] == "starttls"]
    assert log[-2:] == [("quit",), ("close",)]


def test_email_closes_the_connection_even_when_sending_fails() -> None:
    log: list[Any] = []
    channel = email(log, smtp_factory=fake_factory(log, OSError("relay refused")))

    with pytest.raises(OSError, match="relay refused"):
        channel.send(notice())

    assert log[-2:] == [("quit",), ("close",)]


@pytest.mark.parametrize(
    ("options", "field"),
    [
        ({"recipients": []}, "recipient"),
        ({"sender": ""}, "sender"),
        ({"sender": "alerts.example.com"}, "sender"),
        ({"recipients": ["desk.example.com"]}, "each recipient"),
        ({"port": 0}, "port"),
        ({"port": 70000}, "port"),
        ({"security": "tls"}, "security"),
        ({"security": "none", "username": "alerts"}, "plain text"),
    ],
)
def test_email_settings_are_validated(options: dict[str, Any], field: str) -> None:
    settings: dict[str, Any] = {"sender": "a@example.com", "recipients": ["b@example.com"]}
    settings.update(options)

    with pytest.raises(NoticeError, match=field):
        EmailChannel("smtp.example.com", **settings)


def test_email_repr_hides_the_password() -> None:
    channel = email([], password="hunter2", username="alerts")

    text = repr(channel)

    assert "hunter2" not in text
    assert "smtp.example.com" in text and "587" in text
    assert "alerts@example.com" in text and "recipients=2" in text


def test_an_email_failure_through_the_notifier_is_redacted() -> None:
    log: list[Any] = []
    channel = email(log, password="hunter2", smtp_factory=fake_factory(log, OSError("bad hunter2")))

    deliveries = Notifier([channel], secrets=["hunter2"]).notify(notice())

    assert deliveries[0].status == "failed"
    assert "hunter2" not in deliveries[0].error
    assert "***" in deliveries[0].error


# Channel contract


def test_the_contract_passes_for_the_built_in_channels(tmp_path: Path) -> None:
    assert_channel_contract(
        lambda: MemoryChannel(), broken=lambda: MemoryChannel(fail_with=OSError())
    )
    assert_channel_contract(lambda: FileChannel(tmp_path / "outbox.jsonl"))
    assert_channel_contract(lambda: LogChannel(logging.getLogger("test.notify.contract")))


def test_the_contract_passes_for_an_email_channel_with_a_fake_transport() -> None:
    log: list[Any] = []
    assert_channel_contract(
        lambda: email(log),
        broken=lambda: email(log, smtp_factory=fake_factory(log, OSError("unreachable"))),
    )


def test_the_contract_fails_for_a_channel_without_a_name() -> None:
    class Nameless:
        def send(self, item: Notice) -> None:
            return None

    with pytest.raises(AssertionError, match=r"notify\.Channel"):
        assert_channel_contract(Nameless)


def test_the_contract_fails_when_the_broken_channel_does_not_fail() -> None:
    with pytest.raises(AssertionError, match="failed"):
        assert_channel_contract(lambda: MemoryChannel(), broken=lambda: MemoryChannel())


RUN = dt.datetime(2026, 12, 1, 6, 0, tzinfo=dt.UTC)


def test_guard_sends_a_redacted_critical_notice_and_raises_again() -> None:
    channel = MemoryChannel()
    notifier = Notifier([channel], secrets=["hunter2"], clock=lambda: RUN)

    with pytest.raises(RuntimeError, match="hunter2"), notifier.guard("nightly quality"):
        raise RuntimeError("login hunter2 refused")

    [notice] = channel.sent
    assert notice.severity == Severity.CRITICAL
    assert notice.subject == "nightly quality failed"
    assert notice.summary == "RuntimeError: login *** refused"
    assert notice.dedup_key == "failed:nightly quality"


def test_guard_records_a_heartbeat_only_when_the_block_finishes(tmp_path: Path) -> None:
    beat = tmp_path / "state" / "quality.beat"
    notifier = Notifier([MemoryChannel()], clock=lambda: RUN)

    with pytest.raises(ValueError), notifier.guard("job", heartbeat=beat):
        raise ValueError("bad input")
    assert not beat.exists()

    with notifier.guard("job", heartbeat=beat):
        pass
    assert last_beat(beat) == RUN


def test_overdue_is_none_within_the_interval_and_critical_after(tmp_path: Path) -> None:
    beat = tmp_path / "quality.beat"
    heartbeat(beat, source="nightly", now=RUN)
    day = dt.timedelta(days=1)

    assert overdue(beat, day, source="nightly", now=RUN + dt.timedelta(hours=23)) is None
    late = overdue(beat, day, source="nightly", now=RUN + dt.timedelta(hours=30))
    assert late is not None
    assert late.severity == Severity.CRITICAL
    assert late.subject == "nightly is overdue"
    assert "30 hours ago" in late.summary and "every 24 hours" in late.summary
    assert late.dedup_key == "overdue:nightly"


def test_a_missing_or_broken_heartbeat_is_overdue(tmp_path: Path) -> None:
    missing = overdue(tmp_path / "none.beat", dt.timedelta(hours=1), source="job", now=RUN)
    broken_file = tmp_path / "broken.beat"
    broken_file.write_text("{not json", "utf-8")
    broken = overdue(broken_file, dt.timedelta(hours=1), source="job", now=RUN)

    assert missing is not None and "never reported" in missing.subject
    assert broken is not None and "cannot be checked" in broken.subject
    assert broken.severity == Severity.CRITICAL


def test_overdue_notices_are_muted_as_one_problem(tmp_path: Path) -> None:
    channel = MemoryChannel()
    times = iter([RUN, RUN + dt.timedelta(hours=1)])
    notifier = Notifier(
        [channel], mute_repeats_for=dt.timedelta(hours=6), clock=lambda: next(times)
    )
    for hour in (30, 31):
        notice = overdue(
            tmp_path / "none.beat",
            dt.timedelta(days=1),
            source="job",
            now=RUN + dt.timedelta(hours=hour),
        )
        assert notice is not None
        notifier.notify(notice)

    assert len(channel.sent) == 1


def test_heartbeats_and_intervals_are_checked(tmp_path: Path) -> None:
    with pytest.raises(NoticeError, match="time zone"):
        heartbeat(tmp_path / "x.beat", now=dt.datetime(2026, 1, 1))
    with pytest.raises(NoticeError, match="positive"):
        overdue(tmp_path / "x.beat", dt.timedelta(0), source="job")


def test_render_markdown_escapes_text_so_it_shows_as_written() -> None:
    item = notice(
        "Job *failed*",
        summary="ValueError: see [here](https://evil.test) # now",
        source="a_job",
        facts=(("File", "<b>x|y</b>"),),
    )

    markdown = render_markdown(item)

    assert markdown.splitlines()[0] == "**[WARNING] Job \\*failed\\***"
    assert "ValueError: see \\[here\\](https://evil.test) \\# now" in markdown
    assert "- **File**: \\<b\\>x\\|y\\</b\\>" in markdown
    assert "Sent by a\\_job at" in markdown


def test_guard_keeps_the_jobs_error_when_the_state_cannot_be_saved(tmp_path: Path) -> None:
    state = tmp_path / "state.json"
    notifier = Notifier([MemoryChannel()], state=state, clock=lambda: RUN)
    state.mkdir()  # a folder where the file should be: replacing it fails

    with pytest.raises(KeyError, match="nav"), notifier.guard("job"):
        raise KeyError("nav")


def test_guard_logs_a_failure_notice_no_channel_accepted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class Broken:
        name = "broken"

        def send(self, notice: Notice) -> None:
            raise ConnectionError("down")

    notifier = Notifier([Broken()], clock=lambda: RUN)

    with caplog.at_level(logging.ERROR), pytest.raises(ValueError), notifier.guard("job"):
        raise ValueError("bad")

    assert "No channel accepted 'job failed' (broken: ConnectionError: down)" in caplog.text


def test_a_heartbeat_that_cannot_be_written_is_a_notice_not_an_error(tmp_path: Path) -> None:
    channel = MemoryChannel()
    notifier = Notifier([channel], clock=lambda: RUN)
    beat = tmp_path / "beat"
    beat.mkdir()  # a folder where the file should be

    with notifier.guard("job", heartbeat=beat):
        pass

    [sent] = channel.sent
    assert sent.severity == Severity.ERROR
    assert sent.subject == "job finished, but its heartbeat was not recorded"


def test_heartbeat_does_not_follow_a_planted_link_or_leave_temporary_files(
    tmp_path: Path,
) -> None:
    beat = tmp_path / "job.beat"
    target = tmp_path / "precious.txt"
    target.write_text("keep", "utf-8")
    try:
        (tmp_path / "job.beat.tmp").symlink_to(target)  # the old, fixed temporary name
    except OSError:  # Windows without the privilege to make links
        pytest.skip("cannot create a symbolic link here")

    heartbeat(beat, source="job", now=RUN)
    heartbeat(beat, source="job", now=RUN + dt.timedelta(hours=1))

    assert target.read_text("utf-8") == "keep"
    assert last_beat(beat) == RUN + dt.timedelta(hours=1)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "job.beat",
        "job.beat.tmp",
        "precious.txt",
    ]


def test_a_heartbeat_after_the_checks_time_cannot_be_checked(tmp_path: Path) -> None:
    beat = tmp_path / "job.beat"
    heartbeat(beat, source="job", now=RUN + dt.timedelta(hours=2))

    ahead = overdue(beat, dt.timedelta(days=1), source="job", now=RUN)
    drift = overdue(
        beat, dt.timedelta(days=1), source="job", now=RUN + dt.timedelta(hours=1, minutes=58)
    )

    assert ahead is not None and ahead.subject == "job cannot be checked"
    assert "after this check's time" in ahead.summary
    assert drift is None  # a few minutes of clock drift is not an alarm


def test_overdue_needs_an_aware_check_time(tmp_path: Path) -> None:
    with pytest.raises(NoticeError, match="time zone"):
        overdue(
            tmp_path / "x.beat", dt.timedelta(hours=1), source="job", now=dt.datetime(2026, 1, 1)
        )
