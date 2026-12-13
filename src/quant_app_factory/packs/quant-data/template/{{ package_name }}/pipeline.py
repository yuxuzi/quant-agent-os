"""The check: one source's version, read, checked against its saved rules, and its findings."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from quant_toolbox.cleaning import Versions
from quant_toolbox.quality import frame as qf

from .checks import CHECKS
from .config import Config, Source
from .rules import load_rules, rules_path
from .sources import frame_of
from .store import delivery_folder, locate


@dataclass(frozen=True)
class SourceCheck:
    """What `check` found in one version of one source."""

    source: str
    delivery: str
    version: int
    rows: int
    columns: int
    rules: str  # the rules file, or "built-in checks" when there is none
    report: qf.FrameReport

    def findings(self) -> list[dict[str, Any]]:
        """Each finding as a dict: check, severity, column, count, dates, and message."""
        table = self.report.findings
        if len(table) == 0:
            return []
        return [{str(key): value for key, value in row.items()} for row in table.to_dict("records")]

    def counts(self) -> dict[str, int]:
        """The findings by severity, every severity listed (zero when none)."""
        found = Counter(str(finding["severity"]) for finding in self.findings())
        return {level: found.get(level, 0) for level in ("error", "warning", "info")}

    @property
    def clean(self) -> bool:
        """Whether no check at error severity fired."""
        return self.counts()["error"] == 0


def check_source(
    config: Config, source: Source, *, delivery: str | None = None, number: int | None = None
) -> SourceCheck:
    """Check the current version of ``source`` (or the one named), with its saved rules."""
    name, version = locate(config, source, delivery=delivery, number=number)
    raw = Versions(delivery_folder(config, source, name)).read(version)
    frame = frame_of(raw, source)
    rules = load_rules(config, source)
    named = {step.id for step in rules.check_steps}
    report = qf.run(frame, rules, functions={k: v for k, v in CHECKS.items() if k in named}).report
    path = rules_path(config, source)
    return SourceCheck(
        source=source.name,
        delivery=name,
        version=version,
        rows=len(frame),
        columns=len(frame.columns),
        rules=path.relative_to(config.root).as_posix() if path.is_file() else "built-in checks",
        report=report,
    )


def explore_source(
    config: Config, source: Source, *, delivery: str | None = None, number: int | None = None
) -> qf.Profile:
    """Profile a version of ``source`` (its dates, missing cells, repeats, and frequency)."""
    name, version = locate(config, source, delivery=delivery, number=number)
    raw = Versions(delivery_folder(config, source, name)).read(version)
    return qf.explore(frame_of(raw, source), name=f"{source.name} {name} v{version}")
