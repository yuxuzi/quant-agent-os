"""`qaos`: the one command. It mounts each product's commands and serves their toolsets."""

from __future__ import annotations

import getpass
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

import typer
from pydantic import ValidationError
from rich.markup import escape
from rich.table import Table

from quant_agent_os import __version__
from quant_agent_os.api import ApiKeyError, ApiUnavailableError
from quant_agent_os.api.server import DEFAULT_HOST, DEFAULT_PORT
from quant_agent_os.cli import data_app, keys_app, runs_app
from quant_agent_os.config import ConfigFileError, get_settings
from quant_agent_os.data import DirectoryDatasetStore
from quant_agent_os.mcp import MCPUnavailableError
from quant_agent_os.observability import configure_logging
from quant_agent_os.runs import RunStoreError, SqliteRunStore, StudyError, load_contract
from quant_agent_os.tenancy import DEFAULT_TENANT, TenantError, check_tenant
from quant_agent_os.tools import AccessFileError, FileAccessPolicy
from quant_analytics.selection import selection_report
from quant_app_factory.cli import app as factory_app
from quant_app_factory.hub_cli import app as hub_app
from quant_app_factory.legacy_cli import app as legacy_app
from quant_platform.acceptance import GoldFileError, load_gold, run_acceptance
from quant_platform.adapters import AdapterError, write_stub
from quant_platform.cli_common import (
    DatasetsOption,
    StoreOption,
    ToolsetsOption,
    console,
    errors,
    open_catalog,
    parse_toolsets,
)
from quant_platform.composition import DEFAULT_TOOLSETS
from quant_platform.onboarding import connect, doctor, init
from quant_platform.serve import known_secrets, serve_http, serve_stdio
from quant_platform.studies import open_holdout, register_study
from quant_research.cli import EmbedderOption, ModelOption
from quant_research.cli import app as research_app

if TYPE_CHECKING:
    from quant_platform.mapping import MappedDatasetStore

adapter_app = typer.Typer(
    help="Stub adapters: a typed file that maps a fund's source to a standard table.",
    no_args_is_help=True,
)


@adapter_app.command("new")
def adapter_new(
    name: Annotated[
        str, typer.Argument(help="Adapter name: lower case letters, digits, underscores.")
    ],
    table: Annotated[
        str, typer.Option("--table", help="Standard table: returns, prices, and so on.")
    ],
    out: Annotated[
        Path, typer.Option("--out", help="Folder to write the two files into (default: here).")
    ] = Path(),
    force: Annotated[
        bool, typer.Option("--force", help="Overwrite files that already exist.")
    ] = False,
) -> None:
    """Write NAME_adapter.py and test_NAME_adapter.py: the test fails until read is filled in."""
    try:
        written = write_stub(name, table, out, force=force)
    except AdapterError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    for path in written:
        typer.echo(f"Wrote {path}")


# Mounted under the core `data` group: `qaos data adapter new`. Core cannot import this module.
data_app.add_typer(adapter_app, name="adapter")

study_app = typer.Typer(
    help="Studies: register a contract before a search, see its gate, and open its holdout once.",
    no_args_is_help=True,
)
StudyRunsOption = Annotated[
    Path | None, typer.Option("--runs", help="SQLite run store (default: runs.db in the home).")
]
StudyTenantOption = Annotated[
    str, typer.Option("--tenant", help="The study's tenant on a multi-tenant server.")
]


def _study_store(runs: Path | None, *, create: bool = False) -> SqliteRunStore:
    path = runs or get_settings().runs_file
    if not create and not path.is_file():
        errors.print(f"[red]error:[/red] no run store at {path}.")
        raise typer.Exit(1)
    try:
        return SqliteRunStore(path)
    except RunStoreError as error:
        errors.print(f"[red]error:[/red] {escape(str(error))}")
        raise typer.Exit(1) from error


@study_app.command("new")
def study_new(
    contract: Annotated[Path, typer.Argument(help="The study's contract, a TOML file.")],
    principal: Annotated[
        str | None,
        typer.Option(
            "--principal",
            help="On a team server, whose untagged calls count (default: every caller's).",
        ),
    ] = None,
    tenant: StudyTenantOption = DEFAULT_TENANT,
    runs: StudyRunsOption = None,
) -> None:
    """Register CONTRACT: every matching call in this run store counts as its trial, there only."""
    try:
        loaded = load_contract(contract)
        with _study_store(runs, create=True) as store:
            study = register_study(store, loaded, tenant=check_tenant(tenant), principal=principal)
    except (StudyError, TenantError) as error:
        errors.print(f"[red]error:[/red] {escape(str(error))}")
        raise typer.Exit(1) from error
    console.print(
        f"Registered study [bold]{study.study_id}[/bold], contract sha256 {study.sha256[:16]}. "
        f'Tag its calls with study="{study.study_id}", start, and end inside '
        f"{loaded.in_sample.start} to {loaded.in_sample.end}."
    )


@study_app.command("show")
def study_show(
    study_id: Annotated[str, typer.Argument(help="The study's id.")],
    tenant: StudyTenantOption = DEFAULT_TENANT,
    runs: StudyRunsOption = None,
) -> None:
    """Print the study's contract, its gate from the run records, and its holdout's state."""
    with _study_store(runs) as store:
        study = store.get_study(study_id, tenant=tenant)
        if study is None:
            errors.print(f"[red]error:[/red] no study '{escape(study_id)}' in this run store.")
            raise typer.Exit(1)
        report = selection_report(study, store)
    console.print_json(
        data={
            "study": study.model_dump(mode="json"),
            "gate": report.gate,
            "selected": report.selected,
            "trials": report.trials.model_dump(mode="json"),
            "failed_checks": report.failed_checks,
            "holdout": report.holdout.model_dump(mode="json"),
        }
    )


@study_app.command("holdout")
def study_holdout(
    study_id: Annotated[str, typer.Argument(help="The study's id.")],
    candidate: Annotated[
        str, typer.Option("--candidate", help="The candidate's spec hash, from selection_report.")
    ],
    opened_by: Annotated[
        str | None, typer.Option("--by", help="Who opens it (default: this user's name).")
    ] = None,
    directory: Annotated[
        Path | None, typer.Option("--dir", help="Datasets directory (default: the home's).")
    ] = None,
    tenant: StudyTenantOption = DEFAULT_TENANT,
    runs: StudyRunsOption = None,
) -> None:
    """Spend the study's holdout: write the receipt, then run the candidate once on it."""
    root = directory or get_settings().datasets_dir
    if tenant != DEFAULT_TENANT:
        root = root / check_tenant(tenant)
    try:
        with _study_store(runs) as store:
            result = open_holdout(
                store,
                DirectoryDatasetStore(root),
                study_id,
                candidate,
                opened_by=opened_by or getpass.getuser(),
                tenant=tenant,
                policy=get_settings().policy(),
            )
    except StudyError as error:
        errors.print(f"[red]error:[/red] {escape(str(error))}")
        raise typer.Exit(1) from error
    console.print(result.statement)
    console.print_json(data=result.model_dump(mode="json"))
    if result.status != "ok":
        raise typer.Exit(1)


mapping_app = typer.Typer(
    help="Check and preview a mapping file (decision 0037) before it serves; nothing is written.",
    no_args_is_help=True,
)
SourceOption = Annotated[
    list[str] | None,
    typer.Option(
        "--source",
        help="NAME=ENV_VAR: a SQL source the mapping names, and the environment variable holding "
        "its URL. Repeat for each source.",
    ),
]
PREVIEW_COLUMNS = 10
"""The most columns `qaos mapping preview` prints."""


@contextmanager
def _mapped_store(path: Path, sources: list[str] | None) -> Iterator[MappedDatasetStore]:
    """Open ``path``'s mapping over read-only engines for ``sources``, or exit naming the problem.

    A URL comes from the environment, never the command line, and is never printed. The engines
    are disposed when the block ends.
    """
    from quant_platform.mapping import MappedDatasetStore, MappingError, load_mapping

    engines: dict[str, Any] = {}
    for item in sources or []:
        name, sep, variable = item.partition("=")
        if not (sep and name and variable):
            errors.print(f"[red]error:[/red] --source takes NAME=ENV_VAR, not {escape(item)!r}.")
            raise typer.Exit(2)
        url = os.environ.get(variable)
        if not url:
            errors.print(
                f"[red]error:[/red] {escape(variable)} is not set; it holds source "
                f"{escape(name)}'s URL."
            )
            raise typer.Exit(2)
        try:
            from quant_toolbox.data.sql import connect

            engines[name] = connect(url)
        except ImportError as error:
            errors.print(f"[red]error:[/red] {escape(str(error))}")
            raise typer.Exit(1) from error
        except Exception as error:  # the driver's text can quote the URL, so it is not shown
            errors.print(
                f"[red]error:[/red] source {escape(name)}'s URL in {escape(variable)} "
                "cannot be used."
            )
            raise typer.Exit(1) from error
    try:
        try:
            store = MappedDatasetStore(load_mapping(path, engines), engines)
        except MappingError as error:
            errors.print(f"[red]error:[/red] {escape(str(error))}")
            raise typer.Exit(1) from error
        yield store
    finally:
        for engine in engines.values():
            engine.dispose()


@mapping_app.command("check")
def mapping_check(
    mapping: Annotated[Path, typer.Argument(help="The mapping file, TOML.")],
    source: SourceOption = None,
) -> None:
    """Check MAPPING's settings, each source's connection, and every dataset it serves."""
    from quant_agent_os.data import DatasetError, UnknownDatasetError
    from quant_platform.mapping import MappingError
    from quant_platform.sql_store import DatasetReadError

    with _mapped_store(mapping, source) as store:
        try:
            store.check()
        except (ConnectionError, FileNotFoundError) as error:
            errors.print(f"[red]error:[/red] {escape(str(error))}")
            raise typer.Exit(1) from error
        failed = 0
        for dataset_id in store.ids():
            try:
                dataset = store.get(dataset_id)
            except (MappingError, DatasetReadError, DatasetError, UnknownDatasetError) as error:
                failed += 1
                errors.print(f"[red]refused[/red] {escape(dataset_id)}: {escape(str(error))}")
                continue
            info = dataset.info()
            console.print(
                f"[green]ok[/green] {escape(dataset_id)}: {info.rows} rows, {info.column_count} "
                f"columns, {info.first_index} to {info.last_index}"
            )
        total = len(store.ids())
    if failed:
        errors.print(f"{failed} of {total} datasets are refused; none is served partly.")
        raise typer.Exit(1)


@mapping_app.command("preview")
def mapping_preview(
    mapping: Annotated[Path, typer.Argument(help="The mapping file, TOML.")],
    dataset: Annotated[str, typer.Argument(help="A dataset id the mapping serves.")],
    rows: Annotated[int, typer.Option("--rows", min=1, max=20, help="Rows to show, 1 to 20.")] = 5,
    source: SourceOption = None,
) -> None:
    """Print DATASET's first ROWS rows as served, at most 10 columns."""
    from quant_agent_os.data import DatasetError, UnknownDatasetError
    from quant_platform.mapping import MappingError
    from quant_platform.sql_store import DatasetReadError

    with _mapped_store(mapping, source) as store:
        try:
            served = store.get(dataset)
        except (MappingError, DatasetReadError, DatasetError, UnknownDatasetError) as error:
            errors.print(f"[red]error:[/red] {escape(str(error))}")
            raise typer.Exit(1) from error
    names = list(served.columns)[:PREVIEW_COLUMNS]
    table = Table(served.index_name or "row", *names)
    index = served.index or [str(row) for row in range(served.rows)]
    for row in range(min(rows, served.rows)):
        table.add_row(index[row], *(f"{served.columns[name][row]:.6g}" for name in names))
    console.print(table)
    console.print(
        f"{min(rows, served.rows)} of {served.rows} rows and {len(names)} of "
        f"{len(served.columns)} columns, as tools would read dataset {escape(dataset)}."
    )


app = typer.Typer(
    help="Quant-Agent-OS: cited research and computed metrics for AI clients, over MCP.",
    no_args_is_help=True,
)
app.add_typer(research_app)
app.add_typer(data_app, name="data")
app.add_typer(keys_app, name="keys")
app.add_typer(factory_app, name="app", help="App Factory: generate tested Python applications.")
app.add_typer(hub_app, name="hub")
app.add_typer(
    legacy_app, name="legacy", help="Draft tools from existing Python: scan, edit, then wrap."
)
app.add_typer(runs_app, name="runs")
app.add_typer(study_app, name="study")


app.add_typer(mapping_app, name="mapping")
app.command()(connect)
app.command()(doctor)
app.command()(init)


def _show_version(value: bool) -> None:
    if value:
        console.print(f"qaos {__version__}")
        raise typer.Exit()


@app.callback()
def _root(
    _version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            help="Show the version and exit.",
            callback=_show_version,
            is_eager=True,
        ),
    ] = False,
) -> None:
    """Quant-Agent-OS: cited research and computed metrics for AI clients, over MCP."""
    try:
        settings = get_settings()
        configure_logging(
            settings.log_level, secrets=known_secrets(), log_format=settings.log_format
        )
    except (ConfigFileError, ValidationError, ValueError) as error:
        errors.print(f"[red]error:[/red] {escape(str(error))}")
        raise typer.Exit(1) from error


def _serve_stdio(
    toolsets: str | None,
    store: str | None,
    datasets: Path | None,
    runs: Path | None,
    record: bool,
    embedder: EmbedderOption,
    embedding_model: str | None,
) -> None:
    catalog, research = open_catalog(
        parse_toolsets(toolsets),
        store,
        datasets,
        chosen=toolsets is not None,
        embedder=embedder,
        embedding_model=embedding_model,
    )
    try:
        serve_stdio(catalog, runs=runs, record=record)
    except MCPUnavailableError as error:
        errors.print(f"[red]error:[/red] {escape(str(error))}")
        raise typer.Exit(1) from error
    finally:
        if research is not None:
            research.close()


def _serve_http(
    toolsets: str | None,
    store: str | None,
    datasets: Path | None,
    runs: Path | None,
    keys: Path | None,
    host: str,
    port: int,
    allowed_host: list[str],
    embedder: EmbedderOption,
    embedding_model: str | None,
    access_file: Path | None,
    sign_in: Path | None,
) -> None:
    from quant_platform.identity.sign_in import SignInError

    access_file = access_file or get_settings().access_file
    try:
        access = FileAccessPolicy(access_file) if access_file is not None else None
    except AccessFileError as error:
        errors.print(f"[red]error:[/red] {escape(str(error))}")
        raise typer.Exit(1) from error
    catalog, research = open_catalog(
        parse_toolsets(toolsets),
        store,
        datasets,
        chosen=toolsets is not None,
        embedder=embedder,
        embedding_model=embedding_model,
        access=access,
    )
    try:
        serve_http(
            catalog,
            keys=keys,
            runs=runs,
            host=host,
            port=port,
            allowed_hosts=allowed_host,
            sign_in=sign_in,
        )
    except (
        ApiKeyError,
        ApiUnavailableError,
        MCPUnavailableError,
        RunStoreError,
        SignInError,
    ) as error:
        errors.print(f"[red]error:[/red] {escape(str(error))}")
        raise typer.Exit(1) from error
    finally:
        if research is not None:
            research.close()


@app.command("eval")
def evaluate(
    gold: Annotated[Path, typer.Option("--gold", help="The agreed test cases, a TOML file.")],
    output_format: Annotated[
        str, typer.Option("--format", help="Report format: 'markdown' or 'json'.")
    ] = "markdown",
    store: StoreOption = None,
    datasets: DatasetsOption = None,
    access: Annotated[
        Path | None,
        typer.Option(
            help="An access file, so each case reaches what its caller would "
            "(default: QUANT_AGENT_OS_ACCESS_FILE). With one, a case that names no caller fails."
        ),
    ] = None,
) -> None:
    """Run agreed test cases against the served tools, and write a report to attach to acceptance.

    Each case runs as the caller it names, or the file's [caller]; with an access file, as the
    server would apply it. It exits 0 when every case passes, 1 when any fails, and 2 when the
    cases or the access file cannot be read.
    """
    if output_format not in ("markdown", "json"):
        errors.print(f"[red]error:[/red] --format is 'markdown' or 'json', not {output_format!r}.")
        raise typer.Exit(2)
    try:
        cases, digest = load_gold(gold)
    except GoldFileError as error:
        errors.print(f"[red]error:[/red] {escape(str(error))}")
        raise typer.Exit(2) from error
    access = access or get_settings().access_file
    try:
        policy = FileAccessPolicy(access) if access is not None else None
    except AccessFileError as error:
        errors.print(f"[red]error:[/red] {escape(str(error))}")
        raise typer.Exit(2) from error
    catalog, research = open_catalog(
        list(DEFAULT_TOOLSETS), store, datasets, chosen=False, access=policy
    )
    try:
        report = run_acceptance(catalog, cases, digest)
    finally:
        if research:
            research.close()
    sys.stdout.write(
        report.markdown()
        if output_format == "markdown"
        else report.model_dump_json(indent=2) + "\n"
    )
    if not report.passed:
        raise typer.Exit(1)


@app.command()
def serve(
    http: Annotated[
        bool,
        typer.Option(
            "--http", help="Serve over HTTP, for callers with an API key or token, not stdio."
        ),
    ] = False,
    toolsets: ToolsetsOption = None,
    store: StoreOption = None,
    datasets: DatasetsOption = None,
    runs: Annotated[
        Path | None, typer.Option(help="Run store (default: runs.db in the home).")
    ] = None,
    embedder: EmbedderOption = None,
    embedding_model: ModelOption = None,
    record: Annotated[
        bool,
        typer.Option("--record/--no-record", help="Persist every call as a run (stdio only)."),
    ] = True,
    keys: Annotated[
        Path | None,
        typer.Option(help="With --http: API keys file (default: api-keys.toml in the home)."),
    ] = None,
    host: Annotated[
        str, typer.Option(help="With --http: address to bind; loopback by default.")
    ] = DEFAULT_HOST,
    port: Annotated[int, typer.Option(help="With --http: port to listen on.")] = DEFAULT_PORT,
    allowed_host: Annotated[
        list[str] | None,
        typer.Option(
            help="With --http: a public host name clients use (repeat); loopback is always allowed."
        ),
    ] = None,
    access: Annotated[
        Path | None,
        typer.Option(
            help="With --http: an access file saying which groups reach which tools and datasets "
            "(default: QUANT_AGENT_OS_ACCESS_FILE). Without one, any key reaches everything served."
        ),
    ] = None,
    sign_in: Annotated[
        Path | None,
        typer.Option(
            "--sign-in",
            help="With --http: a sign-in file naming the identity providers whose tokens are "
            "accepted beside keys (default: QUANT_AGENT_OS_SIGN_IN_FILE; none: keys only).",
        ),
    ] = None,
) -> None:
    """Serve the toolsets' tools, resources, and prompts to an AI client.

    Over stdio by default, for a client that launches the server; messages go to stderr because
    stdout carries the protocol. With --http, it serves MCP at /mcp and REST at /v1 to callers
    with a key from `qaos keys new`, and with a sign-in file to users signed in by the firm's
    identity provider (decision 0028). Every call is recorded with its principal, and the server
    does not start without a key or sign-in, or without a run store. Put TLS and rate limiting
    in a reverse proxy before binding anything but loopback (decision 0012). The research store
    opens read-only. Permissions come from QUANT_AGENT_OS_GRANTED_PERMISSIONS (read-only by
    default).
    """
    if http:
        if not record:
            errors.print("[red]error:[/red] --http always records; remove --no-record.")
            raise typer.Exit(2)
        _serve_http(
            toolsets,
            store,
            datasets,
            runs,
            keys,
            host,
            port,
            allowed_host or [],
            embedder,
            embedding_model,
            access,
            sign_in,
        )
        return
    if (
        keys is not None
        or host != DEFAULT_HOST
        or port != DEFAULT_PORT
        or allowed_host
        or access
        or sign_in
    ):
        errors.print(
            "[red]error:[/red] --keys, --host, --port, --allowed-host, --access, and --sign-in "
            "need --http."
        )
        raise typer.Exit(2)
    _serve_stdio(toolsets, store, datasets, runs, record, embedder, embedding_model)


@app.command("catalog")
def catalog_command(
    toolsets: ToolsetsOption = None,
    store: StoreOption = None,
    datasets: DatasetsOption = None,
) -> None:
    """List what `qaos serve` would offer: tools, resource templates, and prompts."""
    catalog, research = open_catalog(
        parse_toolsets(toolsets), store, datasets, chosen=toolsets is not None
    )
    try:
        table = Table(title="Quant-Agent-OS catalog")
        for column in ("Kind", "Name", "Description"):
            table.add_column(column)
        for spec in catalog.tools:
            table.add_row("tool", spec.name, spec.description)
        for resource in catalog.resources:
            table.add_row("resource", resource.uri_template, resource.description)
        for prompt in catalog.prompts:
            table.add_row("prompt", prompt.name, prompt.description)
        for view in catalog.views:
            table.add_row("view", view.uri, view.description)
        console.print(table)
    finally:
        if research is not None:
            research.close()


def main() -> None:
    """Run the command-line interface."""
    app()


if __name__ == "__main__":
    main()
