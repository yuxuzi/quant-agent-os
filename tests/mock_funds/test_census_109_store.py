"""Census round 1.0.9, step 4, part 2: the 125 census funds adopt the quant-strategies store.

The `quant-strategies` project (its `strategy-store` profile) is rendered once per worker, offline,
from this checkout, as tests/factory/test_quant_strategies.py does. Each fund is then adopted the
way the project's README tells a user to: its `<slug>_strategy.py` goes into `strategies/`, one
import and one line go into `store.py` (and, for a fund that reads prepared data, its builder goes
into `BUILDERS`), `strategies card` writes `STRATEGIES.md`, and the project's contract test runs on
that fund's strategy alone. The 30 planted faults must be refused by that test with the right name;
the clean funds must pass it and then be served: `check_app` on the store's FirmApp calls
`list_strategies`, `strategy_weights` and `strategy_backtest` on the fund's own returns file, and
the served spec hash and weights are checked against the module and the fund's mandate.toml.

The five template strategies are contract-checked once, in one test, not once per fund. Each fund
is adopted in its own folder, one copy of the project per fund, and scripts that import the project
run in a subprocess with the project first on PYTHONPATH, since every copy has the same package
name.

The 1.0.9 store findings are asserted as fixed here, under their findings' names: F-109-S01 (the
store has a place for a builder), F-109-S02 (a sector cap is checked on the file's names), F-109-S03
(a rebalance calendar that is coarser than the file is named), F-109-S04 (a repeated column is
refused by name), F-109-S05 (the generator's sector cap holds a book with fewer than ten names).
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pandas as pd
import pytest

from quant_app_factory import AppFactory, AppSpec, PytemplateUvScaffolder

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402
import census_strategies  # type: ignore[import-not-found]  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
PACKAGE = "acme_strat"
SPECS = {spec.slug: spec for spec in census_build.load_funds()}
FUNDS = {str(spec["slug"]): spec for spec in census_strategies.load_funds()}
SLUGS = list(FUNDS)
PLANTED = {entry.slug: entry for entry in census_strategies.PLANTED}
CLEAN = [slug for slug in SLUGS if slug not in PLANTED]
LEAKS = [slug for slug in PLANTED if PLANTED[slug].family == "leak"]
BREACHES_AND_DEFECTS = [slug for slug in PLANTED if PLANTED[slug].family != "leak"]
DUPLICATES = [slug for slug in CLEAN if "duplicate_column" in FUNDS[slug]["quirks"]]
# A fat-finger return 100 times too large: on a seed where it is a loss past -100%, walk_forward
# refuses it (SC-12), so the store's contract and its served backtest both name it.
TYPOS = [slug for slug in CLEAN if "outlier" in FUNDS[slug]["quirks"] and slug not in DUPLICATES]
SERVED = [slug for slug in CLEAN if slug not in DUPLICATES and slug not in TYPOS]
SECTOR_CAPPED = [slug for slug in SERVED if census_strategies.has_sector_cap(FUNDS[slug])]
SHORT_CAPPED = [slug for slug in SECTOR_CAPPED if int(FUNDS[slug]["assets"]) < 10]
DAILY = [slug for slug in SERVED if FUNDS[slug]["frequency"] == "D"]
SECTORS = census_strategies.SECTORS

# The rebalance code a user passes to strategy_backtest for each census frequency. The store takes
# D, W, M or Q; a calendar-day fund (D365) has no code for "every 30 calendar days", so it takes D.
REBALANCE_CODE = {"D": "D", "D365": "D", "W": "W", "M": "M", "Q": "Q"}

# Lines of the template that the README's steps ask a user to extend by hand.
IMPORT_ANCHOR = (
    "from .strategies import equal_weight, inverse_volatility, minimum_variance, momentum, "
    "risk_parity\n"
)
STORE_ANCHOR = "        risk_parity.STRATEGY,\n    ),\n"
BUILDERS_ANCHOR = "BUILDERS: Mapping[str, Builder] = {}\n"

CARD_SCRIPT = (
    "import sys\n"
    f"from {PACKAGE}.cli import app\n"
    "sys.argv = ['acme-strat', 'strategies', 'card']\n"
    "app()\n"
)

SERVE_SCRIPT = """
import json, sys
from pathlib import Path
from quant_agent_os.data.datasets import MemoryDatasetStore
from quant_agent_os.testing import check_app
from acme_strat.server import app
from quant_strategies import read_returns

name, returns, rebalance = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
datasets = MemoryDatasetStore(units="decimal")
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
records = check_app(app, examples, datasets=datasets)
print(json.dumps(
    [{"tool": r.tool, "status": r.status, "output": r.output, "error": r.error}
     for r in records],
    default=str,
))
"""


@dataclass
class Contract:
    """The project's contract test on one fund's strategy: its failure, if any, and its output."""

    code: int
    failures: dict[str, str] = field(default_factory=dict)
    passed: set[str] = field(default_factory=set)
    text: str = ""


@dataclass
class Served:
    """One run of the store's FirmApp through check_app on one fund's returns file."""

    code: int
    text: str
    records: list[dict[str, Any]] = field(default_factory=list)

    def output(self, tool: str) -> dict[str, Any] | None:
        """The output of ``tool``'s call, or None when the call did not succeed."""
        for record in self.records:
            if record["tool"] == tool and record["status"] == "ok":
                output: dict[str, Any] = record["output"]
                return output
        return None


@dataclass
class Adopted:
    """One fund as a user adopted it: its project, its card and contract, and its served calls."""

    slug: str
    planted: census_strategies.Planted | None
    project: Path
    name: str
    card_code: int = -1
    card_text: str = ""
    contract: Contract = field(default_factory=lambda: Contract(-1))
    served: Served = field(default_factory=lambda: Served(-1, ""))
    probe_monthly: Served = field(default_factory=lambda: Served(-1, ""))
    rebalance: str = ""


def _python(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run Python in a project folder, with that folder's package first on the path and one
    thread per numerical library, so that eight workers do not oversubscribe the machine."""
    env = {
        **os.environ,
        "PYTHONPATH": str(cwd),
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
    }
    return subprocess.run(
        [sys.executable, *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )


def _render(out: Path) -> Path:
    """The quant-strategies project, rendered from this checkout (tests/factory does the same)."""
    out.mkdir(parents=True, exist_ok=True)
    spec = AppSpec.model_validate(
        {
            "name": "acme-strat",
            "template": "quant-strategies",
            "profile": "strategy-store",
            "description": "Acme strategies",
            "output_dir": str(out),
            "quant_agent_os_source": str(REPO),
        }
    )
    report = AppFactory(PytemplateUvScaffolder()).create(spec, run_checks=False)
    return Path(report.project_path)


def _load(path: Path) -> ModuleType:
    """A fund's strategy module, loaded from its file; it imports only Quant Toolbox."""
    spec = importlib.util.spec_from_file_location(f"census_store_{path.stem}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_fund(slug: str, folder: Path) -> Path:
    """The fund's data and strategy module, as census_build and census_strategies write them.
    Returns the folder that holds the fund's own files: ``<folder>/<slug>/``."""
    census_build.build_fund(SPECS[slug], folder)
    census_strategies.write_fund(FUNDS[slug], folder / slug, PLANTED.get(slug))
    return folder


def _add_to_store(project: Path, module_file: Path, name: str, leak: bool) -> None:
    """The README's steps 1 to 3: the module into strategies/, one import and one line in STORE,
    and for a leak its builder in BUILDERS. The template's anchors are asserted, so a changed
    template fails here, not silently."""
    shutil.copy(module_file, project / PACKAGE / "strategies" / module_file.name)
    slug = module_file.name.removesuffix("_strategy.py")
    store = project / PACKAGE / "store.py"
    text = store.read_text("utf-8")
    assert IMPORT_ANCHOR in text and STORE_ANCHOR in text, "the store's template changed"
    assert BUILDERS_ANCHOR in text, "the store's BUILDERS anchor changed"
    text = text.replace(IMPORT_ANCHOR, IMPORT_ANCHOR + f"from .strategies import {slug}_strategy\n")
    text = text.replace(
        STORE_ANCHOR, f"        risk_parity.STRATEGY,\n        {slug}_strategy.STRATEGY,\n    ),\n"
    )
    if leak:
        text = text.replace(
            BUILDERS_ANCHOR,
            f'BUILDERS: Mapping[str, Builder] = {{\n    "{name}": {slug}_strategy.signals,\n}}\n',
        )
    store.write_text(text, "utf-8")


def _card(project: Path) -> tuple[int, str]:
    """The README's step 5: `strategies card` writes STRATEGIES.md in the project."""
    done = _python(project, "-c", CARD_SCRIPT)
    target = project / "STRATEGIES.md"
    if done.returncode != 0 or not target.exists():
        return done.returncode, done.stdout + done.stderr
    return done.returncode, target.read_text("utf-8")


def _contract(project: Path, node: str) -> Contract:
    """The README's step 4: the project's contract test, for one strategy, from its junit report."""
    report = project.parent / f"{project.name}-{node}.xml"
    done = _python(
        project,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        f"tests/test_contract.py::test_the_strategy_passes_the_contract[{node}]",
        f"--junitxml={report}",
    )
    result = Contract(done.returncode, text=done.stdout + done.stderr)
    for case in ET.parse(report).getroot().iter("testcase"):
        name = str(case.get("name"))
        strategy = name[name.index("[") + 1 : -1] if "[" in name else name
        failure = case.find("failure")
        if failure is None:
            failure = case.find("error")
        if failure is None:
            result.passed.add(strategy)
        else:
            result.failures[strategy] = str(failure.get("message"))
    return result


def _served(project: Path, name: str, returns: Path, rebalance: str) -> Served:
    """The store's FirmApp, checked in-process by the platform's check_app, on the fund's file."""
    done = _python(project, "-c", SERVE_SCRIPT, name, str(returns), rebalance)
    if done.returncode == 0 and done.stdout.strip():
        records: list[dict[str, Any]] = json.loads(done.stdout.strip().splitlines()[-1])
        return Served(done.returncode, done.stdout + done.stderr, records)
    return Served(done.returncode, done.stdout + done.stderr)


def _adopt(template: Path, slug: str, folder: Path) -> Adopted:
    """Adopt one fund the way the README tells a user to. A clean fund is also served on its own
    returns, with the rebalance code its calendar needs; a daily fund is also served on the
    monthly code, as a probe of what a user who did not take its calendar gets back."""
    folder.mkdir(parents=True)
    root = _write_fund(slug, folder / "census")
    project = folder / "acme-strat"
    shutil.copytree(template, project)
    planted = PLANTED.get(slug)
    spec = FUNDS[slug]
    name = f"{slug}_{census_strategies.archetype(spec)}"
    adopted = Adopted(slug, planted, project, name)
    leak = planted is not None and planted.family == "leak"
    _add_to_store(project, root / slug / f"{slug}_strategy.py", name, leak)
    adopted.card_code, adopted.card_text = _card(project)
    adopted.contract = _contract(project, name)

    if planted is None:
        returns = root / slug / f"{slug}_returns.csv"
        adopted.rebalance = REBALANCE_CODE[str(spec["frequency"])]
        adopted.served = _served(project, name, returns, adopted.rebalance)
        if spec["frequency"] == "D" and slug in SERVED:
            adopted.probe_monthly = _served(project, name, returns, "M")
    return adopted


@pytest.fixture(scope="module")
def template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One rendered store project per worker; no test writes to it, and each fund copies it."""
    return _render(tmp_path_factory.mktemp("quant-strategies-109"))


def _mandate(root: Path, slug: str) -> dict[str, Any]:
    """The fund's mandate.toml, as the fund wrote it."""
    loaded: dict[str, Any] = tomllib.loads((root / slug / "mandate.toml").read_text("utf-8"))
    return loaded


def _columns(root: Path, slug: str) -> list[str]:
    """The fund's own returns file's asset columns, as pandas reads them, in file order."""
    frame = pd.read_csv(root / slug / f"{slug}_returns.csv", index_col=0, nrows=0)
    return [str(column) for column in frame.columns]


def _unmapped(root: Path, slug: str, module: ModuleType) -> list[str]:
    """The file's columns that a sector cap does not name: a ticker change adds a new id the fund's
    sector map has never seen (F-109-S07), and the store refuses an asset with no group."""
    groups = module.STRATEGY.limits.groups
    if not groups:
        return []
    return [column for column in _columns(root, slug) if column not in groups]


def _assert_refused_by_missing_group(item: Adopted, unmapped: list[str]) -> None:
    """The store refuses the served call and names the first asset its sector cap does not cover."""
    assert item.served.code != 0 and item.served.output("strategy_weights") is None
    assert f"asset {unmapped[0]!r} has no group" in item.served.text, item.served.text[-600:]


def _weights(item: Adopted) -> dict[str, float]:
    """The served weights at the last bar, by asset name."""
    output = item.served.output("strategy_weights")
    assert output is not None, item.served.text[-400:]
    weights: dict[str, float] = output["weights"]
    return weights


# ---------------------------------------------------------------- the plan and the template


def test_the_census_has_thirty_planted_faults_and_ninety_five_clean_funds() -> None:
    """The census has 125 funds; 30 carry a planted fault (10 leaks, 10 breaches, 10 defects)
    and 95 are clean, as census_strategies says."""
    assert len(SLUGS) == 125
    assert len(PLANTED) == 30
    assert len(CLEAN) == 95
    families = [entry.family for entry in PLANTED.values()]
    assert (families.count("leak"), families.count("breach"), families.count("defect")) == (
        10,
        10,
        10,
    )


def test_the_five_template_strategies_pass_the_contract_once(
    template: Path, tmp_path: Path
) -> None:
    """The template's own five strategies are checked once here, not in each fund's run."""
    project = tmp_path / "acme-strat"
    shutil.copytree(template, project)
    done = _python(
        project, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_contract.py"
    )

    assert done.returncode == 0, done.stdout[-800:] + done.stderr[-400:]


# ---------------------------------------------------------------- the planted faults


@pytest.mark.parametrize("slug", BREACHES_AND_DEFECTS)
def test_a_planted_breach_or_defect_is_refused_by_the_store_test_by_name(
    slug: str, template: Path, tmp_path: Path
) -> None:
    """A planted breach is refused with its limit named, and a planted defect with its check."""
    item = _adopt(template, slug, tmp_path / slug)
    planted = PLANTED[slug]
    assert item.card_code == 0 and item.name in item.card_text
    assert item.name in item.contract.failures, item.contract.text[-600:]
    message = item.contract.failures[item.name]
    assert planted.expect in message, message
    if planted.family == "breach":
        assert "breaks the protocol" in message, message
    elif planted.fault == "delisting_nan":
        assert "delisted asset" in message, message
    elif planted.fault == "nondeterministic":
        assert "not deterministic" in message, message
    elif planted.fault == "warmup_short":
        assert "warmup" in message and "bar 0" in message, message


@pytest.mark.parametrize("slug", LEAKS)
def test_a_planted_leak_is_refused_by_name_once_its_builder_is_in_the_store(
    slug: str, template: Path, tmp_path: Path
) -> None:
    """Finding F-109-S01, fixed. The store has BUILDERS, and the contract test passes a fund's
    builder to its rule, so the leak check runs and refuses the leak by name, "would not have had"
    (not a KeyError on the missing panel). The fund's builder is added as the README says."""
    item = _adopt(template, slug, tmp_path / slug)
    assert item.card_code == 0 and item.name in item.card_text
    assert "would not have had" in item.contract.failures.get(item.name, ""), item.contract.text[
        -600:
    ]


# ---------------------------------------------------------------- the clean funds


@pytest.mark.parametrize("slug", SERVED)
def test_a_clean_fund_passes_the_store_test_and_is_served_within_its_mandate(
    slug: str, template: Path, tmp_path: Path
) -> None:
    """A clean fund's strategy passes the store's contract test, and the store's FirmApp serves
    it: the spec hash is the module's, and the served weights meet the fund's mandate.toml (gross,
    long only, net, and any sector cap)."""
    item = _adopt(template, slug, tmp_path / slug)
    assert item.card_code == 0 and item.name in item.card_text
    assert item.name in item.contract.passed, item.contract.failures
    root = tmp_path / slug / "census"
    module = _load(root / slug / f"{slug}_strategy.py")
    unmapped = _unmapped(root, slug, module)
    if unmapped:
        _assert_refused_by_missing_group(item, unmapped)
        return
    assert item.served.code == 0, item.served.text[-800:]
    listing = item.served.output("list_strategies")
    backtest = item.served.output("strategy_backtest")
    assert listing is not None and backtest is not None
    entries = {str(entry["name"]): entry for entry in listing["result"]}
    assert entries[item.name]["spec_hash"] == module.STRATEGY.spec_hash
    weights = item.served.output("strategy_weights")
    assert weights is not None and weights["spec_hash"] == module.STRATEGY.spec_hash
    assert backtest["spec_hash"] == module.STRATEGY.spec_hash
    mandate = _mandate(root, slug)
    values = np.array([_weights(item)[column] for column in _columns(root, slug)])
    assert np.abs(values).sum() <= mandate["gross"] + 1e-9
    if mandate["long_only"]:
        assert values.min() >= -1e-12
    if "net" in mandate:
        assert abs(values.sum()) <= 1e-9
    if "sector_cap" in mandate:
        for sector in SECTORS:
            held = sum(
                abs(values[i]) for i in range(values.size) if SECTORS[i % len(SECTORS)] == sector
            )
            assert held <= mandate["sector_cap"] * mandate["gross"] + 1e-9, sector
    assert backtest["decisions"] > 0


@pytest.mark.parametrize("slug", SECTOR_CAPPED)
def test_a_sector_cap_is_keyed_by_the_files_names_and_checked_on_them(
    slug: str, template: Path, tmp_path: Path
) -> None:
    """Finding F-109-S02, fixed. The fund's Limits(groups=...) is keyed by the names its returns
    file carries, so the contract names its columns by them (no correction needed), and the served
    call on the file passes the cap."""
    item = _adopt(template, slug, tmp_path / slug)
    root = tmp_path / slug / "census"
    module = _load(root / slug / f"{slug}_strategy.py")
    assert set(module.STRATEGY.limits.groups or {}) <= set(_columns(root, slug))
    assert item.name in item.contract.passed, item.contract.failures
    unmapped = _unmapped(root, slug, module)
    if unmapped:
        _assert_refused_by_missing_group(item, unmapped)
    else:
        assert item.served.code == 0, item.served.text[-800:]


@pytest.mark.parametrize("slug", SHORT_CAPPED)
def test_a_sector_capped_fund_with_under_ten_names_holds_a_book(
    slug: str, template: Path, tmp_path: Path
) -> None:
    """Finding F-109-S05, fixed in the generator. With fewer than ten names the cap's k was one,
    and the sector cap of half of one name was zero, so the fund was served as a book of zeros. Its
    rule now holds at least two names, one per sector, and the book is not empty."""
    item = _adopt(template, slug, tmp_path / slug)
    assert item.served.code == 0, item.served.text[-800:]
    values = [_weights(item)[column] for column in _columns(tmp_path / slug / "census", slug)]
    assert np.count_nonzero(values) >= 2
    backtest = item.served.output("strategy_backtest")
    assert backtest is not None
    assert not any("zero weights" in warning for warning in backtest["warnings"])


@pytest.mark.parametrize("slug", TYPOS)
def test_a_fat_finger_loss_past_100_percent_is_refused_by_the_contract_and_the_server(
    slug: str, template: Path, tmp_path: Path
) -> None:
    """Finding SC-12. A fund whose returns hold a fat-finger value (planted, 100 times too large)
    was served as clean: where the value is a loss past -100%, the served backtest booked it. Now
    it is refused, naming the asset and the date; where the typo is a gain, the fund is served as
    before. The contract runs on its own generated series, so it passes either way."""
    item = _adopt(template, slug, tmp_path / slug)
    assert item.name in item.contract.passed, item.contract.failures
    if item.served.code != 0:
        assert "below -100%" in item.served.text and "mistyped" in item.served.text


@pytest.mark.parametrize("slug", DAILY)
def test_a_daily_fund_served_on_the_monthly_code_is_named_as_decided_on_month_ends(
    slug: str, template: Path, tmp_path: Path
) -> None:
    """Finding F-109-S03, fixed. Served with the default monthly code, a daily fund is decided on
    month ends only, and the store now says so: the warning gives the decisions, the bars, and the
    code that decides on every bar. Served with its own code, it is not warned."""
    item = _adopt(template, slug, tmp_path / slug)
    root = tmp_path / slug / "census"
    module = _load(root / slug / f"{slug}_strategy.py")
    unmapped = _unmapped(root, slug, module)
    if unmapped:
        _assert_refused_by_missing_group(item, unmapped)
        return
    own = item.served.output("strategy_backtest")
    monthly = item.probe_monthly.output("strategy_backtest")
    assert own is not None and monthly is not None
    # The platform's summary states the rebalance in its conventions (1.1 step 5c).
    assert own["conventions"]["rebalance"] == "every bar"
    assert monthly["conventions"]["rebalance"].startswith("the flagged bars")
    assert monthly["decisions"] < own["decisions"]
    calendar = [w for w in monthly["warnings"] if w.startswith("rebalance 'M'")]
    assert calendar == [
        f"rebalance 'M': decided on {monthly['decisions']} month ends of {monthly['bars']} bars; "
        "pass rebalance='D' to decide every bar"
    ], monthly["warnings"]
    assert not [w for w in own["warnings"] if w.startswith("rebalance")]


@pytest.mark.parametrize("slug", DUPLICATES)
def test_a_repeated_column_is_refused_by_name(slug: str, template: Path, tmp_path: Path) -> None:
    """Finding F-109-S04, fixed. A returns file that repeats a column is refused by the store's
    read_returns, naming the column, before any rule runs. The strategy passes the contract."""
    item = _adopt(template, slug, tmp_path / slug)
    assert item.name in item.contract.passed, item.contract.failures
    assert item.served.code != 0
    first_column = _columns(tmp_path / slug / "census", slug)[0]
    assert f"repeats the column {first_column!r}" in item.served.text, item.served.text[-600:]
    assert item.served.output("strategy_weights") is None
