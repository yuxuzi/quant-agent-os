"""`qaos legacy`: turn a fund's existing Python into a draft of tools, on this machine.

`scan` inventories a package without importing it; `wrap` drafts facades, a server file, a
service for stateful code, and a contract test from the edited inventory. The draft is a first
version a developer runs and finishes (decision 0029); the server never reads or writes code.

The loop that finishes it (decision 0042): `check` runs the contract test once and prints what
changed and the next step; `status` prints the same without running; `questions` lists the
developer's decisions, which only the developer `approve`s, at a terminal; `checkpoint` and
`restore` keep and bring back copies of the draft.
"""

from __future__ import annotations

import getpass
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from quant_app_factory.application import legacy_loop
from quant_app_factory.application.legacy import scan, wrap
from quant_app_factory.domain.legacy import Inventory, LegacyError, classify
from quant_app_factory.infrastructure.legacy_files import write_inventory

app = typer.Typer(
    help="Draft tools from a fund's existing Python: scan it, edit the inventory, then wrap.",
    no_args_is_help=True,
)
console = Console()
errors = Console(stderr=True, soft_wrap=True)


def _fail(error: Exception) -> typer.Exit:
    errors.print(f"[red]error:[/red] {escape(str(error))}")
    return typer.Exit(code=1)


@app.command("scan")
def scan_command(
    path: Annotated[Path, typer.Argument(help="A package directory or a .py file.")],
    as_json: Annotated[bool, typer.Option("--json", help="Print the inventory as JSON.")] = False,
    write: Annotated[
        Path | None,
        typer.Option("--write", help="Write an editable inventory (TOML) to this file."),
    ] = None,
    app_name: Annotated[
        str, typer.Option("--app", help="The FirmApp's name in the draft.")
    ] = "legacy",
    force: Annotated[
        bool, typer.Option("--force", help="Replace an existing inventory file.")
    ] = False,
) -> None:
    """Inventory public functions and methods, and classify each, without importing the code."""
    try:
        inventory = scan(path, app=app_name)
        if write is not None:
            write_inventory(inventory, write, force=force)
    except LegacyError as error:
        raise _fail(error) from error
    if as_json:
        print(json.dumps(_as_json(inventory), indent=2))
        return
    _print_table(inventory)
    for reason in inventory.skipped:
        errors.print(f"[yellow]skipped:[/yellow] {escape(reason)}")
    if write is not None:
        console.print(
            f"Wrote {escape(str(write))}. Review each entry with the developer, then run "
            f"qaos legacy wrap {escape(str(write))} --out legacy_tools",
            soft_wrap=True,
        )
    else:
        console.print("Write an editable inventory with --write legacy.toml.")


@app.command("wrap")
def wrap_command(
    inventory: Annotated[Path, typer.Argument(help="An inventory written by `qaos legacy scan`.")],
    out: Annotated[Path, typer.Option("--out", help="The directory to draft into.")],
    force: Annotated[bool, typer.Option("--force", help="Overwrite drafted files.")] = False,
) -> None:
    """Draft facades, a server file, a service, and a contract test from an inventory."""
    try:
        wrapped = wrap(inventory, out, force=force)
    except LegacyError as error:
        raise _fail(error) from error
    for path in wrapped.written:
        console.print(f"wrote {escape(str(path))}", soft_wrap=True)
    console.print(
        f"Drafted {len(wrapped.draft.tools)} tools with {len(wrapped.draft.todos)} open "
        "decisions (TODO). This is a draft: it is not expected to pass first time.",
        soft_wrap=True,
    )
    console.print("Next:")
    for number, step in enumerate(wrapped.next_steps, 1):
        console.print(f"  {number}. {escape(step)}", soft_wrap=True)


Draft = Annotated[Path, typer.Argument(help="The folder `qaos legacy wrap --out` wrote.")]
SHOWN = 3  # failures and questions printed per round; the rest are counted


@app.command("check")
def check_command(
    draft: Draft,
    python: Annotated[
        str | None,
        typer.Option("--python", help="The Python that runs the test (default: this one)."),
    ] = None,
    timeout: Annotated[
        float, typer.Option("--timeout", help="Seconds before the test is stopped.")
    ] = legacy_loop.DEFAULT_TIMEOUT,
    as_json: Annotated[bool, typer.Option("--json", help="Print the round as JSON.")] = False,
) -> None:
    """Run the contract test once; print what changed since the last round and the next step."""
    try:
        report = legacy_loop.check(draft, python=python, timeout=timeout)
    except LegacyError as error:
        raise _fail(error) from error
    _print_report(report, as_json)
    if not report.done:
        raise typer.Exit(code=2 if report.state.last and report.state.last.broken else 0)


@app.command("status")
def status_command(
    draft: Draft,
    as_json: Annotated[bool, typer.Option("--json", help="Print the state as JSON.")] = False,
) -> None:
    """Print the loop's state and the next step, from the last round; runs nothing."""
    try:
        report = legacy_loop.status(draft)
    except LegacyError as error:
        raise _fail(error) from error
    _print_report(report, as_json)


@app.command("questions")
def questions_command(draft: Draft) -> None:
    """List the developer's open decisions (conventions, units, settings, reviews) by id."""
    try:
        asked = legacy_loop.questions(draft)
    except LegacyError as error:
        raise _fail(error) from error
    if not asked:
        console.print("No open questions.")
        return
    for todo in asked:
        console.print(
            f"{todo.key}  {todo.file}:{todo.line}  {escape(todo.context)}",
            soft_wrap=True,
        )
    console.print(
        f"The developer answers each at a terminal: qaos legacy approve {escape(str(draft))} ID",
        soft_wrap=True,
    )


@app.command("approve")
def approve_command(
    draft: Draft,
    key: Annotated[str, typer.Argument(help="The question's id from `qaos legacy questions`.")],
    answer: Annotated[
        str | None, typer.Option("--answer", help="The decision; asked for when left out.")
    ] = None,
) -> None:
    """Record the developer's answer to one question. Only a person at a terminal may approve."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise _fail(
            LegacyError(
                "An approval is the developer's decision, so it is given at a terminal, not by a "
                f"program: ask the developer to run qaos legacy approve {draft} {key}."
            )
        )
    try:
        asked = {todo.key: todo for todo in legacy_loop.questions(draft)}
        if key not in asked:
            raise LegacyError(f"No open question {key}; list them with qaos legacy questions.")
        todo = asked[key]
        console.print(f"{todo.file}:{todo.line} {escape(todo.context)}")
        given = answer or typer.prompt("Your decision")
        if not typer.confirm(f"Approve {given!r} as the answer?"):
            raise typer.Exit(code=1)
        item = legacy_loop.approve(draft, key, given, by=getpass.getuser())
    except LegacyError as error:
        raise _fail(error) from error
    console.print(f"Approved {item.key}. Apply it in the code, delete the TODO, then check.")


@app.command("checkpoint")
def checkpoint_command(
    draft: Draft,
    label: Annotated[str, typer.Option("--label", "-m", help="What this copy is.")] = "",
) -> None:
    """Keep a copy of the draft as it is now."""
    try:
        point = legacy_loop.checkpoint(draft, label)
    except LegacyError as error:
        raise _fail(error) from error
    console.print(f"Checkpoint {point.number}: {len(point.files)} files ({escape(point.label)}).")


@app.command("restore")
def restore_command(
    draft: Draft,
    number: Annotated[int, typer.Argument(help="The checkpoint to bring back.")],
) -> None:
    """Bring back a checkpoint's files, after keeping the current draft as a new checkpoint."""
    try:
        chosen, kept, added = legacy_loop.restore(draft, number)
    except LegacyError as error:
        raise _fail(error) from error
    console.print(
        f"Restored checkpoint {chosen.number} ({escape(chosen.label)}); the draft before it is "
        f"checkpoint {kept.number}.",
        soft_wrap=True,
    )
    if added:
        console.print(f"Left in place, added since: {escape(', '.join(added))}", soft_wrap=True)


def _print_report(report: legacy_loop.Report, as_json: bool) -> None:
    last, found = report.state.last, report.audit
    if as_json:
        print(json.dumps(_report_json(report), indent=1))
        return
    if last is None:
        console.print(f"No round yet. Next: {escape(report.next)}", soft_wrap=True)
        return
    change = report.change
    was = ""
    if change is not None and len(report.state.rounds) > 1:
        previous = report.state.rounds[-2]
        was = f" (was {len(previous.failed)})"
        todo_change = f" ({change.todos:+d})" if change.todos else ""
    else:
        todo_change = ""
    console.print(
        f"Round {last.number}: {len(last.passed)} passed, {len(last.failed)} failed{was}; "
        f"{len(report.todos)} TODOs{todo_change}, {len(found.open)} questions open, "
        f"{len(found.unapplied)} approved to apply.",
        soft_wrap=True,
    )
    if change is not None and (change.fixed or change.broke):
        if change.fixed:
            console.print(f"Fixed: {escape(', '.join(change.fixed))}", soft_wrap=True)
        if change.broke:
            console.print(f"Broke: {escape(', '.join(change.broke))}", soft_wrap=True)
    for name, reason in list(sorted(last.failed.items()))[:SHOWN]:
        console.print(f"  {escape(name)}: {escape(reason)}", soft_wrap=True)
    if len(last.failed) > SHOWN:
        console.print(f"  and {len(last.failed) - SHOWN} more in {last.log}", soft_wrap=True)
    for text in found.unapproved[:SHOWN]:
        console.print(f"[yellow]decided without approval:[/yellow] {escape(text)}", soft_wrap=True)
    if report.checkpoint is not None:
        console.print(
            f"Kept checkpoint {report.checkpoint.number} ({escape(report.checkpoint.label)}).",
            soft_wrap=True,
        )
    if last.log:
        console.print(f"Log: {escape(last.log)}", soft_wrap=True)
    console.print(f"Next: {escape(report.next)}", soft_wrap=True)


def _report_json(report: legacy_loop.Report) -> dict[str, Any]:
    last, found = report.state.last, report.audit
    return {
        "round": last.number if last else 0,
        "passed": len(last.passed) if last else 0,
        "failed": dict(sorted(last.failed.items())) if last else {},
        "todos": len(report.todos),
        "questions": [todo.key for todo in found.open],
        "to_apply": [item.key for item in found.unapplied],
        "decided_without_approval": found.unapproved,
        "checkpoints": [item.number for item in report.state.checkpoints],
        "log": last.log if last else None,
        "done": report.done,
        "next": report.next,
    }


def _print_table(inventory: Inventory) -> None:
    table = Table(title=f"{inventory.source.name}: {len(inventory.entries)} callables")
    table.add_column("Tool")
    table.add_column("Kind")
    table.add_column("Why")
    for entry in inventory.entries:
        found = inventory.found[entry.target]
        _, reasons = classify(found)
        table.add_row(escape(entry.name), entry.kind.value, escape("; ".join(reasons)))
    console.print(table)
    counts = {kind: sum(e.kind.value == kind for e in inventory.entries) for kind in KINDS}
    console.print(", ".join(f"{count} {kind}" for kind, count in counts.items()))


KINDS = ("expose", "facade", "service")


def _as_json(inventory: Inventory) -> dict[str, Any]:
    entries = []
    for entry in inventory.entries:
        found = inventory.found[entry.target]
        _, reasons = classify(found)
        entries.append(
            {
                "target": entry.target,
                "name": entry.name,
                "kind": entry.kind.value,
                "reasons": reasons,
                "signature": found.signature,
                "params": [asdict(param) for param in found.params],
                "returns": found.returns,
                "documented": found.doc is not None,
                "traits": {trait.value: list(seen) for trait, seen in found.traits.items()},
                "data": entry.data,
                "permissions": [permission.value for permission in entry.permissions],
            }
        )
    return {
        "source": str(inventory.source),
        "app": inventory.app,
        "entries": entries,
        "skipped": inventory.skipped,
    }
