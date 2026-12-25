"""A project with the longest name its profile accepts passes its own ruff, as generated."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from quant_app_factory import AppFactory, AppSpec, PytemplateUvScaffolder

# (template, profile, longest project name). The agent-tool pack limits the package name to 32
# characters; the other packs set no limit, so they are tried at 64 characters.
AGENT_TOOL_LIMIT = 32
OTHER_LIMIT = 56
PROFILES = [
    ("agent-tool", "agent-tool", AGENT_TOOL_LIMIT),
    ("agent-tool", "firm-server", AGENT_TOOL_LIMIT),
    ("agent-tool", "firm-hub", AGENT_TOOL_LIMIT),
    ("quant-apps", "alpha-research", OTHER_LIMIT),
    ("quant-apps", "strategy-backtest", OTHER_LIMIT),
    ("quant-apps", "risk-monitor", OTHER_LIMIT),
    ("quant-apps", "performance-report", OTHER_LIMIT),
    ("quant-apps", "fund-dashboard", OTHER_LIMIT),
    ("quant-baseline", "quant-lab", OTHER_LIMIT),
    ("quant-data", "data-quality", OTHER_LIMIT),
    ("quant-strategies", "strategy-store", OTHER_LIMIT),
]


def _long_name(length: int) -> str:
    """A valid slug of exactly ``length`` characters, made of words, ending in a letter."""
    name = ""
    while len(name) < length:
        name += "alpha-" if len(name) + 6 <= length - 1 else "x" * (length - len(name))
    return name[:length].rstrip("-")


@pytest.mark.parametrize(("template", "profile", "length"), PROFILES)
def test_a_longest_name_project_passes_its_own_lint(
    tmp_path: Path, template: str, profile: str, length: int
) -> None:
    name = _long_name(length)
    assert len(name) == length
    answers: dict[str, Any] = {"hub_prefix": "a" * 12} if profile == "firm-hub" else {}
    spec = AppSpec.model_validate(
        {
            "name": name,
            "template": template,
            "profile": profile,
            "description": "A fund application",
            "output_dir": str(tmp_path),
            "answers": answers,
        }
    )

    project = Path(AppFactory(PytemplateUvScaffolder()).create(spec, run_checks=False).project_path)

    for command in (["check", "."], ["format", "--check", "."]):
        done = subprocess.run(
            [sys.executable, "-m", "ruff", *command],
            cwd=project,
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 0, done.stdout + done.stderr


def test_a_many_word_name_derives_a_hub_prefix_the_validator_accepts(tmp_path: Path) -> None:
    """The default prefix is the words' initials; sixteen one-letter words once gave sixteen letters."""
    name = "-".join("abcdefghijklmnop")
    spec = AppSpec.model_validate(
        {
            "name": name,
            "template": "agent-tool",
            "profile": "firm-hub",
            "description": "A fund application",
            "output_dir": str(tmp_path),
        }
    )

    project = Path(AppFactory(PytemplateUvScaffolder()).create(spec, run_checks=False).project_path)

    assert (project / "abcdefghijkl").is_dir()
