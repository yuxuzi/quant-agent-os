"""The agent-tool pack's firm-server profile: one server for a firm's apps, checked offline.

The generated project's tests run in this environment, where quant-agent-os and its extras are
installed, and its lint and type checks run here too. Its locked install is in the opt-in smoke
test, `test_factory_smoke`.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from quant_app_factory import AppFactory, AppSpec, PlanningError, PytemplateUvScaffolder
from quant_app_factory import cli as factory_cli

PACKAGE = "firm_server_app"


def _spec(tmp_path: Path, **fields: Any) -> AppSpec:
    return AppSpec.model_validate(
        {
            "name": "firm-server-app",
            "template": "agent-tool",
            "profile": "firm-server",
            "description": "A firm's server",
            "output_dir": str(tmp_path),
            **fields,
        }
    )


def _render(tmp_path: Path, **fields: Any) -> Path:
    report = AppFactory(PytemplateUvScaffolder()).create(
        _spec(tmp_path, **fields), run_checks=False
    )
    return Path(report.project_path)


def _run(project: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(project)}
    return subprocess.run(
        [sys.executable, *args],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


def test_the_profile_plans_the_firms_server_and_its_files(tmp_path: Path) -> None:
    plan, preview = AppFactory(PytemplateUvScaffolder()).preview(_spec(tmp_path))

    assert {
        f"{PACKAGE}/server.py",
        f"{PACKAGE}/example.py",
        "tests/test_server.py",
        "data/desks.csv",
        "Dockerfile",
        "README.md",
        "AGENTS.md",
        "CLAUDE.md",
        "pyproject.toml",
    } <= set(preview.files)
    assert plan.request.profile == "firm-server"
    assert "tool_name" not in plan.request.data  # the firm's server names no tool of its own
    assert plan.portable is False
    assert preview.template["pack_id"] == "quant-agent-tool"


def test_the_profile_offers_no_components_and_no_tool_name(tmp_path: Path) -> None:
    with pytest.raises(PlanningError, match="has no component"):
        AppFactory(PytemplateUvScaffolder()).preview(_spec(tmp_path, components=["agent-tools"]))
    with pytest.raises(ValueError, match="tool_name applies only to the agent-tool profile"):
        _spec(tmp_path, tool_name="count_words")


def test_the_pyproject_pins_quant_agent_os_and_names_the_server(tmp_path: Path) -> None:
    project = _render(tmp_path, quant_agent_os_source="git+https://example.com/qaos@v9.9.9")

    text = (project / "pyproject.toml").read_text("utf-8")
    assert 'dependencies = ["quant-agent-os[analytics,server]"]' in text
    assert 'quant-agent-os = { git = "https://example.com/qaos", rev = "v9.9.9" }' in text
    assert f'firm-server-app = "{PACKAGE}.server:main"' in text


def test_the_generated_server_passes_its_own_tests_offline(tmp_path: Path) -> None:
    project = _render(tmp_path)

    done = _run(project, "-m", "pytest", "-q", "-p", "no:cacheprovider")

    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-2000:]


def test_the_generated_server_passes_lint_format_and_types(tmp_path: Path) -> None:
    project = _render(tmp_path)

    for command in (
        ["-m", "ruff", "check", "."],
        ["-m", "ruff", "format", "--check", "."],
        ["-m", "mypy", PACKAGE, "tests"],
    ):
        done = _run(project, *command)
        assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-2000:]


def test_the_profile_is_listed_and_new_creates_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))

    listed = CliRunner().invoke(factory_cli.app, ["template", "list"])
    created = CliRunner().invoke(
        factory_cli.app, ["new", "firm-server", "my-server", "--defaults"], input="n\n"
    )

    assert "agent-tool/firm-server" in listed.output, listed.output
    assert (tmp_path / "my-server.toml").is_file(), created.output
    assert 'profile = "firm-server"' in (tmp_path / "my-server.toml").read_text()
