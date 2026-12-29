"""Getting started: `qaos init` makes the home, `connect` a client's config, `doctor` the checks."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
from collections.abc import Callable, Mapping
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.markup import escape
from rich.table import Table

from quant_agent_os import __version__
from quant_agent_os.api import ApiKeyError, load_keys
from quant_agent_os.config import get_settings, home_dir
from quant_agent_os.data import (
    UNITS_FILE,
    DatasetError,
    DirectoryDatasetStore,
    declared_units,
    read_units_file,
    write_units,
)
from quant_agent_os.runs import RunStoreError, check_run_store
from quant_agent_os.tools import READ_ONLY, AccessFileError
from quant_agent_os.tools.access import load_access_rules
from quant_platform.cli_common import console, errors
from quant_platform.composition import DEFAULT_TOOLSETS, available_toolsets
from quant_research import open_research
from quant_research.infrastructure.postgres_store import is_postgres_url
from quant_research.infrastructure.store_common import StoreError

SAMPLE = Path(__file__).parent / "sample"
SERVER_NAME = "quant-agent-os"
DESKTOP_FILE = "claude_desktop_config.json"
# Each extra, the module that shows it is installed, and what is lost without it.
EXTRAS = {
    "server": ("mcp", "`qaos serve` cannot run"),
    "analytics": ("numpy", "no metrics tools"),
    "pdf": ("pypdf", "PDFs are skipped at ingestion"),
    "parquet": ("pyarrow", "`qaos data add` takes CSV only"),
    "postgres": ("psycopg", "SQLite stores only"),
    "factory": ("pytemplate", "`qaos app` cannot run"),
}


class Client(StrEnum):
    """Clients `qaos connect` knows how to configure."""

    CLAUDE = "claude"
    CLAUDE_DESKTOP = "claude-desktop"
    CURSOR = "cursor"
    VSCODE = "vscode"


def client_config_path(client: Client) -> Path:
    """Return where ``client`` reads a project's MCP configuration, relative to the project.

    Claude Desktop has no project file: its file is in the user's application data, see
    ``desktop_config_path``. The name here is that file's name.
    """
    return {
        Client.CLAUDE: Path(".mcp.json"),
        Client.CLAUDE_DESKTOP: Path(DESKTOP_FILE),
        Client.CURSOR: Path(".cursor") / "mcp.json",
        Client.VSCODE: Path(".vscode") / "mcp.json",
    }[client]


def desktop_config_path(
    platform: str = sys.platform, environ: Mapping[str, str] = os.environ
) -> Path | None:
    """Return Claude Desktop's config file on ``platform``, or None where it cannot be found.

    macOS keeps it in the user's Application Support folder; Windows in ``%APPDATA%``.
    """
    if platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Claude" / DESKTOP_FILE
    if platform == "win32" and environ.get("APPDATA"):
        return Path(environ["APPDATA"]) / "Claude" / DESKTOP_FILE
    return None


def server_entry(client: Client, command: str = "qaos", home: str | None = None) -> dict[str, Any]:
    """Return the MCP server entry for ``client``, with ``home`` if it is not the default."""
    entry: dict[str, Any] = {"command": command, "args": ["serve"]}
    if client is Client.VSCODE:
        entry = {"type": "stdio", **entry}
    if home:
        entry["env"] = {"QUANT_AGENT_OS_HOME": home}
    return entry


def _servers_key(client: Client) -> str:
    return "servers" if client is Client.VSCODE else "mcpServers"


def _load_config(path: Path, key: str) -> dict[str, Any]:
    """Return the JSON object in ``path`` (empty if missing), or raise if it cannot be updated."""
    config = json.loads(path.read_text("utf-8")) if path.exists() else {}
    if not isinstance(config, dict) or not isinstance(config.get(key, {}), dict):
        raise ValueError("expected a JSON object")
    return config


def _write_atomic(path: Path, text: str) -> None:
    """Replace ``path`` with ``text`` through a temporary file in the same folder."""
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if path.exists():
            shutil.copymode(path, name)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _connect_desktop(write: bool) -> None:
    """Print Claude Desktop's entry, or merge it into Desktop's own config file with --write."""
    command = shutil.which("qaos") or "qaos"
    # Desktop starts servers without the user's shell, so the home is always written, absolute.
    entry = server_entry(Client.CLAUDE_DESKTOP, command, os.path.abspath(home_dir()))
    if not write:
        typer.echo(json.dumps({"mcpServers": {SERVER_NAME: entry}}, indent=2))
        errors.print(
            "Merge this into claude_desktop_config.json (macOS and Windows), "
            "or run again with --write on macOS or Windows."
        )
        return
    path = desktop_config_path(sys.platform, os.environ)
    if path is None:
        errors.print(
            "[red]error:[/red] --write needs macOS or Windows: Claude Desktop runs only there, "
            "and its config folder is not known elsewhere. Nothing was changed."
        )
        raise typer.Exit(1)
    try:
        config = _load_config(path, "mcpServers")
    except (OSError, ValueError) as error:
        errors.print(
            f"[red]error:[/red] cannot update {escape(str(path))}: {escape(str(error))}. "
            "Nothing was changed."
        )
        raise typer.Exit(1) from error
    existed = path.exists()
    backup = path.with_name(path.name + ".bak")
    path.parent.mkdir(parents=True, exist_ok=True)
    if existed:
        shutil.copy2(path, backup)
    config.setdefault("mcpServers", {})[SERVER_NAME] = entry
    _write_atomic(path, json.dumps(config, indent=2) + "\n")
    kept = (
        f"the previous file is in {escape(str(backup))}" if existed else "no earlier file existed"
    )
    console.print(
        f"Wrote {SERVER_NAME} to {escape(str(path))}; {kept}. "
        "Quit Claude Desktop fully (Cmd+Q on macOS) and reopen it, since it reads this file "
        "only when it starts."
    )


def connect(
    client: Annotated[Client, typer.Argument(help="The client to configure.")],
    write: Annotated[
        bool, typer.Option("--write", help="Write the project's config file, not just print it.")
    ] = False,
    project: Annotated[
        Path | None,
        typer.Option(
            "--project",
            help="The project directory that holds the config file (not for claude-desktop).",
        ),
    ] = None,
) -> None:
    """Print a client's MCP configuration for this server, or write it with --write.

    Writing keeps the file's other servers and replaces only this one. Clients that start
    servers with a short PATH need the full command path, so that is what it uses.
    claude-desktop writes Desktop's own config file in the user's application data instead of a
    project file, so --project is refused for it.
    """
    if client is Client.CLAUDE_DESKTOP:
        if project is not None:
            raise typer.BadParameter(
                "Claude Desktop reads one file in the user's application data, so --project "
                "does not apply to it.",
                param_hint="--project",
            )
        _connect_desktop(write)
        return
    command = shutil.which("qaos") or "qaos"
    key = _servers_key(client)
    entry = server_entry(client, command, os.environ.get("QUANT_AGENT_OS_HOME"))
    if not write:
        typer.echo(json.dumps({key: {SERVER_NAME: entry}}, indent=2))
        errors.print(f"Put this in {client_config_path(client)}, or run again with --write.")
        return
    path = (Path(".") if project is None else project) / client_config_path(client)
    try:
        config = _load_config(path, key)
    except (OSError, ValueError) as error:
        errors.print(
            f"[red]error:[/red] cannot update {path}: {escape(str(error))}. Nothing was changed."
        )
        raise typer.Exit(1) from error
    config.setdefault(key, {})[SERVER_NAME] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2) + "\n", "utf-8")
    console.print(f"Wrote {SERVER_NAME} to {path}. Restart {client.value} to use it.")


def init(
    sample: Annotated[
        bool, typer.Option("--sample", help="Also load a small sample corpus and dataset.")
    ] = False,
) -> None:
    """Create the home, and with --sample load a sample to try. An existing store is kept."""
    settings = get_settings()
    settings.datasets_dir.mkdir(parents=True, exist_ok=True)
    console.print(f"Home: {home_dir()}")
    if sample:
        if is_postgres_url(settings.store) or Path(settings.store).exists():
            console.print("A knowledge store exists, so the sample corpus was not added to it.")
        else:
            with open_research(settings.store) as research:
                result = research.ingest.ingest(SAMPLE / "corpus")
            console.print(f"Sample corpus: {result.chunks} chunks in {settings.store}.")
        store = DirectoryDatasetStore(settings.datasets_dir)
        if "monthly-returns" in store.ids():
            console.print("A dataset named monthly-returns exists, so it was kept.")
        else:
            write_units(store.root, "decimal", "monthly-returns")  # its returns are decimals
            store.put("monthly-returns", SAMPLE / "datasets" / "monthly-returns.csv")
            console.print("Sample dataset: monthly-returns (decimal returns).")
    console.print(
        "Next: `qaos connect claude` (or cursor, vscode); `qaos doctor` checks the setup."
    )


def _check_sign_in(path: Path, add: Callable[[str, str, str], None], *, access: bool) -> None:
    """Add the sign-in rows: the file, and each provider's settings. It contacts no provider."""
    from quant_agent_os.config import SecretConfigError, secret_sources
    from quant_platform.identity.sign_in import (
        SignInError,
        kind_gap,
        load_sign_in_file,
        scope_gap,
    )

    try:
        sign_in = load_sign_in_file(path)
    except SignInError as error:
        add("sign-in", "fail", str(error))
        return
    count = len(sign_in.authorization_servers)
    add("sign-in", "ok", f"on for {sign_in.resource}, {count} identity provider(s)")
    problem = ""
    try:
        missing: set[str | None] = set(sign_in.missing_secrets(secret_sources()))
    except SecretConfigError as error:
        problem = str(error)  # a secret given twice, or an unreadable file: fails every provider
        missing = {server.client_secret_env for server in sign_in.authorization_servers}
    for server in sign_in.authorization_servers:
        if server.jwks:
            claims = f"audiences {', '.join(server.audiences + server.client_ids)}"
            add(
                f"sign-in: {server.issuer}",
                "ok",
                f"complete; checks signatures against its keys (verify = jwks), {claims}",
            )
            if gap := scope_gap(server.scope_map):
                add(f"sign-in scopes: {server.issuer}", "warn", gap)
            if gap := kind_gap(server.client_ids, server.token_use):
                add(f"sign-in tokens: {server.issuer}", "warn", gap)
        elif server.client_secret_env in missing:
            add(
                f"sign-in: {server.issuer}",
                "fail",
                problem
                or (
                    f"set {server.client_secret_env} (or {server.client_secret_env}_FILE) to its "
                    "introspection client secret"
                ),
            )
        else:
            claims = f"tenant claim {server.tenant_claim or '(none)'}, "
            claims += f"groups claim {server.groups_claim or '(none)'}"
            add(f"sign-in: {server.issuer}", "ok", f"complete; tenant {server.tenant}, {claims}")
    if not access:
        add("sign-in access", "warn", "no access file, so every signed-in user reaches everything")


def doctor() -> None:
    """Check the home, stores, datasets, extras, and permissions, and say how to fix what is off.

    It changes nothing, and its output holds no secrets, so it can go in a support ticket.
    """
    settings = get_settings()
    rows: list[tuple[str, str, str]] = []

    def add(check: str, status: str, detail: str) -> None:
        rows.append((check, status, detail))

    add("version", "ok", __version__)

    home = home_dir()
    if home.is_dir():
        add("home", "ok", str(home))
    else:
        add("home", "warn", f"{home} does not exist; run `qaos init`.")

    summary = settings.public_summary()
    if is_postgres_url(settings.store) or Path(settings.store).is_file():
        try:
            with open_research(settings.store, read_only=True):
                add("knowledge store", "ok", summary["store"])
        except StoreError as error:
            add("knowledge store", "fail", str(error))
    else:
        add(
            "knowledge store",
            "warn",
            f"none at {summary['store']}; run `qaos ingest DIR` or `qaos init --sample`.",
        )

    try:
        datasets = DirectoryDatasetStore(settings.datasets_dir)
        ids = datasets.ids()
        if ids:
            add("datasets", "ok", f"{len(ids)} in {settings.datasets_dir}")
            units = read_units_file(settings.datasets_dir / UNITS_FILE)
            undeclared = [one for one in ids if declared_units(units, one) is None]
            if undeclared:
                named = ", ".join(undeclared[:3]) + (", ..." if len(undeclared) > 3 else "")
                add(
                    "units",
                    "warn",
                    f"{len(undeclared)} datasets declare no return units ({named}), so tools "
                    "refuse to read them as returns; run `qaos data units decimal` (or percent, "
                    "with --id for one).",
                )
            else:
                add("units", "ok", "every dataset declares its return units")
        else:
            add("datasets", "warn", f"none in {settings.datasets_dir}; run `qaos data add FILE`.")
    except (DatasetError, OSError) as error:
        add("datasets", "fail", str(error))

    if settings.runs_file.is_file():
        try:
            check_run_store(settings.runs_file)
            add("run store", "ok", str(settings.runs_file))
        except RunStoreError as error:
            add("run store", "fail", str(error))
    else:
        add("run store", "ok", f"none yet at {settings.runs_file}; the first call creates it")

    if settings.api_keys_file.is_file():
        try:
            keys = load_keys(settings.api_keys_file)
            expired = sum(key.expired for key in keys)
            shown = f"{len(keys)} configured" + (f", {expired} expired" if expired else "")
            add("API keys", "ok", shown)
            if not settings.access_file and any(key.groups for key in keys):
                add("groups", "warn", "keys name groups, but no access file applies them")
        except ApiKeyError as error:
            add("API keys", "fail", str(error))
    else:
        add("API keys", "ok", "none; only `qaos serve --http` needs them (`qaos keys new`)")

    if settings.access_file:
        try:
            add("access file", "ok", f"groups: {len(load_access_rules(settings.access_file))}")
        except AccessFileError as error:
            add("access file", "fail", str(error))

    if settings.sign_in_file is None:
        add("sign-in", "ok", "off; `qaos serve --http` takes API keys only")
    else:
        _check_sign_in(settings.sign_in_file, add, access=settings.access_file is not None)

    for extra, (module, without) in EXTRAS.items():
        if importlib.util.find_spec(module) is not None:
            add(f"extra: {extra}", "ok", "installed")
        else:
            status = "fail" if extra == "server" else "info"
            add(f"extra: {extra}", status, f"not installed: {without}")
    served = [name for name in DEFAULT_TOOLSETS if name in available_toolsets()]
    add("default toolsets", "ok", ", ".join(served))

    wider = sorted(p.value for p in settings.granted_permissions - READ_ONLY)
    if wider:
        add("permissions", "warn", f"wider than read-only: {', '.join(wider)}")
    else:
        add("permissions", "ok", "read-only")
    if settings.preapproved_permissions:
        names = ", ".join(sorted(p.value for p in settings.preapproved_permissions))
        add(
            "pre-approved",
            "warn",
            f"every tool runs without an approval for: {names}; name the tools instead with "
            "QUANT_AGENT_OS_PREAPPROVED_TOOLS",
        )
    if summary["preapproved_tools"] != "(none)":
        add(
            "pre-approved tools",
            "info",
            f"run without an approval: {summary['preapproved_tools']} (a server warns at start-up "
            "about a name it does not serve)",
        )

    for old, new in (
        (Path(".quant-research") / "knowledge.db", "knowledge.db"),
        (home / "factory-runs.db", "runs.db"),
    ):
        if old.is_file():
            add("old location", "warn", f"{old} is no longer read; the home uses {home / new}.")

    colours = {"ok": "green", "info": "cyan", "warn": "yellow", "fail": "red"}
    table = Table(title="qaos doctor")
    for column in ("Check", "Status", "Detail"):
        table.add_column(column, overflow="fold")
    for check, status, detail in rows:
        table.add_row(check, f"[{colours[status]}]{status}[/{colours[status]}]", escape(detail))
    console.print(table)
    if any(status == "fail" for _, status, _ in rows):
        raise typer.Exit(1)
