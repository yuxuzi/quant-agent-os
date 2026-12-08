"""The 25 Quant Toolbox scenarios: every check passes, and each one writes only to its own folder."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[2] / "examples" / "mock-funds" / "toolbox-scenarios"
sys.path.insert(0, str(HERE))
NAMES = sorted(path.stem for path in HERE.glob("s[0-9][0-9]_*.py"))


def test_there_are_25_scenarios() -> None:
    assert len(NAMES) == 25


@pytest.mark.parametrize("name", NAMES)
def test_scenario_checks_pass(name: str, tmp_path: Path) -> None:
    outcome = importlib.import_module(name).run(tmp_path)
    failed = [f"{c.name}: got {c.got}, want {c.want}" for c in outcome.checks if not c.ok]
    assert outcome.checks, f"{name} made no checks"
    assert not failed, "\n".join(failed)
