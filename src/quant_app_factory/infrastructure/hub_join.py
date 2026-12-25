"""Join a generated project to a firm's hub: a workspace member that takes the hub's one pin.

A hub is the nearest ancestor directory whose ``pyproject.toml`` has ``[tool.uv.workspace]`` and a
``quant-agent-os`` entry in ``[tool.uv.sources]``. Joining adds the project to the hub's
``members`` and removes the project's own ``quant-agent-os`` source. Both files are edited as
text, so every other line and comment stays, and each result is re-parsed before anything is
written. Nothing here runs on its own: ``qaos app new`` calls it only when the user opts in.
"""

from __future__ import annotations

import copy
import difflib
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

PIN = "quant-agent-os"
TOOLBOX = "quant-toolbox"
SUBDIR = "packages/quant-toolbox"


class HubJoinError(Exception):
    """The project cannot join the hub; the message says why and what to do."""


@dataclass(frozen=True)
class JoinPlan:
    """The exact change: the new text of both files (equal to the old when nothing changes)."""

    hub_file: Path
    project_file: Path
    member: str
    hub_old: str
    hub_new: str
    project_old: str
    project_new: str

    @property
    def changes(self) -> bool:
        """Whether joining writes anything."""
        return self.hub_old != self.hub_new or self.project_old != self.project_new

    def diff(self) -> str:
        """A unified diff of both files."""
        parts: list[str] = []
        for path, old, new in (
            (self.hub_file, self.hub_old, self.hub_new),
            (self.project_file, self.project_old, self.project_new),
        ):
            parts.extend(
                difflib.unified_diff(
                    old.splitlines(keepends=True),
                    new.splitlines(keepends=True),
                    fromfile=f"{path} (before)",
                    tofile=f"{path} (after)",
                )
            )
        return "".join(line if line.endswith("\n") else line + "\n" for line in parts)


def _parse(text: str) -> dict[str, object] | None:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None


def _uv(data: dict[str, object]) -> dict[str, object]:
    tool = data.get("tool")
    uv = tool.get("uv") if isinstance(tool, dict) else None
    return uv if isinstance(uv, dict) else {}


def is_hub_file(file: Path) -> bool:
    """Whether a pyproject.toml is a firm-hub's: a workspace with a quant-agent-os source."""
    try:
        data = tomllib.loads(file.read_text("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return False
    uv = _uv(data)
    sources = uv.get("sources")
    return isinstance(uv.get("workspace"), dict) and isinstance(sources, dict) and PIN in sources


def find_hub(start: Path) -> Path | None:
    """The nearest directory at or above ``start`` that is a firm-hub root, or None."""
    here = start.resolve()
    for directory in (here, *here.parents):
        if (directory / "pyproject.toml").is_file() and is_hub_file(directory / "pyproject.toml"):
            return directory
    return None


def _section(text: str, header: str) -> tuple[int, int] | None:
    """The span of a table's body (after its header line, up to the next table header)."""
    match = re.search(rf"^\[{re.escape(header)}\][ \t]*(#.*)?$", text, re.MULTILINE)
    if match is None:
        return None
    start = match.end()
    following = re.search(r"^\[", text[start:], re.MULTILINE)
    return start, start + following.start() if following else len(text)


def _add_member(text: str, member: str) -> str:
    span = _section(text, "tool.uv.workspace")
    if span is None:
        raise HubJoinError("The hub's pyproject.toml has no [tool.uv.workspace] members list.")
    start, end = span
    body = text[start:end]
    found = re.search(r"^members[ \t]*=[ \t]*\[(.*?)\]", body, re.MULTILINE | re.DOTALL)
    if found is None:
        raise HubJoinError("The hub's [tool.uv.workspace] has no `members = [...]` list to edit.")
    inner = found.group(1)
    item = f'"{member}"'
    if "\n" in inner:
        lines = inner.rstrip().splitlines()
        last = next((line for line in reversed(lines) if line.strip().startswith('"')), None)
        indent = re.match(r"\s*", last).group(0) if last else "    "  # type: ignore[union-attr]
        stripped = inner.rstrip()
        if not stripped.rstrip().endswith(","):
            last_item = re.search(r'("[^"]*"|\'[^\']*\')(?=[ \t]*(#[^\n]*)?\s*$)', stripped)
            if last_item is None:
                raise HubJoinError("Cannot edit the hub's members list safely; add it by hand.")
            stripped = stripped[: last_item.end()] + "," + stripped[last_item.end() :]
        new_inner = f"{stripped}\n{indent}{item},\n"
    else:
        trimmed = inner.rstrip()
        new_inner = f"{trimmed}, {item}" if trimmed.strip() else item
        if trimmed.endswith(","):
            new_inner = f"{trimmed} {item}"
    new_body = body[: found.start(1)] + new_inner + body[found.end(1) :]
    return text[:start] + new_body + text[end:]


def _toolbox_line(hub_data: dict[str, object]) -> str:
    """The hub root's quant-toolbox source, derived from its quant-agent-os source."""
    sources = _uv(hub_data).get("sources")
    pin = sources.get(PIN) if isinstance(sources, dict) else None
    if isinstance(pin, dict) and set(pin) <= {"git", "rev", "tag", "branch"} and "git" in pin:
        parts = [f'{key} = "{value}"' for key, value in pin.items()]
        return f'{TOOLBOX} = {{ {", ".join(parts)}, subdirectory = "{SUBDIR}" }}'
    if isinstance(pin, dict) and set(pin) <= {"path", "editable"} and "path" in pin:
        editable = ", editable = true" if pin.get("editable") else ""
        return f'{TOOLBOX} = {{ path = "{str(pin["path"]).rstrip("/")}/{SUBDIR}"{editable} }}'
    raise HubJoinError(
        "The hub's quant-agent-os source is not a git or path source, so a quant-toolbox source "
        "cannot be derived from it. Add a quant-toolbox source to the hub's [tool.uv.sources] "
        "yourself, then join again."
    )


def _add_toolbox(text: str, line: str) -> str:
    span = _section(text, "tool.uv.sources")
    if span is None:
        raise HubJoinError("The hub's pyproject.toml has no [tool.uv.sources] table.")
    start, end = span
    body = text[start:end]
    found = re.search(rf"^{re.escape(PIN)}[ \t]*=.*$", body, re.MULTILINE)
    if found is None:
        raise HubJoinError("Cannot find the hub's quant-agent-os source line; add one by hand.")
    return text[: start + found.end()] + "\n" + line + text[start + found.end() :]


def _remove_pin(text: str) -> str:
    span = _section(text, "tool.uv.sources")
    if span is None:
        return text
    start, end = span
    body = text[start:end]
    lines = body.splitlines(keepends=True)
    kept = [
        line
        for line in lines
        if not re.match(rf"({re.escape(PIN)}|{re.escape(TOOLBOX)})[ \t]*=", line)
    ]
    return text[:start] + "".join(kept) + text[end:]


def _members(hub_root: Path, data: dict[str, object]) -> list[Path]:
    workspace = _uv(data).get("workspace")
    patterns = workspace.get("members", []) if isinstance(workspace, dict) else []
    found: list[Path] = []
    for pattern in patterns if isinstance(patterns, list) else []:
        found.extend(p.resolve() for p in hub_root.glob(str(pattern)) if p.is_dir())
    return found


def _project_name(directory: Path) -> str | None:
    try:
        data = tomllib.loads((directory / "pyproject.toml").read_text("utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return None
    project = data.get("project")
    name = project.get("name") if isinstance(project, dict) else None
    return str(name) if name else None


def plan_join(hub_root: Path, project: Path) -> JoinPlan:
    """Work out the change for joining ``project`` to the hub; raises HubJoinError if it cannot."""
    hub_root, project = hub_root.resolve(), project.resolve()
    hub_file, project_file = hub_root / "pyproject.toml", project / "pyproject.toml"
    if project == hub_root or hub_root not in project.parents:
        raise HubJoinError(
            f"{project} is outside the hub at {hub_root}; only a project inside the hub's "
            "directory can join it."
        )
    if not project_file.is_file():
        raise HubJoinError(f"{project} has no pyproject.toml.")
    hub_old, project_old = hub_file.read_text("utf-8"), project_file.read_text("utf-8")
    hub_data, project_data = _parse(hub_old), _parse(project_old)
    if hub_data is None or project_data is None:
        raise HubJoinError("A pyproject.toml is not valid TOML; fix it before joining.")
    if "workspace" in _uv(project_data):
        raise HubJoinError(
            f"{project} is a workspace root itself, so it cannot be a member of the hub."
        )
    member = project.relative_to(hub_root).as_posix()
    mine = project_data.get("project")
    name = mine.get("name") if isinstance(mine, dict) else None
    for other in _members(hub_root, hub_data):
        if other != project and name and _project_name(other) == name:
            raise HubJoinError(
                f"The hub already has a member named {name!r} at "
                f"{other.relative_to(hub_root).as_posix()}; rename this project or its member."
            )
    hub_new = hub_old if project in _members(hub_root, hub_data) else _add_member(hub_old, member)
    hub_sources = _uv(hub_data).get("sources")
    added_toolbox = isinstance(hub_sources, dict) and TOOLBOX not in hub_sources
    if added_toolbox:
        hub_new = _add_toolbox(hub_new, _toolbox_line(hub_data))
    project_new = _remove_pin(project_old)
    new_hub, new_project = _parse(hub_new), _parse(project_new)
    if new_hub is None or new_project is None:
        raise HubJoinError("Editing would break a pyproject.toml; join it by hand.")
    if project not in _members(hub_root, new_hub):
        raise HubJoinError("Could not add the project to the hub's members; add it by hand.")
    expect_hub, expect_project = copy.deepcopy(hub_data), copy.deepcopy(project_data)
    if project not in _members(hub_root, hub_data):
        _members_list(expect_hub).append(member)
    if added_toolbox:
        expect_sources = _uv(expect_hub)["sources"]
        assert isinstance(expect_sources, dict)
        derived = _parse(f"[s]\n{_toolbox_line(hub_data)}\n")
        assert derived is not None
        expect_sources[TOOLBOX] = derived["s"][TOOLBOX]  # type: ignore[index]
    sources = _uv(expect_project).get("sources")
    if isinstance(sources, dict):
        sources.pop(PIN, None)
        sources.pop(TOOLBOX, None)
    if new_hub != expect_hub or new_project != expect_project:
        raise HubJoinError("Editing would change more than the join; join it by hand.")
    return JoinPlan(hub_file, project_file, member, hub_old, hub_new, project_old, project_new)


def _members_list(data: dict[str, object]) -> list[object]:
    workspace = _uv(data).get("workspace")
    members = workspace.get("members") if isinstance(workspace, dict) else None
    if not isinstance(members, list):
        raise HubJoinError("The hub's [tool.uv.workspace] has no members list.")
    return members


def _replace(source: Path, target: Path) -> None:
    os.replace(source, target)


def _write_atomic(file: Path, text: str) -> None:
    temp = file.with_name(f".{file.name}.join.tmp")
    temp.write_text(text, "utf-8")
    try:
        _replace(temp, file)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def apply_join(plan: JoinPlan) -> None:
    """Write the change: the project first, the hub last, each by temp file and replace.

    If the hub's write fails, the project's change is put back, so both files are unchanged
    (if even that fails, only the project is changed, and the error says so).
    """
    if not plan.changes:
        return
    if plan.project_new != plan.project_old:
        _write_atomic(plan.project_file, plan.project_new)
    if plan.hub_new != plan.hub_old:
        try:
            _write_atomic(plan.hub_file, plan.hub_new)
        except BaseException:
            if plan.project_new != plan.project_old:
                try:
                    _write_atomic(plan.project_file, plan.project_old)
                except OSError as error:
                    raise HubJoinError(
                        f"The hub was not changed, but {plan.project_file} was and could not be "
                        "restored; put its quant-agent-os source back or retry the join."
                    ) from error
            raise
