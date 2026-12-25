"""The customer's path, run before the tag: install the release in a clean home, generate, check.

`pack_lifecycle.py` checks each pack's templates from this checkout. This script checks what a firm
actually runs (finding BA-01 of the first Brackwater round shipped a pack whose project failed its
own checks, and the repository's tests could not see it, because they import the checkout):

1. a clean home and uv cache, so nothing cached on this machine hides a problem;
2. ``uvx --from "quant-agent-os[analytics,server,factory] @ SOURCE" qaos --version``, as the
   getting-started guide teaches;
3. ``qaos app new TARGET NAME --defaults --yes --source SOURCE`` for every profile of every built-in
   pack, plus pytemplate-uv's bundled library, each running its own checks untouched (a hub
   runs ``uv sync`` and its checks at the root);
4. a manifest: the version printed, Python and the OS, each project's pack, pack version, and
   profile, the quant-agent-os pins in its ``pyproject.toml`` files (which must all name SOURCE),
   the hash of its lock file, how long it took, and the end of its log when it failed.

Before the tag exists, SOURCE is the pushed release candidate's commit (uv reads a ``/`` in a
branch name as part of the repository's address, so name a commit or a branch without one); after
it, the tag:

    uv run python scripts/qualify_release.py --source git+https://github.com/yuxuzi/quant-agent-os@COMMIT

It needs the network and runs the generated projects' code, so it is opt-in, never part of CI. It
exits 1 when the install fails, any project fails its checks, or a pin disagrees with SOURCE.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path

EXTRAS = "analytics,server,factory"
BUNDLED = "bundled/library"
LOG_TAIL = 40
# The environment a clean machine has: everything else (a VIRTUAL_ENV, UV_* settings, a PYTHONPATH,
# credentials) is dropped, so the run cannot borrow this machine's state.
KEPT = ("PATH", "LANG", "LC_ALL", "TERM", "SSL_CERT_FILE", "SSL_CERT_DIR", "TMPDIR")
PIN = re.compile(r"""(quant-agent-os|quant-toolbox)\s*=\s*\{[^}]*\}""")
PIN_GIT = re.compile(r"""git\s*=\s*"([^"]+)\"""")
PIN_REV = re.compile(r"""rev\s*=\s*"([^"]+)\"""")


@dataclass
class Project:
    """One generated project's result."""

    target: str
    name: str
    ok: bool
    seconds: float
    pack: str = ""
    pack_version: str = ""
    profile: str = ""
    pins: list[str] = field(default_factory=list)
    lock_sha256: str = ""
    problems: list[str] = field(default_factory=list)
    log_tail: list[str] = field(default_factory=list)


def targets() -> list[str]:
    """Every profile of every built-in pack, as TEMPLATE/PROFILE, then the bundled library."""
    from quant_app_factory.cli import default_factory
    from quant_app_factory.domain.planner import BUILT_IN_PACKS

    factory = default_factory()
    found = [
        f"{name}/{profile.id}"
        for name in sorted(BUILT_IN_PACKS)
        for profile in factory.describe_template(name).profiles
    ]
    return [*found, BUNDLED]


def project_name(index: int, target: str) -> str:
    """A name as short as a firm's, such as ``t04-alpha-research``."""
    return f"t{index:02d}-{target.rpartition('/')[2]}"


def version_line(output: str) -> str:
    """The ``qaos X.Y.Z`` line of ``qaos --version``, ignoring uv's own lines around it."""
    return next((line for line in output.splitlines() if line.startswith("qaos ")), "")


def clean_environment(home: Path) -> dict[str, str]:
    """This machine's PATH and certificates, with a fresh home, uv cache, and tool folders."""
    env = {key: os.environ[key] for key in KEPT if key in os.environ}
    env.update(
        HOME=str(home),
        UV_CACHE_DIR=str(home / "uv-cache"),
        UV_TOOL_DIR=str(home / "uv-tools"),
        UV_PYTHON_INSTALL_DIR=str(home / "uv-python"),
        XDG_CONFIG_HOME=str(home / ".config"),
        XDG_DATA_HOME=str(home / ".local" / "share"),
        XDG_CACHE_HOME=str(home / ".cache"),
    )
    return env


def pins(project: Path) -> list[str]:
    """Each quant-agent-os and quant-toolbox git pin in the project's pyproject.toml files."""
    found: list[str] = []
    for path in sorted(project.rglob("pyproject.toml")):
        if ".venv" in path.parts:
            continue
        for match in PIN.finditer(path.read_text("utf-8")):
            git, rev = PIN_GIT.search(match.group(0)), PIN_REV.search(match.group(0))
            if git:
                where = path.relative_to(project).as_posix()
                found.append(
                    f"{where}: {match.group(1)} {git.group(1)}@{rev.group(1) if rev else ''}"
                )
    return found


def pin_problems(found: list[str], source: str) -> list[str]:
    """The pins that do not name SOURCE (``git+URL@REF``): every pin must name the same release."""
    url, _, ref = source.removeprefix("git+").rpartition("@")
    return [pin for pin in found if not pin.endswith(f" {url}@{ref}")]


def describe(project: Path) -> tuple[str, str, str]:
    """The pack, its version, and the profile, from the project's .pytemplate.toml."""
    record = project / ".pytemplate.toml"
    if not record.is_file():
        return "", "", ""
    data = tomllib.loads(record.read_text("utf-8"))
    template, profile = data.get("template", {}), data.get("profile", {})
    pack = template.get("pack") or template.get("kind", "")
    return str(pack), str(template.get("pack_version", "")), str(profile.get("id", ""))


def lock_hash(project: Path) -> str:
    """The sha256 of the project's uv.lock, or empty when there is none."""
    lock = project / "uv.lock"
    return hashlib.sha256(lock.read_bytes()).hexdigest() if lock.is_file() else ""


def run(command: list[str], cwd: Path, env: dict[str, str], timeout: int) -> tuple[int, str]:
    """Run COMMAND, returning its exit code and its combined output."""
    try:
        done = subprocess.run(
            command,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as expired:
        output = expired.stdout if isinstance(expired.stdout, str) else ""
        return 124, f"{output}\ntimed out after {timeout} s"
    return done.returncode, done.stdout + done.stderr


def qualify(
    source: str, python: str, chosen: list[str], work: Path, timeout: int
) -> dict[str, object]:
    """Install SOURCE in a clean home under WORK, generate each target, and return the manifest."""
    home = work / "home"
    projects = work / "projects"
    home.mkdir(parents=True)
    projects.mkdir()
    env = clean_environment(home)
    qaos = ["uvx", "--python", python, "--from", f"quant-agent-os[{EXTRAS}] @ {source}", "qaos"]
    started = time.monotonic()
    code, output = run([*qaos, "--version"], projects, env, timeout)
    manifest: dict[str, object] = {
        "source": source,
        "python": python,
        "platform": platform.platform(),
        "install_ok": code == 0,
        "install_seconds": round(time.monotonic() - started, 1),
        "qaos_version": version_line(output) if code == 0 else "",
        "projects": [],
    }
    if code != 0:
        manifest["install_log_tail"] = output.splitlines()[-LOG_TAIL:]
        return manifest
    results: list[Project] = []
    for index, target in enumerate(chosen, 1):
        name = project_name(index, target)
        command = [*qaos, "app", "new", target, name, "--defaults", "--yes"]
        if not target.startswith("bundled/"):
            command += ["--source", source]
        started = time.monotonic()
        code, output = run(command, projects, env, timeout)
        project = projects / name
        pack, version, profile = describe(project)
        found = pins(project) if project.is_dir() else []
        problems = [] if code == 0 else [f"qaos app new exited {code}"]
        if not project.is_dir():
            problems.append("no project was created")
        problems += [f"pin does not name {source}: {pin}" for pin in pin_problems(found, source)]
        result = Project(
            target=target,
            name=name,
            ok=not problems,
            seconds=round(time.monotonic() - started, 1),
            pack=pack,
            pack_version=version,
            profile=profile,
            pins=found,
            lock_sha256=lock_hash(project),
            problems=problems,
            log_tail=[] if not problems else output.splitlines()[-LOG_TAIL:],
        )
        results.append(result)
        print(f"{'ok  ' if result.ok else 'FAIL'} {target} ({result.seconds:.0f} s)", flush=True)
        for problem in problems:
            print(f"     {problem}", flush=True)
    manifest["projects"] = [asdict(result) for result in results]
    return manifest


def main(argv: list[str] | None = None) -> int:
    """Qualify SOURCE as a customer installs it; write the manifest; exit 1 on any failure."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--source", required=True, help="git+https://...@TAG or @BRANCH")
    parser.add_argument("--python", default="3.13", help="the Python a firm installs with")
    parser.add_argument("--manifest", type=Path, default=Path("qualify-manifest.json"))
    parser.add_argument("--keep", type=Path, help="keep the clean home and projects here")
    parser.add_argument("--timeout", type=int, default=1200, help="seconds per command")
    parser.add_argument("targets", nargs="*", help="TEMPLATE/PROFILE (default: every one)")
    args = parser.parse_args(argv)
    if "@" not in args.source.removeprefix("git+"):
        parser.error("--source must name a tag or branch: git+https://...@REF")
    if shutil.which("uvx") is None:
        parser.error("uvx is not on PATH")

    chosen = args.targets or targets()
    if args.keep:
        if args.keep.exists() and any(args.keep.iterdir()):
            parser.error(f"{args.keep} is not empty")
        args.keep.mkdir(parents=True, exist_ok=True)
        manifest = qualify(args.source, args.python, chosen, args.keep.resolve(), args.timeout)
    else:
        with tempfile.TemporaryDirectory(prefix="qaos-qualify-") as scratch:
            manifest = qualify(args.source, args.python, chosen, Path(scratch), args.timeout)
    args.manifest.write_text(json.dumps(manifest, indent=2) + "\n", "utf-8")
    projects = manifest["projects"]
    assert isinstance(projects, list)
    failed = [project["target"] for project in projects if not project["ok"]]
    print(f"qaos {manifest['qaos_version'] or '(install failed)'}; manifest: {args.manifest}")
    if not manifest["install_ok"]:
        print("FAIL the install did not work")
        return 1
    print(f"{len(projects) - len(failed)} of {len(projects)} projects passed their own checks")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
