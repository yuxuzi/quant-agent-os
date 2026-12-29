"""The census funds' 1.1 adoption: a study at a fund, run as a client and its user would run it.

`StudyBench` serves one built fund folder (with the research files of ``census_research.py``)
through a `DirectoryDatasetStore`, records every call in a run store as a recorded server does,
and offers the steps of loop 2 of the 1.1 plan: the user registers a contract (``register``), the
client searches (``backtest``, ``signal``), the gate decides (``report``), and the user opens the
holdout once (``holdout``). The in-sample window is the first ``in_sample_share`` of the fund's
dates; the holdout is the rest.

Each scenario test in ``tests/mock_funds/test_census_11_*.py`` drives a bench and asserts on the
records and the report, as a client would see them.
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from census_build import FundSpec, build_fund  # noqa: E402
from census_research import write_candidates  # noqa: E402

from quant_agent_os.data import DirectoryDatasetStore, write_units  # noqa: E402
from quant_agent_os.runs import (  # noqa: E402
    MemoryRunStore,
    RunRecorder,
    RunStore,
    Study,
    StudyContract,
    Window,
)
from quant_agent_os.runtime import ToolCall, ToolCallRecord, ToolExecutor  # noqa: E402
from quant_agent_os.tenancy import DEFAULT_TENANT  # noqa: E402
from quant_agent_os.tools import PermissionPolicy, ToolRegistry  # noqa: E402
from quant_analytics.selection import SelectionReport, candidate_hash, selection_report  # noqa: E402
from quant_platform import compose  # noqa: E402
from quant_platform.studies import HoldoutResult, open_holdout, register_study  # noqa: E402


class StudyBench:
    """One census fund, its research files, a run store, and the study loop over them."""

    def __init__(
        self,
        spec: FundSpec,
        root: Path,
        *,
        runs: RunStore | None = None,
        in_sample_share: float = 0.75,
        strength: float = 0.4,
        noise: int = 4,
    ) -> None:
        self.spec = spec
        self.folder = root / spec.slug
        if not (self.folder / f"{spec.slug}_returns.csv").exists():
            build_fund(spec, root)
        self.answers = write_candidates(self.folder, spec.slug, strength=strength, noise=noise)
        write_units(self.folder, "decimal")  # its returns are decimals, declared (decision 0047)
        self.datasets = DirectoryDatasetStore(self.folder)
        catalog = compose(policy=PermissionPolicy(), datasets=self.datasets)
        self.executor = ToolExecutor(ToolRegistry(catalog.tools), catalog.policy)
        self.runs: RunStore = runs if runs is not None else MemoryRunStore()
        self.returns = f"{spec.slug}_returns"
        dates = [dt.date.fromisoformat(day) for day in self.datasets.get(self.returns).index or []]
        cut = int(len(dates) * in_sample_share)
        self.dates = dates
        self.in_sample = Window(start=dates[0], end=dates[cut - 1])
        self.holdout_window = Window(start=dates[cut], end=dates[-1])
        self._recorders: dict[tuple[str | None, str], RunRecorder] = {}

    @property
    def planted(self) -> str:
        """The candidate with a real edge."""
        return str(self.answers["planted"])

    @property
    def noise(self) -> list[str]:
        """The candidates with none."""
        return list(self.answers["noise"])

    @property
    def leak(self) -> str:
        """The look-ahead candidate."""
        return str(self.answers["leak"])

    def recorder(self, principal: str | None = None, tenant: str = DEFAULT_TENANT) -> RunRecorder:
        """The recorder of one caller, as a recorded server keeps one per session."""
        key = (principal, tenant)
        if key not in self._recorders:
            self._recorders[key] = RunRecorder(self.runs, principal=principal, tenant=tenant)
        return self._recorders[key]

    def contract(self, study: str = "s1", **changes: Any) -> StudyContract:
        """A contract over this fund's candidates; ``changes`` override any field."""
        fields: dict[str, Any] = {
            "study": study,
            "signals": [self.planted, *self.noise, self.leak],
            "returns": self.returns,
            "in_sample": self.in_sample,
            "holdout": self.holdout_window,
            "cost_bps": 5.0,
            "gate": {"blocks": 8},
        }
        return StudyContract.model_validate({**fields, **changes})

    def register(
        self,
        study: str = "s1",
        *,
        principal: str | None = None,
        tenant: str = DEFAULT_TENANT,
        **changes: Any,
    ) -> Study:
        """The user's `qaos study new`, with the contract ``contract(study, **changes)``."""
        return register_study(
            self.runs, self.contract(study, **changes), tenant=tenant, principal=principal
        )

    def call(
        self,
        tool: str,
        *,
        principal: str | None = None,
        tenant: str = DEFAULT_TENANT,
        trace_id: str | None = None,
        recorded: bool = True,
        **arguments: Any,
    ) -> ToolCallRecord:
        """One client call, recorded unless ``recorded`` is False."""
        step = ToolCall(tool=tool, arguments=arguments, trace_id=trace_id)
        if not recorded:
            return self.executor.execute(step)
        return self.recorder(principal, tenant).call(self.executor, step)

    def _window(self, study: str | None, window: Window | None) -> dict[str, str]:
        if window is None and study is not None:
            window = self.in_sample
        return {} if window is None else {"start": str(window.start), "end": str(window.end)}

    def backtest(
        self,
        signal: str,
        *,
        study: str | None = "s1",
        window: Window | None = None,
        **changes: Any,
    ) -> ToolCallRecord:
        """`run_backtest` of ``signal`` on the fund's returns; tagged and in-sample by default.

        ``principal``, ``tenant``, ``trace_id``, and ``recorded`` pass through to `call`; any
        other keyword overrides a tool argument (``lag``, ``cost_bps``, ``quantiles``, ...).
        """
        passthrough = {
            key: changes.pop(key)
            for key in ("principal", "tenant", "trace_id", "recorded")
            if key in changes
        }
        arguments: dict[str, Any] = {
            "signal": {"dataset": signal},
            "returns": {"dataset": self.returns},
            "cost_bps": 5.0,
            "weighting": "long_short",
            "quantiles": 4,
            "lag": 1,
            **({"study": study} if study else {}),
            **self._window(study, window),
        }
        return self.call("run_backtest", **passthrough, **{**arguments, **changes})

    def signal(
        self,
        signal: str,
        *,
        study: str | None = "s1",
        window: Window | None = None,
        **changes: Any,
    ) -> ToolCallRecord:
        """`analyze_signal` of ``signal``; tagged and in-sample by default, as `backtest`."""
        passthrough = {
            key: changes.pop(key)
            for key in ("principal", "tenant", "trace_id", "recorded")
            if key in changes
        }
        arguments: dict[str, Any] = {
            "signal": {"dataset": signal},
            "returns": {"dataset": self.returns},
            **({"study": study} if study else {}),
            **self._window(study, window),
        }
        return self.call("analyze_signal", **passthrough, **{**arguments, **changes})

    def report(self, study: str = "s1", tenant: str = DEFAULT_TENANT) -> SelectionReport:
        """The gate's report for ``study``, counted from the run store."""
        found = self.runs.get_study(study, tenant=tenant)
        if found is None:
            raise LookupError(f"No study {study!r} in tenant {tenant!r}.")
        return selection_report(found, self.runs)

    def holdout(
        self, candidate: str | ToolCallRecord, study: str = "s1", opened_by: str = "pm"
    ) -> HoldoutResult:
        """The user's `qaos study holdout`: spend ``study``'s holdout on ``candidate`` once."""
        if isinstance(candidate, ToolCallRecord):
            candidate = candidate_hash(candidate)
        return open_holdout(self.runs, self.datasets, study, candidate, opened_by=opened_by)


__all__ = ["StudyBench", "candidate_hash"]
