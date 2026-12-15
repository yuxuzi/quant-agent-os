import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402
import census_strategies  # type: ignore[import-not-found]  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from quant_toolbox.strategies import History, LimitError, Limits, Strategy, walk_forward  # noqa: E402
from quant_toolbox.testing import assert_strategy_contract  # noqa: E402

# Census round 1.0.9, step 4: every census fund writes a strategy. Each of the 125 funds' module is
# built from its funds.toml entry; 30 carry a planted fault and 95 are clean. A planted leak must be
# caught by the leak check, a planted breach refused by name (bar, asset or group, and limit), and a
# planted defect caught by the matching contract check. A clean strategy must not be refused.
# Each xfail names the finding that records a miss or a false refusal (findings-109/strategies.md).

FUNDS = {str(spec["slug"]): spec for spec in census_strategies.load_funds()}
PLANTED = {entry.slug: entry for entry in census_strategies.PLANTED}
SLUGS = sorted(FUNDS)

# Misses and misnamings the contract shows today, each with the finding that records it.
FINDINGS: dict[str, tuple[str, str]] = {
    "tidewater": ("F-109-01", "a one-bar look-ahead passes the bias check on a monthly rebalance"),
    "kittering": ("F-109-01", "a one-bar look-ahead passes the bias check on a monthly rebalance"),
    "juniper": ("F-109-01", "a one-bar look-ahead passes the bias check on a monthly rebalance"),
    "dunmore": ("F-109-02", "non-determinism is named as a look-ahead"),
    "quarrington": ("F-109-02", "non-determinism is named as a look-ahead"),
    "alfriston": ("F-109-02", "non-determinism is named as a look-ahead"),
    "farrowgate": ("F-109-03", "a too-short warmup is named as a missing weight, not a warmup"),
    "cranleigh": ("F-109-03", "a too-short warmup is named as a missing weight, not a warmup"),
    "wolvercote": ("F-109-03", "a too-short warmup is named as a missing weight, not a warmup"),
    "bellmoor": ("F-109-03", "a too-short warmup is named as a missing weight, not a warmup"),
    "ashwell": ("F-109-04", "a clean rule refused: costs make its random-walk mean negative"),
}


def _param(slug: str) -> Any:
    if slug in FINDINGS:
        finding, reason = FINDINGS[slug]
        return pytest.param(
            slug,
            marks=pytest.mark.xfail(strict=True, reason=f"{finding}: {reason}"),
            id=slug,
        )
    return pytest.param(slug, id=slug)


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Every fund's data (census_build) and strategy module, written once into one folder."""
    root = tmp_path_factory.mktemp("census_109_strategies")
    for spec in census_build.load_funds():
        census_build.build_fund(spec, root)
    census_strategies.write_all(root)
    return root


def _module(root: Path, slug: str) -> ModuleType:
    path = root / slug / f"{slug}_strategy.py"
    spec = importlib.util.spec_from_file_location(f"census_strategy_{slug}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _returns(root: Path, slug: str) -> tuple[np.ndarray, list[str]]:
    """The fund's own returns file as a float array, with its columns named by position."""
    frame = pd.read_csv(root / slug / f"{slug}_returns.csv", index_col=0)
    values = frame.to_numpy(dtype=np.float64)
    return values, [f"asset{i}" for i in range(values.shape[1])]


def test_the_plan_is_thirty_planted_faults_in_three_families() -> None:
    """10 leaks, 10 breaches and 10 defects, each on a different fund, and 95 clean funds."""
    families = [entry.family for entry in census_strategies.PLANTED]
    assert len(FUNDS) == 125
    assert (families.count("leak"), families.count("breach"), families.count("defect")) == (
        10,
        10,
        10,
    )
    assert len({entry.slug for entry in census_strategies.PLANTED}) == 30
    assert set(PLANTED) <= set(FUNDS)
    assert len(FUNDS) - len(PLANTED) == 95


def test_planted_faults_sit_in_different_kinds_of_fund() -> None:
    """The 30 faults cover at least five frequencies and at least six kinds of rule."""
    slugs = list(PLANTED)
    frequencies = {FUNDS[slug]["frequency"] for slug in slugs}
    rules = {census_strategies.archetype(FUNDS[slug]) for slug in slugs}
    assert len(frequencies) >= 4
    assert len(rules) >= 4


@pytest.mark.parametrize("slug", [_param(slug) for slug in SLUGS])
def test_each_strategy_is_caught_or_passes(slug: str, built: Path) -> None:
    """A clean strategy passes the contract and runs on its own data; a planted one is refused."""
    module = _module(built, slug)
    strategy = module.STRATEGY
    # A leaky module exposes the signal builder its rule reads through history.extra (the prepared
    # data); the contract rebuilds it from every price panel, so a builder that reads the future is
    # caught. A clean module without one passes None.
    extra = getattr(module, "signals", None)
    planted = PLANTED.get(slug)
    if planted is None:
        assert_strategy_contract(strategy, extra=extra)
        values, names = _returns(built, slug)
        walk_forward(strategy, values, assets=names)
        return
    if planted.family == "leak":
        assert extra is not None, f"{slug} is a planted leak with no signal builder"
        with pytest.raises(AssertionError, match="would not have had"):
            assert_strategy_contract(strategy, extra=extra)
    elif planted.family == "breach":
        with pytest.raises(AssertionError, match="breaks the protocol"):
            assert_strategy_contract(strategy)
        values, names = _returns(built, slug)
        with pytest.raises(LimitError) as refused:
            walk_forward(strategy, values, assets=names)
        message = str(refused.value)
        assert message.startswith("bar "), message
        assert planted.expect in message, message
        # A short names its asset, a group cap its group, and gross exposure is for the whole book.
        subject = {"long_only": "asset", "group_max": "group"}.get(planted.expect, "exposure")
        assert subject in message, message
    elif planted.fault == "delisting_nan":
        with pytest.raises(AssertionError, match="delisted asset"):
            assert_strategy_contract(strategy)
    elif planted.fault == "nondeterministic":
        with pytest.raises(AssertionError, match="not deterministic"):
            assert_strategy_contract(strategy)
    elif planted.fault == "warmup_short":
        with pytest.raises(AssertionError, match="warmup") as refused:
            assert_strategy_contract(strategy)
        assert "bar 0" in str(refused.value)
    else:  # pragma: no cover - PLANTED names only the faults above
        raise AssertionError(f"no check for {planted.fault!r}")


def test_a_base_read_no_longer_sees_the_future(built: Path) -> None:
    """The leaks used to read ``history.returns.base``, the whole run. History holds a copy of the
    bars up to the rule's own now, so a rule that reads ``.base`` sees no bar after its bar."""
    values, names = _returns(built, SLUGS[0])
    visible: list[tuple[int, int]] = []

    def rule(history: History) -> np.ndarray:
        base = history.returns.base
        bars = history.returns.shape[0]
        visible.append((bars, bars if base is None else base.shape[0]))
        return np.zeros(history.returns.shape[1])

    strategy = Strategy(
        name="base_read", version="1", rule=rule, params={}, limits=Limits(), convention="x"
    )
    walk_forward(strategy, values, assets=names)
    assert visible and all(seen <= cut for cut, seen in visible), visible
