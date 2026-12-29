"""`qaos hub`: the prefix and pin read back, the pin moved, and commands refused outside a hub."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from quant_app_factory import AppFactory, AppSpec, PytemplateUvScaffolder, hub_cli

GIT = "git+https://github.com/yuxuzi/quant-agent-os@v1.3.0"


def _hub(tmp_path: Path, source: str = GIT) -> Path:
    spec = AppSpec.model_validate(
        {
            "name": "brackwater-hub",
            "template": "agent-tool",
            "profile": "firm-hub",
            "description": "x",
            "output_dir": str(tmp_path),
            "answers": {"hub_prefix": "bw"},
            "quant_agent_os_source": source,
        }
    )
    report = AppFactory(PytemplateUvScaffolder()).create(spec, run_checks=False)
    return Path(report.project_path)


def test_the_prefix_and_the_pin_are_read_from_the_hub(tmp_path: Path) -> None:
    hub = _hub(tmp_path)

    assert hub_cli.hub_prefix(hub) == "bw"
    assert hub_cli.hub_pin(hub) == GIT


def test_the_pin_pattern_moves_both_lines_and_nothing_else(tmp_path: Path) -> None:
    text = (_hub(tmp_path) / "pyproject.toml").read_text("utf-8")

    moved = hub_cli.PIN_LINE.sub(lambda match: f"{match[1]}v1.4.0{match[3]}", text)

    assert [rev for _, rev, _ in hub_cli.PIN_LINE.findall(moved)] == ["v1.4.0", "v1.4.0"]
    assert moved.replace("v1.4.0", "v1.3.0") == text


def test_upgrade_refuses_a_hub_pinned_by_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub = _hub(tmp_path, source=str(Path(__file__).resolve().parents[2]))
    monkeypatch.chdir(hub)

    result = CliRunner().invoke(hub_cli.app, ["upgrade", "v1.4.0"])

    assert result.exit_code == 1
    assert "by path" in result.output


@pytest.mark.parametrize("command", [["add", "data-quality"], ["check"], ["upgrade", "v1.4.0"]])
def test_a_hub_command_outside_a_hub_says_how_to_make_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: list[str]
) -> None:
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(hub_cli.app, command)

    assert result.exit_code == 1
    assert "qaos hub new" in result.output


def test_hub_is_mounted_on_qaos() -> None:
    from quant_platform.cli import app

    result = CliRunner().invoke(app, ["hub", "--help"])

    assert result.exit_code == 0
    for command in ("new", "add", "check", "upgrade", "qualify"):
        assert command in result.output


@pytest.mark.parametrize(
    ("rev", "link"),
    [("v1.3.2", "releases/tag/v1.3.2"), ("865321ee0af7f7330d2e94be7990b53be0759016", "commit/")],
)
def test_upgrade_links_a_release_or_a_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rev: str, link: str
) -> None:
    hub = _hub(tmp_path)
    monkeypatch.chdir(hub)
    monkeypatch.setattr(hub_cli, "run_command", lambda *args, **kwargs: _Done())

    result = CliRunner().invoke(hub_cli.app, ["upgrade", rev, "--no-checks"])

    assert result.exit_code == 0, result.output
    assert link in result.output.replace("\n", "")
    assert hub_cli.hub_pin(hub) == f"git+https://github.com/yuxuzi/quant-agent-os@{rev}"


def test_check_prints_a_line_per_check_as_it_finishes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub = _hub(tmp_path)
    monkeypatch.chdir(hub)
    monkeypatch.setattr(hub_cli, "run_command", lambda *args, **kwargs: _Done())

    result = CliRunner().invoke(hub_cli.app, ["check"])

    assert result.exit_code == 0, result.output
    for line in ("hub · uv sync ok (12 s)", "hub · mypy ok (12 s)", "hub · pytest -q ok (12 s)"):
        assert line in result.output


class _Done:
    ok = True
    stdout_tail = "done"
    stderr_tail = ""
    duration_ms = 12_000.0
