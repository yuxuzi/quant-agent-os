"""`qaos hub`: a firm's hub in five commands: create it, add a project, check it, move its pin,
and qualify a release before moving to it.

Each command is a shorter way to do what `qaos app` and uv already do, with the hub's conventions
filled in: `hub new` is `qaos app new agent-tool/firm-hub NAME` with every default taken and no
answers file left behind; `hub add` names the project after the hub's prefix and joins it to the
hub's workspace; `hub check` runs every check of the hub and its members; `hub upgrade` moves the
hub's one pin; `hub qualify` installs a release in a clean home and checks what it generates.
Programs run through `run_command`, which scrubs the environment and kills a timed-out tree.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import platform
import re
import shutil
import tempfile
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from quant_agent_os import __version__
from quant_agent_os.runtime.runner import CommandResult, run_command
from quant_app_factory import cli as factory_cli
from quant_app_factory.domain.planner import PRESELECTED_COMPONENTS
from quant_app_factory.infrastructure.hub_join import (
    HubJoinError,
    apply_join,
    find_hub,
    plan_join,
)

app = typer.Typer(
    help="A firm's hub: create it, add projects, check it, move its pin, qualify a release.",
    no_args_is_help=True,
)
console = Console()
errors = Console(stderr=True, soft_wrap=True)
REPOSITORY = "https://github.com/yuxuzi/quant-agent-os"
EXTRAS = "analytics,server,factory"
CHECKS = ("uv run ruff check .", "uv run ruff format --check .", "uv run mypy", "uv run pytest -q")
# A project kind's short name in the hub: `hub add data-quality` in hub `bw` is `bw-data`.
SHORT_NAMES = {
    "data-quality": "data",
    "performance-report": "performance",
    "risk-monitor": "risk",
    "fund-dashboard": "dashboard",
    "strategy-backtest": "backtest",
    "alpha-research": "research",
    "quant-lab": "lab",
}
CHECK_TIMEOUT = 1800.0
SYNC_TIMEOUT = 900.0


def _fail(message: str) -> typer.Exit:
    errors.print(f"[red]{escape(message)}[/red]")
    return typer.Exit(code=1)


def _hub_or_fail(start: Path) -> Path:
    hub = find_hub(start)
    if hub is None:
        raise _fail(
            f"No firm hub at or above {start}: run this inside a hub (a pyproject.toml with "
            "[tool.uv.workspace] and a quant-agent-os source), or create one with `qaos hub new`."
        )
    return hub


def hub_prefix(hub: Path) -> str:
    """The hub's package name (its prefix), from the root pyproject's build backend."""
    data = tomllib.loads((hub / "pyproject.toml").read_text("utf-8"))
    module = data.get("tool", {}).get("uv", {}).get("build-backend", {}).get("module-name")
    if isinstance(module, str) and module:
        return module
    return str(data.get("project", {}).get("name", hub.name)).split("-")[0]


def hub_pin(hub: Path) -> str | None:
    """The quant-agent-os source the hub installs, as `qaos app new --source` takes it."""
    data = tomllib.loads((hub / "pyproject.toml").read_text("utf-8"))
    source = data.get("tool", {}).get("uv", {}).get("sources", {}).get("quant-agent-os", {})
    if "git" in source:
        rev = source.get("rev") or source.get("tag")
        return f"git+{source['git']}" + (f"@{rev}" if rev else "")
    if "path" in source:
        return str((hub / source["path"]).resolve())
    return None


def _create(spec: dict[str, Any], *, yes: bool) -> None:
    """Write ``spec`` to a temporary file and create it, as `qaos app create` does."""
    factory = factory_cli.default_factory()
    check = factory.check_spec(spec)
    if check.spec_toml is None or not check.ready:
        for problem in check.problems:
            errors.print(f"[red]{problem.field}: {escape(problem.message)}[/red]")
        raise typer.Exit(code=1)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"{spec['name']}.toml"
        path.write_text(check.spec_toml, "utf-8")
        factory_cli.create(path, yes=yes, checks=True, runs=None, check_connection=False)


@app.command("new")
def new(
    name: Annotated[str, typer.Argument(help="The hub's name, a lowercase slug (brackwater-hub).")],
    prefix: Annotated[
        str | None,
        typer.Option(help="The hub's package name (bw: bw.core, bw.strategies, and `uv run bw`)."),
    ] = None,
    source: Annotated[
        str | None,
        typer.Option(help="Where the hub installs quant-agent-os from. Default: this release."),
    ] = None,
    description: Annotated[str, typer.Option(help="One line about the hub.")] = "",
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Create without asking.")] = False,
) -> None:
    """Create a firm's hub: a SQL warehouse reader, example strategies, the server, and tutorials.

    It runs the hub's checks, so it finishes green or says what failed. Then:
    `cd NAME && uv run PREFIX demo && uv run PREFIX backtest all`.
    """
    spec: dict[str, Any] = {
        "name": name,
        "template": "agent-tool",
        "profile": "firm-hub",
        "description": description or f"{name}: the firm's quant hub",
        "output_dir": Path.cwd().as_posix(),
        "components": [],
        "answers": {} if prefix is None else {"hub_prefix": prefix},
        "settings": {},
    }
    if source is not None:
        spec["quant_agent_os_source"] = source
    _create(spec, yes=yes)
    chosen = hub_prefix(Path.cwd() / name)
    console.print(
        f"\nNext:\n  cd {name}\n  uv run {chosen} demo           # a demo warehouse\n"
        f"  uv run {chosen} backtest all   # every example strategy\n"
        "Then read README.md: docs/analyst.md, docs/developer.md, docs/deploy.md.",
        soft_wrap=True,
        highlight=False,
    )


@app.command("add")
def add(
    kind: Annotated[
        str,
        typer.Argument(help=f"What to add: {', '.join(SHORT_NAMES)}, or TEMPLATE/PROFILE."),
    ],
    name: Annotated[
        str | None, typer.Argument(help="Project name. Default: PREFIX-<short kind>.")
    ] = None,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Create without asking.")] = False,
) -> None:
    """Add a project to the hub you are in: generated at its root, joined to its workspace."""
    hub = _hub_or_fail(Path.cwd())
    template, profile = factory_cli._resolve_target(kind, None, None)
    if template is None or profile is None:
        raise _fail(f"Name a kind ({', '.join(SHORT_NAMES)}) or TEMPLATE/PROFILE; got {kind!r}.")
    project = name or f"{hub_prefix(hub)}-{SHORT_NAMES.get(kind, profile)}"
    spec: dict[str, Any] = {
        "name": project,
        "template": template,
        "profile": profile,
        "description": f"{project}, in the hub {hub.name}",
        "output_dir": hub.as_posix(),
        "components": list(PRESELECTED_COMPONENTS.get((template, profile), ())),
        "answers": {},
        "settings": {},
    }
    pin = hub_pin(hub)
    if pin is not None:
        spec["quant_agent_os_source"] = pin
    _create(spec, yes=yes)
    try:
        plan = plan_join(hub, hub / project)
        if plan.changes:
            apply_join(plan)
    except HubJoinError as error:
        raise _fail(f"Created {project}, but not joined: {error}") from error
    console.print(
        f"Added {project} to the hub {hub.name}. Its tests: cd {project} && uv run pytest"
    )


@dataclass(frozen=True)
class CheckRow:
    """One check of one project."""

    project: str
    check: str
    result: CommandResult

    @property
    def last_line(self) -> str:
        """The last line the check printed, for the summary."""
        text = (self.result.stdout_tail or self.result.stderr_tail).strip().splitlines()
        return text[-1][:120] if text else ""


def _members(hub: Path) -> list[Path]:
    """The hub's workspace members with their own tests; the server is checked from the root."""
    data = tomllib.loads((hub / "pyproject.toml").read_text("utf-8"))
    names = data.get("tool", {}).get("uv", {}).get("workspace", {}).get("members", [])
    return [
        hub / str(member)
        for member in names
        if str(member) != "server" and (hub / str(member) / "pyproject.toml").is_file()
    ]


def run_checks(
    hub: Path,
    *,
    env: dict[str, str] | None = None,
    projects: list[Path] | None = None,
    log_dir: Path | None = None,
) -> list[CheckRow]:
    """``uv sync``, then ruff, the format check, mypy, and pytest in the hub and each member.

    Every check runs, after a failure too, so the summary names every failure. Each check prints
    one line as it finishes, so a long run shows where it is. ``log_dir`` keeps each check's output
    in a file of its own.
    """
    rows: list[CheckRow] = []
    sync = run_command(["uv", "sync"], cwd=hub, timeout=SYNC_TIMEOUT, extra_env=env)
    rows.append(CheckRow(".", "uv sync", sync))
    _progress("hub", "uv sync", sync)
    for project in [hub, *(projects if projects is not None else _members(hub))]:
        label = "." if project == hub else project.name
        for check in CHECKS:
            result = run_command(
                check.split(), cwd=project, timeout=CHECK_TIMEOUT, extra_env=env, tail_chars=20_000
            )
            rows.append(CheckRow(label, check.removeprefix("uv run "), result))
            _progress("hub" if label == "." else label, check.removeprefix("uv run "), result)
            if log_dir is not None:
                log_dir.mkdir(parents=True, exist_ok=True)
                step = re.sub(r"[^a-z]+", "-", check.removeprefix("uv run ")).strip("-")
                name = "hub" if label == "." else label
                (log_dir / f"{name}-{step}.log").write_text(
                    result.stdout_tail + result.stderr_tail, "utf-8"
                )
    return rows


def _progress(project: str, step: str, result: CommandResult) -> None:
    """One line for a finished step: ``hub · pytest ok (99 s)``."""
    status = "ok" if result.ok else "[red]FAIL[/red]"
    console.print(f"{project} · {step} {status} ({round(result.duration_ms / 1000)} s)")


def _print_rows(rows: list[CheckRow]) -> bool:
    table = Table("project", "check", "result", "last line")
    for row in rows:
        status = "[green]pass[/green]" if row.result.ok else "[red]FAIL[/red]"
        table.add_row(row.project, row.check, status, escape(row.last_line))
    console.print(table)
    return all(row.result.ok for row in rows)


@app.command("check")
def check() -> None:
    """Run every check of the hub you are in: uv sync, ruff, format, mypy, pytest, per project."""
    hub = _hub_or_fail(Path.cwd())
    if not _print_rows(run_checks(hub)):
        raise typer.Exit(code=1)


PIN_LINE = re.compile(r'^(quant-(?:agent-os|toolbox)\s*=\s*\{[^}]*\brev\s*=\s*")([^"]+)(")', re.M)


@app.command("upgrade")
def upgrade(
    tag: Annotated[str, typer.Argument(help="The release to move to, such as v1.4.0.")],
    checks: Annotated[
        bool, typer.Option("--checks/--no-checks", help="Run every check after relocking.")
    ] = True,
) -> None:
    """Move the hub's one quant-agent-os pin to TAG, relock, and run every check.

    Run `qaos hub qualify TAG` first. Then read the release's "For firms" section and delete each
    `# firm code:` workaround it closes, and rerun parity.
    """
    hub = _hub_or_fail(Path.cwd())
    path = hub / "pyproject.toml"
    text = path.read_text("utf-8")
    pins = PIN_LINE.findall(text)
    if not pins:
        raise _fail(
            f"{path} pins quant-agent-os by path or without a rev; edit [tool.uv.sources] by hand."
        )
    before = sorted({rev for _, rev, _ in pins})
    path.write_text(PIN_LINE.sub(lambda match: f"{match[1]}{tag}{match[3]}", text), "utf-8")
    console.print(f"Pin: {', '.join(before)} -> {tag} in {path}")
    lock = run_command(["uv", "lock"], cwd=hub, timeout=SYNC_TIMEOUT)
    if not lock.ok:
        path.write_text(text, "utf-8")
        raise _fail(f"uv lock failed; the pin is back to {', '.join(before)}.\n{lock.stderr_tail}")
    if re.fullmatch(r"[0-9a-f]{7,40}", tag):  # a commit, such as a release candidate: no notes
        console.print(f"Locked at commit {tag}: {REPOSITORY}/commit/{tag}")
    else:
        console.print(f"Locked. Release notes (read 'For firms'): {REPOSITORY}/releases/tag/{tag}")
    if checks and not _print_rows(run_checks(hub)):
        raise typer.Exit(code=1)


def _manifest_lines(
    tag: str, version: str, seconds: float, hub: Path, member: Path, rows: list[CheckRow]
) -> list[str]:
    def q(value: object) -> str:
        return json.dumps(value)  # a TOML basic string is a JSON string

    lock = (hub / "uv.lock").read_text("utf-8") if (hub / "uv.lock").is_file() else ""
    found = re.search(r"quant-agent-os\?rev=[^#\"]+#([0-9a-f]{40})", lock)
    pins = {rev for _, rev, _ in PIN_LINE.findall((hub / "pyproject.toml").read_text("utf-8"))}
    python = (hub / ".python-version").read_text("utf-8").strip()
    lines = [
        "# Written by `qaos hub qualify`; regenerate it, do not edit it.",
        f"date = {q(datetime.datetime.now(datetime.UTC).isoformat(timespec='seconds'))}",
        f"tag = {q(tag)}",
        f"qaos_version = {q(version)}",
        f"qualified_by = {q(f'qaos {__version__}')}",
        f"hub_python = {q(python)}",
        f"commit = {q(found.group(1) if found else 'unknown')}  # what the tag resolved to",
        f"os = {q(f'{platform.system()} {platform.release()} {platform.machine()}')}",
        f"seconds_to_green = {round(seconds)}",
        f"uv_lock_sha256 = {q(hashlib.sha256(lock.encode()).hexdigest())}",
        f"pins_agree = {str(pins == {tag}).lower()}",
        "hand_edits = []  # none: the checks run on the generated files untouched",
    ]
    for project in (hub, member):
        answers = project / ".pytemplate.toml"
        if answers.is_file():
            spec = tomllib.loads(answers.read_text("utf-8"))
            lines += [
                "",
                "[[projects]]",
                f"path = {q('.' if project == hub else project.name)}",
                f"pack = {q(spec.get('template', {}).get('pack', ''))}",
                f"pack_version = {q(spec.get('template', {}).get('pack_version', ''))}",
                f"profile = {q(spec.get('profile', {}).get('id', ''))}",
            ]
    for row in rows:
        lines += [
            "",
            "[[checks]]",
            f"project = {q(row.project)}",
            f"check = {q(row.check)}",
            f"status = {q('pass' if row.result.ok else 'fail')}",
            f"last_line = {q(row.last_line)}",
        ]
    return lines


@app.command("qualify")
def qualify(
    tag: Annotated[
        str, typer.Argument(help="The release to qualify. Default: this one.")
    ] = f"v{__version__}",
    out: Annotated[
        Path | None, typer.Option(help="Where the manifest and logs go. Default: qualify-TAG/.")
    ] = None,
    python: Annotated[str, typer.Option(help="The Python to install qaos with.")] = "3.13",
    repository: Annotated[str, typer.Option(help="The repository to install from.")] = REPOSITORY,
) -> None:
    """Install TAG in a clean home, generate a hub and a joined project, and check them untouched.

    Nothing installed or cached on this machine can make the release look better than it is: the
    home and uv cache are new, empty, and deleted at the end. The firm's own hub is not read.
    Writes `manifest.toml` and one log per check, and exits 1 if any check failed: a failure is a
    release finding, not something to fix in the generated project. It needs the network.
    """
    target = (out or Path(f"qualify-{tag}")).resolve()
    logs = target / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    home = Path(tempfile.mkdtemp(prefix="qaos-qualify-home-"))
    work = Path(tempfile.mkdtemp(prefix="qaos-qualify-work-"))
    env = {
        "HOME": str(home),
        "UV_CACHE_DIR": str(home / "uv-cache"),
        "XDG_CACHE_HOME": str(home / "cache"),
        "XDG_DATA_HOME": str(home / "data"),
    }
    source = f"git+{repository}@{tag}"
    uvx = ["uvx", "--python", python, "--from", f"quant-agent-os[{EXTRAS}] @ {source}", "qaos"]
    try:
        version = run_command([*uvx, "--version"], cwd=work, timeout=SYNC_TIMEOUT, extra_env=env)
        (logs / "install.log").write_text(version.stdout_tail + version.stderr_tail, "utf-8")
        if not version.ok:
            raise _fail(f"The install of {tag} failed; see {logs / 'install.log'}.")
        printed = version.stdout_tail.strip().splitlines()[-1]
        console.print(f"Installed: {printed}")
        steps = [
            ("generate-hub", work, ["app", "new", "agent-tool/firm-hub", "qualify-hub"]),
            ("generate-data", work / "qualify-hub", ["app", "new", "data-quality", "qh-data"]),
        ]
        console.print("Generating a hub and a joined project, then checking (minutes).")
        for label, cwd, arguments in steps:
            console.print(f"{label} …")
            flags = ["--defaults", "--yes", "--source", source]
            if label == "generate-data":
                flags.append("--join-hub")
            made = run_command(
                [*uvx, *arguments, *flags], cwd=cwd, timeout=CHECK_TIMEOUT, extra_env=env
            )
            (logs / f"{label}.log").write_text(made.stdout_tail + made.stderr_tail, "utf-8")
            _progress("qualify", label, made)
            if not made.ok:
                raise _fail(f"{label} failed; see {logs / f'{label}.log'}.")
        hub = work / "qualify-hub"
        member = hub / "qh-data"
        rows = run_checks(hub, env=env, projects=[member], log_dir=logs)
        seconds = time.perf_counter() - started
        (target / "manifest.toml").write_text(
            "\n".join(_manifest_lines(tag, printed, seconds, hub, member, rows)) + "\n", "utf-8"
        )
        passed = _print_rows(rows)
    finally:
        shutil.rmtree(home, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)
    console.print(f"Manifest: {target / 'manifest.toml'} ({round(seconds)} s)")
    if not passed:
        errors.print(
            "[red]A generated project fails its own checks: record a release finding.[/red]"
        )
        raise typer.Exit(code=1)
