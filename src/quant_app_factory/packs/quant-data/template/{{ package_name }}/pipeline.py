"""The steps on a source's data: check and fix a version against its saved rules, and explore it.

`check` and `fix` both read the source's rules file (qf.Rules, in rules/<source>.toml): the checks
it names, and the fix steps and their allowances. A fix keeps its result as the next version of the
delivery, with what made it (the rules' path and sha256, the Quant Toolbox version, and the
command) and its change list, and promotes it only when asked.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from quant_toolbox import __version__ as toolbox_version
from quant_toolbox import cleaning
from quant_toolbox.cleaning import Change, Version, Versions
from quant_toolbox.quality import frame as qf

from . import store
from .checks import CHECKS
from .config import Config, Source
from .rules import load_rules, rules_path
from .sources import frame_of
from .store import StoreError


@dataclass(frozen=True)
class SourceCheck:
    """What `check` found in one version of one source."""

    source: str
    delivery: str
    version: int
    rows: int
    columns: int
    rules: str  # the rules file, or "built-in checks" when there is none
    shape: str  # wide, or long (converted to wide by qf.to_wide)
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


def _named_functions(rules: qf.Rules) -> dict[str, Any]:
    named = {step.id for step in rules.check_steps}
    return {name: function for name, function in CHECKS.items() if name in named}


def check_source(
    config: Config, source: Source, *, delivery: str | None = None, number: int | None = None
) -> SourceCheck:
    """Check the current version of ``source`` (or the one named), with its saved rules."""
    name, version = store.locate(config, source, delivery=delivery, number=number)
    raw = store.read_version(config, source, delivery=name, number=version)
    frame = frame_of(raw, source)
    rules = load_rules(config, source)
    report = qf.run(frame, rules, functions=_named_functions(rules)).report
    path = rules_path(config, source)
    return SourceCheck(
        source=source.name,
        delivery=name,
        version=version,
        rows=len(frame),
        columns=len(frame.columns),
        rules=path.relative_to(config.root).as_posix() if path.is_file() else "built-in checks",
        shape=str(frame.attrs.get("source_shape", "wide")),
        report=report,
    )


@dataclass(frozen=True)
class FixResult:
    """What `fix_source` did: the version it made (None for a dry run), its changes, its steps."""

    delivery: str
    parent: int
    version: Version | None
    changes: list[Change]
    fixes: list[str]


def fix_source(
    config: Config,
    source: Source,
    *,
    delivery: str | None = None,
    number: int | None = None,
    allow_lossy: bool = False,
    dry_run: bool = False,
    promote: bool = False,
    command: str = "fix",
) -> FixResult:
    """Run the rules' fix steps on a version and keep the result as the next version.

    A fix that loses information needs ``allow_lossy`` as well as the rules' own allowance (the
    rules' `allow` is checked by qf.run). A dry run returns the change list and writes nothing.
    A fix never makes its version current unless ``promote`` says so.
    """
    name, base = store.locate(config, source, delivery=delivery, number=number)
    folder = store.delivery_folder(config, source, name)
    raw = Versions(folder).read(base)
    rules = load_rules(config, source)
    fixes = [step.id for step in rules.fix_steps]
    if not fixes:
        raise StoreError(
            f"{source.rules} names no fix step, so there is nothing to fix. Add the fixes "
            "to the rules file, then run fix again."
        )
    lossy = [fix for fix in fixes if qf.FIXES.get(fix) == "lossy"]
    if lossy and not allow_lossy:
        raise StoreError(
            f"{', '.join(lossy)} lose information; run again with --allow-lossy (the rules' "
            "allow must name lossy too)."
        )
    result = qf.run(frame_of(raw, source), rules, functions=_named_functions(rules))
    if result.fixed is None:
        raise StoreError("The rules' fixes produced no result; nothing was written.")
    table, changes = cleaning.from_fixed(result.fixed)
    if dry_run:
        return FixResult(name, base, None, changes, fixes)
    made_by = {
        "rules": source.rules,
        "rules_sha256": store.rules_sha256(config, source),
        "quant_toolbox": toolbox_version,
        "command": command,
        "fixes": fixes,
    }
    made = Versions(folder).record(table, changes, made_by=made_by, note="fix", base=base)
    if promote:
        store.promote(config, source, made.number, delivery=name)
    return FixResult(name, base, made, changes, fixes)


def explore_source(
    config: Config, source: Source, *, delivery: str | None = None, number: int | None = None
) -> qf.Profile:
    """Profile a version of ``source`` (its dates, missing cells, repeats, and frequency)."""
    name, version = store.locate(config, source, delivery=delivery, number=number)
    raw = store.read_version(config, source, delivery=name, number=version)
    return qf.explore(frame_of(raw, source), name=f"{source.name} {name} v{version}")
