"""Register a firm's own functions as tools: an existing function plus a few lines (decision 0024).

    risk = FirmApp("risk", instructions="Use desk VaR for any VaR question.")
    risk.expose(historical_var, returns=Series, convention="Historical, nearest rank")

`FirmApp.expose` reads the function's type hints for the input schema, and its docstring for the
description and parameter descriptions. A parameter marked `Series`, `Frame`, or `Prices` takes
a dataset reference; the dataset is read through the store the app is served with, so the access
guard applies, and the function gets plain values, a NumPy array, or a pandas object, whichever
its hint asks for. Results gain the data's fingerprints, the code's version, the stated
convention, and ``computed`` evidence. `FirmApp.call_service` registers a read-only internal
service the same way, from a typed stub. Registration stays explicit, in the firm's own server
file (decision 0020): nothing here discovers or loads code.

NumPy and pandas are never imported unless a function's hints name them.
"""

from __future__ import annotations

import dataclasses
import importlib.metadata
import inspect
import json
import math
import re
import string
import types
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal, Union, get_args, get_origin, get_type_hints

from pydantic import BaseModel, ConfigDict, Field, create_model
from pydantic.fields import FieldInfo

# The service's side of a forwarded caller (decision 0030), re-exported for a firm's service.
from quant_agent_os.caller_assertion import CALLER_HEADER as CALLER_HEADER
from quant_agent_os.caller_assertion import CallerAssertionError as CallerAssertionError
from quant_agent_os.caller_assertion import VerifiedCaller as VerifiedCaller
from quant_agent_os.caller_assertion import WeakSecretError
from quant_agent_os.caller_assertion import sign_caller as sign_caller
from quant_agent_os.caller_assertion import verify_caller as verify_caller
from quant_agent_os.config import SecretConfigError, read_secret
from quant_agent_os.data.datasets import Dataset, DatasetStore, within
from quant_agent_os.evidence import Evidence, SourceRef
from quant_agent_os.runtime import note_read
from quant_agent_os.strategy_results import (
    STUDY_INPUTS,
    StrategySummary,
    check_study,
    is_strategy_result,
    study_fields,
    summarize,
)
from quant_agent_os.tools.access import current_caller
from quant_agent_os.tools.contracts import ToolContractError, ToolSpec
from quant_agent_os.tools.permissions import Permission
from quant_agent_os.tools.permissions import Refused as Refused  # a firm's tool refuses a caller
from quant_agent_os.tools.registry import DuplicateToolError, ToolRegistry

__all__ = [
    "CALLER_HEADER",
    "CallerAssertionError",
    "DataMarker",
    "FirmApp",
    "Frame",
    "FrameRef",
    "FrameValue",
    "Prices",
    "Refused",
    "Returns",
    "ReturnsSeries",
    "Series",
    "SeriesRef",
    "ServiceError",
    "ServiceUnavailableError",
    "VerifiedCaller",
    "service_timeout",
    "sign_caller",
    "verify_caller",
]

BY_REFERENCE = "Pass data as dataset references from list_datasets, not as values."
PROVENANCE = frozenset({"data_versions", "code_version", "convention", "warnings", "evidence"})
MERGED = frozenset({"data_versions", "warnings", "evidence"})  # a function may return its own


@dataclass(frozen=True)
class DataMarker:
    """Marks a parameter that takes a dataset reference instead of values."""

    kind: Literal["series", "frame"]
    description: str
    returns: bool = False  # read by the dataset's declared units, refused without (decision 0047)


Series = DataMarker("series", "One column of a dataset, by reference.")
Frame = DataMarker("frame", "Columns of one dataset, by reference; every column by default.")
Prices = DataMarker("frame", "Asset prices, one column per asset, by reference.")
Returns = DataMarker(
    "frame",
    "Simple returns, one column per asset, by reference; read as decimals by the dataset's "
    "declared units.",
    returns=True,
)
ReturnsSeries = DataMarker(
    "series",
    "One column of simple returns, by reference; read as decimals by the dataset's declared units.",
    returns=True,
)


class SeriesRef(BaseModel):
    """One column of a dataset."""

    model_config = ConfigDict(extra="forbid")

    dataset: str = Field(min_length=1, description="A dataset id from list_datasets")
    column: str = Field(min_length=1, description="The column in that dataset")


class FrameRef(BaseModel):
    """Columns of one dataset."""

    model_config = ConfigDict(extra="forbid")

    dataset: str = Field(min_length=1, description="A dataset id from list_datasets")
    columns: list[str] | None = Field(
        default=None, min_length=1, description="Columns to use; default: every column"
    )


class FrameValue(BaseModel):
    """A table returned by a tool: an index and named columns."""

    index: list[str] | None = None
    columns: dict[str, list[Any]]


@dataclass(frozen=True)
class _Input:
    name: str
    marker: DataMarker | None
    target: Any  # the function's own hint, without Annotated or None
    optional: bool


@dataclass(frozen=True)
class _Exposed:
    function: Callable[..., Any]
    name: str
    description: str
    version: str
    inputs: tuple[_Input, ...]
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    flatten: bool  # the result's fields go at the top of the output, beside the provenance
    convention: str | None
    code_version: str | None
    permissions: frozenset[Permission]
    timeout_seconds: float
    max_output_bytes: int
    deterministic: bool
    idempotent: bool
    service: _Service | None = None  # the function stands for a service called over HTTP
    strategy: bool = False  # it returns a StrategyResult: windowed, noted, summarised


class FirmApp:
    """A named group of a firm's tools, with instructions for clients.

    Expose functions with `expose`, add ready-made tools (such as a generated application's
    ``agent-tools``) with `include`, and serve the app with ``quant_platform.serve_apps``. With
    ``prefix``, every exposed tool's name starts with the app's name, which avoids clashes
    between apps.
    """

    def __init__(self, name: str, *, instructions: str | None = None, prefix: bool = False) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", name):
            raise ToolContractError(
                f"App name '{name}' must be snake_case, start with a letter, and be at most "
                "32 characters."
            )
        self.name = name
        self.instructions = instructions
        self.prefix = prefix
        self._exposed: list[_Exposed] = []
        self._included: list[ToolSpec[Any, Any]] = []

    @property
    def names(self) -> list[str]:
        """The names of the app's tools, in the order they were added."""
        return [entry.name for entry in self._exposed] + [spec.name for spec in self._included]

    def expose(
        self,
        function: Callable[..., Any],
        /,
        *,
        name: str | None = None,
        description: str | None = None,
        convention: str | None = None,
        version: str = "1.0.0",
        permissions: Iterable[Permission] = (),
        timeout_seconds: float = 10.0,
        max_output_bytes: int = 100_000,
        deterministic: bool = True,
        idempotent: bool = True,
        **data: DataMarker,
    ) -> Callable[..., Any]:
        """Register ``function`` as a tool and return it unchanged.

        Mark parameters that take a dataset reference by name, as in ``returns=Series``, or
        in the function's own hint, as in ``Annotated[pd.Series, Series]``. ``convention``
        says how the figure is defined, and is added to the description and every result.
        Declare every permission the function needs beyond reading data: the platform cannot
        detect a function that writes files or calls out. Raises `ToolContractError` naming
        what to change when the function cannot be exposed as it is. To refuse a caller, raise
        `Refused` with a message: the call is recorded as ``denied``, not as an error.

        A function that returns Quant Toolbox's `StrategyResult` is a strategy backtest a study
        counts (decision 0043): the platform adds ``study``, ``start``, and ``end``, reads only that
        window, notes the series for the ledger, and returns a summary, never the series.
        """
        self._add(
            function,
            name=name,
            description=description,
            convention=convention,
            version=version,
            permissions=permissions,
            timeout_seconds=timeout_seconds,
            max_output_bytes=max_output_bytes,
            deterministic=deterministic,
            idempotent=idempotent,
            data=data,
        )
        return function

    def call_service(
        self,
        stub: Callable[..., Any],
        /,
        *,
        url: str,
        method: Literal["GET", "POST"] = "POST",
        token_env: str | None = None,
        forward_caller: bool = False,
        caller_secret_env: str | None = None,
        name: str | None = None,
        description: str | None = None,
        convention: str | None = None,
        version: str = "1.0.0",
        permissions: Iterable[Permission] = (),
        timeout_seconds: float = 10.0,
        max_output_bytes: int = 100_000,
        deterministic: bool = False,
        idempotent: bool = True,
        **data: DataMarker,
    ) -> Callable[..., Any]:
        """Register a read-only internal service as a tool, described by ``stub``, and return it.

        ``stub`` is a function whose hints and docstring describe the service, as for `expose`;
        its body never runs. Each call sends the arguments to ``url``: as a JSON object with
        POST, or as a query string with GET. A ``{name}`` in the URL's path takes that
        argument instead, and must be one path segment (no ``/``, ``\\``, ``.``, or ``..``).
        Data references are read and sent as values, and the JSON answer is checked against
        the stub's return type. The host is fixed here, redirects are not
        followed, and a larger answer than ``max_output_bytes`` is refused. ``token_env``
        names an environment variable whose value is sent as a bearer token; it is read at
        each call and never shown.

        The service's HTTP timeout is ``timeout_seconds`` less a fifth of it (`service_timeout`),
        so it fires before the tool's own limit. An outage (unreachable, no answer in time, or a
        5xx status) reaches the caller as a message naming the tool and not the address
        (`ServiceUnavailableError`); other failures stay internal, with their details in the
        run record.

        With ``forward_caller=True``, each call also sends who is calling: a signed assertion
        of the caller's principal, tenant, and groups, and the tool's name, valid for 60 s, in
        the ``X-QAOS-Caller`` header (decision 0030). It is signed with HMAC-SHA256 under the
        secret in the environment variable ``caller_secret_env``, read at each call and never
        shown; the service checks it with `verify_caller`. A call with no caller, as over stdio,
        is refused rather than sent without one. Off by default.

        The tool needs `network`, which needs an approval for each
        call unless the operator pre-approves it, and the service must not change anything:
        declare `external_action` in ``permissions`` for one that does.
        """
        self._add(
            stub,
            name=name,
            description=description,
            convention=convention,
            version=version,
            permissions={*permissions, Permission.NETWORK},
            timeout_seconds=timeout_seconds,
            max_output_bytes=max_output_bytes,
            deterministic=deterministic,
            idempotent=idempotent,
            data=data,
            endpoint=_Endpoint(url, method, token_env, forward_caller, caller_secret_env),
        )
        return stub

    def _add(
        self,
        function: Callable[..., Any],
        *,
        name: str | None,
        description: str | None,
        convention: str | None,
        version: str,
        permissions: Iterable[Permission],
        timeout_seconds: float,
        max_output_bytes: int,
        deterministic: bool,
        idempotent: bool,
        data: Mapping[str, DataMarker],
        endpoint: _Endpoint | None = None,
    ) -> None:
        tool_name = f"{self.name}_{name or function.__name__}" if self.prefix else name
        tool_name = tool_name or function.__name__
        if tool_name in self.names:
            raise DuplicateToolError(f"App '{self.name}' already has a tool named '{tool_name}'.")
        doc = _Docstring.parse(inspect.getdoc(function) or "")
        inputs = _inputs(function, tool_name, data)
        strategy = _returns_strategy(function, tool_name, inputs, endpoint)
        service = (
            _Service.build(tool_name, endpoint, inputs, timeout_seconds, max_output_bytes)
            if endpoint
            else None
        )
        input_model = _input_model(tool_name, function, inputs, doc, strategy=strategy)
        output_model, flatten = _output_model(tool_name, function)
        summary = description or doc.summary
        if not summary:
            raise ToolContractError(
                f"Tool '{tool_name}' needs a description: give the function a docstring, or "
                "pass description=."
            )
        text = summary.rstrip(".") + "."
        if convention:
            text += f" Convention: {convention.rstrip('.')}."
        if any(entry.marker for entry in inputs):
            text += f" {BY_REFERENCE}"
            permissions = {*permissions, Permission.READ_LOCAL_DATA}
        entry = _Exposed(
            function=service or function,
            name=tool_name,
            description=text,
            version=version,
            inputs=inputs,
            input_model=input_model,
            output_model=output_model,
            flatten=flatten,
            convention=convention,
            code_version=None if service else _code_version(function),
            permissions=frozenset(permissions),
            timeout_seconds=timeout_seconds,
            max_output_bytes=max_output_bytes,
            deterministic=deterministic,
            idempotent=idempotent,
            service=service,
            strategy=strategy,
        )
        _build(entry, None)  # checks the name, version, and limits now, not when served
        self._exposed.append(entry)

    def include(self, tools: Iterable[ToolSpec[Any, Any]] | ToolRegistry) -> None:
        """Add ready-made tools as they are, such as a generated application's registry."""
        specs = tools.specs() if isinstance(tools, ToolRegistry) else list(tools)
        for spec in specs:
            if spec.name in self.names:
                raise DuplicateToolError(
                    f"App '{self.name}' already has a tool named '{spec.name}'."
                )
            self._included.append(spec)

    def tools(self, datasets: DatasetStore | None = None) -> list[ToolSpec[Any, Any]]:
        """Return the app's tools, reading data from ``datasets``.

        Pass the store the server serves, wrapped in its access guard when there is one, so a
        caller reaches only the datasets it may. Raises `ToolContractError` when a tool reads
        data and no store is given.
        """
        readers = [entry.name for entry in self._exposed if any(i.marker for i in entry.inputs)]
        if readers and datasets is None:
            raise ToolContractError(
                f"{', '.join(readers)} read datasets; serve app '{self.name}' with datasets=."
            )
        return [_build(entry, datasets) for entry in self._exposed] + list(self._included)


def _build(entry: _Exposed, store: DatasetStore | None) -> ToolSpec[Any, Any]:
    def run(params: BaseModel) -> BaseModel:
        return _call(entry, store, params)

    return ToolSpec(
        name=entry.name,
        description=entry.description,
        version=entry.version,
        input_model=entry.input_model,
        output_model=entry.output_model,
        function=run,
        permissions=entry.permissions,
        timeout_seconds=entry.timeout_seconds,
        max_output_bytes=entry.max_output_bytes,
        deterministic=entry.deterministic,
        idempotent=entry.idempotent,
    )


def _call(entry: _Exposed, store: DatasetStore | None, params: BaseModel) -> BaseModel:
    # Only a strategy tool has the platform's study inputs; a firm's own start or end is its own.
    study, start, end = (
        (getattr(params, name, None) for name in STUDY_INPUTS) if entry.strategy else (None,) * 3
    )
    arguments: dict[str, Any] = {}
    read: dict[str, Dataset] = {}
    sources: list[SourceRef] = []
    warnings: list[str] = []
    for item in entry.inputs:
        value = getattr(params, item.name)
        if item.marker is None or value is None:
            arguments[item.name] = value
            continue
        assert store is not None  # FirmApp.tools refuses a reader without a store
        dataset = read.get(value.dataset) or within(store.get(value.dataset), start, end)
        read[dataset.id] = dataset
        if item.marker.returns:
            dataset = dataset.as_returns()
        if isinstance(value, SeriesRef):
            columns = {value.column: dataset.column(value.column)}
        else:
            columns = {name: dataset.column(name) for name in value.columns or dataset.columns}
        passed = "sent as null" if entry.service else "passed as NaN"
        gaps = {
            column: missing
            for column, values in columns.items()
            if (missing := sum(math.isnan(number) for number in values))
        }
        location = f"{dataset.rows} rows, sha256 {dataset.fingerprint[:12]}"
        if len(columns) == 1:
            ((column, _),) = columns.items()
            if gaps:
                warnings.append(
                    f"{dataset.id}.{column} has {gaps[column]} missing values, {passed}."
                )
            sources.append(SourceRef(source_id=f"{dataset.id}.{column}", location=location))
        else:
            # One source and one warning per dataset read: a wide dataset has hundreds of columns.
            if gaps:
                warnings.append(
                    f"{dataset.id}: {len(gaps)} of {len(columns)} columns have missing values "
                    f"({sum(gaps.values())} cells), {passed}: {_first(gaps)}."
                )
            sources.append(
                SourceRef(
                    source_id=dataset.id,
                    location=f"{len(columns)} columns ({_first(columns)}), {location}",
                )
            )
        arguments[item.name] = _as_target(item, dataset, columns)
    for dataset in read.values():
        note_read(dataset.id, dataset.fingerprint, dataset.dates, dataset.rows)
    if entry.strategy:
        contract = check_study(study, start, end, list(read))
        result: Any = summarize(
            entry.function(**arguments),
            entry.name,
            study=study,
            contract=contract,
            start=start,
            end=end,
        )
    else:
        result = _plain(entry.function(**arguments))
    if entry.flatten and not isinstance(result, dict):
        raise TypeError(f"{entry.name} gave {type(result).__name__}, not an object with fields.")
    fields: dict[str, Any] = dict(result) if entry.flatten else {"result": result}
    versions = {f"dataset:{d.id}": d.fingerprint for d in read.values()}
    versions.update(fields.pop("data_versions", None) or {})
    if entry.service:
        statement = f"{entry.name} retrieved {_summary(result)} from the service at "
        statement += entry.service.url
        if sources:
            statement += f", given {', '.join(source.source_id for source in sources)}"
        sources.append(SourceRef(source_id=entry.service.url, location=entry.service.method))
    else:
        statement = f"{entry.name} computed {_summary(result)}"
        if sources:
            statement += f" from {', '.join(source.source_id for source in sources)}"
    if entry.convention:
        statement += f", by the convention: {entry.convention.rstrip('.')}"
    own_warnings = fields.pop("warnings", None) or []
    own_evidence = fields.pop("evidence", None) or []
    return entry.output_model.model_validate(
        {
            **fields,
            "data_versions": versions,
            "code_version": entry.code_version,
            "convention": entry.convention,
            "warnings": [*own_warnings, *warnings],
            "evidence": [
                *own_evidence,
                Evidence(
                    kind="retrieved" if entry.service else "computed",
                    statement=statement + ".",
                    sources=sources,
                ),
            ],
        }
    )


def _first(names: Mapping[str, object], shown: int = 5) -> str:
    listed = ", ".join(list(names)[:shown])
    return listed if len(names) <= shown else f"{listed}, and {len(names) - shown} more"


def _summary(result: Any) -> str:
    if isinstance(result, bool) or not isinstance(result, int | float):
        return "its result"
    return f"{result:.6g}"


# Services

LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1"})
QUERY_TYPES = (str, int, float, bool)


class ServiceError(RuntimeError):
    """Raised when an internal service cannot be reached or answers with an error.

    The executor reports it as an internal failure, and its text, which holds the service's
    address, stays in the run record for the operator. Only `ServiceUnavailableError` reaches
    a caller.
    """


class ServiceUnavailableError(ServiceError, LookupError):
    """A service that is down, unreachable, too slow, or failing with a 5xx status.

    Its message names the tool and not the service's address. It is a `LookupError`, so the
    executor passes the message to the caller (security finding F-5), and a caller can tell an
    outage from a bug.
    """


def service_timeout(limit: float) -> float:
    """Return the HTTP timeout of a service call under a tool's ``limit``.

    It is the limit less a fifth of it, at most 2 s: 8 s under the default 10 s, 0.8 s under 1 s.
    The service's timeout then fires before the tool's own, so the caller hears about the service.
    """
    return limit - min(2.0, limit / 5)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None  # urllib then raises HTTPError with the redirect's status


@dataclass(frozen=True)
class _Endpoint:
    """Where and how `FirmApp.call_service` reaches a service, as registered."""

    url: str
    method: Literal["GET", "POST"]
    token_env: str | None
    forward_caller: bool
    caller_secret_env: str | None


ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True)
class _Service:
    """Calls one endpoint of a firm's service with a tool's arguments."""

    tool_name: str
    url: str  # as registered, with any {name} in the path; safe to show
    method: Literal["GET", "POST"]
    token_env: str | None
    caller_secret_env: str | None  # set only when the caller is forwarded
    path_names: tuple[str, ...]
    timeout_seconds: float  # the HTTP timeout, under the tool's own limit (`service_timeout`)
    max_bytes: int

    @classmethod
    def build(
        cls,
        tool_name: str,
        endpoint: _Endpoint,
        inputs: Sequence[_Input],
        timeout_seconds: float,
        max_bytes: int,
    ) -> _Service:
        """Check the endpoint against the stub's parameters, so mistakes stop the server early."""
        url, method, token_env = endpoint.url, endpoint.method, endpoint.token_env
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ToolContractError(
                f"Tool '{tool_name}': url must be an http or https address, not '{url}'."
            )
        if "@" in parts.netloc or "{" in parts.netloc:
            raise ToolContractError(
                f"Tool '{tool_name}': the url's host must be fixed, with no credentials or "
                "{name}; use token_env= for a token."
            )
        if method not in ("GET", "POST"):
            raise ToolContractError(f"Tool '{tool_name}': method must be GET or POST.")
        off_loopback = parts.scheme == "http" and parts.hostname not in LOOPBACK
        if token_env and off_loopback:
            raise ToolContractError(
                f"Tool '{tool_name}': a token is sent only over https; use an https url."
            )
        secret_env = _caller_secret_env(tool_name, endpoint, off_loopback)
        names = {item.name for item in inputs}
        try:
            fields = [
                field for _, field, _, _ in string.Formatter().parse(url) if field is not None
            ]
        except ValueError as error:
            raise ToolContractError(f"Tool '{tool_name}': the url is malformed: {error}") from error
        unknown = [field for field in fields if field not in names]
        if unknown:
            raise ToolContractError(
                f"Tool '{tool_name}': the url names {', '.join(unknown)}, which the stub's "
                "parameters do not."
            )
        if method == "GET":
            for item in inputs:
                origin = get_origin(item.target)
                inner = get_args(item.target)[0] if origin in (list, tuple) else item.target
                if item.marker is not None or not _query_value(inner):
                    raise ToolContractError(
                        f"Tool '{tool_name}': parameter '{item.name}' cannot go in a query "
                        "string; use method='POST'."
                    )
        return cls(
            tool_name,
            url,
            method,
            token_env,
            secret_env,
            tuple(fields),
            service_timeout(timeout_seconds),
            max_bytes,
        )

    def __call__(self, **arguments: Any) -> Any:
        values = _json_ready(_plain(arguments))
        url = self.url.format(
            **{name: _path_segment(name, values.pop(name)) for name in self.path_names}
        )
        headers = {"Accept": "application/json"}
        if self.token_env:
            token = _read(self.token_env)
            if not token:
                raise ServiceError(
                    f"Set {self.token_env} (or {self.token_env}_FILE) to the token for {self.url}."
                )
            headers["Authorization"] = f"Bearer {token}"
        if self.caller_secret_env:
            headers[CALLER_HEADER] = self._assertion(self.caller_secret_env)
        body = None
        if self.method == "GET":
            query = urllib.parse.urlencode(
                {key: value for key, value in values.items() if value is not None}, doseq=True
            )
            if query:
                url += ("&" if urllib.parse.urlsplit(url).query else "?") + query
        else:
            body = json.dumps(values, allow_nan=False).encode()
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=body, headers=headers, method=self.method)
        opener = urllib.request.build_opener(_NoRedirect)
        try:
            with opener.open(request, timeout=self.timeout_seconds) as response:
                answer = response.read(self.max_bytes + 1)
        except urllib.error.HTTPError as error:
            error.close()
            if 500 <= error.code < 600:
                raise ServiceUnavailableError(
                    f"The {self.tool_name} service failed (HTTP {error.code})."
                ) from None
            raise ServiceError(
                f"The service at {self.url} answered {error.code} {error.reason}"
                + ("; redirects are not followed." if 300 <= error.code < 400 else ".")
            ) from None
        except TimeoutError:
            raise self._timed_out() from None
        except urllib.error.URLError as error:
            if isinstance(error.reason, TimeoutError):  # the connection was not made in time
                raise self._timed_out() from None
            raise ServiceUnavailableError(
                f"The {self.tool_name} service is not reachable."
            ) from error
        except OSError as error:
            raise ServiceUnavailableError(
                f"The {self.tool_name} service is not reachable."
            ) from error
        if len(answer) > self.max_bytes:
            raise ServiceError(
                f"The service at {self.url} answered with more than {self.max_bytes} bytes."
            )
        try:
            return json.loads(answer)
        except ValueError:
            raise ServiceError(f"The service at {self.url} did not answer with JSON.") from None

    def _timed_out(self) -> ServiceUnavailableError:
        return ServiceUnavailableError(
            f"The {self.tool_name} service did not answer within {self.timeout_seconds:g} s."
        )

    def _assertion(self, secret_env: str) -> str:
        """Sign who is calling, or refuse the call: never an assertion without a caller."""
        caller = current_caller()
        if caller is None:
            raise ServiceError(
                f"{self.tool_name} sends its caller to {self.url}, and this call has no "
                "authenticated caller; it runs only when served over HTTP."
            )
        secret = _read(secret_env)
        if not secret:
            raise ServiceError(
                f"Set {secret_env} (or {secret_env}_FILE) to the secret shared with {self.url}."
            )
        try:
            return sign_caller(
                secret,
                principal=caller.principal,
                tenant=caller.tenant,
                groups=caller.groups,
                tool=self.tool_name,
            )
        except WeakSecretError:
            raise ServiceError(f"{secret_env} must hold at least 32 bytes.") from None


def _read(name: str) -> str | None:
    """Read a secret the service call names, or refuse the call when it is given twice."""
    try:
        return read_secret(name)
    except SecretConfigError as error:
        raise ServiceError(str(error)) from None


def _caller_secret_env(tool_name: str, endpoint: _Endpoint, off_loopback: bool) -> str | None:
    """Return the variable that holds the secret for a forwarded caller, or None; check it."""
    secret_env = endpoint.caller_secret_env
    if not endpoint.forward_caller:
        if secret_env:
            raise ToolContractError(
                f"Tool '{tool_name}': caller_secret_env does nothing without "
                "forward_caller=True; set both, or neither."
            )
        return None
    if not secret_env:
        raise ToolContractError(
            f"Tool '{tool_name}': forward_caller=True needs caller_secret_env=, the name of the "
            "environment variable holding the secret shared with the service."
        )
    if not ENV_NAME.fullmatch(secret_env):
        raise ToolContractError(
            f"Tool '{tool_name}': caller_secret_env must name an environment variable, such as "
            "RISK_CALLER_SECRET, not hold the secret."
        )
    if secret_env == endpoint.token_env:
        raise ToolContractError(
            f"Tool '{tool_name}': caller_secret_env and token_env must differ, or the secret "
            "would be sent as the token."
        )
    if off_loopback:
        raise ToolContractError(
            f"Tool '{tool_name}': a caller is forwarded only over https; use an https url."
        )
    return secret_env


def _path_segment(name: str, value: Any) -> str:
    """Return ``value`` as one segment of a URL's path, or raise `ValueError` if it is not one.

    An empty segment, ``.``, ``..``, or a value holding ``/`` or ``\\`` could make the request
    reach another endpoint than the one registered: directly, or through a proxy that decodes
    ``%2F`` before it normalizes the path. Those are refused; everything else is escaped.
    """
    text = "" if value is None else str(value)
    if text in ("", ".", "..") or "/" in text or "\\" in text:
        raise ValueError(f"{name} must name one path segment, without '/' or '\\', not {text!r}.")
    return urllib.parse.quote(text, safe="")


def _query_value(hint: Any) -> bool:
    hint = _without_none(hint)[0]
    if get_origin(hint) is Literal:
        return True
    return isinstance(hint, type) and issubclass(hint, QUERY_TYPES)


def _json_ready(value: Any) -> Any:
    """``value`` with NaN and infinity as null, which JSON can carry."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: _json_ready(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_ready(item) for item in value]
    return value


# Inputs


def _inputs(
    function: Callable[..., Any], tool_name: str, marked: Mapping[str, DataMarker]
) -> tuple[_Input, ...]:
    hints = _hints(function, tool_name)
    parameters = inspect.signature(function).parameters
    unknown = set(marked) - set(parameters)
    if unknown:
        raise ToolContractError(
            f"Tool '{tool_name}': {', '.join(sorted(unknown))} marked as data, but "
            f"{function.__name__} has no such parameter."
        )
    if not all(isinstance(given, DataMarker) for given in marked.values()):
        raise ToolContractError(
            f"Tool '{tool_name}': mark data parameters with Series, Frame, or Prices."
        )
    inputs: list[_Input] = []
    for name, parameter in parameters.items():
        if parameter.kind in (parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD):
            raise ToolContractError(
                f"Tool '{tool_name}': *{name} cannot be exposed; name each parameter."
            )
        if parameter.kind is parameter.POSITIONAL_ONLY:
            raise ToolContractError(
                f"Tool '{tool_name}': {name} is positional-only; tools are called by name."
            )
        if name not in hints:
            raise ToolContractError(
                f"Tool '{tool_name}': parameter '{name}' needs a type hint, such as float or "
                "list[float]."
            )
        hint, annotated = _unwrap(hints[name])
        marker: DataMarker | None = marked.get(name) or next(
            (meta for meta in annotated if isinstance(meta, DataMarker)), None
        )
        target, optional = _without_none(hint)
        if marker is not None:
            target = _data_member(target)
            _check_data_target(tool_name, name, marker, target)
        elif _library(target):
            raise ToolContractError(
                f"Tool '{tool_name}': parameter '{name}' is a {_library(target)} value; mark it "
                f"as data ({name}=Series or {name}=Frame), so a client passes a dataset reference."
            )
        inputs.append(_Input(name, marker, target, optional))
    return tuple(inputs)


def _input_model(
    tool_name: str,
    function: Callable[..., Any],
    inputs: Sequence[_Input],
    doc: _Docstring,
    *,
    strategy: bool = False,
) -> type[BaseModel]:
    hints = _hints(function, tool_name)
    parameters = inspect.signature(function).parameters
    fields: dict[str, Any] = {}
    for item in inputs:
        default = parameters[item.name].default
        required = default is inspect.Parameter.empty
        info: dict[str, Any] = {"description": doc.parameters.get(item.name)}
        if item.marker is not None:
            reference: Any = SeriesRef if item.marker.kind == "series" else FrameRef
            annotation = reference | None if item.optional else reference
            info["description"] = info["description"] or item.marker.description
            if not required and default is not None:
                raise ToolContractError(
                    f"Tool '{tool_name}': data parameter '{item.name}' can default only to None."
                )
        else:
            annotation = hints[item.name]
        field = Field(**info) if required else Field(default, **info)
        fields[item.name] = (annotation, field)
    if strategy:
        fields.update(study_fields())
    model = create_model(
        _model_name(tool_name, "Input"), __config__=ConfigDict(extra="forbid"), **fields
    )
    _check_schema(tool_name, model, "input")
    return model


def _returns_strategy(
    function: Callable[..., Any],
    tool_name: str,
    inputs: Sequence[_Input],
    endpoint: _Endpoint | None,
) -> bool:
    """Whether ``function`` returns a `StrategyResult`; refuse what the platform would add to."""
    returned = _hints(function, tool_name).get("return")
    if not is_strategy_result(_unwrap(returned)[0]):
        return False
    if endpoint is not None:
        raise ToolContractError(
            f"Tool '{tool_name}': a service answers JSON, not a StrategyResult; expose the "
            "function that runs the strategy instead."
        )
    taken = sorted({item.name for item in inputs} & set(STUDY_INPUTS))
    if taken:
        raise ToolContractError(
            f"Tool '{tool_name}' returns a StrategyResult, so the platform adds "
            f"{', '.join(STUDY_INPUTS)}; rename its parameter {', '.join(taken)}."
        )
    if not any(item.marker for item in inputs):
        raise ToolContractError(
            f"Tool '{tool_name}' returns a StrategyResult, so it must read its returns as a "
            "dataset (returns=Frame): a study checks which data a trial read."
        )
    return True


def _data_member(target: Any) -> Any:
    """For a data parameter hinted as a union, such as ``ndarray | Sequence[float]``, the member
    the server builds: a NumPy array if the union has one, otherwise its first member."""
    if get_origin(target) not in (Union, types.UnionType):
        return target
    members = list(get_args(target))
    return next((member for member in members if _library(member) == "numpy"), members[0])


def _check_data_target(tool_name: str, name: str, marker: DataMarker, target: Any) -> None:
    origin = get_origin(target) or target
    if marker.kind == "series":
        ok = (
            target is Any
            or origin in (list, tuple, Sequence)
            or _library(target)
            in (
                "numpy",
                "pandas.Series",
            )
        )
        expected = "list[float], tuple[float, ...], a NumPy array, or a pandas Series"
    else:
        ok = (
            target is Any
            or origin in (dict, Mapping)
            or _library(target)
            in (
                "numpy",
                "pandas.DataFrame",
            )
        )
        expected = "dict[str, list[float]], a NumPy array, or a pandas DataFrame"
    if not ok:
        raise ToolContractError(
            f"Tool '{tool_name}': data parameter '{name}' must be hinted as {expected}."
        )


def _as_target(item: _Input, dataset: Dataset, columns: dict[str, list[float]]) -> Any:
    library = _library(item.target)
    if item.marker is not None and item.marker.kind == "series":
        ((column, values),) = columns.items()
        if library == "numpy":
            import numpy as np

            return np.asarray(values, dtype=float)
        if library == "pandas.Series":
            import pandas as pd

            return pd.Series(values, index=_pandas_index(dataset), name=column, dtype=float)
        origin = get_origin(item.target) or item.target
        return tuple(values) if origin is tuple else list(values)
    if library == "numpy":
        import numpy as np

        return np.column_stack([np.asarray(values, dtype=float) for values in columns.values()])
    if library == "pandas.DataFrame":
        import pandas as pd

        return pd.DataFrame(columns, index=_pandas_index(dataset), dtype=float)
    return {name: list(values) for name, values in columns.items()}


def _pandas_index(dataset: Dataset) -> Any:
    import pandas as pd

    if dataset.dates is not None:
        return pd.DatetimeIndex(dataset.dates, name=dataset.index_name)
    if dataset.index is not None:
        return pd.Index(dataset.index, name=dataset.index_name)
    return None


# Outputs


def _output_model(tool_name: str, function: Callable[..., Any]) -> tuple[type[BaseModel], bool]:
    hints = _hints(function, tool_name)
    if "return" not in hints:
        raise ToolContractError(
            f"Tool '{tool_name}': {function.__name__} needs a return type hint, such as float, "
            "a dataclass, or a Pydantic model."
        )
    returned, _ = _unwrap(hints["return"])
    fields: dict[str, Any]
    if is_strategy_result(returned):
        returned = StrategySummary  # the client gets the summary; the ledger keeps the series
    if isinstance(returned, type) and issubclass(returned, BaseModel):
        fields = {
            name: (_output_type(info.annotation), _copy_field(info))
            for name, info in returned.model_fields.items()
        }
        flatten = True
    elif dataclasses.is_dataclass(returned) and isinstance(returned, type):
        types_of = get_type_hints(returned)
        fields = {
            field.name: (_output_type(types_of[field.name]), _dataclass_field(field))
            for field in dataclasses.fields(returned)
        }
        flatten = True
    elif _is_typeddict(returned):
        fields = {
            name: (_output_type(hint), ...) for name, hint in get_type_hints(returned).items()
        }
        flatten = True
    elif returned is None or returned is type(None):
        raise ToolContractError(
            f"Tool '{tool_name}': {function.__name__} returns nothing; a tool must return a result."
        )
    else:
        fields = {"result": (_output_type(returned), ...)}
        flatten = False
    clash = (set(fields) & PROVENANCE) - MERGED
    if clash:
        raise ToolContractError(
            f"Tool '{tool_name}': the result's field {', '.join(sorted(clash))} is added by the "
            "platform; rename it in the result."
        )
    fields.update(
        data_versions=(dict[str, str], Field(default_factory=dict)),
        code_version=(str | None, Field(default=None, description="Version of the firm's code")),
        convention=(str | None, None),
        warnings=(list[str], Field(default_factory=list)),
        evidence=(list[Evidence], Field(default_factory=list)),
    )
    model = create_model(_model_name(tool_name, "Output"), **fields)
    _check_schema(tool_name, model, "output")
    return model, flatten


def _output_type(hint: Any) -> Any:
    """The schema type of a returned value after `_plain` converts it."""
    hint, _ = _unwrap(hint)
    library = _library(hint)
    if library == "numpy":
        name = getattr(hint, "__name__", "")
        if "int" in name:
            return int
        if "float" in name:
            return float
        if "bool" in name:
            return bool
        return list[Any]
    if library == "pandas.Series":
        return dict[str, Any]
    if library == "pandas.DataFrame":
        return FrameValue
    if dataclasses.is_dataclass(hint) and isinstance(hint, type):
        types_of = get_type_hints(hint)
        return create_model(  # type: ignore[call-overload]
            hint.__name__,
            **{
                f.name: (_output_type(types_of[f.name]), _dataclass_field(f))
                for f in dataclasses.fields(hint)
            },
        )
    origin, args = get_origin(hint), get_args(hint)
    if origin in (list, Sequence) and args:
        return list[_output_type(args[0])]  # type: ignore[misc]
    if origin is tuple and args:
        return list[Any]
    if origin in (dict, Mapping) and len(args) == 2:
        return dict[str, _output_type(args[1])]  # type: ignore[misc]
    if origin in (Union, types.UnionType):
        return Union[tuple(_output_type(arg) for arg in args)]  # noqa: UP007
    return hint


def _plain(value: Any) -> Any:
    """``value`` as JSON-ready Python: models, dataclasses, NumPy, and pandas values converted."""
    if isinstance(value, BaseModel):
        return {name: _plain(getattr(value, name)) for name in type(value).model_fields}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _plain(getattr(value, field.name)) for field in dataclasses.fields(value)
        }
    if isinstance(value, Mapping):
        return {_key(key): _plain(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(item) for item in value]
    library = _library(type(value))
    if library == "numpy":
        return _plain(value.tolist())  # an array becomes lists, a scalar a Python number
    if library == "pandas.Series":
        return {_key(key): _plain(item) for key, item in value.items()}
    if library == "pandas.DataFrame":
        return {
            "index": [_key(key) for key in value.index],
            "columns": {_key(name): _plain(value[name].tolist()) for name in value.columns},
        }
    return value


def _key(key: Any) -> str:
    if hasattr(key, "isoformat"):
        return str(key.isoformat()).removesuffix("T00:00:00")
    return str(key)


# Shared helpers


def _hints(function: Callable[..., Any], tool_name: str) -> dict[str, Any]:
    try:
        return get_type_hints(function, include_extras=True)
    except (NameError, TypeError) as error:
        raise ToolContractError(
            f"Tool '{tool_name}': cannot read the type hints of {function.__name__}: {error}"
        ) from error


def _unwrap(hint: Any) -> tuple[Any, tuple[Any, ...]]:
    if get_origin(hint) is Annotated:
        base, *metadata = get_args(hint)
        return base, tuple(metadata)
    return hint, ()


def _without_none(hint: Any) -> tuple[Any, bool]:
    if get_origin(hint) in (Union, types.UnionType):
        args = [arg for arg in get_args(hint) if arg is not type(None)]
        if len(args) == 1 and len(args) < len(get_args(hint)):
            return args[0], True
    return hint, False


def _library(hint: Any) -> str | None:
    """'numpy', 'pandas.Series', or 'pandas.DataFrame' for those libraries' types, else None."""
    hint = get_origin(hint) or hint
    module = getattr(hint, "__module__", "") or ""
    if module == "numpy" or module.startswith("numpy."):
        return "numpy"
    if module == "pandas" or module.startswith("pandas."):
        name = getattr(hint, "__name__", "")
        return f"pandas.{name}" if name in ("Series", "DataFrame") else "pandas"
    return None


def _is_typeddict(hint: Any) -> bool:
    return isinstance(hint, type) and issubclass(hint, dict) and hasattr(hint, "__total__")


def _copy_field(info: FieldInfo) -> Any:
    if info.is_required():
        return Field(description=info.description)
    if info.default_factory is not None:
        return Field(default_factory=info.default_factory, description=info.description)
    return Field(info.default, description=info.description)


def _dataclass_field(field: dataclasses.Field[Any]) -> Any:
    if field.default is not dataclasses.MISSING:
        return Field(field.default)
    if field.default_factory is not dataclasses.MISSING:
        return Field(default_factory=field.default_factory)
    return ...


def _model_name(tool_name: str, suffix: str) -> str:
    return "".join(part.capitalize() for part in tool_name.split("_")) + suffix


def _check_schema(tool_name: str, model: type[BaseModel], direction: str) -> None:
    try:
        model.model_json_schema(mode="serialization" if direction == "output" else "validation")
    except Exception as error:  # pydantic raises several types for a type it cannot describe
        raise ToolContractError(
            f"Tool '{tool_name}': its {direction} has a type with no JSON schema ({error}); use "
            "plain types, dataclasses, or Pydantic models."
        ) from error


def _code_version(function: Callable[..., Any]) -> str | None:
    """'<distribution> <version>' for the installed package that holds ``function``, or None."""
    package = (getattr(function, "__module__", "") or "").split(".")[0]
    for distribution in importlib.metadata.packages_distributions().get(package, []):
        try:
            return f"{distribution} {importlib.metadata.version(distribution)}"
        except importlib.metadata.PackageNotFoundError:
            continue
    try:
        source = Path(inspect.getfile(function)).resolve()
    except (TypeError, OSError):
        return None
    return _editable_version(package, source)


def _editable_version(package: str, source: Path) -> str | None:
    """The version of an editable install whose ``.pth`` path holds ``package`` at ``source``.

    An editable install records only a ``.pth`` file, so `packages_distributions` cannot name
    the package that a project under development serves from its own source tree.
    """
    for distribution in importlib.metadata.distributions():
        for file in distribution.files or []:
            if file.suffix != ".pth":
                continue
            try:
                lines = (file.read_text() or "").splitlines()
            except (OSError, UnicodeDecodeError):
                continue
            for line in lines:
                if not line.strip() or line.startswith(("#", "import")):
                    continue
                root = Path(line.strip()).resolve()
                if source == root / f"{package}.py" or source.is_relative_to(root / package):
                    return f"{distribution.metadata['Name']} {distribution.version}"
    return None


@dataclass(frozen=True)
class _Docstring:
    """A docstring's first paragraph and its parameter descriptions (Google, NumPy, or Sphinx)."""

    summary: str
    parameters: dict[str, str]

    @classmethod
    def parse(cls, text: str) -> _Docstring:
        paragraphs = text.strip().split("\n\n")
        summary = " ".join(paragraphs[0].split()) if paragraphs and paragraphs[0] else ""
        if re.match(r"(Args|Arguments|Parameters|Returns|Raises):?\s*$", paragraphs[0].strip()):
            summary = ""
        found: dict[str, str] = {}
        for match in re.finditer(r"^\s*:param\s+(?:\S+\s+)?(\w+):\s*(.+)$", text, re.MULTILINE):
            found[match.group(1)] = match.group(2).strip()
        section = re.search(
            r"^(?:Args|Arguments|Parameters):?\s*\n(?:-+\s*\n)?(.*?)(?:\n\s*\n(?=\S)|\Z)",
            text,
            re.MULTILINE | re.DOTALL,
        )
        if section:
            current: str | None = None
            for line in section.group(1).splitlines():
                google = re.match(r"^\s{0,8}(\w+)\s*(?:\([^)]*\))?:\s*(.*)$", line)
                numpy = re.match(r"^(\w+)\s*:\s*\S.*$", line)
                if numpy and not line.startswith(" "):
                    current = numpy.group(1)
                    found.setdefault(current, "")
                elif google and not line.startswith("        "):
                    current = google.group(1)
                    found[current] = google.group(2).strip()
                elif current and line.strip():
                    found[current] = f"{found[current]} {line.strip()}".strip()
        return cls(summary, {name: text for name, text in found.items() if text})
