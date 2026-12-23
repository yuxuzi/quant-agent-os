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
from .config import Config, Pair, Source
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
    restated: tuple[dict[str, Any], ...] = ()  # a long source's dates posted twice (last kept)

    def findings(self) -> list[dict[str, Any]]:
        """Each finding as a dict: check, severity, column, count, dates, and message.

        A long source's repeated (date, id) postings come first, as a "restated" warning: the last
        posting of each was kept, so the delivery is ingested, not refused.
        """
        listed = [_restatement(self.restated)] if self.restated else []
        table = self.report.findings
        if len(table) == 0:
            return listed
        return listed + [
            {str(key): value for key, value in row.items()} for row in table.to_dict("records")
        ]

    def counts(self) -> dict[str, int]:
        """The findings by severity, every severity listed (zero when none)."""
        found = Counter(str(finding["severity"]) for finding in self.findings())
        return {level: found.get(level, 0) for level in ("error", "warning", "info")}

    @property
    def clean(self) -> bool:
        """Whether no check at error severity fired."""
        return self.counts()["error"] == 0


_NAMED_IDS = 10  # the ids a restated finding names before it says "and N more"


def _restatement(restated: tuple[dict[str, Any], ...]) -> dict[str, Any]:
    """The restated dates of a long source, as a finding (no values): how many ids were posted
    twice, and how many of those changed. The posting kept is the last one."""
    days = [str(item["date"]) for item in restated]
    postings = sum(int(item["ids"]) for item in restated)
    changed = sum(int(item["changed"]) for item in restated)
    names = list(dict.fromkeys(str(name) for item in restated for name in item.get("names", [])))
    shown = ", ".join(names[:_NAMED_IDS]) + (
        f" and {len(names) - _NAMED_IDS} more" if len(names) > _NAMED_IDS else ""
    )
    return {
        "check": "restated",
        "severity": "warning",
        "column": None,
        "count": postings,
        "dates": days,
        "message": (
            f"{len(days)} date(s) posted twice for {postings} id(s) ({shown}), {changed} of them "
            "changed. The first posting of each is dropped and the last is kept (a restatement); "
            "compare names it."
        ),
    }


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
        restated=tuple(frame.attrs.get("restated", ())),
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


@dataclass(frozen=True)
class SourceRun:
    """What `run` made of one source: its check of the version it reports, or why it was refused.

    ``promoted`` is True when `run` made the checked version current (promote = "clean" and no
    error finding); the check then describes that version.
    """

    source: str
    check: SourceCheck | None
    refused: str | None = None
    promoted: bool = False
    note: str | None = None  # why the latest version was not promoted, when promote = "clean"

    @property
    def status(self) -> str:
        """refused, errors, warnings, or clean (info findings alone are clean)."""
        if self.check is None:
            return "refused"
        counts = self.check.counts()
        if counts["error"]:
            return "errors"
        return "warnings" if counts["warning"] else "clean"


@dataclass(frozen=True)
class PairRun:
    """What the comparison of one pair found: qf.compare's result, or why it was refused.

    A pair's breaks are its cells that differ or are blank on one side after the pair's
    normalization. Breaks make it "errors" (exit 1 in run); causes named or columns and dates on
    one side only make it "warnings"; otherwise it is "clean".
    """

    left: str
    right: str
    comparison: qf.Comparison | None
    normalize: bool = False
    refused: str | None = None
    dates: str = "exact"  # the dates setting the pair compared with

    @property
    def name(self) -> str:
        """The pair as the reports name it: left, then right."""
        return f"{self.left}-{self.right}"

    def counts(self) -> dict[str, int]:
        """Cells compared, cells that agree, breaks, and columns with breaks; zeros when refused."""
        if self.comparison is None:
            return {"cells": 0, "agree": 0, "breaks": 0, "columns_with_breaks": 0}
        cells = int(self.comparison.kinds.to_numpy().size)
        breaks = int(self.comparison.mask.to_numpy().sum())
        broken = int(self.comparison.mask.any(axis=0).sum())
        return {
            "cells": cells,
            "agree": cells - breaks,
            "breaks": breaks,
            "columns_with_breaks": broken,
        }

    def period_hint(self) -> bool:
        """True when no cell is compared under dates="exact", and dates="period" would match
        dates that exact mode cannot (a monthly pair whose vendor dates its months on the 1st)."""
        if self.comparison is None or self.dates != "exact" or self.counts()["cells"]:
            return False
        return any("dates='period' matches" in note for note in self.comparison.structure.notes)

    @property
    def status(self) -> str:
        """refused, nothing (no cell compared, with the period hint), errors, warnings, or clean.

        "nothing" is exit 2, as a refusal is: the pair compared no cell, so it has no answer."""
        if self.comparison is None:
            return "refused"
        if self.counts()["breaks"]:
            return "errors"
        if self.period_hint():
            return "nothing"
        structure = self.comparison.structure
        if self.comparison.causes or structure.columns_left_only or structure.columns_right_only:
            return "warnings"
        if structure.dates_left_only or structure.dates_right_only:
            return "warnings"
        return "clean"


@dataclass(frozen=True)
class RunResult:
    """What `run` found across the sources and the pairs, in config.toml's order."""

    sources: tuple[SourceRun, ...]
    pairs: tuple[PairRun, ...] = ()

    @property
    def exit_code(self) -> int:
        """2 if any source was refused or any pair was refused or compared nothing, 1 if any error
        finding or break fired, else 0."""
        if any(item.check is None for item in self.sources) or any(
            item.status in ("refused", "nothing") for item in self.pairs
        ):
            return 2
        if any(item.status == "errors" for item in self.sources) or any(
            item.status == "errors" for item in self.pairs
        ):
            return 1
        return 0


def _latest_version(config: Config, source: Source) -> tuple[str, int] | None:
    """The highest version of the latest delivery (by name), or None when there is none."""
    listed = store.history(config, source)
    if not listed:
        return None
    name, versions = listed[-1]
    if not versions:
        return None
    return name, max(version.number for version in versions)


def run_source(config: Config, source: Source) -> SourceRun:
    """Check one source for `run`: promote its latest version when config says "clean" and it has
    no error finding, then check the current version. A refusal is recorded, not raised."""
    note: str | None = None
    try:
        pointer = store.current(config, source)
        current = None if pointer is None else (pointer.delivery, pointer.version)
        if config.promote == "clean":
            latest = _latest_version(config, source)
            if latest is not None and latest != current:
                name, number = latest
                candidate = check_source(config, source, delivery=name, number=number)
                if candidate.clean:
                    store.promote(config, source, number, delivery=name, author="run")
                    return SourceRun(source.name, candidate, promoted=True)
                errors = candidate.counts()["error"]
                note = f"{name} v{number} has {errors} error finding(s); run did not promote it"
        return SourceRun(source.name, check_source(config, source), note=note)
    except ValueError as error:  # a refusal: the message names the line or the command to change
        return SourceRun(source.name, None, refused=_joined(str(error), note))
    except Exception as error:  # not a refusal, but the other sources still run and are reported
        reason = f"{type(error).__name__}: {error}"
        return SourceRun(source.name, None, refused=_joined(reason, note))


def _joined(reason: str, note: str | None) -> str:
    return reason if note is None else f"{reason} ({note})"


def run_sources(config: Config) -> RunResult:
    """`run`: check every source of config.toml, in order, then compare every declared pair."""
    return RunResult(
        tuple(run_source(config, source) for source in config.sources),
        tuple(compare_pair(config, pair) for pair in config.pairs),
    )


def _current_frame(config: Config, source: Source) -> Any:
    """The frame of the current version of ``source``, as `check` and `explore` read it."""
    name, version = store.locate(config, source, delivery=None, number=None)
    raw = store.read_version(config, source, delivery=name, number=version)
    return frame_of(raw, source)


def compare_frames(
    config: Config, pair: Pair | None, left: str, right: str, *, normalize: bool = False
) -> PairRun:
    """Compare the current versions of two sources with a pair's settings (or qf's defaults).

    ``normalize`` applies the scale, sign, and lag causes whatever the pair says; a refusal is
    recorded in the run, not raised.
    """
    settings = pair or Pair(left=left, right=right)
    applied = normalize or settings.normalize
    try:
        comparison = qf.compare(
            _current_frame(config, config.source(left)),
            _current_frame(config, config.source(right)),
            ids=dict(settings.ids) or None,
            dates=settings.dates,
            atol=settings.atol,
            rtol=settings.rtol,
            normalize=applied,
        )
        return PairRun(left, right, comparison, normalize=applied, dates=settings.dates)
    except ValueError as error:
        return PairRun(
            left, right, None, normalize=applied, refused=str(error), dates=settings.dates
        )
    except Exception as error:  # not a refusal, but the other pairs still run and are reported
        return PairRun(
            left,
            right,
            None,
            normalize=applied,
            refused=f"{type(error).__name__}: {error}",
            dates=settings.dates,
        )


def compare_pair(config: Config, pair: Pair) -> PairRun:
    """Compare one declared pair with its own settings, for `run`."""
    return compare_frames(config, pair, pair.left, pair.right)


def diff_versions(
    config: Config, source: Source, number_a: int, number_b: int, *, delivery: str | None
) -> tuple[qf.Comparison, list[Change]]:
    """qf.compare of two versions of one source, with the change list recorded for version B."""
    name, _ = store.locate(config, source, delivery=delivery, number=None)
    folder = store.delivery_folder(config, source, name)
    first = frame_of(Versions(folder).read(number_a), source)
    second = frame_of(Versions(folder).read(number_b), source)
    return qf.compare(first, second), Versions(folder).changes(number_b)
