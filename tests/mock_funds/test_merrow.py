"""examples/mock-funds/merrow: pod and firm risk tools, the estate, and access, offline."""

import json
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from quant_agent_os.runtime import ToolCall, ToolExecutor
from quant_agent_os.tools import Caller, FileAccessPolicy, PermissionPolicy, ToolRegistry
from quant_agent_os.tools.access import acting_as

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "merrow"
for sub in ("facility/warehouse", "site"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

import build_merrow  # noqa: E402
import merrow_server  # noqa: E402
import merrow_tools as tools  # noqa: E402
from merrow_store import POD_IDS, build_store  # noqa: E402

from quant_platform.acceptance import load_gold, run_acceptance  # noqa: E402

PLATFORM = re.compile(r"^\s*(from|import)\s+(quant_agent_os|quant_platform|quant_research)\b", re.M)
ACCESS = ROOT / "facility" / "access.toml"
RISK = Caller(principal="raj", groups=frozenset({"risk"}))
PM1 = Caller(principal="pm1", groups=frozenset({"pm-pod-01"}))
PM7 = Caller(principal="pm7", groups=frozenset({"pm-pod-07"}))
BETA = {"dataset": "ref_security", "column": "beta"}
MARKET = {"dataset": "factors", "column": "MKT"}
AS_OF = "2026-10-08"  # the known-answer day (index 199)


@pytest.fixture(scope="module")
def estate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("merrow") / "estate"
    build_merrow.build(path)
    return path


@pytest.fixture(scope="module")
def known(estate: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((estate / "known_answers.json").read_text())
    return loaded


@pytest.fixture(scope="module")
def catalog(estate: Path) -> Any:
    access = FileAccessPolicy(ACCESS)
    return merrow_server.build_catalog(estate / "estate.sqlite", PermissionPolicy(), access)


def _run(catalog: Any, tool: str, caller: Caller | None = None, **arguments: Any) -> Any:
    executor = ToolExecutor(
        ToolRegistry(catalog.tools), catalog.policy, access=catalog.access
    )  # as the HTTP server builds it
    if caller is None:
        return executor.execute(ToolCall(tool=tool, arguments=arguments))
    with acting_as(caller):
        return executor.execute(ToolCall(tool=tool, arguments=arguments))


def _limit(pod: str, as_of: str = AS_OF) -> dict[str, Any]:
    return {
        "portfolio": {"dataset": f"w_{pod}"},
        "names_beta": BETA,
        "returns": {"dataset": f"r_{pod}", "column": "ret"},
        "market": MARKET,
        "as_of": as_of,
    }


def test_the_estate_has_the_stated_shape(estate: Path) -> None:
    with closing(sqlite3.connect(estate / "estate.sqlite")) as db:
        assert db.execute("SELECT COUNT(*) FROM securities").fetchone()[0] == 400
        assert db.execute("SELECT COUNT(DISTINCT date) FROM prices").fetchone()[0] == 250
        assert db.execute("SELECT COUNT(DISTINCT book) FROM holdings").fetchone()[0] == 8
        factors = db.execute("SELECT COUNT(DISTINCT entity) FROM returns WHERE basis='factor'")
        assert factors.fetchone()[0] == 6


def test_the_generator_is_deterministic(
    estate: Path, tmp_path: Path, known: dict[str, Any]
) -> None:
    again = build_merrow.build(tmp_path / "again")
    assert json.dumps(again, sort_keys=True) == json.dumps(known, sort_keys=True)
    with (
        closing(sqlite3.connect(estate / "estate.sqlite")) as one,
        closing(sqlite3.connect(tmp_path / "again" / "estate.sqlite")) as two,
    ):
        for table in ("prices", "returns", "holdings", "measures"):
            query = f"SELECT * FROM {table} ORDER BY 1, 2, 3"
            assert one.execute(query).fetchall() == two.execute(query).fetchall(), table


def test_datasets_are_declared_and_read_through_the_platform_store(estate: Path) -> None:
    store = build_store(estate / "estate.sqlite")
    assert len(store.ids()) == 5 + 2 * len(POD_IDS)
    assert store.get("ref_security").columns.keys() == {"beta", "sector_code"}
    assert len(store.get("w_pod_07").columns) == 60
    assert store.get("factors").columns.keys() >= {"MKT"}


def test_limit_check_reproduces_pod_seven_known_answers(
    catalog: Any, known: dict[str, Any]
) -> None:
    record = _run(catalog, "merrow_limit_check", RISK, **_limit("pod_07"))
    assert record.status == "ok"
    out = record.output
    truth = known["pod_07"]
    assert out["pod_gross"] == pytest.approx(truth["gross"], abs=1e-9)
    assert out["pod_net"] == pytest.approx(truth["net"], abs=1e-9)
    assert out["beta_ex_ante"] == pytest.approx(truth["ex_ante_beta"], abs=1e-9)
    assert out["beta_realised"] == pytest.approx(truth["realised_beta"], abs=1e-9)
    assert out["drawdown"] == pytest.approx(truth["drawdown"], abs=1e-9)
    assert out["status"]["net"] == "breach"
    assert out["status"]["drawdown"] == "breach"


def test_drawdown_stop_finds_the_first_breach_day(catalog: Any, known: dict[str, Any]) -> None:
    record = _run(
        catalog,
        "merrow_drawdown_stop",
        RISK,
        returns={"dataset": "r_pod_07", "column": "ret"},
    )
    assert record.output["first_breach_date"] == known["pod_07"]["stop_breach_date"]
    assert record.output["status"] == "breach"


def test_firm_exposure_nets_shared_names_and_keeps_net(catalog: Any, known: dict[str, Any]) -> None:
    record = _run(
        catalog,
        "merrow_firm_exposure",
        RISK,
        weights={"dataset": "w_firm"},
        names_beta=BETA,
        as_of=AS_OF,
    )
    truth = known["firm"]
    assert record.output["firm_gross_netted"] == pytest.approx(truth["gross_netted"], abs=1e-9)
    assert record.output["firm_gross_sum_of_pods"] == pytest.approx(truth["gross_sum_of_pods"])
    assert record.output["netting_offset"] == pytest.approx(truth["netting_offset"], abs=1e-9)
    assert record.output["firm_net"] == pytest.approx(truth["net"], abs=1e-9)


def test_allocation_gives_capital_only_to_positive_sharpe(
    catalog: Any, known: dict[str, Any]
) -> None:
    record = _run(catalog, "merrow_allocate", RISK, returns={"dataset": "r_pods"}, as_of=AS_OF)
    share = record.output["share"]
    assert share == pytest.approx(known["allocation"], abs=1e-9)
    assert sum(share.values()) == pytest.approx(1.0)
    for pod, sharpe in record.output["sharpe"].items():
        assert (share[pod] > 0) == (sharpe > 0)


def test_a_pod_pm_reads_only_its_own_pod(catalog: Any) -> None:
    own = _run(catalog, "merrow_limit_check", PM1, **_limit("pod_01"))
    assert own.status == "ok"
    other = _run(catalog, "merrow_limit_check", PM1, **_limit("pod_07"))
    assert other.status == "error"
    assert "w_pod_07" in str(other.error)


def test_a_refused_pod_looks_like_a_missing_one(catalog: Any) -> None:
    refused = _run(catalog, "merrow_limit_check", PM1, **_limit("pod_07"))
    missing = _run(catalog, "merrow_limit_check", PM1, **_limit("pod_99"))
    refused_text = str(refused.error).replace("w_pod_07", "X").replace("r_pod_07", "X")
    missing_text = str(missing.error).replace("w_pod_99", "X").replace("r_pod_99", "X")
    listing = str(refused.error).split("the datasets are ")[-1]
    assert "pod_07" not in listing and "w_firm" not in listing
    assert refused_text.split("; the datasets")[-1] == missing_text.split("; the datasets")[-1]


def test_firm_tools_are_refused_to_a_pod_pm(catalog: Any) -> None:
    record = _run(
        catalog,
        "merrow_firm_exposure",
        PM1,
        weights={"dataset": "w_firm"},
        names_beta=BETA,
        as_of=AS_OF,
    )
    # A refused tool looks like a missing one (decision 0021), and the auditor sees the refusal.
    assert record.status == "unknown_tool" and record.refused == ["tool.call merrow_firm_exposure"]
    assert "merrow_firm_exposure" not in (record.error or "").split("Available:")[-1]
    allocation = _run(catalog, "merrow_allocate", PM7, returns={"dataset": "r_pods"}, as_of=AS_OF)
    assert allocation.status == "unknown_tool" and allocation.refused


def test_the_acceptance_cases_pass(estate: Path) -> None:
    access = FileAccessPolicy(ACCESS)
    catalog = merrow_server.build_catalog(estate / "estate.sqlite", PermissionPolicy(), access)
    gold, digest = load_gold(ROOT / "site" / "merrow_acceptance.toml")
    report = run_acceptance(catalog, gold, digest)
    assert report.passed, report.markdown()


def test_the_legacy_drawdown_misses_a_first_day_loss() -> None:
    """The 2019 spreadsheet's drawdown starts its peak at the first wealth, not at 1."""
    if str(ROOT / "facility" / "legacy") not in sys.path:
        sys.path.insert(0, str(ROOT / "facility" / "legacy"))
    from merrow_quant import drawdown as legacy

    first_day_loss = [-0.06, 0.01]
    assert legacy.current_drawdown(first_day_loss) == pytest.approx(0.0)
    assert tools.drawdown_stop(_series(first_day_loss)).drawdown == pytest.approx(-0.0506)


def _series(values: list[float]) -> Any:
    import pandas as pd

    return pd.Series(values, index=pd.date_range("2026-01-02", periods=len(values), freq="B"))


def test_facility_code_imports_no_platform() -> None:
    for path in (ROOT / "facility").rglob("*.py"):
        assert not PLATFORM.search(path.read_text()), path


def test_access_has_the_groups_the_findings_name() -> None:
    import tomllib

    groups = tomllib.loads(ACCESS.read_text())["groups"]
    assert len(groups) == 10
    assert groups["pm-pod-03"]["datasets"][:2] == ["w_pod_03", "r_pod_03"]
    assert "risk" in groups


# ---- round 3b: the toolbox's netting against the fund's old netting ----------------------------


def test_net_books_matches_the_old_netting_on_the_funds_weights(estate: Path) -> None:
    from quant_toolbox.risk import net_books

    data = build_store(estate / "estate.sqlite").get("w_firm")
    frame = pd.DataFrame(data.columns, index=pd.to_datetime(data.index), dtype=float)
    row = frame.loc[pd.Timestamp(AS_OF)]
    books: dict[str, dict[str, float]] = {}
    for column, value in row.items():
        pod, _, name = str(column).partition("|")
        books.setdefault(pod, {})[name] = float(value)

    # The old netting, inline: a pandas add over the pods, and each pod's own absolute sum.
    old_net = pd.Series(0.0, index=sorted({n for b in books.values() for n in b}))
    old_sum_of_pods = 0.0
    for weights in books.values():
        held = pd.Series(weights, dtype=float)
        old_net = old_net.add(held, fill_value=0.0)
        old_sum_of_pods += float(held.abs().sum())
    old_gross = float(old_net.abs().sum())

    netted = net_books(books)
    assert netted.gross == pytest.approx(old_gross, abs=1e-9)
    assert netted.gross_of_books == pytest.approx(old_sum_of_pods, abs=1e-9)
    assert netted.offset == pytest.approx(old_sum_of_pods - old_gross, abs=1e-9)
    assert netted.net == pytest.approx(float(old_net.sum()), abs=1e-9)
    assert netted.offset > 0.0  # the firm nets some shared names on this day
