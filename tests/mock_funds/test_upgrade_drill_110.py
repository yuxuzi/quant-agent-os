"""The 1.1.0 upgrade drill (1.1 plan step 7; decision 0044, step 5).

The question: does a project a firm generated at 1.0.9 and then changed in its own habit pass its
own tests on the 1.1.0 candidate, with no file changed? Each project is rendered from the v1.0.9
packs (extracted from the tag with git archive) and pinned to v1.0.9's own tree. Its firm-style
edits are made and its own tests run green there (the control). Then the one change allowed, the
pin (quant-agent-os and quant-toolbox point at this worktree), and its own pytest, unchanged.

Opt-in: skipped unless QAOS_UPGRADE_DRILL=1. It needs the v1.0.9 tag in the git history, which
shallow CI checkouts lack, and it is slow. Offline: uv runs with --offline, from the uv cache and
local paths only. QAOS_UPGRADE_DRILL_OUT names the folder the projects and results.jsonl go in.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

from quant_app_factory import AppFactory, AppSpec, PytemplateUvScaffolder

ROOT = Path(__file__).resolve().parents[2]
TAG = "v1.0.9"
CENSUS = ROOT / "examples" / "mock-funds" / "census"
if str(CENSUS) not in sys.path:
    sys.path.insert(0, str(CENSUS))
import census_build  # type: ignore[import-not-found]  # noqa: E402
import census_strategies  # type: ignore[import-not-found]  # noqa: E402

pytestmark = pytest.mark.skipif(
    os.environ.get("QAOS_UPGRADE_DRILL") != "1",
    reason="the upgrade drill is opt-in: set QAOS_UPGRADE_DRILL=1 (needs the v1.0.9 tag)",
)

PACKAGE = "acme_strat"
UNCHANGED_BY_PIN = {"pyproject.toml", "uv.lock"}
IGNORED_PARTS = {".venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".git"}

# The store's 1.0.9 anchors (the template's store.py, not the 2.0.0 one the census test uses).
IMPORT_ANCHOR = (
    "from .strategies import equal_weight, inverse_volatility, minimum_variance, momentum, "
    "risk_parity\n"
)
STORE_ANCHOR_109 = "    risk_parity.STRATEGY,\n)\n"

REBALANCE_CODE = {"D": "D", "D365": "D", "W": "W", "M": "M", "Q": "Q"}

# The firm's habit, by census fund: five of the first 25 get an edit beyond adoption.
EDITS: dict[str, str] = {
    "brackenridge": "extra",
    "northam": "limit",
    "saltash": "rebalance",
    "ashcombe": "extra+rebalance",
    "inglewood": "limit",
}

RENDER_109 = """
import json, sys
from pathlib import Path
import quant_app_factory
from quant_app_factory import AppFactory, AppSpec, PytemplateUvScaffolder
spec = AppSpec.model_validate(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
report = AppFactory(PytemplateUvScaffolder()).create(spec, run_checks=False)
print(quant_app_factory.__file__)
print(report.project_path)
"""

SERVE = """
import json, sys
from pathlib import Path
from quant_agent_os.data.datasets import MemoryDatasetStore
from quant_agent_os.testing import check_app
from acme_strat.backtest import read_returns
from acme_strat.server import store

name, returns, rebalance = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
datasets = MemoryDatasetStore()
datasets.put("returns", read_returns(returns))
examples = {
    "list_strategies": {},
    "strategy_weights": {"strategy": name, "returns": {"dataset": "returns"}},
    "strategy_backtest": {
        "strategy": name,
        "returns": {"dataset": "returns"},
        "rebalance": rebalance,
    },
}
for spec in store.tools(datasets):
    if spec.name not in examples:
        examples[spec.name] = {}
records = check_app(store, examples, datasets=datasets)
print(json.dumps(
    [{"tool": r.tool, "status": r.status, "output": r.output, "error": r.error}
     for r in records],
    default=str,
))
"""


CARD_109 = (
    "import sys\n"
    "from acme_strat.cli import app\n"
    "sys.argv = ['acme-strat', 'strategies', 'card']\n"
    "app()\n"
)


def _env() -> dict[str, str]:
    """The environment for uv and the projects: no VIRTUAL_ENV, one thread per numeric library."""
    env = {key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"}
    env.update({"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"})
    return env


def _uv(project: Path, *args: str, timeout: int = 1200) -> subprocess.CompletedProcess[str]:
    """Run uv in a project folder, offline."""
    return subprocess.run(
        ["uv", *args],
        cwd=project,
        env=_env(),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _log(text: subprocess.CompletedProcess[str]) -> str:
    """The tail of a run's output, for a failure message."""
    return (text.stdout + text.stderr)[-1500:]


def _snapshot(project: Path) -> dict[str, str]:
    """Each file of a project, by relative path, with its digest (caches and the venv left out)."""
    files: dict[str, str] = {}
    for path in sorted(project.rglob("*")):
        rel = path.relative_to(project)
        if not path.is_file() or IGNORED_PARTS & set(rel.parts):
            continue
        files[str(rel)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def _changed(before: dict[str, str], after: dict[str, str]) -> set[str]:
    """The paths added, removed, or changed between two snapshots."""
    return {rel for rel in set(before) | set(after) if before.get(rel) != after.get(rel)}


def _bump_pin(project: Path, v109: Path) -> None:
    """The one change allowed: the quant-agent-os and quant-toolbox pins point at this worktree."""
    path = project / "pyproject.toml"
    text = path.read_text(encoding="utf-8")
    assert str(v109) in text, f"{path} does not pin the v1.0.9 tree"
    path.write_text(text.replace(str(v109), str(ROOT)), encoding="utf-8")
    assert str(ROOT) in path.read_text(encoding="utf-8")


def _record(out: Path, entry: dict[str, Any]) -> None:
    """Append one project's result to results.jsonl under the drill's output folder."""
    with (out / "results.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")


def _lint(project: Path, package: str) -> dict[str, int]:
    """ruff and mypy, to report only; never a failure of the drill."""
    return {
        "ruff_check": _uv(project, "run", "--offline", "ruff", "check", ".").returncode,
        "ruff_format": _uv(
            project, "run", "--offline", "ruff", "format", "--check", "."
        ).returncode,
        "mypy": _uv(project, "run", "--offline", "mypy", package, "tests").returncode,
    }


def _specs() -> dict[str, dict[str, Any]]:
    """The census funds the 1.0.9 store round served: the first 25 clean, non-duplicate ones."""
    funds = {str(entry["slug"]): entry for entry in census_strategies.load_funds()}
    planted = {entry.slug for entry in census_strategies.PLANTED}
    served = [
        slug
        for slug in funds
        if slug not in planted and "duplicate_column" not in funds[slug]["quirks"]
    ]
    return {slug: funds[slug] for slug in served[:25]}


FUNDS = _specs()
SLUGS = list(FUNDS)


# ---------------------------------------------------------------- fixtures


@pytest.fixture(scope="session")
def out(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The drill's output folder, one per xdist worker; QAOS_UPGRADE_DRILL_OUT names the root."""
    base = os.environ.get("QAOS_UPGRADE_DRILL_OUT")
    root = Path(base) if base else tmp_path_factory.getbasetemp()
    worker = os.environ.get("PYTEST_XDIST_WORKER", "main")
    folder = root / worker
    folder.mkdir(parents=True, exist_ok=True)
    return folder


@pytest.fixture(scope="session")
def v109(out: Path) -> Path:
    """The v1.0.9 tree, extracted from the tag with git archive."""
    check = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "--verify", "--quiet", f"{TAG}^{{commit}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if check.returncode != 0:
        pytest.fail(f"the {TAG} tag is not in this checkout's history; fetch the tags first")
    dest = out / f"tree-{TAG}"
    if not dest.exists():
        dest.mkdir(parents=True)
        archive = subprocess.run(
            ["git", "-C", str(ROOT), "archive", TAG], capture_output=True, check=True
        )
        subprocess.run(["tar", "-x", "-C", str(dest)], input=archive.stdout, check=True)
    return dest


def _render_109(v109: Path, out_dir: Path, spec: dict[str, Any]) -> Path:
    """Render a project with the v1.0.9 quant_app_factory and packs, in a subprocess that puts
    the extracted tree first on the path. Returns the project folder."""
    shutil.rmtree(out_dir / spec["name"], ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    spec = {**spec, "output_dir": str(out_dir)}
    spec_file = out_dir.parent / f"{out_dir.name}-{spec['name']}.spec.json"
    spec_file.write_text(json.dumps(spec), encoding="utf-8")
    done = subprocess.run(
        [sys.executable, "-c", RENDER_109, str(spec_file)],
        cwd=out_dir,
        env={**_env(), "PYTHONPATH": str(v109 / "src")},
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    if done.returncode != 0:
        pytest.fail(f"v1.0.9 render failed:\n{_log(done)}")
    factory, project = done.stdout.strip().splitlines()[-2:]
    assert factory.startswith(str(v109)), f"rendered with {factory}, not v1.0.9"
    return Path(project)


def _store_spec(source: Path) -> dict[str, Any]:
    """The quant-strategies strategy-store spec, with its package name acme-strat."""
    return {
        "name": "acme-strat",
        "template": "quant-strategies",
        "profile": "strategy-store",
        "description": "Acme strategies",
        "quant_agent_os_source": str(source),
    }


@pytest.fixture(scope="session")
def store_template(v109: Path, out: Path) -> Path:
    """One 1.0.9 store, rendered once per worker; each fund copies it."""
    return _render_109(v109, out / "render-109" / "store", _store_spec(v109))


@pytest.fixture(scope="session")
def reference_200(out: Path) -> Path:
    """The candidate's 2.0.0 store, rendered in-process: the reference the migration note names."""
    folder = out / "reference-200"
    shutil.rmtree(folder / "acme-strat", ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    spec = AppSpec.model_validate({**_store_spec(ROOT), "output_dir": str(folder)})
    return Path(AppFactory(PytemplateUvScaffolder()).create(spec, run_checks=False).project_path)


# ---------------------------------------------------------------- one fund's store at 1.0.9


def _generate(slug: str, root: Path) -> Path:
    """The fund's data and strategy module, as census_build and census_strategies write them."""
    specs = {spec.slug: spec for spec in census_build.load_funds()}
    census_build.build_fund(specs[slug], root)
    census_strategies.write_fund(FUNDS[slug], root / slug, None)
    return root / slug


def _adopt(project: Path, slug: str, fund: Path) -> str:
    """The README's steps 1 to 3 at 1.0.9: the module into strategies/, one import and one line
    in STORE. Returns the strategy's name, as the store lists it."""
    module = fund / f"{slug}_strategy.py"
    shutil.copy(module, project / PACKAGE / "strategies" / module.name)
    store = project / PACKAGE / "store.py"
    text = store.read_text("utf-8")
    assert IMPORT_ANCHOR in text and STORE_ANCHOR_109 in text, "the 1.0.9 store.py changed"
    text = text.replace(IMPORT_ANCHOR, IMPORT_ANCHOR + f"from .strategies import {slug}_strategy\n")
    text = text.replace(
        STORE_ANCHOR_109, f"    risk_parity.STRATEGY,\n    {slug}_strategy.STRATEGY,\n)\n"
    )
    store.write_text(text, "utf-8")
    return f"{slug}_{census_strategies.archetype(FUNDS[slug])}"


def _write_firm_test(project: Path, body: str, imports: str) -> None:
    """The firm's own test for its edit, in tests/test_firm.py."""
    (project / "tests" / "test_firm.py").write_text(
        f'"""The firm\'s own checks of its edits (the drill\'s habit)."""\n\n{imports}\n\n{body}',
        encoding="utf-8",
    )


def _edit(project: Path, slug: str, kind: str) -> None:
    """The firm-style edits beyond adoption, each with the firm's own test."""
    server = project / PACKAGE / "server.py"
    text = server.read_text("utf-8")
    tests: list[str] = []
    imports = ["from acme_strat.store import STORE"]
    if "extra" in kind:
        anchor = "__all__ = "
        assert text.count(anchor) == 1
        block = (
            "@dataclass(frozen=True)\n"
            "class StoreSize:\n"
            '    """How many strategies the firm\'s store holds."""\n\n'
            "    strategies: int\n\n\n"
            "def store_size() -> StoreSize:\n"
            '    """The number of strategies the firm\'s store holds."""\n'
            "    return StoreSize(strategies=len(STORE))\n\n\n"
            'store.expose(store_size, convention="The number of strategies the store holds")\n\n\n'
        )
        text = text.replace(anchor, block + anchor)
        server_test = project / "tests" / "test_server.py"
        served = server_test.read_text("utf-8")
        assert served.count('"list_strategies": {},') == 1 and served.count("== 3") == 1
        served = served.replace(
            '"list_strategies": {},', '"list_strategies": {},\n        "store_size": {},'
        )
        server_test.write_text(served.replace("== 3", "== 4"), "utf-8")
        imports.append("from acme_strat.server import store_size")
        tests.append(
            "def test_store_size_counts_the_store() -> None:\n"
            "    assert store_size().strategies == len(STORE)\n"
        )
    if "rebalance" in kind:
        new, count = re.subn(r'rebalance: str = "M"', 'rebalance: str = "W"', text)
        assert count == 1, "the served backtest's default rebalance changed"
        text = new
        imports += ["import inspect", "from acme_strat.server import strategy_backtest"]
        tests.append(
            "def test_the_firm_default_rebalance_is_weekly() -> None:\n"
            "    default = inspect.signature(strategy_backtest).parameters['rebalance'].default\n"
            "    assert default == 'W'\n"
        )
    server.write_text(text, "utf-8")
    if "limit" in kind:
        module = project / PACKAGE / "strategies" / f"{slug}_strategy.py"
        source = module.read_text("utf-8")
        new, count = re.subn(r"^GROSS = [0-9.]+", "GROSS = 0.9", source, flags=re.M)
        assert count == 1, f"{module.name} has no single GROSS constant"
        module.write_text(new, "utf-8")
        imports.append(f"from acme_strat.strategies.{slug}_strategy import STRATEGY")
        tests.append(
            "def test_the_firm_tightened_the_gross_limit() -> None:\n"
            "    assert STRATEGY.limits.gross == 0.9\n"
        )
    if tests:
        _write_firm_test(project, "\n\n".join(tests), "\n".join(imports))


def _build_store(
    template: Path, slug: str, root: Path, edit: str | None = None
) -> tuple[Path, str]:
    """A 1.0.9 store for one fund: copied from the template, adopted, and edited by the firm."""
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    fund = _generate(slug, root / "census")
    project = root / "acme-strat"
    shutil.copytree(template, project)
    name = _adopt(project, slug, fund)
    if edit:
        _edit(project, slug, edit)
    return project, name


def _bump_and_check(project: Path, v109: Path) -> None:
    """The pin bump, then a sync offline, for a project already edited and tested at 1.0.9."""
    _bump_pin(project, v109)
    synced = _uv(project, "sync", "--offline")
    assert synced.returncode == 0, _log(synced)


def _unmapped(fund: Path, slug: str) -> list[str]:
    """Returns columns a sector cap does not name, which the store refuses by name."""
    spec = importlib.util.spec_from_file_location(f"drill_{slug}", fund / f"{slug}_strategy.py")
    assert spec is not None and spec.loader is not None
    module: ModuleType = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    groups = module.STRATEGY.limits.groups
    if not groups:
        return []
    frame = pd.read_csv(fund / f"{slug}_returns.csv", index_col=0, nrows=0)
    return [str(column) for column in frame.columns if column not in groups]


def _serve(project: Path, name: str, returns: Path, rebalance: str) -> dict[str, Any]:
    """The store's FirmApp, checked by the platform's check_app on the fund's own returns file."""
    done = _uv(project, "run", "--offline", "python", "-c", SERVE, name, str(returns), rebalance)
    if done.returncode == 0 and done.stdout.strip():
        records: list[dict[str, Any]] = json.loads(done.stdout.strip().splitlines()[-1])
        return {"code": 0, "records": records, "text": done.stdout[-400:]}
    return {"code": done.returncode, "records": [], "text": _log(done)}


# ---------------------------------------------------------------- the store drill


@pytest.mark.parametrize("slug", SLUGS)
def test_a_store_the_firm_generated_at_1_0_9_passes_its_own_tests_on_the_candidate(
    slug: str, out: Path, v109: Path, store_template: Path
) -> None:
    """A store generated at 1.0.9, adopted and edited by the firm: its own tests pass at 1.0.9
    (the control), and after the pin bump, with no other file changed, they pass on the candidate.
    The store's served calls on the fund's own returns are checked too."""
    started = time.monotonic()
    root = out / "stores" / slug
    project, name = _build_store(store_template, slug, root, EDITS.get(slug))
    fund = root / "census" / slug

    baseline_sync = _uv(project, "sync", "--offline")
    assert baseline_sync.returncode == 0, _log(baseline_sync)
    card = _uv(project, "run", "--offline", "python", "-c", CARD_109)
    assert card.returncode == 0, "strategies card failed at 1.0.9:\n" + _log(card)
    baseline = _uv(project, "run", "--offline", "pytest", "-q", "-p", "no:cacheprovider")
    assert baseline.returncode == 0, "control failed at 1.0.9:\n" + _log(baseline)

    before = _snapshot(project)
    _bump_and_check(project, v109)
    after_sync = _snapshot(project)
    result = _uv(project, "run", "--offline", "pytest", "-q", "-p", "no:cacheprovider")
    after_tests = _snapshot(project)
    changed = _changed(before, after_tests)
    lint = _lint(project, PACKAGE)

    returns = fund / f"{slug}_returns.csv"
    unmapped = _unmapped(fund, slug)
    served = _serve(project, name, returns, _rebalance(slug))
    entry = {
        "kind": "store",
        "slug": slug,
        "edit": EDITS.get(slug, "none"),
        "baseline_rc": baseline.returncode,
        "candidate_rc": result.returncode,
        "changed": sorted(changed),
        "changed_by_sync": sorted(_changed(before, after_sync)),
        "deprecation_mentions": (result.stdout + result.stderr).count("DeprecationWarning"),
        "served_rc": served["code"],
        "lint": lint,
        "seconds": round(time.monotonic() - started, 1),
    }
    _record(out, entry)

    assert result.returncode == 0, "candidate failed its own tests:\n" + _log(result)
    assert changed <= UNCHANGED_BY_PIN, f"more than the pin changed: {sorted(changed)}"
    if unmapped:
        assert served["code"] != 0 and f"asset {unmapped[0]!r} has no group" in served["text"]
    else:
        assert served["code"] == 0, served["text"]
        tools = {record["tool"]: record for record in served["records"]}
        for tool in ("list_strategies", "strategy_weights", "strategy_backtest"):
            assert tools[tool]["status"] == "ok", tools[tool]


def _rebalance(slug: str) -> str:
    """The rebalance code the fund's calendar needs, as the census uses it."""
    return REBALANCE_CODE[str(FUNDS[slug]["frequency"])]


# ---------------------------------------------------------------- the apps


APPS_109: list[tuple[str, str, str, str]] = [
    ("risk-mon", "risk-monitor", "risk_mon", "risk-mon"),
    ("strat-bt", "strategy-backtest", "strat_bt", "strat-bt"),
]


@pytest.mark.parametrize(("name", "profile", "package", "_id"), APPS_109)
def test_a_quant_app_generated_at_1_0_9_passes_its_own_tests_on_the_candidate(
    name: str, profile: str, package: str, _id: str, out: Path, v109: Path
) -> None:
    """A quant-apps project with agent-tools, generated at 1.0.9 and unchanged by the firm: its own
    tests pass at 1.0.9, and after the pin bump, with no other file changed, on the candidate."""
    started = time.monotonic()
    spec = {
        "name": name,
        "template": "quant-apps",
        "profile": profile,
        "description": f"{name} for the drill",
        "quant_agent_os_source": str(v109),
        "components": ["agent-tools"],
    }
    project = _render_109(v109, out / "apps" / name / "render", spec)
    baseline = _uv(project, "sync", "--offline")
    assert baseline.returncode == 0, _log(baseline)
    control = _uv(project, "run", "--offline", "pytest", "-q", "-p", "no:cacheprovider")
    assert control.returncode == 0, "control failed at 1.0.9:\n" + _log(control)

    before = _snapshot(project)
    _bump_and_check(project, v109)
    result = _uv(project, "run", "--offline", "pytest", "-q", "-p", "no:cacheprovider")
    changed = _changed(before, _snapshot(project))
    _record(
        out,
        {
            "kind": "app",
            "slug": name,
            "profile": profile,
            "baseline_rc": control.returncode,
            "candidate_rc": result.returncode,
            "changed": sorted(changed),
            "deprecation_mentions": (result.stdout + result.stderr).count("DeprecationWarning"),
            "lint": _lint(project, package),
            "seconds": round(time.monotonic() - started, 1),
        },
    )
    assert result.returncode == 0, "candidate failed its own tests:\n" + _log(result)
    assert changed <= UNCHANGED_BY_PIN, f"more than the pin changed: {sorted(changed)}"


# ---------------------------------------------------------------- the firm's server


FIRM_EXAMPLES = """STORE_EXAMPLES: dict[str, dict[str, Any]] = {
    "list_strategies": {},
    "strategy_weights": {"strategy": "brackenridge_equal", "returns": {"dataset": "returns"}},
    "strategy_backtest": {
        "strategy": "brackenridge_equal",
        "returns": {"dataset": "returns"},
        "rebalance": "M",
    },
    "store_size": {},
}
"""


def test_the_candidate_firm_server_lists_a_1_0_9_store_and_a_1_0_9_risk_monitor(
    out: Path, v109: Path, store_template: Path
) -> None:
    """A firm server rendered from the candidate's agent-tool/firm-server, listing the store the
    firm generated at 1.0.9 (its `store` FirmApp, with the firm's store_size) and the 1.0.9 risk
    monitor's registry, offline. Its own smoke test builds and lists both."""
    started = time.monotonic()
    firm_out = out / "firm"
    firm_out.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(firm_out / "firm-desk", ignore_errors=True)
    spec = AppSpec.model_validate(
        {
            "name": "firm-desk",
            "template": "agent-tool",
            "profile": "firm-server",
            "description": "The drill's firm server",
            "output_dir": str(firm_out),
            "quant_agent_os_source": str(ROOT),
        }
    )
    server_project = Path(
        AppFactory(PytemplateUvScaffolder()).create(spec, run_checks=False).project_path
    )

    store, _ = _build_store(
        store_template, "brackenridge", firm_out / "store", EDITS["brackenridge"]
    )
    _bump_pin(store, v109)
    risk = _render_109(
        v109,
        firm_out / "risk" / "render",
        {
            "name": "risk-mon",
            "template": "quant-apps",
            "profile": "risk-monitor",
            "description": "risk-mon for the drill",
            "quant_agent_os_source": str(v109),
            "components": ["agent-tools"],
        },
    )
    _bump_pin(risk, v109)

    pyproject = server_project / "pyproject.toml"
    text = pyproject.read_text("utf-8")
    deps = 'dependencies = ["quant-agent-os[analytics,server]"]'
    assert text.count(deps) == 1
    text = text.replace(
        deps, 'dependencies = ["quant-agent-os[analytics,server]", "acme-strat", "risk-mon"]'
    )
    sources = "[tool.uv.sources]\n"
    assert text.count(sources) == 1
    text = text.replace(
        sources,
        sources
        + f'acme-strat = {{ path = "{store}", editable = true }}\n'
        + f'risk-mon = {{ path = "{risk}", editable = true }}\n',
    )
    pyproject.write_text(text, "utf-8")

    server = server_project / "firm_desk" / "server.py"
    code = server.read_text("utf-8")
    code = code.replace(
        "from firm_desk import example\n",
        "from acme_strat.server import store as strategies\n"
        "from risk_mon.tools import registry as risk_registry\n"
        "from firm_desk import example\n",
    )
    risk_lines = 'risk = FirmApp("risk_monitor")\nrisk.include(risk_registry())\n'
    code = code.replace(
        "APPS: list[FirmApp] = [example.app]\n",
        risk_lines + "APPS: list[FirmApp] = [example.app, strategies, risk]\n" + FIRM_EXAMPLES,
    )
    code = code.replace(
        "EXAMPLES: dict[str, dict[str, dict[str, Any]]] = {example.app.name: example.EXAMPLES}\n",
        "EXAMPLES: dict[str, dict[str, dict[str, Any]]] = {\n"
        "    example.app.name: example.EXAMPLES,\n"
        "    strategies.name: STORE_EXAMPLES,\n"
        '    risk.name: {"risk_report": {}, "check_risk_limits": {}},\n'
        "}\n",
    )
    assert "STORE_EXAMPLES" in code and "risk.include" in code, "the firm server template changed"
    server.write_text(code, "utf-8")

    data = server_project / "data"
    shutil.copy(
        firm_out / "store" / "census" / "brackenridge" / "brackenridge_returns.csv",
        data / "returns.csv",
    )
    synced = _uv(server_project, "sync", "--offline")
    assert synced.returncode == 0, _log(synced)
    env = _env()
    env["RISK_MON_CONFIG"] = str(risk / "config.toml")
    done = subprocess.run(
        [
            "uv",
            "run",
            "--offline",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
        ],
        cwd=server_project,
        env=env,
        capture_output=True,
        text=True,
        timeout=1200,
        check=False,
    )
    listed = _uv(
        server_project,
        "run",
        "--offline",
        "python",
        "-c",
        "from firm_desk.server import APPS\nprint([n for app in APPS for n in app.names])",
    )
    _record(
        out,
        {
            "kind": "firm-server",
            "candidate_rc": done.returncode,
            "tools_listed": listed.stdout.strip().splitlines()[-1:]
            if listed.returncode == 0
            else [],
            "lint": _lint(server_project, "firm_desk"),
            "seconds": round(time.monotonic() - started, 1),
        },
    )
    assert done.returncode == 0, "the firm server failed:\n" + _log(done)
    for tool in ("list_strategies", "strategy_backtest", "store_size", "risk_report"):
        assert tool in listed.stdout, listed.stdout + listed.stderr


# ---------------------------------------------------------------- the 2.0.0 migration note


MIGRATIONS = [
    pytest.param("brackenridge", id="brackenridge"),
    pytest.param("calloway", id="calloway"),
]


def _migrate(project: Path, reference: Path, firm_edit: str | None) -> list[str]:
    """The 2.0.0 changelog's steps 1 to 5, in order, as the note now reads. Returns the steps taken.

    Step 1 is a no-op for these stores (they carry the serve component, which already pins
    quant-agent-os). The firm's own function on the 1.0.9 server (brackenridge's store_size) is
    carried into app.expose(...) after the 2.0.0 server's `app`, per step 3.
    """
    steps: list[str] = ["1: pyproject already pins quant-agent-os (serve component)"]
    store = project / PACKAGE / "store.py"
    server = project / PACKAGE / "server.py"
    old_server = server.read_text("utf-8")
    firm_block = ""
    if firm_edit and "extra" in firm_edit:
        start = old_server.index("@dataclass(frozen=True)\nclass StoreSize")
        firm_block = old_server[start : old_server.index("__all__ = ")]
        firm_block = firm_block.replace("store.expose(", "app.expose(")

    # Step 2: BUILDERS above STORE, and STORE built as Store((...), builders=BUILDERS).
    text = store.read_text("utf-8")
    assert "from quant_toolbox.strategies import Strategy\n" in text
    text = text.replace(
        "from quant_toolbox.strategies import Strategy\n", "from quant_strategies import Store\n"
    )
    block = re.search(r"STORE: tuple\[Strategy, \.\.\.\] = \(\n(.*?)\n\)\n", text, re.S)
    assert block is not None, "the 1.0.9 STORE tuple is not where it was"
    entries = "".join("    " + line + "\n" for line in block.group(1).splitlines())
    text = text.replace(
        block.group(0), f"STORE = Store(\n    (\n{entries}    ),\n    builders=BUILDERS,\n)\n"
    )
    builders = "BUILDERS: Mapping[str, Builder] = {}\n"
    assert text.count(builders) == 1
    text = text.replace(builders, "").replace("STORE = Store(", builders + "STORE = Store(")
    store.write_text(text, "utf-8")
    steps.append("2: store.py: BUILDERS above STORE; STORE = Store((...), builders=BUILDERS)")

    # Step 3: server.py is the 2.0.0 file; the firm's exposed function goes back as app.expose.
    shutil.copy(reference / PACKAGE / "server.py", server)
    if firm_block:
        text = server.read_text("utf-8")
        text = text.replace(
            "from .store import STORE\n",
            "from dataclasses import dataclass\n\nfrom .store import STORE\n",
            1,
        )
        text = text.replace(
            "app = strategy_store(STORE)\n",
            "app = strategy_store(STORE)\n\n\n" + firm_block.rstrip() + "\n",
        )
        server.write_text(text, "utf-8")
        steps.append("3: server.py: the 2.0.0 file, with the firm's store_size as app.expose(...)")
    else:
        steps.append("3: server.py: the 2.0.0 file (no function of the firm's to add back)")

    # Step 4: cli.py, backtest.py, and the two tests; the new test_server gets the example call.
    shutil.copy(reference / PACKAGE / "cli.py", project / PACKAGE / "cli.py")
    shutil.copy(reference / PACKAGE / "card.py", project / PACKAGE / "card.py")
    (project / PACKAGE / "backtest.py").unlink()
    (project / "tests" / "test_backtest.py").unlink()
    (project / "tests" / "test_server.py").unlink()
    shutil.copy(reference / "tests" / "test_backtest.py", project / "tests" / "test_backtest.py")
    shutil.copy(reference / "tests" / "test_server.py", project / "tests" / "test_server.py")
    if firm_block:
        served = (project / "tests" / "test_server.py").read_text("utf-8")
        assert served.count('"list_strategies": {},') == 1 and served.count("== 3") == 1
        served = served.replace(
            '"list_strategies": {},', '"list_strategies": {},\n        "store_size": {},'
        )
        served = served.replace("== 3", "== 4")
        old_tools = 'TOOLS = {"list_strategies", "strategy_weights", "strategy_backtest"}'
        assert served.count(old_tools) == 1, "the 2.0.0 test_server's TOOLS changed"
        served = served.replace(
            old_tools,
            'TOOLS = {"list_strategies", "strategy_weights", "strategy_backtest", "store_size"}',
        )
        (project / "tests" / "test_server.py").write_text(served, "utf-8")
    steps.append(
        "4: cli.py, card.py, test_backtest.py, test_server.py replaced; backtest.py deleted"
    )
    return steps


@pytest.mark.parametrize("slug", MIGRATIONS)
def test_a_1_0_9_store_migrated_per_the_2_0_0_note_passes_its_tests(
    slug: str,
    out: Path,
    v109: Path,
    store_template: Path,
    reference_200: Path,
) -> None:
    """The 2.0.0 note's steps 1 to 5, in order, on a store at the candidate pin; then its tests,
    the card, ruff, and mypy, as the note's step 5 names them. A failure is a finding, not a fix."""
    started = time.monotonic()
    root = out / "migrations" / slug
    project, _ = _build_store(store_template, slug, root, EDITS.get(slug))
    _bump_and_check(project, v109)
    steps = _migrate(project, reference_200, EDITS.get(slug))
    synced = _uv(project, "sync", "--offline")
    assert synced.returncode == 0, _log(synced)
    card = _uv(project, "run", "--offline", "acme-strat", "strategies", "card")
    steps.append(f"5: uv run acme-strat strategies card -> rc {card.returncode}")
    assert card.returncode == 0, "the card failed:\n" + _log(card)
    fixed = _uv(project, "run", "--offline", "ruff", "check", "--fix", ".")
    steps.append(f"5: uv run ruff check --fix . -> rc {fixed.returncode}")
    imported = _uv(
        project,
        "run",
        "--offline",
        "python",
        "-c",
        "from acme_strat.server import app as strategies; print(strategies.name)",
    )
    steps.append(
        f"firm server import 'from acme_strat.server import app' -> rc {imported.returncode}"
    )
    assert imported.returncode == 0 and imported.stdout.strip().endswith("strategies"), _log(
        imported
    )
    result = _uv(project, "run", "--offline", "pytest", "-q", "-p", "no:cacheprovider")
    lint = {
        "ruff_check": _uv(project, "run", "--offline", "ruff", "check", ".").returncode,
        "ruff_format": _uv(
            project, "run", "--offline", "ruff", "format", "--check", "."
        ).returncode,
        "mypy": _uv(project, "run", "--offline", "mypy", PACKAGE, "tests").returncode,
    }
    _record(
        out,
        {
            "kind": "migration",
            "slug": slug,
            "steps": steps,
            "candidate_rc": result.returncode,
            "lint": lint,
            "seconds": round(time.monotonic() - started, 1),
        },
    )
    assert result.returncode == 0, "the migrated store failed:\n" + _log(result)
    assert lint == {"ruff_check": 0, "ruff_format": 0, "mypy": 0}, lint
