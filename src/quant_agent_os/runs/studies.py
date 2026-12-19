"""Studies (decision 0041): a contract the user registers before a search, and its one-use holdout.

A study's contract names the data, the in-sample and holdout windows, the costs, and the bars its
gate uses. ``qaos study new`` hashes it into the run store, and the study counts the calls in that
store only. A contract never changes: a changed one is a new study. The holdout opens once, with
``qaos study holdout``: its receipt is written before any holdout data is read, so a failure still
spends it.

While a recorder records a call, `current_ledger` names its store, tenant, and principal, so a
tool can look up a study and read the records without being built with the store.
"""

from __future__ import annotations

import hashlib
import json
import tomllib
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from quant_agent_os.tenancy import DEFAULT_TENANT

if TYPE_CHECKING:
    from quant_agent_os.runs.store import RunStore

STUDY_ID = r"^[a-z0-9][a-z0-9._-]{0,63}$"


class StudyError(ValueError):
    """Raised when a contract is invalid, a study is unknown, or its holdout is spent."""


class Window(BaseModel):
    """Dates from ``start`` to ``end``, both included."""

    model_config = ConfigDict(extra="forbid")

    start: date
    end: date

    @model_validator(mode="after")
    def _ordered(self) -> Window:
        if self.start > self.end:
            raise ValueError(f"start {self.start} is after end {self.end}")
        return self

    def covers(self, first: date, last: date) -> bool:
        """Return whether ``first`` to ``last`` lies inside this window."""
        return self.start <= first and last <= self.end

    def overlaps(self, first: date, last: date) -> bool:
        """Return whether ``first`` to ``last`` shares a date with this window."""
        return first <= self.end and self.start <= last


class StudyGate(BaseModel):
    """The bars a study's gate uses. Each one is an assumption; the defaults are conservative.

    ``sharpe_confidence``: the probabilistic Sharpe ratio (one trial) or the deflated Sharpe
    ratio (two or more) must reach it. ``max_pbo``: the probability of backtest overfitting must
    be below it. ``blocks``: the blocks CSCV cuts the in-sample bars into. ``cost_multiple``: the
    mean net return must stay positive at this multiple of the contract's costs too.
    """

    model_config = ConfigDict(extra="forbid")

    sharpe_confidence: float = Field(default=0.95, ge=0.5, lt=1.0)
    max_pbo: float = Field(default=0.2, gt=0.0, le=0.5)
    blocks: int = Field(default=16, ge=2, le=20, multiple_of=2)
    cost_multiple: float = Field(default=2.0, ge=1.0, le=10.0)


class StudyContract(BaseModel):
    """What a study may search and what counts as done, written before the search starts.

    ``signals`` are the signal datasets its candidates may use, ``returns`` the returns they are
    traded on. ``space`` records the parameter space the user intends to search; it is shown in
    the report, and calls outside it still count. ``operator_statement`` is an operator's
    statement, such as that the holdout data cannot be read from the researcher's machine; the
    report shows it as a statement, not a measurement.
    """

    model_config = ConfigDict(extra="forbid")

    study: str = Field(pattern=STUDY_ID)
    hypothesis: str = Field(default="", max_length=2000)
    signals: list[str] = Field(min_length=1, max_length=500)
    returns: str = Field(min_length=1)
    in_sample: Window
    holdout: Window
    cost_bps: float = Field(ge=0.0, le=1000.0)
    benchmark_sharpe: float = Field(default=0.0, ge=-5.0, le=5.0)
    min_lag: int = Field(default=1, ge=1, le=63)
    space: dict[str, list[str | int | float | bool]] = Field(default_factory=dict)
    gate: StudyGate = Field(default_factory=StudyGate)
    operator_statement: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _holdout_after_in_sample(self) -> StudyContract:
        if self.holdout.start <= self.in_sample.end:
            raise ValueError(
                f"the holdout must start after the in-sample window ends ({self.in_sample.end})"
            )
        return self

    def sha256(self) -> str:
        """Return the hash of the contract's canonical JSON."""
        canonical = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()


def load_contract(path: Path) -> StudyContract:
    """Read a contract from a TOML file, or raise `StudyError` naming what is wrong."""
    try:
        data: dict[str, Any] = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise StudyError(f"Cannot read the contract {path}: {error.strerror}.") from error
    except tomllib.TOMLDecodeError as error:
        raise StudyError(f"{path} is not valid TOML: {error}.") from error
    try:
        return StudyContract.model_validate(data)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item['loc']) or 'contract'}: {item['msg']}"
            for item in error.errors()
        )
        raise StudyError(f"{path} is not a valid study contract: {problems}.") from error


class Study(BaseModel):
    """A registered study: its contract, the contract's hash, and who registered it, when."""

    contract: StudyContract
    sha256: str
    tenant: str = DEFAULT_TENANT
    principal: str | None = None
    registered_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def study_id(self) -> str:
        """The study's id, from its contract."""
        return self.contract.study


def spec_hash(name: str, version: str, params: dict[str, Any]) -> str:
    """Return a candidate's identity: SHA-256 of the canonical JSON of name, version, and params.

    Sorted keys, no whitespace, no NaN: the bytes `quant_toolbox.strategies.Strategy.spec_hash`
    hashes, so a firm's strategy and a served backtest are counted the same way (decision 0043).
    Raises `ValueError` for params that are not JSON values.
    """
    text = json.dumps(
        {"name": name, "version": version, "params": params},
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class HoldoutReceipt(BaseModel):
    """The one use of a study's holdout, written before any holdout data is read."""

    study: str
    tenant: str = DEFAULT_TENANT
    contract_sha256: str
    candidate: str = Field(description="The canonical spec hash of the candidate run once")
    opened_by: str
    opened_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class Ledger:
    """The run store a call is recorded in, and its caller's tenant and principal."""

    store: RunStore
    tenant: str = DEFAULT_TENANT
    principal: str | None = None

    def study(self, study_id: str) -> Study | None:
        """Return the study ``study_id`` of this tenant, or None."""
        return self.store.get_study(study_id, tenant=self.tenant)


_ledger: ContextVar[Ledger | None] = ContextVar("qaos_ledger", default=None)


def current_ledger() -> Ledger | None:
    """Return the ledger of the call being recorded, or None when it is not recorded."""
    return _ledger.get()


@contextmanager
def recording_to(ledger: Ledger) -> Iterator[Ledger]:
    """Make ``ledger`` the current one for the calls made inside the block."""
    token = _ledger.set(ledger)
    try:
        yield ledger
    finally:
        _ledger.reset(token)
