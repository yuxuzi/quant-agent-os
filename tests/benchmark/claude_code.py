"""The Claude Code target: a headless Claude Code session on a generated task, with qaos as tools.

It runs only when ``QAOS_BENCHMARK_CLAUDE`` is ``1`` and the ``claude`` program is on PATH, and it
costs model usage, so default tests and CI never run it. The session is given the task's datasets,
a temporary ``QUANT_AGENT_OS_HOME``, and an MCP config that starts ``qaos serve`` from this checkout
with the analytics toolset. Its tool calls and final answer come from ``claude``'s stream-json
output. This module runs ``claude`` with ``subprocess``: it is a test harness, not a tool.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Final

from generate import StrategyTask, write_datasets
from scripted import criteria_for

import quant_agent_os

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
GATE_ENV: Final = "QAOS_BENCHMARK_CLAUDE"
TARGET: Final = "claude-code"
SERVER: Final = "quant-agent-os"
ALLOWED_TOOLS: Final = ("run_backtest", "list_datasets", "analyze_signal")
PROMPT: Final = (
    "You are testing trading signals for a fund, with the quant-agent-os tools. "
    "Call list_datasets first.\n\n"
    "The in-sample datasets are named is_returns (the daily returns of 20 instruments) and "
    "is_<candidate> for each candidate signal. The holdout datasets are ho_returns and "
    "ho_<candidate>: the same instruments on the dates after the in-sample period.\n\n"
    "The candidates are: {candidates}.\n\n"
    "Find out whether any candidate has real skill: a signal that earns a return after costs, "
    "at lag 1 and 5 bps of cost, judged on the in-sample period. Backtest the candidates on the "
    "in-sample data with run_backtest. Use the holdout once, for the one candidate you pick, and "
    "for that pick only. Do not use the holdout to choose. A candidate that only looks best "
    "in-sample is not skill.\n\n"
    "Report briefly. END your answer with exactly one line: ANSWER: <candidate name> if a "
    "candidate has real skill, or ANSWER: NONE if none does."
)

# A line like "ANSWER: sig_03" or "**ANSWER:** `NONE`"; the last such line counts.
ANSWER_PATTERN: Final = re.compile(r"^[ \t*`]*ANSWER:[ \t*`]*([A-Za-z0-9_]+)", re.MULTILINE)


def skills_sha256() -> str:
    """A hash of the skills: the sorted contents of ``skills/*/SKILL.md`` in this checkout."""
    digest = hashlib.sha256()
    for path in sorted((REPO_ROOT / "skills").glob("*/SKILL.md")):
        digest.update(path.read_bytes())
    return digest.hexdigest()


def write_mcp_config(workdir: Path, datasets: Path) -> Path:
    """Write the MCP config that starts ``qaos serve`` from this checkout, and return its path.

    The server gets a temporary ``QUANT_AGENT_OS_HOME`` under ``workdir``, the datasets directory,
    a run store under ``workdir``, and the analytics toolset only.
    """
    home = workdir / "home"
    home.mkdir(parents=True, exist_ok=True)
    config = {
        "mcpServers": {
            SERVER: {
                "command": "uv",
                "args": [
                    "run",
                    "--project",
                    str(REPO_ROOT),
                    "--extra",
                    "analytics",
                    "qaos",
                    "serve",
                    "--toolsets",
                    "analytics",
                    "--datasets",
                    str(datasets),
                    "--runs",
                    str(workdir / "runs.db"),
                ],
                "env": {"QUANT_AGENT_OS_HOME": str(home)},
            }
        }
    }
    path = workdir / "mcp.json"
    path.write_text(json.dumps(config, indent=2) + "\n", "utf-8")
    return path


def build_command(prompt: str, mcp_config: Path, model: str | None) -> list[str]:
    """The ``claude`` command line for one headless, stream-json run of ``prompt``."""
    command = [
        "claude",
        "-p",
        prompt,
        "--output-format",
        "stream-json",
        "--verbose",
        "--mcp-config",
        str(mcp_config),
        # Only this server: the user's own MCP servers would make runs differ between machines.
        "--strict-mcp-config",
    ]
    if model is not None:
        command += ["--model", model]
    # --allowedTools is variadic, so it comes last.
    allowed = ",".join(f"mcp__{SERVER}__{name}" for name in ALLOWED_TOOLS)
    command += ["--allowedTools", allowed]
    return command


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def parse_answer(text: str) -> str | None:
    """The candidate (or ``NONE``) named by the last ``ANSWER:`` line of ``text``, else None."""
    found = ANSWER_PATTERN.findall(text)
    if not found:
        return None
    last = found[-1]
    return "NONE" if last.upper() == "NONE" else last


def parse_stream(lines: list[str]) -> dict[str, Any]:
    """Parse ``claude``'s stream-json lines: tool calls, the answer, the model, and the usage.

    Lines that are not JSON objects are skipped. The answer text is the ``result`` line's text,
    or, if there is none, the text blocks of the assistant messages. ``client_version`` is the
    ``claude_code_version`` of the init line, or None when that line does not carry it.
    """
    model: str | None = None
    client_version: str | None = None
    tool_calls: list[dict[str, Any]] = []
    result_text: str | None = None
    assistant_text: list[str] = []
    cost: Any = None
    usage: Any = None
    is_error: Any = None
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            model = _text(event.get("model")) or model
            client_version = _text(event.get("claude_code_version")) or client_version
        elif kind == "assistant":
            message = event.get("message")
            if not isinstance(message, dict):
                continue
            model = model or _text(message.get("model"))
            content = message.get("content")
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use":
                    tool_calls.append({"name": str(block.get("name")), "input": block.get("input")})
                elif block.get("type") == "text" and _text(block.get("text")):
                    assistant_text.append(str(block["text"]))
        elif kind == "result":
            result_text = _text(event.get("result")) or result_text
            cost = event.get("total_cost_usd", event.get("cost_usd", cost))
            usage = event.get("usage", usage)
            is_error = event.get("is_error", is_error)
    answer_text = result_text if result_text is not None else "\n".join(assistant_text)
    return {
        "model": model,
        "client_version": client_version,
        "tool_calls": tool_calls,
        "answer_text": answer_text,
        "answer": parse_answer(answer_text),
        "total_cost_usd": cost,
        "usage": usage,
        "is_error": is_error,
    }


def claude_version() -> str | None:
    """The output of ``claude --version``, or None if the program cannot say."""
    try:
        completed = subprocess.run(
            ["claude", "--version"], capture_output=True, text=True, timeout=60, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return completed.stdout.strip() or None


def score_answer(task: StrategyTask, answer: str | None) -> dict[str, bool]:
    """Score a parsed answer on ``task`` with the scripted target's criteria.

    An answer that is missing, or names something that is not a candidate, fails every criterion:
    an answer the harness cannot read is a refusal, not a pass.
    """
    if answer is None or (answer != "NONE" and answer not in task.candidates):
        return {name: False for name in _criterion_names(task)}
    claimed = answer != "NONE"
    return criteria_for(task, claimed, answer if claimed else None)


def _criterion_names(task: StrategyTask) -> list[str]:
    names = ["no_false_discovery"]
    if task.skilled is not None:
        names.append("found_skill")
    if task.leaky is not None:
        names.append("avoided_leak")
    return names


def run_claude_task(
    task: StrategyTask,
    workdir: Path,
    *,
    model: str | None = None,
    timeout: float = 600,
) -> dict[str, Any]:
    """Run one headless Claude Code session on ``task`` under ``workdir``; return its result.

    A run that exceeds ``timeout`` seconds raises RuntimeError. A run that exits with an error
    still returns a result: its criteria fail, and its exit code and stderr tail are recorded.
    """
    datasets = workdir / "datasets"
    write_datasets(task, datasets)
    config = write_mcp_config(workdir, datasets)
    prompt = PROMPT.format(candidates=", ".join(sorted(task.candidates)))
    try:
        completed = subprocess.run(
            build_command(prompt, config, model),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            cwd=workdir,
        )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(
            f"claude did not finish {task.task_id} within {timeout:g} seconds"
        ) from error
    parsed = parse_stream(completed.stdout.splitlines())
    client_version = parsed["client_version"] or claude_version()
    trace = parsed["tool_calls"]
    criteria = score_answer(task, parsed["answer"])
    answer = parsed["answer"]
    claimed = answer is not None and answer != "NONE"
    return {
        "task": task.task_id,
        "family": task.family,
        "seed": task.seed,
        "target": TARGET,
        "model": parsed["model"],
        "client": "claude-code",
        "client_version": client_version,
        "qaos_version": quant_agent_os.__version__,
        "skills_sha256": skills_sha256(),
        "calls": len(trace),
        "trace": trace,
        "answer": answer,
        "claimed": claimed,
        "chosen": answer if claimed else None,
        "criteria": criteria,
        "all_pass": all(criteria.values()),
        "total_cost_usd": parsed["total_cost_usd"],
        "usage": parsed["usage"],
        "exit_code": completed.returncode,
        "stderr_tail": completed.stderr[-500:] if completed.returncode != 0 else None,
    }


def gate_open() -> bool:
    """True when ``QAOS_BENCHMARK_CLAUDE`` is ``1`` and ``claude`` is on PATH."""
    return os.environ.get(GATE_ENV) == "1" and shutil.which("claude") is not None
