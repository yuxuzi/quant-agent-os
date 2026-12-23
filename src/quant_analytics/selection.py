"""A study's selection report and gate (decision 0041), counted from the records, not the model.

The report reads the run store a call is recorded in. It counts every backtest or signal call
tagged with the study, and every untagged one on the study's signals and returns, as trials; it
rebuilds each candidate's net returns from the per-bar series the ledger keeps, at the contract's
costs and at a multiple of them (gross less turnover times the rate: exact at the rate the run used,
and first order at another, since costs paid from the book move its later trades a little); and it
applies the contract's gate, a conjunction of named
checks. A ranking only chooses among the candidates that pass.

Assumptions, each a check the gate names:
- Trials are distinct candidates by canonical spec hash, so a parameter sweep counts each point:
  correlated trials make the deflated Sharpe ratio err strict.
- One candidate (N = 1) is a pre-registered hypothesis: the probabilistic Sharpe ratio against
  the contract's benchmark. Two or more: the deflated Sharpe ratio at N and V, and the
  probability of backtest overfitting by CSCV on the candidates' shared in-sample bars.
- DSR and PBO measure selection among trials. They do not detect leakage, which the study's
  windows and minimum lag stop by structure, for calls through this server.
- Claims are scoped to what this server sees: calls made through it, in this run store.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, Field

from quant_agent_os.evidence import Evidence
from quant_agent_os.runs import HoldoutReceipt, RunRecord, RunStore, Study
from quant_agent_os.runs import spec_hash as core_spec_hash
from quant_agent_os.runtime import CallSeries, ToolCallRecord
from quant_toolbox.performance import (
    deflated_sharpe_ratio,
    minimum_track_record,
    probabilistic_sharpe_ratio,
    probability_of_backtest_overfitting,
)
from quant_toolbox.research import TRADE_LAG

TRIAL_TOOLS = ("run_backtest", "analyze_signal")
# Inputs that change what is read or how it is reported, not which strategy is tried.
NOT_THE_CANDIDATE = frozenset(
    {"study", "start", "end", "cost_bps", "periods_per_year", "risk_free", "benchmark"}
)
SHOWN = 20
"""The most candidates and call ids a report lists; the counts are always complete."""
SMOOTHED = 0.4
"""Lag-1 autocorrelation of net returns above which a candidate is warned about (finding C-1)."""
DATA_WARNINGS = ("look like percentages", "look like levels")
"""A call's warnings that say its returns are not fractions: its candidate fails (finding D-12)."""
NOT_ADVICE = "A study's report is research on simulated returns, not a recommendation to trade."


class Trials(BaseModel):
    """How the trials were counted. ``n`` is what the statistics use."""

    n: int = Field(description="Distinct candidates, by spec hash, that returned a result")
    with_series: int = Field(description="Candidates with a backtest series in the ledger")
    signal_studies: int = Field(description="Candidates tried only as a signal study")
    raw_calls: int = Field(description="Every call counted, repeats included")
    tagged_calls: int
    failed_calls: int = Field(description="Counted calls that failed; outside n")
    unattributed: list[str] = Field(
        default_factory=list, description="Calls whose data or window cannot be recovered"
    )
    lower_bound: bool = Field(description="True when n may undercount the trials")
    reasons: list[str] = Field(default_factory=list)


class Candidate(BaseModel):
    """One candidate's statistics at the contract's costs, and its gate checks."""

    candidate: str = Field(description="Canonical spec hash")
    signal: str = Field(description="The signal it trades, or a firm's strategy and its version")
    arguments: dict[str, Any] = Field(description="Its last call's arguments")
    bars: int
    first_date: date
    last_date: date
    sharpe_ratio: float | None = Field(description="Annual, net at the contract's costs")
    statistic: Literal["psr", "dsr"]
    confidence: float | None = Field(description="PSR at N = 1, DSR at N >= 2")
    mean_net: float
    mean_net_at_multiple: float
    autocorrelation: float | None = Field(
        default=None, description="Lag-1 autocorrelation of the net returns"
    )
    checks: dict[str, bool]
    passed: bool
    warnings: list[str] = Field(
        default_factory=list,
        description="Its calls' own warnings, and what the report noticed about them",
    )


class Holdout(BaseModel):
    """The holdout's state, and what this run store shows about reads of its window."""

    window: tuple[date, date]
    spent: bool
    receipt: HoldoutReceipt | None = None
    reads_before_receipt: list[str] = Field(
        default_factory=list, description="Calls that read the holdout window first"
    )
    records_checked: int
    statement: str


class SelectionReport(BaseModel):
    """A study's trials, statistics, gate, and holdout, counted from the run store."""

    study: str
    contract_sha256: str
    hypothesis: str
    gate: Literal["pass", "fail"]
    selected: str | None = Field(description="The best passing candidate by Sharpe ratio")
    failed_checks: list[str] = Field(description="Study-wide checks that failed")
    trials: Trials
    sharpe_variance: float | None = Field(description="V: variance of annual Sharpe ratios")
    pbo: float | None
    pbo_note: str
    candidates: list[Candidate]
    holdout: Holdout
    years_needed: float | None = Field(
        description="Years of data the best candidate's Sharpe ratio needs to pass at this bar"
    )
    gate_bars: dict[str, float]
    related_studies: list[str] = Field(
        default_factory=list,
        description="Other studies on the same signals and returns, with their tagged calls",
    )
    scope: str
    operator_statement: str | None
    statements: list[str]
    evidence: list[Evidence] = Field(default_factory=list)


def spec_hash(tool: str, tool_version: str | None, arguments: dict[str, Any]) -> str:
    """Return the spec hash of the built-in strategy a ``tool`` call with ``arguments`` tries.

    The served tool is a strategy named by the tool, versioned by the tool's major version (a
    minor upgrade mid-study keeps a candidate), with its arguments less `NOT_THE_CANDIDATE` as its
    params: the identity a firm's `Strategy.spec_hash` has (decision 0043).
    """
    major = (tool_version or "").split(".", 1)[0]
    params = {k: v for k, v in arguments.items() if k not in NOT_THE_CANDIDATE}
    return core_spec_hash(tool, major, params)


def candidate_hash(record: ToolCallRecord) -> str:
    """Return the spec hash of the strategy ``record`` tried: a firm's own, or the served tool's."""
    if record.series is not None and record.series.candidate is not None:
        return record.series.candidate
    return spec_hash(record.tool, record.tool_version, record.arguments)


def _dataset(arguments: dict[str, Any], name: str) -> str | None:
    value = arguments.get(name)
    return value.get("dataset") if isinstance(value, dict) else None


def _firm(record: ToolCallRecord) -> bool:
    """Whether ``record`` is a firm's strategy backtest: its series names its own candidate."""
    return record.series is not None and record.series.candidate is not None


def _counted(study: Study, record: ToolCallRecord, run: RunRecord | None) -> bool:
    """Whether ``record`` is a trial of ``study``: tagged, or untagged on its data.

    A served backtest or signal study is a trial by its tool. A firm's tool is one by its noted
    series, or, when it failed, by its tag and window: only a trial states a study with a window.
    """
    window = "start" in record.arguments and "end" in record.arguments
    if record.tool not in TRIAL_TOOLS and not _firm(record) and not window:
        return False
    tenant = run.tenant if run else None
    if record.study is not None:
        return record.study == study.study_id and tenant in (None, study.tenant)
    contract = study.contract
    if _firm(record):
        if not any(read.dataset == contract.returns for read in record.reads):
            return False
    elif record.tool not in TRIAL_TOOLS:
        return False  # an untagged firm call that noted nothing is not known to be a trial
    elif (
        _dataset(record.arguments, "signal") not in contract.signals
        or _dataset(record.arguments, "returns") != contract.returns
    ):
        return False
    if run is None:
        return True  # its caller cannot be checked, so it counts: more trials, never fewer
    if run.tenant != study.tenant:
        return False
    # On a team server, an untagged call counts when it comes from the study's principal. On
    # stdio there is no bound caller, so every matching call in the store counts.
    return study.principal is None or run.principal in (None, study.principal)


def _sharpe(values: np.ndarray, periods_per_year: int) -> float | None:
    spread = float(values.std(ddof=1)) if values.size > 1 else 0.0
    if not math.isfinite(spread) or spread <= 0.0:
        return None
    return float(values.mean() / spread * math.sqrt(periods_per_year))


def _defined(value: float) -> float | None:
    return value if math.isfinite(value) else None


def _in_window(series: CallSeries, start: date, end: date) -> CallSeries:
    keep = [i for i, day in enumerate(series.dates) if start <= day <= end]
    return series.model_copy(
        update={
            "dates": [series.dates[i] for i in keep],
            "gross": [series.gross[i] for i in keep],
            "turnover": [series.turnover[i] for i in keep],
        }
    )


def _holdout(
    study: Study, records: list[ToolCallRecord], receipt: HoldoutReceipt | None
) -> Holdout:
    contract = study.contract
    window = contract.holdout
    watched = {contract.returns, *contract.signals}
    cutoff: datetime | None = receipt.opened_at if receipt else None
    early = [
        record.call_id
        for record in records
        if (cutoff is None or record.started_at < cutoff)
        and any(
            read.dataset in watched
            and read.first is not None
            and read.last is not None
            and window.overlaps(read.first, read.last)
            for read in record.reads
        )
    ]
    route = (
        f"checked from {len(records)} records in this run store: a shell command, another MCP "
        "server, or a local file would not appear in them"
    )
    if early:
        statement = (
            f"{len(early)} calls through this server read the holdout window "
            f"{'before the receipt' if receipt else 'before it was opened'} ({route})."
        )
    else:
        statement = (
            "No call through this server read the holdout window "
            f"{'before the receipt' if receipt else 'so far'} ({route})."
        )
    return Holdout(
        window=(window.start, window.end),
        spent=receipt is not None,
        receipt=receipt,
        reads_before_receipt=early[:SHOWN],
        records_checked=len(records),
        statement=statement,
    )


def selection_report(study: Study, store: RunStore) -> SelectionReport:
    """Return ``study``'s selection report, counted from the records in ``store``."""
    contract = study.contract
    gate = contract.gate
    every = store.list_calls(datetime.min.replace(tzinfo=UTC), _far())
    runs: dict[str, RunRecord | None] = {}

    def run_of(record: ToolCallRecord) -> RunRecord | None:
        key = record.run_id or ""
        if key not in runs:
            stored = store.get_run(key) if key else None
            runs[key] = stored.run if stored else None
        return runs[key]

    # The holdout's own run, named by the audit trail the command wrote, is not a trial.
    holdout_runs = {
        str(event.details.get("call_id"))
        for event in store.list_events(study.registered_at, _far())
        if event.event == "study.holdout.result" and event.subject == study.study_id
    }
    counted = [
        record
        for record in every
        if record.call_id not in holdout_runs and _counted(study, record, run_of(record))
    ]
    failed = [record for record in counted if record.status != "ok"]
    succeeded = [record for record in counted if record.status == "ok"]
    unattributed: list[str] = []
    latest: dict[str, ToolCallRecord] = {}
    fingerprints: dict[str, dict[str, set[str]]] = {}
    for record in succeeded:
        named = (
            {contract.returns, *contract.signals}
            if _firm(record)
            else {_dataset(record.arguments, "signal"), _dataset(record.arguments, "returns")}
        )
        dated = [read for read in record.reads if read.dataset in named]
        if not dated or any(read.first is None or read.last is None for read in dated):
            unattributed.append(record.call_id)
            continue
        if record.tool == "run_backtest" and record.series is None:
            unattributed.append(record.call_id)
            continue
        latest[candidate_hash(record)] = record
        versions = fingerprints.setdefault(candidate_hash(record), {})
        for read in dated:
            versions.setdefault(read.dataset, set()).add(read.fingerprint)
    reasons: list[str] = []
    if unattributed:
        reasons.append(
            f"{len(unattributed)} calls on the study's data have no dataset or date window in "
            "their records, so the trial count is a lower bound."
        )
    pruned = [
        event
        for event in store.list_events(study.registered_at, _far())
        if event.event == "runs.pruned"
    ]
    if pruned:
        reasons.append(
            f"Runs were pruned from this store after the study was registered (before "
            f"{pruned[-1].subject}), so calls may be missing and the trial count is a lower bound."
        )
    first_record = min((record.started_at for record in every), default=None)
    trials = Trials(
        n=len(latest),
        with_series=sum(1 for record in latest.values() if record.series is not None),
        signal_studies=sum(1 for record in latest.values() if record.tool == "analyze_signal"),
        raw_calls=len(counted),
        tagged_calls=sum(1 for record in counted if record.study == study.study_id),
        failed_calls=len(failed),
        unattributed=unattributed[:SHOWN],
        lower_bound=bool(reasons),
        reasons=reasons,
    )

    window = contract.in_sample
    nets: dict[str, CallSeries] = {}
    for key, record in latest.items():
        if record.series is None:
            continue
        clipped = _in_window(record.series, window.start, window.end)
        if len(clipped.dates) >= 3:
            nets[key] = clipped
    sharpes = {
        key: _sharpe(np.asarray(series.net(contract.cost_bps)), series.periods_per_year)
        for key, series in nets.items()
    }
    defined = [value for value in sharpes.values() if value is not None]
    variance = float(np.var(defined, ddof=1)) if len(defined) >= 2 else None
    n = max(trials.n, 1)

    pbo: float | None = None
    if len(nets) < 2:
        pbo_note = "Not computed: it needs at least two candidates with a backtest series."
    else:
        shared = sorted(set.intersection(*(set(series.dates) for series in nets.values())))
        if len(shared) < 2 * gate.blocks:
            pbo_note = (
                f"Not computed: the candidates share {len(shared)} in-sample bars, and "
                f"{gate.blocks} blocks need at least {2 * gate.blocks}."
            )
        else:
            columns = []
            for series in nets.values():
                position = {day: i for i, day in enumerate(series.dates)}
                values = series.net(contract.cost_bps)
                columns.append([values[position[day]] for day in shared])
            result = probability_of_backtest_overfitting(np.asarray(columns).T, gate.blocks)
            pbo = result.pbo
            pbo_note = (
                f"CSCV over {len(nets)} candidates on {len(shared)} shared bars, "
                f"{result.splits} splits of {gate.blocks} blocks."
            )

    holdout = _holdout(study, every, store.get_receipt(study.study_id, tenant=study.tenant))
    study_checks = {
        "all_calls_attributed": not trials.lower_bound,
        "holdout_unread_before_receipt": not holdout.reads_before_receipt,
        "pbo_below_bar": n < 2 or (pbo is not None and pbo < gate.max_pbo),
        "a_candidate_has_a_series": bool(nets),
    }
    failed_checks = [name for name, ok in study_checks.items() if not ok]

    candidates: list[Candidate] = []
    for key, series in nets.items():
        record = latest[key]
        net = np.asarray(series.net(contract.cost_bps))
        stressed = np.asarray(series.net(contract.cost_bps * gate.cost_multiple))
        if n == 1:
            statistic: Literal["psr", "dsr"] = "psr"
            confidence = probabilistic_sharpe_ratio(
                net, series.periods_per_year, contract.benchmark_sharpe
            )
        else:
            statistic = "dsr"
            confidence = deflated_sharpe_ratio(
                net, series.periods_per_year, n, max(variance or 0.0, 0.0)
            )
        # An untagged call is not refused at lag 0, but it still counts, so it cannot pass either.
        lag = series.lag if _firm(record) else record.arguments.get("lag", TRADE_LAG)
        warnings = _candidate_warnings(record, contract.cost_bps, fingerprints.get(key, {}))
        autocorrelation = _autocorrelation(net)
        if autocorrelation is not None and autocorrelation > SMOOTHED:
            warnings.append(
                f"Its net returns are autocorrelated ({autocorrelation:.2f} at lag 1), as smoothed "
                "or stale returns are: the Sharpe ratio and its confidence overstate it, and a "
                "look-ahead can pay at lag 1."
            )
        checks = {
            "lag_at_least_contract": isinstance(lag, int) and lag >= contract.min_lag,
            "returns_are_fractions": not any(
                phrase in warning for warning in warnings for phrase in DATA_WARNINGS
            ),
            f"{statistic}_at_bar": math.isfinite(confidence)
            and confidence >= gate.sharpe_confidence,
            "positive_net_at_costs": float(net.mean()) > 0.0,
            "positive_net_at_multiple": float(stressed.mean()) > 0.0,
            **study_checks,
        }
        candidates.append(
            Candidate(
                candidate=key,
                signal=(series.strategy if _firm(record) else None)
                or _dataset(record.arguments, "signal")
                or "",
                arguments=record.arguments,
                bars=len(series.dates),
                first_date=series.dates[0],
                last_date=series.dates[-1],
                sharpe_ratio=sharpes[key],
                statistic=statistic,
                confidence=_defined(confidence),
                mean_net=float(net.mean()),
                mean_net_at_multiple=float(stressed.mean()),
                autocorrelation=autocorrelation,
                checks=checks,
                passed=all(checks.values()),
                warnings=warnings,
            )
        )
    candidates.sort(
        key=lambda item: -math.inf if item.sharpe_ratio is None else item.sharpe_ratio,
        reverse=True,
    )
    passing = [item for item in candidates if item.passed]
    selected = passing[0].candidate if passing else None

    years: float | None = None
    if candidates:
        best = candidates[0]
        series = nets[best.candidate]
        bars = minimum_track_record(
            series.net(contract.cost_bps),
            series.periods_per_year,
            contract.benchmark_sharpe,
            gate.sharpe_confidence,
        )
        years = _defined(bars / series.periods_per_year)

    scope = (
        "Counted from calls through this server, in this run store"
        + (f", from its first record on {first_record.date()}" if first_record else "")
        + ". Calls a client made elsewhere (its shell, files, or other servers) are not seen."
    )
    related = _related_studies(study, store, every)
    statements = _statements(study, trials, candidates, selected, pbo, years, failed, related)
    return SelectionReport(
        study=study.study_id,
        contract_sha256=study.sha256,
        hypothesis=contract.hypothesis,
        gate="pass" if selected is not None else "fail",
        selected=selected,
        failed_checks=failed_checks,
        trials=trials,
        sharpe_variance=variance,
        pbo=pbo,
        pbo_note=pbo_note,
        candidates=candidates[:SHOWN],
        holdout=holdout,
        years_needed=years,
        gate_bars={
            "sharpe_confidence": gate.sharpe_confidence,
            "max_pbo": gate.max_pbo,
            "blocks": gate.blocks,
            "cost_multiple": gate.cost_multiple,
            "cost_bps": contract.cost_bps,
            "benchmark_sharpe": contract.benchmark_sharpe,
        },
        related_studies=related,
        scope=scope,
        operator_statement=contract.operator_statement,
        statements=statements,
        evidence=[Evidence(kind="computed", statement=text) for text in statements],
    )


def _statements(
    study: Study,
    trials: Trials,
    candidates: list[Candidate],
    selected: str | None,
    pbo: float | None,
    years: float | None,
    failed: list[ToolCallRecord],
    related: list[str],
) -> list[str]:
    bound = " (a lower bound)" if trials.lower_bound else ""
    lines = [
        f"Study '{study.study_id}' counted {trials.n} distinct trials{bound} from "
        f"{trials.raw_calls} calls, {trials.failed_calls} of them failed.",
    ]
    if pbo is not None:
        lines.append(f"The probability of backtest overfitting is {pbo:.2f}.")
    if selected is not None:
        chosen = next(item for item in candidates if item.candidate == selected)
        lines.append(
            f"Candidate {selected[:12]} on '{chosen.signal}' passes the gate: "
            f"{chosen.statistic.upper()} {chosen.confidence:.3f}, Sharpe ratio "
            f"{chosen.sharpe_ratio:.2f} net of the contract's costs."
        )
        lines.extend(f"Candidate {selected[:12]}: {warning}" for warning in chosen.warnings)
    elif candidates:
        best = candidates[0]
        failing = ", ".join(name for name, ok in best.checks.items() if not ok)
        lines.append(
            f"No candidate passes the gate. The best by Sharpe ratio, {best.candidate[:12]} on "
            f"'{best.signal}', fails: {failing}."
        )
        if not best.checks.get(f"{best.statistic}_at_bar", True):
            lines.append("Its results are not distinguishable from luck at the contract's bars.")
    elif failed:
        lines.append(
            f"No candidate has a backtest series; {len(failed)} counted calls failed, the first "
            f"({failed[0].call_id}) with: {failed[0].error}"
        )
    else:
        lines.append("No candidate has a backtest series in this run store yet.")
    if years is not None and selected is None:
        lines.append(
            f"The best candidate's Sharpe ratio would need about {years:.1f} years of data to "
            "pass the contract's bar."
        )
    if related:
        lines.append(
            f"Related studies on the same signals and returns: {', '.join(related)}. Their trials "
            "are counted separately, and an untagged call on these data counts in each of them."
        )
    lines.append(NOT_ADVICE)
    return lines


def _autocorrelation(values: np.ndarray) -> float | None:
    """Lag-1 autocorrelation of ``values``, or None below 3 values or with no variation."""
    if values.size < 3:
        return None
    left, right = values[:-1], values[1:]
    if float(left.std()) == 0.0 or float(right.std()) == 0.0:
        return None
    return _defined(float(np.corrcoef(left, right)[0, 1]))


def _candidate_warnings(
    record: ToolCallRecord, cost_bps: float, versions: dict[str, set[str]]
) -> list[str]:
    """Its last call's own warnings, a cost other than the contract's, and changed data."""
    output = record.output or {}
    warnings = [str(warning) for warning in output.get("warnings", [])]
    charged = (
        record.series.cost_bps
        if record.series is not None and record.series.candidate is not None
        else record.arguments.get("cost_bps")
    )
    if isinstance(charged, int | float) and float(charged) != cost_bps:
        warnings.append(
            f"Its call charged {float(charged):g} bps; the report re-costs it at the contract's "
            f"{cost_bps:g} bps (finding A-5)."
        )
    changed = sorted(name for name, seen in versions.items() if len(seen) > 1)
    if changed:
        warnings.append(
            f"Its calls read different versions of {', '.join(repr(name) for name in changed)}: "
            "the data changed between them, and the candidate is counted once (finding B-21)."
        )
    return warnings


def _related_studies(study: Study, store: RunStore, records: list[ToolCallRecord]) -> list[str]:
    """Other studies of the tenant on the same signals and returns, each with its tagged calls."""
    contract = study.contract
    related = []
    for other in store.list_studies(tenant=study.tenant):
        if other.study_id == study.study_id:
            continue
        if other.contract.returns != contract.returns:
            continue
        if not set(other.contract.signals) & set(contract.signals):
            continue
        tagged = sum(1 for record in records if record.study == other.study_id)
        related.append(f"'{other.study_id}' ({tagged} tagged calls)")
    return related


def _far() -> datetime:
    return datetime.max.replace(tzinfo=UTC)
