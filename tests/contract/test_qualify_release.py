"""`scripts/qualify_release.py`, offline parts (the run itself needs the network: opt-in)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "qualify_release.py"
SOURCE = "git+https://github.com/yuxuzi/quant-agent-os@v1.2.0"


@pytest.fixture(scope="module")
def qualify() -> ModuleType:
    spec = importlib.util.spec_from_file_location("qualify_release", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _hub(root: Path, member_rev: str = "v1.2.0") -> Path:
    (root / "qh-core").mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        '[tool.uv.sources]\nquant-agent-os = { git = "https://github.com/yuxuzi/quant-agent-os", '
        'rev = "v1.2.0" }\n',
        "utf-8",
    )
    (root / "qh-core" / "pyproject.toml").write_text(
        '[tool.uv.sources]\nquant-toolbox = { git = "https://github.com/yuxuzi/quant-agent-os", '
        f'rev = "{member_rev}", subdirectory = "packages/quant-toolbox" }}\n',
        "utf-8",
    )
    (root / ".pytemplate.toml").write_text(
        'schema = 2\n[template]\nkind = "pack"\npack = "quant-agent-tool"\npack_version = "2.1.0"\n'
        '[profile]\nid = "firm-hub"\n',
        "utf-8",
    )
    (root / "uv.lock").write_text("version = 1\n", "utf-8")
    return root


def test_every_pin_is_read_and_must_name_the_source(qualify: ModuleType, tmp_path: Path) -> None:
    hub = _hub(tmp_path / "hub", member_rev="v1.1.2")
    found = qualify.pins(hub)
    assert found == [
        "pyproject.toml: quant-agent-os https://github.com/yuxuzi/quant-agent-os@v1.2.0",
        "qh-core/pyproject.toml: quant-toolbox https://github.com/yuxuzi/quant-agent-os@v1.1.2",
    ]
    assert qualify.pin_problems(found, SOURCE) == [found[1]]


def test_the_manifest_records_the_pack_and_the_lock(qualify: ModuleType, tmp_path: Path) -> None:
    hub = _hub(tmp_path / "hub")
    assert qualify.describe(hub) == ("quant-agent-tool", "2.1.0", "firm-hub")
    assert len(qualify.lock_hash(hub)) == 64
    assert qualify.describe(tmp_path) == ("", "", "")
    assert qualify.lock_hash(tmp_path) == ""


def test_the_environment_is_a_clean_machine(
    qualify: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VIRTUAL_ENV", "/somewhere/.venv")
    monkeypatch.setenv("UV_INDEX_URL", "https://mirror.example")
    env = qualify.clean_environment(tmp_path)
    assert "VIRTUAL_ENV" not in env and "UV_INDEX_URL" not in env
    assert env["HOME"] == str(tmp_path)
    assert env["UV_CACHE_DIR"].startswith(str(tmp_path))
    assert env["PATH"]


def test_every_built_in_profile_and_the_bundled_library_are_targets(qualify: ModuleType) -> None:
    found = qualify.targets()
    assert "agent-tool/firm-hub" in found
    assert "quant-strategies/strategy-store" in found
    assert found[-1] == "bundled/library"
    assert len(found) == len(set(found))


def test_a_source_without_a_ref_is_refused(qualify: ModuleType) -> None:
    with pytest.raises(SystemExit):
        qualify.main(["--source", "git+https://github.com/yuxuzi/quant-agent-os"])


def test_names_are_short_and_the_version_line_is_found(qualify: ModuleType) -> None:
    assert qualify.project_name(4, "quant-apps/alpha-research") == "t04-alpha-research"
    assert qualify.project_name(12, "bundled/library") == "t12-library"
    output = "Installed 69 packages in 212ms\nqaos 1.2.0\n"
    assert qualify.version_line(output) == "qaos 1.2.0"
