"""Record runs as they happen: the run, each tool call and its usage, and the audit trail."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from quant_agent_os import __version__
from quant_agent_os.runs.models import AuditEvent, RunKind, RunRecord, RunStatus, UsageEvent
from quant_agent_os.runs.redaction import redact, redact_error
from quant_agent_os.runs.store import RunStore, RunStoreError
from quant_agent_os.runs.studies import Ledger, recording_to
from quant_agent_os.runtime.approvals import Approval
from quant_agent_os.runtime.call import ToolCall
from quant_agent_os.runtime.executor import NOT_STARTED, ToolCallRecord, ToolExecutor
from quant_agent_os.tenancy import DEFAULT_TENANT

logger = logging.getLogger("quant_agent_os.runs")


class RunNotFoundError(LookupError):
    """Raised when a run id is not in the run store."""


class NotAwaitingApprovalError(RuntimeError):
    """Raised when approving or resuming a run that is not waiting for an approval."""


def outcome(records: list[ToolCallRecord]) -> RunStatus:
    """Return a run's status from its calls; a later call for the same input supersedes.

    A quota refusal of a call that was already waiting for an approval leaves it waiting: the
    call never started and its approval was not used (decision 0015).
    """
    statuses = {record.status for record in _latest(records).values()}
    if "approval_required" in statuses:
        return "awaiting_approval"
    return "completed" if statuses <= {"ok"} else "failed"


def _merged_versions(records: list[ToolCallRecord]) -> dict[str, str]:
    versions: dict[str, str] = {}
    for record in records:
        if record.status == "ok":
            versions.update(record.data_versions)
    return versions


class RunRecorder:
    """Write runs, tool calls, and audit events to a `RunStore`.

    Arguments and outputs are redacted (`redact`) before they are stored, and error messages
    lose the secrets they may quote (`redact_error`). Audit events carry
    only ids, hashes, and statuses. A store failure is logged and never fails the call: losing
    an answer the tool already produced would not make the record more complete.

    ``principal`` names the authenticated caller (for example an API key's principal) on the
    run and on every audit event, and ``tenant`` the caller's tenant (decision 0013); a recorder
    is cheap, so an HTTP server makes one per request.

    Every recorded call also gets a usage event (decision 0015), sized before redaction, with
    the toolset that ``toolsets`` (tool name to toolset) names for its tool.

    A call that needs an approval leaves its run ``awaiting_approval``. The operator grants it
    with `approve` and runs the waiting calls with `resume`, in the same run, so the approval's
    run id, tool, and input hash all match.
    """

    def __init__(
        self,
        store: RunStore,
        *,
        actor: str = "local",
        principal: str | None = None,
        tenant: str = DEFAULT_TENANT,
        toolsets: Mapping[str, str] | None = None,
    ) -> None:
        self.store = store
        self.actor = actor
        self.principal = principal
        self.tenant = tenant
        self.toolsets = toolsets or {}

    def ledger(self) -> Ledger:
        """Return this recorder's store, tenant, and principal, for the calls it records."""
        return Ledger(self.store, self.tenant, self.principal)

    def call(
        self, executor: ToolExecutor, step: ToolCall, *, study: str | None = None
    ) -> ToolCallRecord:
        """Execute ``step`` as a one-call run and record it.

        ``study`` tags the record with a study the operator's command runs for, such as a holdout,
        whose call cannot name the study in its own arguments.
        """
        run = self.start("call", step.tool, registry_digest=executor.registry.digest())
        with recording_to(self.ledger()):
            record = executor.execute(step, run_id=run.run_id)
        if study is not None:
            record = record.model_copy(update={"study": study})
        self.record_call(record)
        self.finish(
            run,
            outcome([record]),
            data_versions=record.data_versions,
            error=None if record.status == "ok" else record.error,
        )
        return record

    def approve(self, run_id: str, *, approved_by: str) -> list[Approval]:
        """Grant one single-use approval for each call the run is waiting on.

        Only an operator may call this; no tool or client can. Raises `RunNotFoundError` or
        `NotAwaitingApprovalError`.
        """
        stored = self.store.get_run(run_id)
        if stored is None:
            raise RunNotFoundError(f"No run {run_id} in the run store.")
        if stored.run.status != "awaiting_approval":
            raise NotAwaitingApprovalError(
                f"Run {run_id} is {stored.run.status}, not awaiting an approval."
            )
        approvals = [
            Approval(
                run_id=run_id,
                tool=record.tool,
                input_sha256=record.input_sha256 or "",
                approved_by=approved_by,
            )
            for record in _waiting(stored.calls)
        ]
        for approval in approvals:
            self.store.grant(approval)
            self._event(
                run_id,
                "approval.granted",
                approval.tool,
                {
                    "approval_id": approval.approval_id,
                    "input_sha256": approval.input_sha256,
                    "approved_by": approved_by,
                },
            )
        return approvals

    def resume(
        self, executor: ToolExecutor, run_id: str, steps: list[ToolCall] | None = None
    ) -> list[ToolCallRecord]:
        """Run the calls ``run_id`` is waiting on, in that run, and record how it ends.

        A call whose approval is missing records ``approval_required`` again, so resuming
        without `approve` changes nothing. Stored arguments are redacted, so a caller holding
        the original call passes it as ``steps``; the approval still binds its input hash.
        """
        stored = self.store.get_run(run_id)
        if stored is None:
            raise RunNotFoundError(f"No run {run_id} in the run store.")
        if stored.run.status != "awaiting_approval":
            raise NotAwaitingApprovalError(
                f"Run {run_id} is {stored.run.status}, not awaiting an approval."
            )
        waiting = steps or [
            ToolCall(tool=call.tool, arguments=call.arguments) for call in _waiting(stored.calls)
        ]
        with recording_to(self.ledger()):
            records = [executor.execute(step, run_id=run_id) for step in waiting]
        for record in records:
            self.record_call(record)
        history = [*stored.calls, *records]
        failed = [record.error for record in records if record.status not in ("ok",)]
        self.finish(
            stored.run,
            outcome(history),
            data_versions=_merged_versions(history),
            error=failed[0] if failed else None,
        )
        return records

    def start(
        self,
        kind: RunKind,
        goal: str,
        *,
        registry_digest: str,
        run_id: str | None = None,
    ) -> RunRecord:
        """Record that a run started and return it."""
        run = RunRecord(
            run_id=run_id or uuid.uuid4().hex,
            kind=kind,
            status="running",
            goal=goal,
            actor=self.actor,
            principal=self.principal,
            tenant=self.tenant,
            platform_version=__version__,
            registry_digest=registry_digest,
            started_at=datetime.now(UTC),
        )
        self._safely(self.store.save_run, run)
        self._event(run.run_id, "run.started", goal, {"kind": kind})
        return run

    def record_call(self, record: ToolCallRecord) -> None:
        """Record one tool call (redacted) with its usage event, and its audit event."""
        usage = UsageEvent.of(
            record,
            interface=self.actor,
            tenant=self.tenant,
            principal=self.principal,
            toolset=self.toolsets.get(record.tool),
        )
        stored = record.model_copy(
            update={
                "arguments": redact(record.arguments),
                "output": redact(record.output),
                "error": redact_error(record.error),
                "error_detail": redact_error(record.error_detail),
            }
        )
        self._safely(lambda call: self.store.add_call(call, usage), stored)
        self._event(
            record.run_id or "",
            "tool.called",
            record.tool,
            {
                "call_id": record.call_id,
                "status": record.status,
                "input_sha256": record.input_sha256,
                "duration_ms": record.duration_ms,
                "approval": record.approval,
                **({"refused": record.refused} if record.refused else {}),
            },
        )

    def finish(
        self,
        run: RunRecord,
        status: RunStatus,
        *,
        data_versions: dict[str, str] | None = None,
        error: str | None = None,
    ) -> RunRecord:
        """Record how the run ended and return the final record."""
        finished = run.model_copy(
            update={
                "status": status,
                "finished_at": None if status == "awaiting_approval" else datetime.now(UTC),
                "data_versions": data_versions or {},
                "error": error,
            }
        )
        self._safely(self.store.save_run, finished)
        event = "approval.required" if status == "awaiting_approval" else "run.finished"
        self._event(run.run_id, event, run.goal, {"status": status})
        return finished

    def _event(self, run_id: str, event: str, subject: str, details: dict[str, Any]) -> None:
        self._safely(
            self.store.append_event,
            AuditEvent(
                run_id=run_id,
                actor=self.actor,
                principal=self.principal,
                event=event,
                subject=subject,
                details=details,
            ),
        )

    @staticmethod
    def _safely(write: Any, item: Any) -> None:
        try:
            write(item)
        except RunStoreError as error:
            logger.warning("Run not fully recorded: %s", error)


def _latest(records: list[ToolCallRecord]) -> dict[tuple[str, str | None], ToolCallRecord]:
    """Return each call's latest attempt (same tool and input); a call refused before it
    started does not supersede an attempt that is waiting for an approval."""
    latest: dict[tuple[str, str | None], ToolCallRecord] = {}
    for record in records:
        key = (record.tool, record.input_sha256)
        earlier = latest.get(key)
        waiting = earlier is not None and earlier.status == "approval_required"
        if not (record.status in NOT_STARTED and waiting):
            latest[key] = record
    return latest


def _waiting(calls: list[ToolCallRecord]) -> list[ToolCallRecord]:
    """Return the calls whose latest attempt (same tool and input) needs an approval."""
    return [call for call in _latest(calls).values() if call.status == "approval_required"]
