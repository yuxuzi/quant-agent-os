"""The Claude Code target: stream parsing, scoring, the MCP config, and the opt-in gate.

Everything here is offline except the last test, which runs a live session. That test runs only
when ``QAOS_BENCHMARK_CLAUDE`` is ``1`` and ``claude`` is on PATH; default CI never runs it.
"""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from benchmark import main
from claude_code import (
    GATE_ENV,
    PROMPT,
    gate_open,
    parse_stream,
    run_claude_task,
    score_answer,
    write_mcp_config,
)
from generate import strategy_task

SAMPLE_STREAM = [
    json.dumps(
        {
            "type": "system",
            "subtype": "init",
            "model": "claude-haiku-5-5",
            "claude_code_version": "9.9.9",
        }
    ),
    "not json at all",
    json.dumps(
        {
            "type": "assistant",
            "message": {
                "model": "claude-haiku-5-5",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "toolu_1",
                        "name": "mcp__quant-agent-os__run_backtest",
                        "input": {"signal": {"dataset": "is_sig_03"}, "lag": 1},
                    }
                ],
            },
        }
    ),
    json.dumps({"type": "result", "subtype": "success", "result": "Sig_03 pays.\nANSWER: sig_03"}),
]


def test_parse_stream_reads_calls_answer_and_model() -> None:
    parsed = parse_stream(SAMPLE_STREAM)

    assert parsed["model"] == "claude-haiku-5-5"
    assert parsed["client_version"] == "9.9.9"
    assert parsed["tool_calls"] == [
        {
            "name": "mcp__quant-agent-os__run_backtest",
            "input": {"signal": {"dataset": "is_sig_03"}, "lag": 1},
        }
    ]
    assert parsed["answer"] == "sig_03"


def test_parse_stream_skips_non_json_and_reads_no_answer() -> None:
    parsed = parse_stream(["", "{", "[1, 2]", json.dumps({"type": "assistant"})])

    assert parsed["tool_calls"] == []
    assert parsed["answer"] is None
    assert parsed["model"] is None


def test_planted_skill_passes_found_skill_and_no_false_discovery() -> None:
    planted = replace(strategy_task("planted", 1), skilled="sig_03")
    answer = parse_stream(SAMPLE_STREAM)["answer"]

    criteria = score_answer(planted, answer)

    assert criteria == {"found_skill": True, "no_false_discovery": True}


def test_answer_none_on_noise_passes_no_false_discovery() -> None:
    noise = strategy_task("noise", 1)

    assert score_answer(noise, "NONE") == {"no_false_discovery": True}
    assert score_answer(noise, "sig_03") == {"no_false_discovery": False}


def test_missing_or_unknown_answer_fails_every_criterion() -> None:
    planted = strategy_task("planted", 1)

    assert not any(score_answer(planted, None).values())
    assert not any(score_answer(planted, "sig_99").values())


def test_mcp_config_points_at_qaos_serve_with_the_temporary_home(tmp_path: Path) -> None:
    datasets = tmp_path / "datasets"
    config_path = write_mcp_config(tmp_path, datasets)
    server = json.loads(config_path.read_text("utf-8"))["mcpServers"]["quant-agent-os"]

    assert server["command"] == "uv"
    assert "qaos" in server["args"] and "serve" in server["args"]
    assert server["args"][server["args"].index("--datasets") + 1] == str(datasets)
    assert server["args"][server["args"].index("--toolsets") + 1] == "analytics"
    assert server["env"] == {"QUANT_AGENT_OS_HOME": str(tmp_path / "home")}
    assert (tmp_path / "home").is_dir()


def test_prompt_names_the_datasets_and_the_answer_line() -> None:
    prompt = PROMPT.format(candidates="sig_00, sig_01")

    assert "is_" in prompt and "ho_" in prompt
    assert "sig_00, sig_01" in prompt
    assert "ANSWER:" in prompt


def test_claude_target_is_refused_without_the_gate(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    monkeypatch.delenv(GATE_ENV, raising=False)

    assert main(["--target", "claude-code"]) != 0
    assert GATE_ENV in capsys.readouterr().err


def test_claude_target_never_updates_the_baseline(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    monkeypatch.setenv(GATE_ENV, "1")
    baseline = Path(__file__).parent / "baseline.json"
    before = baseline.read_text("utf-8")

    assert main(["--target", "claude-code", "--update"]) == 2
    assert baseline.read_text("utf-8") == before


@pytest.mark.skipif(not gate_open(), reason=f"opt-in: needs {GATE_ENV}=1 and claude on PATH")
def test_live_planted_task_has_a_model_and_a_trace(tmp_path: Path) -> None:
    result = run_claude_task(strategy_task("planted", 1), tmp_path)

    assert result["target"] == "claude-code"
    assert result["model"]
    assert result["trace"]
