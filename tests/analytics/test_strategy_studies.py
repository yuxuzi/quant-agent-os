"""Strategies in studies (1.1 plan, step 5c; decision 0043): one candidate identity, and a firm's
strategy counted in a study beside the served backtest."""

from datetime import date
from typing import Any

import numpy as np
import pandas as pd
import pytest

from quant_agent_os.data import MemoryDatasetStore
from quant_agent_os.registration import FirmApp, Frame
from quant_agent_os.runs import (
    MemoryRunStore,
    RunRecorder,
    RunStore,
    StudyContract,
    StudyError,
    Window,
    spec_hash,
)
from quant_agent_os.runtime import CallSeries, ToolCall, ToolCallRecord, ToolExecutor
from quant_agent_os.tools import PermissionPolicy, ToolContractError, ToolRegistry
from quant_analytics.selection import candidate_hash, selection_report
from quant_analytics.selection import spec_hash as backtest_spec_hash
from quant_analytics.tools import analytics_tools
from quant_platform.studies import open_holdout, register_study
from quant_toolbox.strategies import Limits, Strategy, StrategyResult, walk_forward


def _rule(history: Any, *, tilt: float) -> np.ndarray:
    weights = np.full(len(history.assets), 1.0 / len(history.assets))
    weights[0] += tilt
    return weights / weights.sum()


def _strategy(version: str = "1.0.0", tilt: float = 0.0) -> Strategy:
    return Strategy(
        name="tilted",
        version=version,
        rule=_rule,
        params={"tilt": tilt},
        limits=Limits(),
        convention="equal weight, tilted to the first asset",
    )


def _record(tool: str, version: str, arguments: dict[str, Any], **series: Any) -> ToolCallRecord:
    noted = (
        CallSeries(dates=[], gross=[], turnover=[], cost_bps=0.0, periods_per_year=252, **series)
        if series
        else None
    )
    return ToolCallRecord.model_validate(
        {
            "tool": tool,
            "tool_version": version,
            "status": "ok",
            "arguments": arguments,
            "series": noted,
        }
    )


def test_the_core_hash_is_the_bytes_a_strategy_hashes() -> None:
    strategy = _strategy(tilt=0.25)

    assert spec_hash("tilted", "1.0.0", {"tilt": 0.25}) == strategy.spec_hash


def test_a_new_version_of_a_strategy_is_a_new_candidate() -> None:
    assert _strategy("1.0.0").spec_hash != _strategy("1.1.0").spec_hash


def test_a_served_backtest_is_named_by_its_tool_and_major_version() -> None:
    arguments = {"signal": {"dataset": "s"}, "quantiles": 5, "start": "2020-01-01", "cost_bps": 9}
    one = _record("run_backtest", "1.0.9", arguments)

    # The window and the costs are not the candidate; the params are.
    assert candidate_hash(one) == spec_hash(
        "run_backtest", "1", {"signal": {"dataset": "s"}, "quantiles": 5}
    )
    assert candidate_hash(one) == candidate_hash(_record("run_backtest", "1.1.0", arguments))
    assert candidate_hash(one) != candidate_hash(_record("run_backtest", "2.0.0", arguments))
    assert backtest_spec_hash("run_backtest", "1.0.9", arguments) == candidate_hash(one)


def test_a_firm_strategy_is_its_own_spec_hash_whatever_its_tool() -> None:
    strategy = _strategy()
    record = _record(
        "strategy_backtest", "1.0.0", {"strategy": "tilted"}, candidate=strategy.spec_hash
    )

    assert candidate_hash(record) == strategy.spec_hash


# A small market: 300 business days of 4 assets, a signal, and a dataset no study names.
DAYS = pd.bdate_range("2021-01-01", periods=300)
IN = Window(start=DAYS[0].date(), end=DAYS[199].date())
OUT = Window(start=DAYS[200].date(), end=DAYS[-1].date())
RNG = np.random.default_rng(5)
COLUMNS = ["A", "B", "C", "D"]
RETURNS = pd.DataFrame(0.0003 + 0.01 * RNG.standard_normal((300, 4)), DAYS, COLUMNS)
SIGNAL = pd.DataFrame(RNG.standard_normal((300, 4)), DAYS, COLUMNS)


def _datasets() -> MemoryDatasetStore:
    datasets = MemoryDatasetStore(units="decimal")
    datasets.put("rets", RETURNS)
    datasets.put("sig", SIGNAL)
    datasets.put("other", RETURNS * 2)
    return datasets


def _contract(**changes: Any) -> StudyContract:
    fields: dict[str, Any] = {
        "study": "s1",
        "signals": ["sig"],
        "returns": "rets",
        "in_sample": IN,
        "holdout": OUT,
        "cost_bps": 2.0,
        "gate": {"blocks": 4},
    }
    return StudyContract.model_validate({**fields, **changes})


def _store_app(version: str = "1.0.0", lag: int = 1) -> FirmApp:
    """A firm's store with one strategy, served the way the quant-strategies pack serves it."""

    def tilted_backtest(returns: pd.DataFrame, tilt: float = 0.0) -> StrategyResult:
        """Walk the tilted strategy forward over ``returns``."""
        strategy = _strategy(version, tilt)
        return walk_forward(
            strategy, returns.to_numpy(), dates=list(returns.index), cost_bps=5.0, lag=lag
        )

    app = FirmApp("store")
    app.expose(tilted_backtest, returns=Frame, convention="Walk-forward, linear costs")
    return app


def _executor(app: FirmApp | None = None) -> ToolExecutor:
    datasets = _datasets()
    specs = [*analytics_tools(datasets).specs(), *(app or _store_app()).tools(datasets)]
    return ToolExecutor(ToolRegistry(specs), PermissionPolicy())


def _window(study: str | None = "s1") -> dict[str, Any]:
    return {"study": study, "start": str(IN.start), "end": str(IN.end)} if study else {}


def _firm(store: RunStore, executor: ToolExecutor, study: str | None = "s1", **changes: Any):
    arguments = {"returns": {"dataset": "rets"}, **_window(study), **changes}
    return RunRecorder(store).call(executor, ToolCall(tool="tilted_backtest", arguments=arguments))


def _served(store: RunStore, executor: ToolExecutor, study: str | None = "s1") -> ToolCallRecord:
    arguments = {
        "signal": {"dataset": "sig"},
        "returns": {"dataset": "rets"},
        "cost_bps": 2.0,
        "quantiles": 2,
        **_window(study),
    }
    return RunRecorder(store).call(executor, ToolCall(tool="run_backtest", arguments=arguments))


def test_a_store_strategy_and_a_served_backtest_count_in_one_n() -> None:
    store, executor = MemoryRunStore(), _executor()
    study = register_study(store, _contract())
    firm = _firm(store, executor)
    served = _served(store, executor)

    assert firm.status == "ok", firm.error
    assert served.status == "ok", served.error
    report = selection_report(study, store)
    assert report.trials.n == 2 and report.trials.with_series == 2
    by_hash = {candidate.candidate: candidate for candidate in report.candidates}
    assert by_hash[_strategy().spec_hash].signal == "tilted 1.0.0"
    assert by_hash[candidate_hash(served)].signal == "sig"


def test_the_same_strategy_at_a_new_version_is_a_new_candidate() -> None:
    store = MemoryRunStore()
    study = register_study(store, _contract())
    _firm(store, _executor(_store_app("1.0.0")))
    _firm(store, _executor(_store_app("1.0.0")))  # a repeat is the same candidate
    assert selection_report(study, store).trials.n == 1

    _firm(store, _executor(_store_app("1.1.0")))
    assert selection_report(study, store).trials.n == 2


def test_the_client_sees_a_summary_and_the_ledger_keeps_the_series() -> None:
    store = MemoryRunStore()
    register_study(store, _contract())
    record = _firm(store, _executor(), tilt=0.1)

    output = record.output or {}
    assert output["spec_hash"] == _strategy(tilt=0.1).spec_hash
    assert output["noted"] is True and output["study"] == "s1"
    assert output["last_date"] <= str(IN.end)
    assert not {"backtest", "gross", "net", "turnover", "dates"} & set(output)
    assert record.series is not None and record.series.candidate == output["spec_hash"]
    assert record.series.dates[-1] <= IN.end
    assert [read.dataset for read in record.reads] == ["rets"]
    assert record.reads[0].last is not None and record.reads[0].last <= IN.end


@pytest.mark.parametrize(
    ("changes", "message", "failed"),
    [
        ({"end": str(OUT.end)}, "outside it", 1),
        ({"returns": {"dataset": "other"}}, "trades the returns 'rets'", 1),
        ({"start": None}, "states start and end", 1),
        ({"study": "nope"}, "No study 'nope'", 0),  # a trial of no study this one counts
    ],
)
def test_a_tagged_store_call_outside_its_contract_fails_beside_n(
    changes: dict[str, Any], message: str, failed: int
) -> None:
    store = MemoryRunStore()
    study = register_study(store, _contract())
    record = _firm(store, _executor(), **changes)

    assert record.status == "error" and message in (record.error or "")
    trials = selection_report(study, store).trials
    assert (trials.n, trials.failed_calls) == (0, failed)


def test_a_store_strategy_that_trades_sooner_than_the_contract_allows_is_refused() -> None:
    store = MemoryRunStore()
    study = register_study(store, _contract(min_lag=2))
    record = _firm(store, _executor(_store_app(lag=1)))

    assert record.status == "error" and "at least 2 bar(s)" in (record.error or "")
    assert selection_report(study, store).trials.failed_calls == 1
    assert _firm(store, _executor(_store_app(lag=2))).status == "ok"


def test_an_untagged_store_call_on_the_studys_returns_still_counts() -> None:
    store = MemoryRunStore()
    study = register_study(store, _contract())
    record = _firm(store, _executor(), study=None)

    assert record.status == "ok" and record.study is None
    assert selection_report(study, store).trials.n == 1


def test_the_holdout_command_refuses_a_firms_candidate() -> None:
    store = MemoryRunStore()
    register_study(store, _contract())
    _firm(store, _executor())

    with pytest.raises(StudyError, match="a firm's strategy"):
        open_holdout(store, _datasets(), "s1", _strategy().spec_hash[:12], opened_by="me")
    assert store.get_receipt("s1") is None  # nothing was spent


def test_a_firm_tool_notes_what_it_read_even_when_it_is_not_a_strategy() -> None:
    def mean_return(returns: pd.DataFrame) -> float:
        """The mean return of every asset and bar."""
        return float(returns.to_numpy().mean())

    app = FirmApp("plain")
    app.expose(mean_return, returns=Frame)
    executor = ToolExecutor(ToolRegistry(app.tools(_datasets())), PermissionPolicy())
    record = RunRecorder(MemoryRunStore()).call(
        executor, ToolCall(tool="mean_return", arguments={"returns": {"dataset": "rets"}})
    )

    assert record.status == "ok", record.error
    assert [(read.dataset, read.first, read.last) for read in record.reads] == [
        ("rets", DAYS[0].date(), DAYS[-1].date())
    ]
    assert "study" not in (record.output or {})


def test_a_strategy_tool_that_names_a_platform_input_is_refused_at_registration() -> None:
    def clashing(returns: pd.DataFrame, start: date | None = None) -> StrategyResult:
        """A strategy backtest with its own start."""
        raise NotImplementedError

    with pytest.raises(ToolContractError, match="rename its parameter start"):
        FirmApp("bad").expose(clashing, returns=Frame)


def test_a_strategy_tool_must_read_its_returns_by_reference() -> None:
    def inline(returns: list[float]) -> StrategyResult:
        """A strategy backtest on values."""
        raise NotImplementedError

    with pytest.raises(ToolContractError, match="returns=Frame"):
        FirmApp("bad").expose(inline)
