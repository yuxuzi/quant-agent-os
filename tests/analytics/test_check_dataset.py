"""`check_dataset` (1.1 plan, H2): each quality scenario, served as a dataset, checked by the tool.

The acceptance evidence for H2 runs the scenarios of `quant_toolbox.quality.scenarios` whose data is
one wide table: the planted problem is found, clean data is untouched, and no semantic or lossy fix
is on in a draft. A scenario whose problem lives outside the served table (a calendar, an as-of
date, a reference source, a lifetime) cannot be found from the table alone and is listed below.
"""

from __future__ import annotations

import math
import tomllib
from typing import Any

import numpy as np
import pytest

from quant_agent_os.data import Dataset, DatasetError, parse_dataset
from quant_agent_os.runtime import ToolCall, ToolExecutor
from quant_agent_os.tools import PermissionPolicy
from quant_analytics.tools import analytics_tools
from quant_toolbox.quality.frame import FIXES
from quant_toolbox.quality.scenarios import SCENARIOS

# Planted in what the subject carries besides its table, which a served dataset lacks.
OUTSIDE_THE_TABLE = {
    "holiday_rows": "a trading calendar",
    "missing_session": "a trading calendar",
    "two_markets": "a calendar per asset",
    "late_feed": "an as-of date",
    "slow_publisher": "an as-of date and the publisher's late periods",
    "vendor_mismatch": "a second source to compare",
    "returns_disagree_with_prices": "the prices the returns came from",
    "benchmark_short_of_one": "a target sum",
    "renamed_asset": "the assets' lifetimes",
    "expired_contract": "the assets' lifetimes",
    "listing_ramp": "the assets' lifetimes",
    "universe_coverage_drop": "the assets' lifetimes",
}
# The dataset store refuses repeated and unordered dates before any tool reads them, naming the fix;
# a mapping's saved rules (sort_dates, drop_repeated_rows) run before that refusal.
REFUSED_WHEN_SERVED = {
    "duplicate_dates": "repeats index values",
    "unordered_dates": "is not in date order",
    "everything_wrong": "repeats index values",
}
WIDE = sorted(name for name, scenario in SCENARIOS.items() if scenario.subject is not None)


class _Store:
    def __init__(self, *datasets: Dataset) -> None:
        self.datasets = {dataset.id: dataset for dataset in datasets}

    def get(self, dataset_id: str) -> Dataset:
        return self.datasets[dataset_id]

    def ids(self) -> list[str]:
        return sorted(self.datasets)

    def check(self) -> None:
        return None


def _served(name: str) -> tuple[ToolExecutor, str]:
    if name in REFUSED_WHEN_SERVED:
        pytest.skip(f"the dataset store refuses it first: {REFUSED_WHEN_SERVED[name]}")
    subject = SCENARIOS[name].subject
    assert subject is not None
    made = subject()
    lines = ["date," + ",".join(made.columns)]
    for day, row in zip(made.dates, np.asarray(made.values), strict=True):
        cells = ["" if math.isnan(value) else repr(float(value)) for value in row]
        lines.append(f"{day.isoformat()}," + ",".join(cells))
    dataset = parse_dataset(name, ("\n".join(lines) + "\n").encode(), index_column="date")
    executor = ToolExecutor(analytics_tools(_Store(dataset)), PermissionPolicy())
    return executor, made.kind


def _check(name: str, **arguments: Any) -> dict[str, Any]:
    executor, kind = _served(name)
    record = executor.execute(
        ToolCall(tool="check_dataset", arguments={"dataset": name, "kind": kind, **arguments})
    )
    assert record.status == "ok", record.error
    assert record.output is not None
    return record.output


@pytest.mark.parametrize("name", WIDE)
def test_the_planted_problem_is_found_from_the_served_table(name: str) -> None:
    if name in OUTSIDE_THE_TABLE:
        pytest.skip(f"planted in {OUTSIDE_THE_TABLE[name]}, not in the table")
    output = _check(name)

    found = {(row["check"], row["column"]) for row in output["findings"]}
    assert set(SCENARIOS[name].expected) <= found, output["findings"]
    if not SCENARIOS[name].expected:
        assert output["findings_total"] == 0, output["findings"]


@pytest.mark.parametrize("name", WIDE)
def test_a_draft_turns_on_only_structural_fixes_and_passes_its_own_gate(name: str) -> None:
    output = _check(name)
    drafted = tomllib.loads(output["draft"])

    assert all(FIXES[fix["id"]] == "structural" for fix in drafted.get("fixes", []))
    assert "allow" not in drafted
    assert all(item["fix_class"] in ("semantic", "lossy") for item in output["proposals"])
    tried = _check(name, rules=output["draft"])["dry_run"]
    assert tried["gate"] == "pass", tried["reasons"]


@pytest.mark.parametrize("name", ["clean_returns", "clean_prices", "clean_weights"])
def test_clean_data_is_untouched(name: str) -> None:
    output = _check(name)
    tried = _check(name, rules=output["draft"])["dry_run"]

    assert output["findings_total"] == 0 and output["proposals"] == []
    assert (tried["cells_changed"], tried["rows_dropped"], tried["changes"]) == (0, 0, [])


@pytest.mark.parametrize(("name", "message"), sorted(REFUSED_WHEN_SERVED.items()))
def test_repeated_and_unordered_dates_are_refused_by_the_store_naming_the_fix(
    name: str, message: str
) -> None:
    subject = SCENARIOS[name].subject
    assert subject is not None
    made = subject()
    lines = ["date," + ",".join(made.columns)]
    lines += [f"{day.isoformat()}," + ",".join("0.0" for _ in made.columns) for day in made.dates]
    with pytest.raises(DatasetError, match=message):
        parse_dataset(name, ("\n".join(lines) + "\n").encode(), index_column="date")


def test_a_semantic_fix_is_proposed_with_its_evidence_and_turned_on_only_by_the_rules() -> None:
    output = _check("percent_returns")
    (proposal,) = output["proposals"]

    assert (proposal["fix"], proposal["fix_class"], proposal["column"]) == (
        "percent_to_decimal",
        "semantic",
        "ASSET01",
    )
    assert "percentages" in proposal["evidence"]
    assert "percent_to_decimal" not in output["draft"]
    rules = 'kind = "returns"\nallow = ["semantic"]\n\n[[fixes]]\nid = "percent_to_decimal"\n'
    tried = _check("percent_returns", rules=rules)["dry_run"]
    assert tried["gate"] == "pass", tried["reasons"]
    assert tried["cells_changed"] > 0 and len(tried["changes"]) <= 20
    assert {change["column"] for change in tried["changes"]} == {"ASSET01"}


def test_a_fix_that_leaves_its_finding_fails_the_gate() -> None:
    wrong_way = (
        'kind = "returns"\nallow = ["semantic"]\n\n[[fixes]]\nid = "scale"\nfactor = 100.0\n'
    )
    tried = _check("percent_returns", rules=wrong_way)["dry_run"]

    assert tried["gate"] == "fail"
    assert not tried["gate_checks"]["targeted_findings_gone"]
    assert "percent_units" in tried["reasons"][0]


def test_a_dataset_without_dates_is_refused_by_name() -> None:
    dataset = parse_dataset("book", b"asset,weight\nAAA,0.6\nBBB,0.4\n", index_column="asset")
    executor = ToolExecutor(analytics_tools(_Store(dataset)), PermissionPolicy())
    record = executor.execute(ToolCall(tool="check_dataset", arguments={"dataset": "book"}))

    assert record.status == "error" and "has no dates" in (record.error or "")


def test_levels_checked_as_returns_are_named_and_never_proposed_as_percentages() -> None:
    lines = ["date,IDX"] + [f"2024-01-{day:02d},{100.0 + day * 0.37:.4f}" for day in range(1, 29)]
    dataset = parse_dataset("idx", ("\n".join(lines) + "\n").encode(), index_column="date")
    executor = ToolExecutor(analytics_tools(_Store(dataset)), PermissionPolicy())

    def check(kind: str) -> dict[str, Any]:
        arguments = {"dataset": "idx", "kind": kind}
        record = executor.execute(ToolCall(tool="check_dataset", arguments=arguments))
        assert record.output is not None, record.error
        return record.output

    as_returns = check("returns")
    assert "levels" in as_returns["findings"][0]["message"]
    assert as_returns["proposals"] == [] and as_returns["unanswered"] == ["percent_units"]
    assert "percent_units" not in {row["check"] for row in check("prices")["findings"]}
