"""Studies as commands the user runs (decision 0041): register a contract, and open its holdout.

These are the one-use or contract-setting steps, so they are commands, never tools: a client drafts
the contract, and only the user's command makes it count. `open_holdout` writes the receipt before
reading any holdout data, so a failure, even a crash, still spends the holdout.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel

from quant_agent_os.data import DatasetStore
from quant_agent_os.runs import (
    AuditEvent,
    HoldoutReceipt,
    RunRecorder,
    RunStore,
    Study,
    StudyContract,
    StudyError,
)
from quant_agent_os.runtime import ToolCall, ToolExecutor
from quant_agent_os.tenancy import DEFAULT_TENANT
from quant_agent_os.tools import PermissionPolicy
from quant_analytics.selection import NOT_ADVICE, NOT_THE_CANDIDATE, candidate_hash
from quant_analytics.tools import analytics_tools


class HoldoutResult(BaseModel):
    """The one run of a candidate on its study's holdout."""

    receipt: HoldoutReceipt
    call_id: str
    status: str
    error: str | None = None
    sharpe_ratio: float | None = None
    probabilistic_sharpe_ratio: float | None = None
    annualized_return: float | None = None
    bars: int | None = None
    statement: str


def register_study(
    store: RunStore,
    contract: StudyContract,
    *,
    tenant: str = DEFAULT_TENANT,
    principal: str | None = None,
    actor: str = "cli",
) -> Study:
    """Register ``contract`` in ``store`` and record it; the same contract again is a no-op.

    ``principal`` is whose untagged calls count on a team server; without one, every matching
    call in the store counts. Raises `StudyError` when the id names a different contract.
    """
    study = store.save_study(
        Study(contract=contract, sha256=contract.sha256(), tenant=tenant, principal=principal)
    )
    store.append_event(
        AuditEvent(
            run_id="",
            actor=actor,
            principal=principal,
            event="study.registered",
            subject=study.study_id,
            details={"sha256": study.sha256, "tenant": tenant},
        )
    )
    return study


def _candidate(store: RunStore, study: Study, candidate: str) -> tuple[str, dict[str, Any]]:
    """Return the full spec hash and the arguments of the study's backtest ``candidate``."""
    calls = store.list_calls(datetime.min.replace(tzinfo=UTC), datetime.max.replace(tzinfo=UTC))
    firm = {
        candidate_hash(record)
        for record in calls
        if record.study == study.study_id
        and record.series is not None
        and record.series.candidate is not None
        and record.series.candidate.startswith(candidate)
    }
    if firm:
        raise StudyError(
            f"Candidate {candidate} is a firm's strategy, served by the firm's own server; "
            "`qaos study holdout` runs only run_backtest candidates in this version. Run the "
            "strategy once over the holdout window through the firm's tool instead, and record "
            "that you did."
        )
    matches = [
        record
        for record in calls
        if record.tool == "run_backtest"
        and record.status == "ok"
        and record.study == study.study_id
        and candidate_hash(record).startswith(candidate)
    ]
    hashes = {candidate_hash(record) for record in matches}
    if not matches:
        failed = [
            record
            for record in calls
            if record.tool == "run_backtest"
            and record.status != "ok"
            and record.study == study.study_id
        ]
        if failed:
            raise StudyError(
                f"No backtest tagged with study '{study.study_id}' succeeded, so it has no "
                f"candidate to open the holdout on; {len(failed)} failed, the first with: "
                f"{failed[0].error}"
            )
        raise StudyError(
            f"No successful backtest tagged with study '{study.study_id}' has candidate "
            f"{candidate}; take a hash from its selection_report."
        )
    if len(hashes) > 1:
        raise StudyError(
            f"Candidate {candidate} matches {len(hashes)} candidates; give more of it."
        )
    chosen = matches[-1]
    arguments = {k: v for k, v in chosen.arguments.items() if k not in NOT_THE_CANDIDATE}
    return candidate_hash(chosen), arguments


def open_holdout(
    store: RunStore,
    datasets: DatasetStore,
    study_id: str,
    candidate: str,
    *,
    opened_by: str,
    tenant: str = DEFAULT_TENANT,
    policy: PermissionPolicy | None = None,
) -> HoldoutResult:
    """Spend study ``study_id``'s holdout on ``candidate``, run it once, and record the result.

    The receipt is written first; a holdout already spent, or a failure after the receipt, is not
    run again. Raises `StudyError` for an unknown study or candidate, or a spent holdout.
    """
    study = store.get_study(study_id, tenant=tenant)
    if study is None:
        raise StudyError(f"No study '{study_id}' is registered in this run store.")
    full, arguments = _candidate(store, study, candidate)
    receipt = HoldoutReceipt(
        study=study_id,
        tenant=tenant,
        contract_sha256=study.sha256,
        candidate=full,
        opened_by=opened_by,
    )
    spent = store.spend_holdout(receipt)
    if spent is not None:
        raise StudyError(
            f"The holdout of study '{study_id}' was spent on "
            f"{spent.opened_at:%Y-%m-%d %H:%M} UTC by {spent.opened_by}, "
            f"on candidate {spent.candidate[:12]}. It opens once."
        )
    store.append_event(
        AuditEvent(
            run_id="",
            actor="cli",
            principal=opened_by,
            event="study.holdout.opened",
            subject=study_id,
            details={"candidate": full, "sha256": study.sha256},
        )
    )
    contract = study.contract
    executor = ToolExecutor(analytics_tools(datasets), policy or PermissionPolicy())
    recorder = RunRecorder(store, actor="cli", principal=opened_by, tenant=tenant)
    step = ToolCall(
        tool="run_backtest",
        arguments={
            **arguments,
            "cost_bps": contract.cost_bps,
            "start": contract.holdout.start.isoformat(),
            "end": contract.holdout.end.isoformat(),
        },
        trace_id=f"holdout:{study_id}",
    )
    record = recorder.call(executor, step, study=study_id)
    output = record.output or {}
    summary = output.get("summary") or {}
    inference = output.get("sharpe_inference") or {}
    result = HoldoutResult(
        receipt=receipt,
        call_id=record.call_id,
        status=record.status,
        error=record.error,
        sharpe_ratio=summary.get("sharpe_ratio"),
        probabilistic_sharpe_ratio=inference.get("probabilistic_sharpe_ratio"),
        annualized_return=summary.get("annualized_return"),
        bars=summary.get("bars"),
        statement=_statement(study_id, record.status, summary),
    )
    store.append_event(
        AuditEvent(
            run_id=record.run_id or "",
            actor="cli",
            principal=opened_by,
            event="study.holdout.result",
            subject=study_id,
            details={
                "candidate": full,
                "status": record.status,
                "call_id": record.call_id,
                "sharpe_ratio": result.sharpe_ratio,
                "bars": result.bars,
            },
        )
    )
    return result


def _statement(study_id: str, status: str, summary: dict[str, Any]) -> str:
    if status != "ok":
        return f"The holdout of study '{study_id}' is spent; its one run failed. {NOT_ADVICE}"
    sharpe = summary.get("sharpe_ratio")
    shown = f"{sharpe:.2f}" if isinstance(sharpe, int | float) else "undefined"
    return (
        f"On the holdout of study '{study_id}' ({summary.get('first_date')} to "
        f"{summary.get('last_date')}, {summary.get('bars')} bars), the candidate's simulated "
        f"Sharpe ratio is {shown}, net of the contract's costs. {NOT_ADVICE}"
    )
