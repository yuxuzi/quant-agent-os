"""A source's saved rules: which checks run on it, read from its rules file (qf.Rules, as TOML).

`rules init` writes the file from the data: every built-in check that flags something on the
current version, and every firm check that does. The file is then the firm's to edit, and `check`
reads it as written. With no file, every built-in check runs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from quant_toolbox.quality import frame as qf

from .checks import CHECKS
from .config import Config, Source
from .store import StoreError

HEADER = "# Saved quality rules: the checks that run on this source. Edit them, then run check.\n"


def rules_path(config: Config, source: Source) -> Path:
    """Where the source's rules file is."""
    return config.root / source.rules


def load_rules(config: Config, source: Source) -> qf.Rules:
    """The rules file as written, or every built-in check when there is none."""
    path = rules_path(config, source)
    if not path.is_file():
        return qf.Rules(kind=source.kind)
    return qf.Rules.from_toml(path)


def init_rules(config: Config, source: Source, frame: Any, *, force: bool = False) -> Path:
    """Write the source's rules file from the checks that flag ``frame``; refuse to replace one."""
    path = rules_path(config, source)
    if path.exists() and not force:
        raise StoreError(
            f"{path} exists; edit it, or pass --force to write it again from the data."
        )
    findings = qf.check(frame, kind=source.kind).findings
    fired = sorted({str(name) for name in findings["check"]}) if len(findings) else []
    fired += [name for name, function in CHECKS.items() if bool(function(frame).any().any())]
    rules = qf.Rules(kind=source.kind)
    for name in fired:
        rules = rules.check(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    rules.to_toml(path)
    path.write_text(HEADER + path.read_text("utf-8"), "utf-8")
    return path
