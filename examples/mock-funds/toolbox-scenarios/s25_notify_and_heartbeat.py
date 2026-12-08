"""Platform engineer at Zennor Ridge (nightly jobs): failure notices, redacted secrets, heartbeats.

Quirks: a password in the message; a clock 2 hours late (the job's clock runs ahead of the
monitor's).
Every name and number is generated.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from pathlib import Path

import numpy as np
from _harness import Outcome

from quant_toolbox import notify
from quant_toolbox.testing import assert_channel_contract

T0 = dt.datetime(2024, 5, 1, 2, 0, tzinfo=dt.UTC)  # the nightly run's real time
EVERY = dt.timedelta(days=1)


def run(out: Path) -> Outcome:
    """Send a redacted failure notice to three channels, then watch a heartbeat go overdue."""
    rng = np.random.default_rng(25)
    o = Outcome()
    password = f"pw-{int(rng.integers(10**8, 10**9))}-zr"
    outbox = out / "outbox.jsonl"
    memory = notify.MemoryChannel("pager")
    logger = logging.getLogger("zennor.test")
    captured: list[str] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured.append(self.format(record))

    handler = _Capture()
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    channels: list[notify.Channel] = [
        notify.FileChannel(outbox, "outbox"),
        memory,
        notify.LogChannel(logger, "log"),
    ]
    notifier = notify.Notifier(channels, secrets=[password], clock=lambda: T0)

    # the caller redacts what it puts in the message, as the notifier only redacts errors and guards
    raw_summary = f"Load failed: login with password={password} refused by warehouse"
    safe = notify.Notice(
        "Nightly load failed",
        notify.redact(raw_summary, [password]),
        notify.Severity.CRITICAL,
        source="zennor-nightly",
        facts=(("Job", "nightly"), ("Password", notify.redact(password, [password]))),
        link="https://runbook.example/zennor",
        created=T0,
    )
    deliveries = notifier.notify(safe)
    o.true(
        "all three channels sent",
        [d.status for d in deliveries] == ["sent"] * 3,
        str([d.status for d in deliveries]),
    )
    o.true("secret absent from rendered text", password not in notify.render_text(safe))
    o.true("secret absent from rendered markdown", password not in notify.render_markdown(safe))
    o.true("secret absent from the outbox", password not in outbox.read_text("utf-8"))
    o.true(
        "secret absent from the memory channel",
        all(password not in json.dumps(n.to_dict()) for n in memory.sent),
    )
    o.true("secret absent from the log", all(password not in line for line in captured))
    o.true(
        "redact returns the text with *** in its place",
        notify.redact(f"x {password} y", [password]) == "x *** y",
    )

    leaky = notify.Notice("Leaky", f"raw {password}", notify.Severity.ERROR, created=T0)
    leak = notify.Notifier([notify.MemoryChannel("m")], secrets=[password], clock=lambda: T0)
    leak.notify(leaky)
    o.true(
        "a plain notify() sends its text as written (secrets= covers errors and guard(); "
        "owner decision pending)",
        password
        in json.dumps(
            [n.to_dict() for n in leak.channels[0].sent]
            if hasattr(leak.channels[0], "sent")
            else []
        )
        and password in notify.render_text(leaky),
    )
    o.finding(
        "Notifier(secrets=[pw]).notify(Notice(summary contains pw)) sends the password unredacted "
        "to every channel: `secrets` only scrubs send errors and guard() notices "
        "(_notifier.py notify/guard). "
        "Callers must redact their own text, which this scenario does before building the Notice."
    )

    def failing() -> None:
        raise RuntimeError(f"login failed for {password}")

    try:
        with notifier.guard("zennor-nightly"):
            failing()
    except RuntimeError:
        pass
    last = memory.sent[-1]
    o.true(
        "guard re-raises and sends a critical notice",
        last.severity == notify.Severity.CRITICAL and last.subject == "zennor-nightly failed",
        last.subject,
    )
    o.true("guard notice has the password removed", password not in json.dumps(last.to_dict()))

    minimal = notify.Notifier(
        [notify.MemoryChannel("quiet")], minimum=notify.Severity.ERROR, clock=lambda: T0
    )
    info = notify.Notice("Routine", "all good", notify.Severity.INFO, created=T0)
    o.true("below minimum is not sent", minimal.notify(info)[0].status == "below_minimum")

    muted = notify.Notifier(
        [notify.MemoryChannel("m2")], mute_repeats_for=dt.timedelta(hours=1), clock=lambda: T0
    )
    first = muted.notify(safe)[0].status
    again = muted.notify(safe)[0].status
    o.true(
        "a repeat inside the window is muted",
        (first, again) == ("sent", "muted"),
        f"{first}, {again}",
    )

    beat = out / "nightly.beat"
    notify.heartbeat(beat, source="zennor-nightly", now=T0)
    o.true("last_beat reads the heartbeat", notify.last_beat(beat) == T0)
    o.true(
        "no notice one interval after the beat",
        notify.overdue(beat, EVERY, source="zennor-nightly", now=T0 + EVERY) is None,
    )
    late = notify.overdue(
        beat, EVERY, source="zennor-nightly", now=T0 + EVERY + dt.timedelta(minutes=1)
    )
    o.true(
        "overdue one minute after the interval",
        late is not None and late.severity == notify.Severity.CRITICAL,
        str(late),
    )
    o.true(
        "overdue names the interval",
        late is not None and any("24 hours" in v for _, v in late.facts),
        str(late.facts if late else None),
    )

    skewed = out / "skewed.beat"
    job_clock = T0 + dt.timedelta(hours=2)  # the job's clock runs 2 hours ahead of the monitor
    notify.heartbeat(skewed, source="zennor-skew", now=job_clock)
    clash = notify.overdue(skewed, EVERY, source="zennor-skew", now=T0 + dt.timedelta(minutes=30))
    o.true(
        "a beat in the future is reported as a clock fault",
        clash is not None and "clock" in clash.summary,
        str(clash.summary if clash else None),
    )

    missing = notify.overdue(out / "never.beat", EVERY, source="zennor-new", now=T0)
    o.true(
        "no heartbeat file is overdue",
        missing is not None and "never" in missing.subject,
        str(missing),
    )
    torn = out / "torn.beat"
    torn.write_text("{not json", encoding="utf-8")
    unreadable = notify.overdue(torn, EVERY, source="zennor-torn", now=T0)
    o.true(
        "unreadable heartbeat is overdue",
        unreadable is not None and unreadable.severity == notify.Severity.CRITICAL,
        str(unreadable.subject if unreadable else None),
    )

    assert_channel_contract(lambda: notify.MemoryChannel("contract"))
    o.true("channel contract holds for MemoryChannel", True)
    try:
        assert_channel_contract(
            lambda: notify.MemoryChannel("contract"),
            broken=lambda: notify.MemoryChannel("broken", fail_with=RuntimeError("relay down")),
        )
        o.true("broken channel is reported as failed", True)
    except AssertionError as problem:
        o.true("broken channel is reported as failed", False, str(problem))

    o.refuses(
        "unknown severity",
        lambda: notify.Notice(
            "Bad",
            severity="urgent",  # type: ignore[arg-type]
            created=T0,
        ),
        (notify.NoticeError, ValueError, TypeError, KeyError),
        mentions="severity",
    )
    logger.removeHandler(handler)
    return o
