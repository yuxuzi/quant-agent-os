"""A project made inside a firm's hub can join it: opt-in, atomic, and nothing else changes."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from quant_app_factory import AppFactory, AppSpec, PytemplateUvScaffolder
from quant_app_factory import cli as factory_cli
from quant_app_factory.infrastructure import hub_join

PIN = "quant-agent-os"
TOOLBOX = "quant-toolbox"


def _render(tmp_path: Path, name: str, template: str, profile: str, **answers: str) -> Path:
    spec = AppSpec.model_validate(
        {
            "name": name,
            "template": template,
            "profile": profile,
            "description": "x",
            "output_dir": str(tmp_path),
            "answers": answers,
        }
    )
    report = AppFactory(PytemplateUvScaffolder()).create(spec, run_checks=False)
    return Path(report.project_path)


def _hub(tmp_path: Path) -> Path:
    return _render(tmp_path, "quant-hub", "agent-tool", "firm-hub", hub_prefix="qh")


def _toml(path: Path) -> dict[str, Any]:
    return tomllib.loads((path / "pyproject.toml").read_text("utf-8"))


def _new(
    hub: Path, monkeypatch: pytest.MonkeyPatch, *args: str, name: str = "dq", tty: str | None = None
) -> Any:
    monkeypatch.chdir(hub)
    monkeypatch.setenv("HOME", str(hub))
    monkeypatch.setattr(factory_cli, "_is_interactive", lambda: tty is not None)
    return CliRunner().invoke(
        factory_cli.app,
        ["new", "strategy-backtest", name, "--defaults", "-y", *args],
        input=tty or "",
    )


@pytest.fixture
def no_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    """Skip the generated project's own uv checks; these tests are about the join."""
    real = AppFactory.create

    def create(self: AppFactory, spec: AppSpec, **kw: Any) -> Any:
        kw["run_checks"] = False
        return real(self, spec, **kw)

    monkeypatch.setattr(AppFactory, "create", create)


def _join_plan(tmp_path: Path, name: str = "dq") -> tuple[Path, Path]:
    hub = _hub(tmp_path)
    project = _render(hub, name, "quant-apps", "strategy-backtest")
    return hub, project


def test_join_adds_the_member_drops_the_pin_and_keeps_the_rest(tmp_path: Path) -> None:
    hub, project = _join_plan(tmp_path)
    hub_before, project_before = _toml(hub), _toml(project)
    assert PIN in project_before["tool"]["uv"]["sources"]

    hub_join.apply_join(hub_join.plan_join(hub, project))

    hub_after, project_after = _toml(hub), _toml(project)
    assert hub_after["tool"]["uv"]["workspace"]["members"] == ["server", "dq"]
    hub_before["tool"]["uv"]["workspace"]["members"].append("dq")
    assert hub_after == hub_before
    del project_before["tool"]["uv"]["sources"][PIN]
    del project_before["tool"]["uv"]["sources"][TOOLBOX]
    assert project_after == project_before


def test_the_upgrade_is_one_line_in_the_hub(tmp_path: Path) -> None:
    hub, project = _join_plan(tmp_path)
    other = _render(hub, "dq2", "quant-apps", "strategy-backtest")
    for member in (project, other):
        hub_join.apply_join(hub_join.plan_join(hub, member))

    text = (hub / "pyproject.toml").read_text("utf-8")
    pin = next(line for line in text.splitlines() if line.startswith(PIN))
    (hub / "pyproject.toml").write_text(
        text.replace(pin, f'{PIN} = {{ git = "https://example.com/qaos", rev = "v9" }}')
    )
    assert _toml(hub)["tool"]["uv"]["sources"][PIN]["rev"] == "v9"
    for member in (project, other):
        sources = _toml(member).get("tool", {}).get("uv", {}).get("sources", {})
        assert PIN not in sources and TOOLBOX not in sources
    assert _toml(hub)["tool"]["uv"]["sources"][TOOLBOX]["subdirectory"] == "packages/quant-toolbox"


def test_a_repeat_run_changes_nothing(tmp_path: Path) -> None:
    hub, project = _join_plan(tmp_path)
    hub_join.apply_join(hub_join.plan_join(hub, project))
    before = ((hub / "pyproject.toml").read_text(), (project / "pyproject.toml").read_text())

    plan = hub_join.plan_join(hub, project)
    hub_join.apply_join(plan)

    assert not plan.changes
    assert before == (
        (hub / "pyproject.toml").read_text(),
        (project / "pyproject.toml").read_text(),
    )


def test_a_taken_member_name_and_a_project_outside_are_refused(tmp_path: Path) -> None:
    hub, project = _join_plan(tmp_path)
    twin = _render(hub / "server", "dq", "quant-apps", "strategy-backtest")
    hub_join.apply_join(hub_join.plan_join(hub, twin))

    with pytest.raises(hub_join.HubJoinError, match="already has a member named"):
        hub_join.plan_join(hub, project)
    outside = _render(tmp_path / "..", "outside-dq", "quant-apps", "strategy-backtest")
    with pytest.raises(hub_join.HubJoinError, match="outside the hub"):
        hub_join.plan_join(hub, outside)


def test_other_settings_and_comments_in_the_hub_are_kept(tmp_path: Path) -> None:
    hub, project = _join_plan(tmp_path)
    file = hub / "pyproject.toml"
    file.write_text(
        file.read_text("utf-8").replace(
            'members = ["server"]',
            'members = [\n    "server",  # deployed alone\n    "tools/x"\n]\n\n'
            "[tool.uv]\npackage = true",
        )
        + "\n# keep me\n"
    )
    before = _toml(hub)

    hub_join.apply_join(hub_join.plan_join(hub, project))

    text = file.read_text("utf-8")
    assert "# deployed alone" in text and "# keep me" in text
    after = _toml(hub)
    assert after["tool"]["uv"]["workspace"]["members"] == ["server", "tools/x", "dq"]
    assert after["tool"]["uv"]["package"] is True
    after["tool"]["uv"]["workspace"]["members"].remove("dq")
    assert after == before


def test_an_interrupted_hub_write_leaves_both_files_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub, project = _join_plan(tmp_path)
    before = ((hub / "pyproject.toml").read_text(), (project / "pyproject.toml").read_text())
    real = hub_join._replace

    def broken(source: Path, target: Path) -> None:
        if target == hub / "pyproject.toml":
            raise OSError("interrupted")
        real(source, target)

    monkeypatch.setattr(hub_join, "_replace", broken)
    with pytest.raises(OSError, match="interrupted"):
        hub_join.apply_join(hub_join.plan_join(hub, project))

    assert before == (
        (hub / "pyproject.toml").read_text(),
        (project / "pyproject.toml").read_text(),
    )
    assert not list(hub.glob(".*.tmp")) and not list(project.glob(".*.tmp"))


def test_non_interactive_with_the_flag_joins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_checks: None
) -> None:
    hub = _hub(tmp_path)

    result = _new(hub, monkeypatch, "--join-hub")

    assert result.exit_code == 0, result.output
    assert _toml(hub)["tool"]["uv"]["workspace"]["members"] == ["server", "dq"]
    assert PIN not in _toml(hub / "dq")["tool"]["uv"].get("sources", {})


def test_non_interactive_without_the_flag_stays_standalone_with_a_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_checks: None
) -> None:
    hub = _hub(tmp_path)
    before = (hub / "pyproject.toml").read_text()

    result = _new(hub, monkeypatch)

    assert result.exit_code == 0, result.output
    assert "--join-hub" in result.output
    assert (hub / "pyproject.toml").read_text() == before
    assert PIN in _toml(hub / "dq")["tool"]["uv"]["sources"]


def test_no_join_hub_stays_standalone_silently(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_checks: None
) -> None:
    hub = _hub(tmp_path)

    result = _new(hub, monkeypatch, "--no-join-hub", tty="")

    assert result.exit_code == 0, result.output
    assert "Join the hub?" not in result.output
    assert PIN in _toml(hub / "dq")["tool"]["uv"]["sources"]


@pytest.mark.parametrize(("answer", "joined"), [("y\n", True), ("n\n", False), ("\n", False)])
def test_interactive_shows_the_diff_before_writing_and_asks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_checks: None, answer: str, joined: bool
) -> None:
    hub = _hub(tmp_path)
    seen: list[str] = []
    real = hub_join.apply_join
    monkeypatch.setattr(
        factory_cli, "apply_join", lambda plan: (seen.append(plan.diff()), real(plan))
    )

    result = _new(hub, monkeypatch, tty=answer)

    assert result.exit_code == 0, result.output
    assert result.output.index('+members = ["server", "dq"]') < result.output.index("Join the hub?")
    assert (PIN not in _toml(hub / "dq")["tool"]["uv"].get("sources", {})) is joined
    assert bool(seen) is joined
    assert ("dq" in _toml(hub)["tool"]["uv"]["workspace"]["members"]) is joined


def test_join_hub_outside_a_hub_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_checks: None
) -> None:
    result = _new(tmp_path, monkeypatch, "--join-hub")

    assert result.exit_code == 1
    assert "no firm-hub found" in result.output.replace("\n", " ")
    assert not (tmp_path / "dq").exists()


def test_a_data_quality_project_joins_and_drops_its_toolbox_source(tmp_path: Path) -> None:
    hub = _hub(tmp_path)
    project = _render(hub, "dq", "quant-data", "data-quality")
    assert TOOLBOX in _toml(project)["tool"]["uv"]["sources"]

    hub_join.apply_join(hub_join.plan_join(hub, project))

    assert TOOLBOX not in _toml(project)["tool"]["uv"].get("sources", {})
    assert _toml(hub)["tool"]["uv"]["workspace"]["members"] == ["server", "dq"]


@pytest.mark.parametrize("local", [True, False])
def test_a_hub_without_a_toolbox_source_gets_one_derived_from_its_pin(
    tmp_path: Path, local: bool
) -> None:
    hub = _hub(tmp_path)
    file = hub / "pyproject.toml"
    lines = file.read_text("utf-8").splitlines(keepends=True)
    file.write_text("".join(line for line in lines if not line.startswith(TOOLBOX)))
    if local:
        pin = next(line for line in lines if line.startswith(PIN))
        file.write_text(
            file.read_text("utf-8").replace(pin, f'{PIN} = {{ path = "../os", editable = true }}\n')
        )
    project = _render(hub, "dq", "quant-data", "data-quality")

    plan = hub_join.plan_join(hub, project)
    assert f"+{TOOLBOX} = " in plan.diff()
    hub_join.apply_join(plan)

    derived = _toml(hub)["tool"]["uv"]["sources"][TOOLBOX]
    if local:
        assert derived == {"path": "../os/packages/quant-toolbox", "editable": True}
    else:
        assert derived["subdirectory"] == "packages/quant-toolbox" and "git" in derived


def test_an_underivable_hub_pin_is_refused(tmp_path: Path) -> None:
    hub = _hub(tmp_path)
    file = hub / "pyproject.toml"
    lines = file.read_text("utf-8").splitlines(keepends=True)
    file.write_text(
        "".join(
            f'{PIN} = {{ url = "https://example.com/x.zip" }}\n' if line.startswith(PIN) else line
            for line in lines
            if not line.startswith(TOOLBOX)
        )
    )
    project = _render(hub, "dq", "quant-data", "data-quality")

    with pytest.raises(hub_join.HubJoinError, match="cannot be derived"):
        hub_join.plan_join(hub, project)
