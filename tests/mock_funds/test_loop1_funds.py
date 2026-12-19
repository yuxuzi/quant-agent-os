"""Loop 1 at two mock funds (1.1 plan, H2): data scanned, a real problem fixed only by saved rules.

Corvane's local closes have no price for its Japanese names on Japanese holidays. `check_dataset`
names the gaps and proposes `ffill`, a lossy fix, left off; nothing served changes until the fund
saves rules and names them in its mapping's ``quality`` key, and then the served values change
exactly as the dry run said, while the source files never do. Sablecroft's public index holds
levels: checked as returns, it is named as levels, and no fix that would change it is proposed.
"""

from __future__ import annotations

import hashlib
import math
import shutil
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("duckdb_engine")
pytest.importorskip("empyrical")

FUNDS = Path(__file__).parents[2] / "examples" / "mock-funds"
for _folder in ("corvane/facility/warehouse", "corvane/site", "sablecroft/site"):
    if str(FUNDS / _folder) not in sys.path:
        sys.path.insert(0, str(FUNDS / _folder))
sys.path.insert(0, str(FUNDS / "sablecroft" / "facility" / "warehouse"))

import build_sablecroft  # noqa: E402
import corvane_mapped  # noqa: E402
import sablecroft_mapped  # noqa: E402
from build_corvane import build  # noqa: E402
from corvane_mapped import MAPPING_FILES, MAPPING_SQL  # noqa: E402

from quant_analytics.onboarding import CheckRequest, check_dataset  # noqa: E402
from quant_platform.mapping import MappedDatasetStore, MappingError, load_mapping  # noqa: E402

RULES = 'kind = "prices"\nallow = ["lossy"]\n\n[[fixes]]\nid = "ffill"\nlimit = 2\n'


@pytest.fixture(scope="module")
def corvane_site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    root = tmp_path_factory.mktemp("corvane_loop1")
    build(root / "estate")
    (root / "db").mkdir()
    engine = corvane_mapped.build_database(root / "estate", root / "db" / "corvane.duckdb")
    corvane_mapped.export_csv(engine, MAPPING_SQL, root / "site" / "corvane_csv")
    engine.dispose()
    shutil.copy(MAPPING_FILES, root / "site" / MAPPING_FILES.name)
    yield root / "site"


def _with_quality(site: Path, rules: str) -> Path:
    (site / "quality").mkdir(exist_ok=True)
    (site / "quality" / "px_close_local.toml").write_text(rules)
    text = (site / MAPPING_FILES.name).read_text()
    entry = '[datasets.px_close_local]\ntable = "prices"\n'
    assert entry in text
    path = site / "mapping_with_quality.toml"
    path.write_text(text.replace(entry, entry + 'quality = "quality/px_close_local.toml"\n'))
    return path


def _digest(folder: Path) -> str:
    files = sorted(folder.rglob("*.csv"))
    return hashlib.sha256(b"".join(path.read_bytes() for path in files)).hexdigest()


def test_corvane_holiday_gaps_are_filled_only_by_saved_rules(corvane_site: Path) -> None:
    source = _digest(corvane_site / "corvane_csv")
    plain = MappedDatasetStore(load_mapping(corvane_site / MAPPING_FILES.name)).get(
        "px_close_local"
    )

    scan = check_dataset(plain, CheckRequest(dataset="px_close_local", kind="prices"))
    assert {row.check for row in scan.findings} == {"missing_values"}
    assert {proposal.fix for proposal in scan.proposals} == {"ffill"}
    assert "ffill" not in scan.draft  # lossy: proposed with its evidence, never on in a draft
    tried = check_dataset(
        plain, CheckRequest(dataset="px_close_local", kind="prices", rules=RULES)
    ).dry_run
    assert tried is not None and tried.cells_changed > 0

    served = MappedDatasetStore(load_mapping(_with_quality(corvane_site, RULES))).get(
        "px_close_local"
    )
    changed = [
        (day, name)
        for name, values in plain.columns.items()
        for day, before, after in zip(plain.index, values, served.columns[name], strict=True)
        if not (before == after or (math.isnan(before) and math.isnan(after)))
    ]
    assert len(changed) == tried.cells_changed
    assert f"{tried.cells_changed} cells changed" in served._context["quality"]
    assert _digest(corvane_site / "corvane_csv") == source  # the source never changes


def test_a_rules_file_that_cannot_be_read_refuses_the_mapping(corvane_site: Path) -> None:
    with pytest.raises(MappingError, match="quality"):
        load_mapping(
            _with_quality(corvane_site, "kind = 'returns'\n[[fixes]]\nid = 'no_such_fix'\n")
        )


@pytest.fixture(scope="module")
def sablecroft_store(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Any]:
    root = tmp_path_factory.mktemp("sablecroft_loop1")
    build_sablecroft.build(root / "lake")
    engine = sablecroft_mapped.open_database(root / "lake", root / "db")
    yield sablecroft_mapped.sql_store(engine)
    engine.dispose()


def test_sablecroft_index_levels_are_named_and_no_fix_is_proposed(sablecroft_store: Any) -> None:
    table = sablecroft_store.get("idx_public")

    as_returns = check_dataset(table, CheckRequest(dataset="idx_public", kind="returns"))
    assert all("levels" in row.message for row in as_returns.findings)
    assert as_returns.proposals == [] and "[[fixes]]" not in as_returns.draft
    as_prices = check_dataset(table, CheckRequest(dataset="idx_public", kind="prices"))
    assert "percent_units" not in {row.check for row in as_prices.findings}
