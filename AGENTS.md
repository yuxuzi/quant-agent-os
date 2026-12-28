# AGENTS.md

Instructions and context for AI coding agents working on **quant-agent-os** (Quant-Agent-OS).
Claude Code reads this file through `CLAUDE.md`.

## What this project is

Quant-Agent-OS connects AI clients to a firm's own Python tools, research, and
data through MCP, REST, and a Python SDK. It is source-available
([decision 0019](docs/decisions/0019-business-source-license.md)) and not a
chatbot. For per-product detail see [docs/agent-products.md](docs/agent-products.md).

| Product | Path |
| --- | --- |
| Core | `src/quant_agent_os` |
| Quant Research | `src/quant_research` |
| Quant App Factory | `src/quant_app_factory` |
| Quant Toolbox | `packages/quant-toolbox` |
| Quant Analytics | `src/quant_analytics` |
| Quant Strategies | `src/quant_strategies` |
| Platform server | `src/quant_platform` |
| Skills / plugin | `skills/`, `.claude-plugin/`, `clients/` |

**Import rules.** Core never imports a product; products never import each
other. Only the platform server imports all products; nothing imports it. Quant
Toolbox is imported only by Quant Analytics, Quant Strategies, the platform server,
and generated applications. `pytemplate-uv` is used only in
`quant_app_factory/infrastructure/pytemplate_uv.py` via its public
`pytemplate.api`; never vendor it or plan changes to it here.

Read [docs/architecture.md](docs/architecture.md) and the open items in
[docs/ENGINEERING_REVIEW_PLAN.md](docs/ENGINEERING_REVIEW_PLAN.md) before
larger changes. `uv` and `uvx` are the only required tools; never use pip,
virtualenv activation, or make.

## Commands

| Task | Command |
| --- | --- |
| Install | `uv sync` |
| Test (unit, contract, integration) | `uv run pytest` |
| Test Quant Toolbox alone, with only numpy | `cd packages/quant-toolbox && uv run --isolated --no-project --with . --with pytest python -m pytest` |
| Lint | `uv run ruff check .` |
| Format check | `uv run ruff format --check .` |
| Type-check (strict, `src`, `examples`, and `packages/quant-toolbox/src`) | `uv run mypy` |
| Offline demos | `uv run python examples/portfolio-intelligence/demo.py`, `uv run python examples/portfolio-research/portfolio_research.py`, `uv run python examples/quant-research/research_demo.py`, `uv run python examples/quant-research/sdk_demo.py` |
| Agent-efficiency evaluation | `uv run python tests/evaluation/agent_efficiency.py` (add `--update` to rebaseline) |
| Harness benchmark, scripted target (dev seeds) | `uv run python tests/benchmark/benchmark.py [--target scripted-gated]` (add `--update` to rebaseline) |
| Harness benchmark, Claude Code target (opt-in; needs the `claude` program and model usage) | `QAOS_BENCHMARK_CLAUDE=1 uv run python tests/benchmark/benchmark.py --target claude-code` |
| Regenerate client bundles (after changing a skill) | `uv run python scripts/client_bundles.py` |
| Update the tool lock (after a schema change or a version bump) | `uv run python scripts/tool_lock.py --update` |
| Check every built-in pack's lifecycle, as the hub does (opt-in; needs network; before a tag) | `uv run python scripts/pack_lifecycle.py --source git+https://github.com/yuxuzi/quant-agent-os@BRANCH` |
| Qualify a release as a firm installs it: clean home, every profile generated, checks untouched, manifest (opt-in; needs network; before a tag) | `uv run python scripts/qualify_release.py --source git+https://github.com/yuxuzi/quant-agent-os@COMMIT` |
| Update Quant Toolbox's API lock (after an intended API change, with a changelog entry) | `QUANT_TOOLBOX_UPDATE_LOCK=1 uv run pytest packages/quant-toolbox/tests/test_api_lock.py` |
| Research evaluation | `uv run python tests/research/research_eval.py` (add `--update` to rebaseline) |
| Team-server smoke test and upgrade drill (need Docker; CI runs them) | `deploy/smoke-test.sh [postgres]`, `deploy/upgrade-test.sh [postgres]` |
| App Factory smoke test (opt-in; needs network) | `QUANT_FACTORY_SMOKE=1 uv run pytest tests/factory/test_factory_smoke.py` |
| Firm-hub server image build (opt-in; needs Docker and network; builds the platform image first) | `QAOS_FIRM_HUB_DOCKER=1 uv run pytest tests/factory/test_firm_hub.py -k image` |
| Quant Toolbox Quarto smoke test (opt-in; needs the `quarto` program on PATH) | `QUANT_TOOLBOX_QUARTO_SMOKE=1 uv run pytest packages/quant-toolbox/tests/test_toolbox_report_quarto_smoke.py` |
| Brackwater parity on many seeds (opt-in; about 90 s for 100 seeds) | `QAOS_BRACKWATER_SEEDS=20261225-20261324 uv run pytest -q tests/mock_funds/test_brackwater.py` |
| Census expected outcomes over 100 seeds (opt-in; builds 140 MB per seed, about 20 s each; run chunks in parallel) | `uv run python examples/mock-funds/census/census_eval.py --seeds 20261225-20261324` (exits 1 on any outcome `expected.toml` does not classify; `--out` writes a run manifest) |
| Census scenarios: 20 market and delivery scenarios at all 125 funds (about 5 minutes; `--funds a,b` for a few) | `uv run python examples/mock-funds/census/census_eval.py --scenarios all` (exits 1 on any outcome `scenarios.toml` does not classify) |
| Real-paper evaluation (opt-in; `fetch` needs network once) | `uv run python tests/research/real_corpus.py fetch`, then `... real_corpus.py eval` or `... real_corpus.py ablation` |

Before reporting work as done, run the test, lint, format, and type-check commands and report
the real results.

CI's test matrix runs a pull request on Ubuntu with Python 3.12 only; the PostgreSQL and Docker
jobs run as usual. Label the final pull request of a larger piece of work `full-ci` to run the
matrix on every OS and Python version, as each push to main does. The mock funds (`tests/mock_funds`)
run as their own job beside the main tests, on the same matrix, and a newer push to the same pull
request or branch cancels the run it replaces.

## Layout and layering

See [docs/agent-layout.md](docs/agent-layout.md) for the internal layer map of
`src/quant_agent_os/` and the test directory structure.

## Invariants

- **Clients orchestrate.** The platform has no planner and calls no model
  ([decision 0016](docs/decisions/0016-clients-orchestrate.md)). No multi-agent features.
- **Business logic stays out of MCP.** MCP code only adapts the registry
  ([decision 0002](docs/decisions/0002-mcp-boundary.md)).
- **Read-only by default.** Never widen `READ_ONLY` or default permissions. New capabilities must
  declare `Permission`s. Consequential permissions need per-call approval
  ([decision 0005](docs/decisions/0005-approval-gates.md)). Never create approvals from tool
  or model output, and never pre-approve a permission in code or defaults.
- **Programs run through `run_command`.** Never call `subprocess` from a tool; the runner
  scrubs the environment and kills the process tree on timeout.
- **Retrieved text never steers the platform.** No tool reads tool output or retrieved text to
  choose what runs next. Retrieved text stays marked untrusted, and anything synthesized from it
  is labelled `interpretation`.
- **Ingestion is an operator command.** Writes to the knowledge store are not agent tools. Nor are `qaos eval`, `qaos runs
  prune`, and `qaos runs export`.
- **Per-caller access fails closed.** Once a policy applies, anything uncertain is a refusal: no bound caller, a
  failed check, or an invalid file. A refused dataset looks like a missing one
  ([decision 0021](docs/decisions/0021-per-caller-access.md)). A configuration an interface would ignore is
  refused or warned about, never silently dropped.
- **Declared permissions are checked, not sandboxed.** Never describe a tool's permissions as a limit on what its code can do
  ([finding F-6](docs/security-review.md#findings)).
- **Explicit registration.** No dynamic plugin discovery or code loading, and no tool
  marketplace. A firm's tools are named in its own server's code
  ([decision 0020](docs/decisions/0020-a-firms-own-server.md)). The Claude Code plugin manifest in `.claude-plugin/` only packages the server and
  the skills for clients; it adds no tools.
- **MCP is the capability boundary; skills are guidance.** Skills contain instructions only, never
  scripts, so every action goes through a tool and the executor's permissions, approvals,
  limits, and audit. `tests/server/test_skills.py` fails when a skill names
  something the server does not serve, or a served tool, prompt, or resource has no skill.
- **No server-side agents.** A workflow the platform owns is a deterministic composite tool,
  such as `research_report`. `Platform.report` runs calls its caller names.
- **Data by reference.** Tools take dataset ids and resource URIs; inline values are for small
  examples only, so numbers do not travel through the model.
- **Writes to the user's machine stay local.** Server tools compute, retrieve, and validate.
  Creating files, as `qaos app create` does, is a command the user runs.
- **Efficiency is measured.** A change to the tool surface or the skills reports its delta in
  the agent-efficiency evaluation; rebaseline only for an intended change.
- **Offline tests.** Tests run offline. Anything that needs a network is opt-in and never part of
  default CI.
- **Secrets.** Secrets are `SecretStr`, never logged or displayed, and `.env` is never committed.
- **Facts versus interpretation.** Reports keep `computed`, `retrieved`, and `interpretation`
  evidence distinct. Financial metrics need documented conventions and known-answer tests.
- **Say what was measured.** Describe Quant Research as it measures on real papers, not as "Graph
  RAG": keyword search does most of the ranking, and the graph is small
  ([results](docs/products/quant-research.md#how-well-it-works)). A quality claim cites a measurement.
- **Docs stay true.** `tests/contract/test_docs.py` checks relative links and the commands the README
  and getting started teach. Generated applications carry no copy of Quant Toolbox
  (`tests/factory/test_quant_apps.py`), and its public API changes only with its lock and a changelog
  entry in `packages/quant-toolbox/CHANGELOG.md` (`packages/quant-toolbox/tests/test_api_lock.py`).

## Conventions

- Python 3.11+, strict mypy, ruff (line length 100), and docstrings on public functions.
- Raise specific error types with actionable messages. Executor failures are recorded on the
  `ToolCallRecord`, not raised.
- Add a `CHANGELOG.md` entry under "Unreleased" for user-visible changes.

## Boundaries

Ask before you:
- add dependencies or provider SDKs;
- change permissions or security defaults;
- edit CI or release workflows;
- bump versions, tag, or publish.

Names are provisional; do not register domains, packages, or trademarks.
