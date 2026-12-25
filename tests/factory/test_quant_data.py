"""The quant-data pack: a data-quality project, rendered offline and checked in this environment.

The project's own tests, ruff, and its strict mypy run here, on the rendered project, against this
checkout of Quant Toolbox. Its locked install and the full lifecycle (uv sync included) run in the
opt-in smoke test, `test_factory_smoke`.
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
from quant_app_factory.domain.planner import BUILT_IN_PACKS, QUANT_DATA_PACK

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "acme_dq"


def _render(out: Path, spec_extra: dict[str, object] | None = None) -> Path:
    spec = AppSpec.model_validate(
        {
            "name": "acme-dq",
            "template": "quant-data",
            "profile": "data-quality",
            "description": "Acme data quality",
            "output_dir": str(out),
            "quant_agent_os_source": str(ROOT),
            **(spec_extra or {}),
        }
    )
    report = AppFactory(PytemplateUvScaffolder()).create(spec, run_checks=False)
    return Path(report.project_path)


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """One rendered project for the module, with the compare component on (the default); each
    test reads it, and none writes to it."""
    yield _render(tmp_path_factory.mktemp("quant-data"))


@pytest.fixture(scope="module")
def project_without_compare(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """One rendered project with the compare component deselected: its spec sets components."""
    yield _render(tmp_path_factory.mktemp("quant-data-off"), {"components": []})


def _tool(project: Path, *args: str) -> subprocess.CompletedProcess[str]:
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


def test_the_pack_is_registered_and_passes_pytemplate_uvs_check() -> None:
    assert BUILT_IN_PACKS["quant-data"] == QUANT_DATA_PACK

    report = api.check_pack(QUANT_DATA_PACK)

    assert [(problem.code, problem.message) for problem in report.problems] == []


def test_the_project_carries_no_copy_of_quant_toolbox(project: Path) -> None:
    copies = [
        path.relative_to(project).as_posix()
        for path in project.rglob("*.py")
        if path.name in ("cleaning.py", "quality.py", "report.py", "_versions.py")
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
        "config.toml",
        "pyproject.toml",
        "AGENTS.md",
        "README.md",
        "LIMITATIONS.md",
        "data/sample/prices.csv",
        f"{PACKAGE}/store.py",
        f"{PACKAGE}/cli.py",
        "tests/test_store.py",
        "tests/test_pipeline.py",
        "tests/test_notebooks.py",
        "tests/test_run.py",
        f"{PACKAGE}/pipeline.py",
        f"{PACKAGE}/reports.py",
        "notebooks/01_explore.py",
        "notebooks/02_fix_and_save_rules.py",
        "notebooks/03_compare_versions.py",
        "notebooks/03_compare_sources.py",
        "tests/test_compare.py",
        "data/sample/pair_ours.csv",
        "data/sample/pair_vendor.csv",
        f"{PACKAGE}/notebook.py",
    } <= names
    assert "notebook" in (project / "pyproject.toml").read_text("utf-8")


def test_the_compare_docs_and_config_teach_the_pair_and_its_exit_codes(project: Path) -> None:
    """The 1.0.8 documentation: a long source, a [[compare]] pair with normalize on, the period
    hint, the compare command, and what the exit codes mean."""
    config = (project / "config.toml").read_text("utf-8")
    readme = (project / "README.md").read_text("utf-8")
    limits = (project / "LIMITATIONS.md").read_text("utf-8")

    assert '# shape = "long"' in config  # the commented long source, with its keys
    assert '# date = "date"' in config and '# id = "id"' in config
    assert '# value = "value"' in config
    assert "# normalize = true" in config  # the sample pair normalizes
    assert 'dates = "period"' in config and "exits 2" in config
    assert "## Compare two sources" in readme
    assert "acme-dq compare" in readme and "--html" in readme and "--json" in readme
    assert "First 20" in readme and "does not list them" in readme
    assert "2 refused, or nothing compared" in readme
    assert "restatement" in limits and "refused by name" not in limits


def test_without_the_compare_component_the_pair_files_are_absent(
    project_without_compare: Path,
) -> None:
    names = {
        path.relative_to(project_without_compare).as_posix()
        for path in project_without_compare.rglob("*")
        if path.is_file()
    }

    assert (
        not {
            "notebooks/03_compare_sources.py",
            "tests/test_compare.py",
            "data/sample/pair_ours.csv",
            "data/sample/pair_vendor.csv",
        }
        & names
    )
    assert "notebooks/03_compare_versions.py" in names


def test_the_generated_project_passes_its_own_tests(project: Path) -> None:
    done = _tool(project, "-m", "pytest", "-q", "-p", "no:cacheprovider")

    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-2000:]


def test_without_the_compare_component_the_project_passes_its_own_tests(
    project_without_compare: Path,
) -> None:
    done = _tool(project_without_compare, "-m", "pytest", "-q", "-p", "no:cacheprovider")

    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-2000:]


@pytest.mark.parametrize("which", ["project", "project_without_compare"])
def test_the_generated_project_passes_ruff_and_its_format_check(
    which: str, request: pytest.FixtureRequest
) -> None:
    project = request.getfixturevalue(which)
    for command in (["check", "."], ["format", "--check", "."]):
        done = _tool(project, "-m", "ruff", *command)

        assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("which", ["project", "project_without_compare"])
def test_the_generated_project_passes_strict_mypy(
    which: str, request: pytest.FixtureRequest
) -> None:
    project = request.getfixturevalue(which)
    done = _tool(project, "-m", "mypy", PACKAGE, "tests")

    assert done.returncode == 0, done.stdout + done.stderr


def test_a_bare_mypy_checks_the_project_it_names(project: Path) -> None:
    # BA-19 of the first customer round: the generated AGENTS.md lists no target, so a bare
    # `uv run mypy` refused with "Missing target" and checked nothing.
    done = _tool(project, "-m", "mypy")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "Success" in done.stdout


def test_the_new_command_builds_the_project_by_template_and_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))

    done = CliRunner().invoke(
        factory_cli.app,
        ["new", "quant-data/data-quality", "my-dq", "--defaults", "--source", str(ROOT)],
        input="n\n",
    )

    assert (tmp_path / "my-dq.toml").is_file(), done.output
    assert 'template = "quant-data"' in (tmp_path / "my-dq.toml").read_text("utf-8")
    assert 'profile = "data-quality"' in (tmp_path / "my-dq.toml").read_text("utf-8")


def test_the_data_quality_shortcut_names_the_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))

    CliRunner().invoke(
        factory_cli.app,
        ["new", "data-quality", "my-short", "--defaults", "--source", str(ROOT)],
        input="n\n",
    )

    assert 'template = "quant-data"' in (tmp_path / "my-short.toml").read_text("utf-8")


def test_every_template_names_its_mypy_targets() -> None:
    # BA-19 and BA-35 of the first customer round: a bare `uv run mypy` in a generated project
    # refused with "Missing target". Every template's [tool.mypy] names the package and the tests,
    # as its lifecycle check (`uv run mypy {package} tests`) does.
    packs = ROOT / "src" / "quant_app_factory" / "packs"
    templates = sorted(packs.glob("*/**/template/pyproject.toml.jinja"))
    assert len(templates) >= 10
    for template in templates:
        text = template.read_text("utf-8")
        if "[tool.uv.workspace]" in text:
            # A workspace root (agent-tool/firm-hub) names the hub's package and the server's.
            assert '["{{ hub_prefix }}", "server/{{ hub_prefix }}_server"]' in text, template
        elif "[tool.mypy]" in text:
            assert 'files = ["{{ package_name }}", "tests"]' in text, template
