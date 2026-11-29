# Internal layout

Detail for agents editing the Core layer of **quant-agent-os**.
Linked from [AGENTS.md](../AGENTS.md).

## `src/quant_agent_os/` layer order (imports go downward only)

1. `tools/`: contract (`ToolSpec`, `@tool`), registry, permissions, per-caller
   access; `tenancy.py` (tenant ids).
2. `runtime/call.py`, `runtime/approvals.py`, `runtime/runner.py`,
   `runtime/executor.py`: tool calls, approvals, the subprocess runner, and
   bounded execution.
3. `evidence/`, `reporting/`, `runs/`: evidence, report models, rendering; the
   run store, `RunRecorder`, and audit. `runs/` reuses only the `REDACTED`
   marker and `redact_text` from `observability/logging.py`.
4. `config/`, `data/` (datasets read by id), `serving.py` (tenant surfaces),
   `registration.py` (`FirmApp`; `caller_assertion.py` signs a forwarded
   caller), `mcp/` (stdio, HTTP), `sdk/`, `testing.py` (`check_tool`,
   `check_app`), `observability/`, `cli.py`.

## Test directories

| Directory | Scope |
| --- | --- |
| `tests/unit` | Unit tests |
| `tests/contract` | Every tool honours the contract; MCP equals a direct call |
| `tests/integration` | End-to-end, offline |
| `tests/evaluation` | Opt-in quality evaluations |
| `tests/<product>` | Each product's own tests |
| `packages/quant-toolbox/tests` | Quant Toolbox — runs under both metrics backends |
