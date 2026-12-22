"""A firm's strategy backtest in the ledger: a `FirmApp` tool that returns a `StrategyResult`.

The return type says it, with no flag (decision 0043). The platform adds ``study``, ``start``, and
``end`` to such a tool, reads only that window of its data, checks a tagged call against its
study's contract, and notes the per-bar series with the strategy's spec hash, so a study counts a
firm's strategy as it counts a served backtest. The client gets a summary, never the series: data
stays by reference.

Quant Strategies and Quant Toolbox are not imported here. The type is known by its module and name,
as `registration` knows NumPy's and pandas' types, and its fields are read by name: ``backtest``
(``gross``, ``net``, ``turnover``, one row more than ``dates``), ``decisions``, ``spec_hash``,
``conventions``, ``warnings``, ``dates``, ``cost_bps``, ``name``, ``version``, and ``lag``.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from quant_agent_os.data import infer_periods_per_year, parse_date
from quant_agent_os.runs import STUDY_ID, StudyContract, current_ledger
from quant_agent_os.runtime import CallSeries, note_series

STUDY_INPUTS = ("study", "start", "end")
"""The inputs the platform adds to a tool that returns a `StrategyResult`."""


STRATEGY_RESULT_PACKAGES = ("quant_strategies", "quant_toolbox")
"""The packages whose `StrategyResult` is the ledger's: the Quant Strategies product, and the
deprecated copy in Quant Toolbox that 1.0.9 projects still return (decision 0035)."""


def is_strategy_result(hint: Any) -> bool:
    """Whether ``hint`` is a `StrategyResult` of Quant Strategies or of the deprecated Quant Toolbox
    copy, known by its module and name without importing either (core imports no product)."""
    module = getattr(hint, "__module__", "") or ""
    from_package = any(
        module == package or module.startswith(f"{package}.")
        for package in STRATEGY_RESULT_PACKAGES
    )
    return from_package and getattr(hint, "__name__", "") == "StrategyResult"


def study_fields() -> dict[str, Any]:
    """The input fields the platform adds: the study tag and the window read."""
    return {
        "study": (
            str | None,
            Field(
                default=None,
                pattern=STUDY_ID,
                description="A study the user registered (qaos study new): the call counts as "
                "its trial, and needs start and end inside its in-sample window",
            ),
        ),
        "start": (date | None, Field(default=None, description="First date read (YYYY-MM-DD)")),
        "end": (date | None, Field(default=None, description="Last date read (YYYY-MM-DD)")),
    }


class StrategySummary(BaseModel):
    """A firm's strategy backtest as the client sees it: totals and identity, not the series."""

    strategy: str = Field(description="The strategy's name")
    version: str
    spec_hash: str = Field(description="The candidate's identity in a study")
    study: str | None = Field(description="The study the call is a trial of, if tagged")
    bars: int = Field(description="Bars of returns walked forward")
    first_date: date | None
    last_date: date | None
    decisions: int = Field(description="Bars at which the rule decided weights")
    cost_bps: float = Field(description="Cost charged per unit of one-way turnover")
    lag: int = Field(description="Bars from a decision to its trade")
    total_return_gross: float | None
    total_return_net: float | None
    mean_turnover: float | None = Field(description="One-way turnover per bar")
    noted: bool = Field(description="Whether its series is in the ledger, so a study counts it")
    conventions: dict[str, str]


def check_study(
    study: str | None, start: date | None, end: date | None, datasets: list[str]
) -> StudyContract | None:
    """Refuse a call its window or study does not allow; return the study's contract, if tagged.

    A tagged call states ``start`` and ``end`` inside the in-sample window, and reads the study's
    returns and nothing outside its returns and signals. Raises `ValueError` naming what to change.
    """
    if start is not None and end is not None and start > end:
        raise ValueError(f"start {start} is after end {end}.")
    if study is None:
        return None
    if start is None or end is None:
        raise ValueError("a study call states start and end, inside the study's in-sample window.")
    ledger = current_ledger()
    if ledger is None:
        raise ValueError(
            "This call is not recorded, so it cannot count in a study; call through a server "
            "that records runs."
        )
    found = ledger.study(study)
    if found is None:
        raise ValueError(
            f"No study '{study}' is registered in this run store; the user registers one with "
            "`qaos study new CONTRACT`."
        )
    contract = found.contract
    if not contract.in_sample.covers(start, end):
        raise ValueError(
            f"Study '{contract.study}' reads only its in-sample window, {contract.in_sample.start} "
            f"to {contract.in_sample.end}; {start} to {end} is outside it."
        )
    if contract.returns not in datasets:
        raise ValueError(
            f"Study '{contract.study}' trades the returns '{contract.returns}'; this call reads "
            f"{', '.join(repr(name) for name in datasets) or 'no dataset'}."
        )
    allowed = {contract.returns, *contract.signals}
    other = [name for name in datasets if name not in allowed]
    if other:
        raise ValueError(
            f"Study '{contract.study}' names the returns '{contract.returns}' and its signals; "
            f"this call also reads {', '.join(repr(name) for name in other)}."
        )
    return contract


def summarize(
    result: Any,
    tool: str,
    *,
    study: str | None,
    contract: StudyContract | None,
    start: date | None,
    end: date | None,
) -> dict[str, Any]:
    """Note ``result``'s series for the ledger and return its summary's fields, with warnings.

    A tagged call whose series cannot be noted, whose dates leave its window, or whose lag is
    shorter than its contract's, is refused with the reason (`ValueError`): it fails, and a study
    reports it beside its count. An untagged one is warned that no study can count it.
    """
    if not is_strategy_result(type(result)):
        raise TypeError(f"{tool} gave {type(result).__name__}, not the StrategyResult it declares.")
    backtest = result.backtest
    gross = _floats(backtest.gross)[1:]  # row 0 is the start, before the first bar
    net = _floats(backtest.net)[1:]
    turnover = _floats(backtest.turnover)[1:]
    dates = [_as_date(value) for value in result.dates or ()]
    lag = int(result.lag)
    warnings = [str(warning) for warning in result.warnings]
    if contract is not None and lag < contract.min_lag:
        raise ValueError(
            f"Study '{contract.study}' trades at least {contract.min_lag} bar(s) after the "
            f"decision; {tool} traded {lag} bar(s) after it."
        )
    known = [day for day in dates if day is not None]
    outside = [day for day in known if (start and day < start) or (end and day > end)]
    if outside:
        raise ValueError(
            f"{tool} returned dates outside the window it was given ({start} to {end}), such as "
            f"{outside[0]}: its function must read only the data it is passed."
        )
    series, reason = _series(result, gross, turnover, dates)
    if series is not None:
        note_series(series)
    elif study is not None:
        raise ValueError(f"{tool} cannot count in study '{study}': {reason}.")
    else:
        warnings.append(f"Not noted for the ledger, so no study can count it: {reason}.")
    return {
        "strategy": str(result.name),
        "version": str(result.version),
        "spec_hash": str(result.spec_hash),
        "study": study,
        "bars": len(gross),
        "first_date": min(known, default=None),
        "last_date": max(known, default=None),
        "decisions": len(result.decisions),
        "cost_bps": float(result.cost_bps),
        "lag": lag,
        "total_return_gross": _compounded(gross),
        "total_return_net": _compounded(net),
        "mean_turnover": _mean(turnover),
        "noted": series is not None,
        "conventions": {str(key): str(value) for key, value in result.conventions.items()},
        "warnings": warnings,
    }


def _series(
    result: Any, gross: list[float], turnover: list[float], dates: list[date | None]
) -> tuple[CallSeries | None, str]:
    """The series from the first bar that traded, as `run_backtest` notes it, or why not."""
    if not result.name or not result.spec_hash:
        return None, "the result names no strategy"
    if not dates:
        return None, "the result has no dates; pass dates to walk_forward"
    if len(dates) != len(gross) or None in dates:
        return None, "its dates are not one date per bar of returns"
    traded = next((i for i, value in enumerate(turnover) if value > 0.0), None)
    if traded is None:
        return None, "the strategy never traded"
    kept = [day for day in dates[traded:] if day is not None]
    values = gross[traded:] + turnover[traded:]
    if not all(math.isfinite(value) for value in values):
        return None, "its returns or turnover have missing values after the first trade"
    periods = infer_periods_per_year(kept)
    if periods is None:
        return None, "its dates show no regular frequency"
    series = CallSeries(
        dates=kept,
        gross=gross[traded:],
        turnover=turnover[traded:],
        cost_bps=float(result.cost_bps),
        periods_per_year=periods,
        candidate=str(result.spec_hash),
        strategy=f"{result.name} {result.version}",
        lag=int(result.lag),
    )
    return series, ""


def _floats(values: Any) -> list[float]:
    return [float(value) for value in values]


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):  # pandas' Timestamp too
        return value.date()
    if isinstance(value, date):
        return value
    return parse_date(str(value)[:10])  # an ISO string, or NumPy's datetime64


def _compounded(values: list[float]) -> float | None:
    finite = [value for value in values if math.isfinite(value)]
    return math.prod(1.0 + value for value in finite) - 1.0 if finite else None


def _mean(values: list[float]) -> float | None:
    finite = [value for value in values if math.isfinite(value)]
    return sum(finite) / len(finite) if finite else None
