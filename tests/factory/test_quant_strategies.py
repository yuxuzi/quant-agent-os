"""The quant-strategies pack: a strategy store, rendered offline and checked in this environment.

The project's own tests, ruff, its strict mypy, its CLI, and its served app run here, on the
rendered project, against this checkout of Quant Toolbox. Its locked install and the full lifecycle
(uv sync included) run in the opt-in smoke test, `test_factory_smoke`.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from pytemplate import api
from typer.testing import CliRunner

from quant_app_factory import AppFactory, AppSpec, PytemplateUvScaffolder
from quant_app_factory import cli as factory_cli
from quant_app_factory.domain.planner import BUILT_IN_PACKS, QUANT_STRATEGIES_PACK

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "acme_strat"


def _render(out: Path, spec_extra: dict[str, object] | None = None) -> Path:
    spec = AppSpec.model_validate(
        {
            "name": "acme-strat",
            "template": "quant-strategies",
            "profile": "strategy-store",
            "description": "Acme strategies",
            "output_dir": str(out),
            "quant_agent_os_source": str(ROOT),
            **(spec_extra or {}),
        }
    )
    report = AppFactory(PytemplateUvScaffolder()).create(spec, run_checks=False)
    return Path(report.project_path)


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """One rendered project for the module, with the serve component on (the default); each
    test reads it, and none writes to it."""
    yield _render(tmp_path_factory.mktemp("quant-strategies"))


@pytest.fixture(scope="module")
def project_without_serve(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """One rendered project with the serve component deselected: its spec sets components."""
    yield _render(tmp_path_factory.mktemp("quant-strategies-off"), {"components": []})


def _python(project: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(project)}
    return subprocess.run(
        [sys.executable, *args],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )


def test_the_pack_is_registered_and_passes_pytemplate_uvs_check() -> None:
    assert BUILT_IN_PACKS["quant-strategies"] == QUANT_STRATEGIES_PACK

    report = api.check_pack(QUANT_STRATEGIES_PACK)

    assert [(problem.code, problem.message) for problem in report.problems] == []


def test_the_project_carries_no_copy_of_quant_toolbox(project: Path) -> None:
    copies = [
        path.relative_to(project).as_posix()
        for path in project.rglob("*.py")
        if path.name in ("rules.py", "strategy.py", "walk_forward.py", "_protocol.py")
    ]

    assert copies == []
    assert "quant-toolbox" in (project / "pyproject.toml").read_text("utf-8")


def test_the_project_imports_only_public_toolbox_names(project: Path) -> None:
    private = [
        f"{path.relative_to(project).as_posix()}: {line.strip()}"
        for path in project.rglob("*.py")
        for line in path.read_text("utf-8").splitlines()
        if "quant_toolbox." in line and "import" in line and "._" in line.split("import")[0]
    ]

    assert private == []


def test_the_project_has_the_pieces_it_promises(project: Path) -> None:
    names = {path.relative_to(project).as_posix() for path in project.rglob("*") if path.is_file()}

    assert {
        "pyproject.toml",
        "AGENTS.md",
        "README.md",
        "LIMITATIONS.md",
        "STRATEGIES.md",
        "data/sample_returns.csv",
        f"{PACKAGE}/store.py",
        f"{PACKAGE}/server.py",
        f"{PACKAGE}/cli.py",
        f"{PACKAGE}/strategies/equal_weight.py",
        f"{PACKAGE}/strategies/minimum_variance.py",
        f"{PACKAGE}/strategies/risk_parity.py",
        "tests/test_contract.py",
        "tests/test_known_answers.py",
        "tests/test_server.py",
    } <= names


def test_the_store_is_served_and_its_scipy_stays_in_the_project(project: Path) -> None:
    pyproject = (project / "pyproject.toml").read_text("utf-8")
    server = (project / PACKAGE / "server.py").read_text("utf-8")

    assert "scipy" in pyproject  # the two optimisers, in this project only
    assert "quant-agent-os" in pyproject  # the serve component
    assert "app = strategy_store(STORE)" in server


def test_the_behaviour_is_not_generated_and_the_server_is_wiring_only(project: Path) -> None:
    """Decision 0044: the store's behaviour is quant-agent-os's, so no file of it is generated."""
    assert not (project / PACKAGE / "backtest.py").exists()
    server = (project / PACKAGE / "server.py").read_text("utf-8")
    code = [
        line
        for line in server.splitlines()
        if line.strip() and not line.startswith(('"""', "    ", "The ", "`"))
    ]
    assert not any(line.startswith(("def ", "class ")) for line in code)
    assert len([line for line in server.splitlines() if line.strip()]) <= 14


def test_a_project_without_serve_has_no_server(project_without_serve: Path) -> None:
    assert not (project_without_serve / PACKAGE / "server.py").exists()
    assert not (project_without_serve / "tests" / "test_server.py").exists()
    pyproject = (project_without_serve / "pyproject.toml").read_text("utf-8")
    assert '"quant-agent-os",' in pyproject  # the store depends on it; only server.py is absent


@pytest.mark.parametrize("which", ["project", "project_without_serve"])
def test_the_projects_own_tests_pass_offline(which: str, request: pytest.FixtureRequest) -> None:
    project = request.getfixturevalue(which)
    result = _python(project, "-m", "pytest", "-q", "-p", "no:cacheprovider")

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("which", ["project", "project_without_serve"])
def test_the_generated_project_passes_ruff_and_its_format_check(
    which: str, request: pytest.FixtureRequest
) -> None:
    project = request.getfixturevalue(which)
    for command in (["check", "."], ["format", "--check", "."]):
        done = _python(project, "-m", "ruff", *command)

        assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("which", ["project", "project_without_serve"])
def test_the_generated_project_passes_strict_mypy(
    which: str, request: pytest.FixtureRequest
) -> None:
    project = request.getfixturevalue(which)
    done = _python(project, "-m", "mypy", PACKAGE, "tests")

    assert done.returncode == 0, done.stdout + done.stderr


def test_a_bare_mypy_checks_the_project_it_names(project: Path) -> None:
    # BA-35 of the first customer round: with no mypy target, a bare `uv run mypy` checked nothing.
    done = _python(project, "-m", "mypy")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "Success" in done.stdout


def test_the_project_checks_its_strategies_and_serves_them(project: Path) -> None:
    """The CLI's contract check and the served app's platform check, run in-process."""
    result = _python(project, "-c", _CHECK_SCRIPT)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "ok" in result.stdout


_CHECK_SCRIPT = """
import sys
from pathlib import Path
from quant_agent_os.data.datasets import MemoryDatasetStore
from quant_agent_os.testing import check_app
from acme_strat.server import app
from acme_strat.store import STORE
from quant_strategies import read_returns
from quant_strategies.testing import assert_strategy_contract

for strategy in STORE:
    assert_strategy_contract(strategy)
    print("ok", strategy.name)
datasets = MemoryDatasetStore(units="decimal")
datasets.put("returns", read_returns(Path("data/sample_returns.csv")))
examples = {
    "list_strategies": {},
    "strategy_weights": {"strategy": "equal_weight", "returns": {"dataset": "returns"}},
    "strategy_backtest": {"strategy": "equal_weight", "returns": {"dataset": "returns"}},
}
records = check_app(app, examples, datasets=datasets)
assert len(records) == 3, records
print("ok app", len(records))
sys.exit(0)
"""


def test_the_cli_refuses_an_unknown_strategy_with_exit_two(project: Path) -> None:
    result = _python(
        project,
        "-c",
        f"import sys; sys.argv = ['x', 'strategies', 'backtest', 'nope']\n"
        f"from {PACKAGE}.cli import app; app()",
    )

    assert result.returncode == 2, result.stdout + result.stderr


def test_the_new_command_builds_the_store_by_template_and_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))

    CliRunner().invoke(
        factory_cli.app,
        ["new", "quant-strategies/strategy-store", "my-strat", "--defaults", "--source", str(ROOT)],
        input="n\n",
    )

    spec = (tmp_path / "my-strat.toml").read_text("utf-8")
    assert 'template = "quant-strategies"' in spec
    assert 'profile = "strategy-store"' in spec


def test_the_strategy_store_shortcut_names_the_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))

    CliRunner().invoke(
        factory_cli.app,
        ["new", "strategy-store", "my-short", "--defaults", "--source", str(ROOT)],
        input="n\n",
    )

    assert 'template = "quant-strategies"' in (tmp_path / "my-short.toml").read_text("utf-8")
