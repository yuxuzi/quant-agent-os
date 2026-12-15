"""Census round 1.0.9, step 4, part 2: the 125 census funds adopt the quant-strategies store.

The `quant-strategies` project (its `strategy-store` profile) is rendered once per worker, offline,
from this checkout, as tests/factory/test_quant_strategies.py does. Each fund is then adopted the
way the project's README tells a user to: its `<slug>_strategy.py` goes into `strategies/`, one
import and one line go into `store.py`, `strategies card` writes `STRATEGIES.md`, and the project's
own contract test runs. The 30 planted faults must be refused by that test with the right name;
the 95 clean funds must pass it, and then be served: `check_app` on the store's FirmApp calls
`list_strategies`, `strategy_weights` and `strategy_backtest` on the fund's own returns file,
and the
served spec hash and weights are checked against the module and the fund's mandate.toml.

Where a first try fails, the test applies the correction a user would make and records it in
`Adopted.corrections`; the first try is kept too, so a test can say what happened before it.
Tests that record a finding pass on today's behaviour and say so in their names. The findings are
written up in examples/mock-funds/census/findings-109/store.md.

Each fund is adopted in its own folder, one copy of the project per fund, and each test adopts only
its own fund, so every fund's full adoption runs once. Scripts that import the project run in a
subprocess with the project first on PYTHONPATH, since every copy has the same package name, and
with one thread each, so eight workers do not oversubscribe the machine.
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
SECTOR_CAPPED = [slug for slug in CLEAN if census_strategies.has_sector_cap(FUNDS[slug])]
SECTORS = census_strategies.SECTORS

# The rebalance code a user passes to strategy_backtest for each census frequency. The store takes
# D, W, M or Q; a calendar-day fund (D365) has no code for "every 30 calendar days", so it takes D.
REBALANCE_CODE = {"D": "D", "D365": "D", "W": "W", "M": "M", "Q": "Q"}

# Lines of the template that the README's step 2 asks a user to extend by hand.
IMPORT_ANCHOR = (
    "from .strategies import equal_weight, inverse_volatility, minimum_variance, momentum, "
    "risk_parity\n"
)
STORE_ANCHOR = "    risk_parity.STRATEGY,\n)\n"
CONTRACT_IMPORT = f"from {PACKAGE}.store import STORE\n"
CONTRACT_CALL = "    assert_strategy_contract(strategy)\n"
LEAK_CORRECTION = "wire the signals builder into the contract test (extra=)"
SECTOR_CORRECTION = "sector cap keyed by position, not by asset name"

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
records = check_app(store, examples, datasets=datasets)
print(json.dumps(
    [{"tool": r.tool, "status": r.status, "output": r.output, "error": r.error}
     for r in records],
    default=str,
))
"""


@dataclass
class Contract:
    """The project's contract test on one fund's store: each strategy's failure, if any."""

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
    """One fund as a user adopted it: its project, contract, served calls, and corrections."""

    slug: str
    planted: census_strategies.Planted | None
    project: Path
    name: str
    card_code: int = -1
    card_text: str = ""
    contract_first: Contract = field(default_factory=lambda: Contract(-1))
    contract: Contract = field(default_factory=lambda: Contract(-1))
    served_first: Served = field(default_factory=lambda: Served(-1, ""))
    served: Served = field(default_factory=lambda: Served(-1, ""))
    probe_monthly: Served = field(default_factory=lambda: Served(-1, ""))
    rebalance: str = ""
    corrections: list[str] = field(default_factory=list)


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


def _add_to_store(project: Path, module_file: Path) -> None:
    """The README's steps 1 and 2: the module into strategies/, and one import and one line in
    STORE. The template's anchors are asserted, so a changed template fails here, not silently."""
    shutil.copy(module_file, project / PACKAGE / "strategies" / module_file.name)
    slug = module_file.name.removesuffix("_strategy.py")
    store = project / PACKAGE / "store.py"
    text = store.read_text("utf-8")
    assert IMPORT_ANCHOR in text and STORE_ANCHOR in text, "the store's template changed"
    text = text.replace(IMPORT_ANCHOR, IMPORT_ANCHOR + f"from .strategies import {slug}_strategy\n")
    text = text.replace(
        STORE_ANCHOR, f"    risk_parity.STRATEGY,\n    {slug}_strategy.STRATEGY,\n)\n"
    )
    store.write_text(text, "utf-8")


def _card(project: Path) -> tuple[int, str]:
    """The README's step 4: `strategies card` writes STRATEGIES.md in the project."""
    done = _python(project, "-c", CARD_SCRIPT)
    target = project / "STRATEGIES.md"
    if done.returncode != 0 or not target.exists():
        return done.returncode, done.stdout + done.stderr
    return done.returncode, target.read_text("utf-8")


def _contract(project: Path) -> Contract:
    """The README's step 3: the project's own contract test, read from its junit report."""
    report = project.parent / f"{project.name}-contract.xml"
    done = _python(
        project,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "tests/test_contract.py",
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


def _wire_builder(project: Path, slug: str, name: str) -> None:
    """The correction for a leak: the store names the builder its rule reads through `extra`, and
    the contract test passes it. Nothing in the template does this, so the user writes it."""
    store = project / PACKAGE / "store.py"
    store.write_text(
        store.read_text("utf-8") + f"\nBUILDERS = {{{name!r}: {slug}_strategy.signals}}\n",
        "utf-8",
    )
    contract = project / "tests" / "test_contract.py"
    text = contract.read_text("utf-8")
    assert CONTRACT_IMPORT in text and CONTRACT_CALL in text, "the contract test changed"
    text = text.replace(CONTRACT_IMPORT, f"from {PACKAGE}.store import BUILDERS, STORE\n")
    text = text.replace(
        CONTRACT_CALL, "    assert_strategy_contract(strategy, extra=BUILDERS.get(strategy.name))\n"
    )
    contract.write_text(text, "utf-8")


def _key_sectors_by_position(project: Path, slug: str) -> None:
    """The correction for a sector cap on named assets. The served call names the file's columns,
    while the contract's random walks name them asset0..N, so a map keyed by name passes one or the
    other. The cap moves into the rule, keyed by position, and out of the store's Limits."""
    module = project / PACKAGE / "strategies" / f"{slug}_strategy.py"
    text = module.read_text("utf-8")
    edits = [
        ("        groups=GROUPS,\n", "        groups=None,\n"),
        (
            "        group_max={sector: 0.5 * GROSS for sector in SECTORS},\n",
            "        group_max=None,\n",
        ),
        (
            "        sector = GROUPS[history.assets[int(index)]]\n",
            "        sector = SECTORS[int(index) % len(SECTORS)]\n",
        ),
    ]
    for old, new in edits:
        assert old in text, f"{slug}: the module's text changed ({old.strip()!r})"
        text = text.replace(old, new)
    module.write_text(text, "utf-8")


def _adopt(template: Path, slug: str, folder: Path, *, contract: bool = True) -> Adopted:
    """Adopt one fund the way the README tells a user to, then make the corrections it needs.

    With ``contract`` the README's card and contract steps run as well; without it, only the store
    and its served calls run, which is all a finding about the served path needs."""
    folder.mkdir(parents=True)
    root = _write_fund(slug, folder / "census")
    project = folder / "acme-strat"
    shutil.copytree(template, project)
    planted = PLANTED.get(slug)
    spec = FUNDS[slug]
    name = f"{slug}_{census_strategies.archetype(spec)}"
    adopted = Adopted(slug, planted, project, name)
    _add_to_store(project, root / slug / f"{slug}_strategy.py")

    if contract:
        adopted.card_code, adopted.card_text = _card(project)
        adopted.contract_first = adopted.contract = _contract(project)
        refused_for_no_builder = (
            planted is not None
            and planted.family == "leak"
            and any("KeyError" in message for message in adopted.contract.failures.values())
        )
        if refused_for_no_builder:
            # As shipped, the store's contract test has no builder to pass, so the leak's rule
            # fails with a KeyError. The correction is to wire the builder and run the test again.
            _wire_builder(project, slug, name)
            adopted.corrections.append(LEAK_CORRECTION)
            adopted.card_code, adopted.card_text = _card(project)
            adopted.contract = _contract(project)

    if planted is None:
        returns = root / slug / f"{slug}_returns.csv"
        adopted.rebalance = REBALANCE_CODE[str(spec["frequency"])]
        adopted.served_first = adopted.served = _served(project, name, returns, adopted.rebalance)
        if adopted.served.code != 0 and census_strategies.has_sector_cap(spec):
            _key_sectors_by_position(project, slug)
            adopted.corrections.append(SECTOR_CORRECTION)
            if contract:
                adopted.card_code, adopted.card_text = _card(project)
                adopted.contract = _contract(project)
            adopted.served = _served(project, name, returns, adopted.rebalance)
        # The probe: the same fund with the default monthly code, to see what a user who did not
        # take the fund's own calendar would get back.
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


def _weights(item: Adopted) -> dict[str, float]:
    """The served weights at the last bar, by asset name."""
    output = item.served.output("strategy_weights")
    assert output is not None, item.served.text[-400:]
    weights: dict[str, float] = output["weights"]
    return weights


# ---------------------------------------------------------------- the plan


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
def test_a_planted_leak_is_refused_as_shipped_by_a_key_error_and_by_name_once_wired(
    slug: str, template: Path, tmp_path: Path
) -> None:
    """Finding F-109-S01 (bug). As shipped, the store's contract test has no place for a builder,
    so a leak's rule fails on a missing `extra` key: refused, but not named, because the leak check
    never runs. Once the user wires the builder into the contract test (the correction), the same
    store's test refuses the leak by name, with "would not have had". Passes on today's behaviour.
    """
    item = _adopt(template, slug, tmp_path / slug)
    as_shipped = item.contract_first.failures.get(item.name, "")
    assert "KeyError" in as_shipped, as_shipped
    assert "would not have had" not in as_shipped
    assert item.corrections == [LEAK_CORRECTION]
    assert "would not have had" in item.contract.failures.get(item.name, ""), item.contract.text[
        -600:
    ]


@pytest.mark.parametrize("slug", LEAKS[:1])
def test_a_leak_with_its_builder_still_cannot_be_served_by_the_store(
    slug: str, template: Path, tmp_path: Path
) -> None:
    """Finding F-109-S01 (gap). The served tools never pass `extra`, so a rule that reads prepared
    data fails on its first call through the server, whatever the store's own test says. Checked
    on the first leak only: the served path is the same for all ten. Passes on today's behaviour."""
    item = _adopt(template, slug, tmp_path / slug, contract=False)
    served = _served(
        item.project,
        item.name,
        tmp_path / slug / "census" / slug / f"{slug}_returns.csv",
        REBALANCE_CODE[str(FUNDS[slug]["frequency"])],
    )
    assert served.code != 0 and "KeyError" in served.text


# ---------------------------------------------------------------- the clean funds


@pytest.mark.parametrize("slug", CLEAN)
def test_a_clean_fund_passes_the_store_test_and_is_served_within_its_mandate(
    slug: str, template: Path, tmp_path: Path
) -> None:
    """A clean fund's strategy passes the store's contract test (after any correction recorded),
    and the store's FirmApp serves it: the spec hash is the module's, and the served weights meet
    the fund's mandate.toml (gross, long only, net, and any sector cap)."""
    item = _adopt(template, slug, tmp_path / slug)
    assert item.card_code == 0 and item.name in item.card_text
    assert item.name in item.contract.passed, (item.corrections, item.contract.failures)
    assert item.served.code == 0, (item.corrections, item.served.text[-800:])
    root = tmp_path / slug / "census"
    module = _load(root / slug / f"{slug}_strategy.py")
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


# ---------------------------------------------------------------- the findings, as they are today


@pytest.mark.parametrize("slug", SECTOR_CAPPED)
def test_a_sector_capped_fund_fails_its_first_served_call_on_the_file_names(
    slug: str, template: Path, tmp_path: Path
) -> None:
    """Finding F-109-S02 (bug). A sector cap keyed by asset name passes the store's contract test,
    whose random walks name assets asset0..N, and fails the served call, which names the file's
    columns, with a KeyError. Passes on today's behaviour, and records the correction it needed."""
    item = _adopt(template, slug, tmp_path / slug, contract=False)
    assert item.served_first.code != 0
    assert "KeyError" in item.served_first.text
    assert item.corrections == [SECTOR_CORRECTION]


@pytest.mark.parametrize("slug", [s for s in SECTOR_CAPPED if int(FUNDS[s]["assets"]) < 10])
def test_a_sector_capped_fund_with_under_ten_names_is_served_as_a_book_of_zeros(
    slug: str, template: Path, tmp_path: Path
) -> None:
    """Finding F-109-S05 (bug, in the census generator). With fewer than ten names the rule's cap
    is floor(0.5 * k) with k = 1, which is 0, so no name is eligible and the book is empty. The fund
    passes its contract and is served as a book of zeros with a zero return. The store does say so
    in its warnings, which is the part that works; the generator's rule is the defect. Passes today.
    """
    item = _adopt(template, slug, tmp_path / slug, contract=False)
    assert item.served.code == 0
    values = [_weights(item)[column] for column in _columns(tmp_path / slug / "census", slug)]
    assert np.count_nonzero(values) == 0
    backtest = item.served.output("strategy_backtest")
    assert backtest is not None and backtest["total_return"] == 0.0
    assert any("zero weights" in warning for warning in backtest["warnings"])


@pytest.mark.parametrize("slug", [s for s in CLEAN if FUNDS[s]["frequency"] == "D"])
def test_a_daily_fund_served_with_the_default_monthly_code_decides_on_month_ends_silently(
    slug: str, template: Path, tmp_path: Path
) -> None:
    """Finding F-109-S03 (gap). The store takes a rebalance code, and the rule keeps its own cadence
    in bars. A daily fund served with the default "M" is decided on month ends only, so it makes
    far fewer decisions than on its own calendar, and no warning says so: the warnings are about
    missing values, not about the calendar. Passes today."""
    item = _adopt(template, slug, tmp_path / slug, contract=False)
    own = item.served.output("strategy_backtest")
    monthly = item.probe_monthly.output("strategy_backtest")
    assert own is not None and monthly is not None
    assert own["rebalance"] == "D" and monthly["rebalance"] == "M"
    assert monthly["decisions"] < own["decisions"]
    cadence = [w for w in monthly["warnings"] if "rebalanc" in w or "calendar" in w]
    assert cadence == []


@pytest.mark.parametrize("slug", [s for s in CLEAN if "duplicate_column" in FUNDS[s]["quirks"]])
def test_a_repeated_column_is_held_as_a_tenth_asset(
    slug: str, template: Path, tmp_path: Path
) -> None:
    """Finding F-109-S04 (bug). A file that repeats a column is read by the store's read_returns
    with pandas' renamed header ("NAME.1"), so the repeat becomes a separate asset that an equal
    weight rule holds, and nothing warns about it. Passes on today's behaviour."""
    item = _adopt(template, slug, tmp_path / slug, contract=False)
    columns = _columns(tmp_path / slug / "census", slug)
    weights = _weights(item)
    assert len(weights) == len(columns)
    repeats = [name for name in columns if name.endswith(".1")]
    assert repeats and repeats[0] in weights
    assert weights[repeats[0]] > 0.0
