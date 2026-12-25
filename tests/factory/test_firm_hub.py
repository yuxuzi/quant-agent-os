"""The agent-tool pack's firm-hub profile: a firm's quant hub, one package and its server, checked offline.

The hub's tests run here with its package and its server on the path, in this environment, where
quant-agent-os and its extras are installed. Its locked install (one uv.lock, from a plain
`uv sync`) is in the opt-in smoke test, `test_factory_smoke`.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from quant_app_factory import AppFactory, AppSpec, PytemplateUvScaffolder
from quant_app_factory import cli as factory_cli
from quant_app_factory.domain.ports import ScaffoldRequestError

PREFIX = "qh"
LAYERS = ("core", "strategies", "sim")
TEXT_SUFFIXES = {".py", ".toml", ".md", ".csv", ".example", ".gitignore", ".dockerignore", ""}


def _spec(tmp_path: Path, **fields: Any) -> AppSpec:
    return AppSpec.model_validate(
        {
            "name": "quant-hub",
            "template": "agent-tool",
            "profile": "firm-hub",
            "description": "A firm's quant hub",
            "output_dir": str(tmp_path),
            "answers": {"hub_prefix": PREFIX},
            **fields,
        }
    )


def _render(tmp_path: Path, **fields: Any) -> Path:
    spec = _spec(tmp_path, **fields)
    report = AppFactory(PytemplateUvScaffolder()).create(spec, run_checks=False)
    return Path(report.project_path)


def _run(project: Path, *args: str) -> subprocess.CompletedProcess[str]:
    members = [str(project), str(project / "server")]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(members)}
    return subprocess.run(
        [sys.executable, *args],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


def test_the_profile_plans_one_package_a_server_and_their_files(tmp_path: Path) -> None:
    plan, preview = AppFactory(PytemplateUvScaffolder()).preview(_spec(tmp_path))

    assert {
        "pyproject.toml",
        "AGENTS.md",
        "CLAUDE.md",
        "README.md",
        ".python-version",
        ".env.example",
        ".gitignore",
        "config/portfolios/README.md",
        f"{PREFIX}/__init__.py",
        f"{PREFIX}/py.typed",
        f"{PREFIX}/core/warehouse.py",
        f"{PREFIX}/strategies/store.py",
        f"{PREFIX}/strategies/example/rule.py",
        f"{PREFIX}/sim/run.py",
        "tests/test_import_rules.py",
        "server/pyproject.toml",
        f"server/{PREFIX}_server/server.py",
        "server/tests/test_server.py",
        "server/Dockerfile",
    } <= set(preview.files)
    assert plan.request.profile == "firm-hub"
    assert plan.portable is False
    assert preview.template["pack_id"] == "quant-agent-tool"


def test_the_prefix_must_be_a_short_lowercase_identifier(tmp_path: Path) -> None:
    for bad in ("Qh", "q-h", "1qh", "averyveryverylongprefix"):
        with pytest.raises(ScaffoldRequestError, match="prefix"):
            AppFactory(PytemplateUvScaffolder()).preview(
                _spec(tmp_path, answers={"hub_prefix": bad})
            )


def test_the_workspace_has_one_member_and_one_lock_file_is_made_by_sync(tmp_path: Path) -> None:
    project = _render(tmp_path)

    text = (project / "pyproject.toml").read_text("utf-8")
    assert 'members = ["server"]' in text
    assert "[tool.uv.workspace]" in text
    assert "package = false" not in text
    # No lock is shipped: `uv sync` writes the one at the root.
    assert list(project.rglob("uv.lock")) == []
    assert (project / "server" / "pyproject.toml").is_file()
    for layer in LAYERS:
        assert (project / PREFIX / layer / "__init__.py").is_file(), layer
        assert not (project / f"{PREFIX}-{layer}").exists(), layer


def test_the_rendered_hub_has_exactly_one_platform_pin(tmp_path: Path) -> None:
    project = _render(tmp_path, quant_agent_os_source="/x/qaos")

    pins = [
        path
        for path in project.rglob("pyproject.toml")
        if re.search(r"^quant-agent-os\s*=", path.read_text("utf-8"), re.MULTILINE)
    ]
    assert pins == [project / "pyproject.toml"]
    assert not re.search(r"quant-agent-os\s*=", (project / "server" / "pyproject.toml").read_text())


def test_plain_sync_installs_the_server_through_the_dev_group(tmp_path: Path) -> None:
    project = _render(tmp_path)

    root = tomllib.loads((project / "pyproject.toml").read_text("utf-8"))
    assert f"{PREFIX}-server" in root["dependency-groups"]["dev"]
    assert root["tool"]["uv"]["sources"][f"{PREFIX}-server"] == {"workspace": True}
    server = tomllib.loads((project / "server" / "pyproject.toml").read_text("utf-8"))
    assert server["project"]["name"] == f"{PREFIX}-server"
    assert "quant-hub" in server["project"]["dependencies"]
    assert server["tool"]["uv"]["sources"]["quant-hub"] == {"workspace": True}


def test_one_import_rule_test_checks_the_whole_hub(tmp_path: Path) -> None:
    project = _render(tmp_path)

    assert (project / "tests" / "test_import_rules.py").is_file()
    assert not (project / "server" / "tests" / "test_import_rules.py").exists()


def test_no_secret_is_rendered_into_any_file(tmp_path: Path) -> None:
    project = _render(tmp_path)

    credential = re.compile(r"://[^/\s:@]+:[^/\s@]+@")
    for path in project.rglob("*"):
        if path.is_file() and path.suffix in TEXT_SUFFIXES | {".jinja"}:
            assert not credential.search(path.read_text("utf-8", errors="ignore")), path


def test_the_generated_hub_passes_its_tests_offline(tmp_path: Path) -> None:
    project = _render(tmp_path)

    done = _run(project, "-m", "pytest", "-q", "-p", "no:cacheprovider")

    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-2000:]


def test_the_generated_hub_passes_lint_format_and_types(tmp_path: Path) -> None:
    project = _render(tmp_path)

    for command in (
        ["-m", "ruff", "check", "."],
        ["-m", "ruff", "format", "--check", "."],
        ["-m", "mypy"],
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
        factory_cli.app, ["new", "firm-hub", "my-hub", "--defaults"], input="n\n"
    )

    assert "agent-tool/firm-hub" in listed.output, listed.output
    assert (tmp_path / "my-hub.toml").is_file(), created.output
    assert 'profile = "firm-hub"' in (tmp_path / "my-hub.toml").read_text()
