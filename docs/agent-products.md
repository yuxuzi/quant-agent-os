# Product reference

Detail for agents working inside a specific product of **quant-agent-os**.
Linked from [AGENTS.md](../AGENTS.md).

## Core (`src/quant_agent_os`)

Typed tool contract and registry, permission policy, bounded executor,
evidence-linked reports, and the MCP adapter. `qaos` (`quant_platform.cli`) is
the one command; each product's `cli.py` is a Typer app it mounts, and each
`tools.py` holds what serving needs, so serving imports no command module.
Importing `quant_platform.cli` must work with no extra installed; a test checks
that. One wheel holds five import names
([decision 0018](decisions/0018-one-wheel.md)).

## Quant Research (`src/quant_research`)

Cited keyword search with entity linking and a small graph of extracted facts,
plus optional semantic search. Layered as `domain` → `application` →
`infrastructure`, with `tools.py` and `cli.py` as interfaces and
`bootstrap.py` as the composition root.

## Quant App Factory (`src/quant_app_factory`)

Python application generation. An `AppSpec` goes through the
`ArchitecturePlanner` and a `ScaffoldProvider` (pytemplate-uv), and the
generated project's checks run through the subprocess runner. Template packs
are in `quant_app_factory/packs/`: `agent-tool`, `quant-baseline`, and
`quant-apps`, with one application per stage of a fund's work
([decision 0022](decisions/0022-one-application-per-stage.md)). `qaos legacy`
(`legacy_cli.py`) scans a fund's existing Python with `ast` and drafts facades,
a server file, a service, and a `check_app` test, on the developer's machine
([decision 0029](decisions/0029-legacy-conversion-is-a-local-draft.md)).

`pytemplate-uv` is a third-party library of App Factory
([decision 0006](decisions/0006-pytemplate-uv-as-a-library.md)):
- Import only its public `pytemplate.api`, and only in
  `quant_app_factory/infrastructure/pytemplate_uv.py`, behind the
  `ScaffoldProvider` port.
- Core and Quant Research never import it.
- Never vendor it, and never plan changes to it here.

## Quant Toolbox (`packages/quant-toolbox`)

The MIT library under Quant Analytics and every generated application
([decision 0026](decisions/0026-quant-toolbox.md)), released as its own
distribution `quant-toolbox` with its own version and changelog
([decision 0027](decisions/0027-quant-toolbox-package.md)). Eleven subpackages
in layers, `data`, `notify` → `performance`, `quality` → `risk`, `research` →
`report`, `audit`, `strategies` → `testing`, `cleaning`; a layer imports only earlier ones, and only their public names. Only
numpy at module level: pygal, plotly, openpyxl, pandas, sqlalchemy, and
empyrical load in the function that needs them. Metrics run on empyrical when it
is installed and on numpy otherwise, held equal by
`packages/quant-toolbox/tests/test_backends.py`. Its public API is locked in
`packages/quant-toolbox/tests/api.lock.json`.

## Quant Analytics (`src/quant_analytics`)

Performance and risk metrics as tools, computed by Quant Toolbox
([decision 0010](decisions/0010-analytics-on-empyrical.md)). `computed.py` adds
typed results, warnings, and evidence; `tools.py` registers
`analyze_performance` and friends.

## Sign-in and approvals (`quant_platform.identity`)

OAuth token checks and the browser approval page for a firm's own server.
`qaos serve --http` and `serve_apps` accept tokens only when a sign-in file is
configured ([decision 0028](decisions/0028-oauth-sign-in-on-a-firms-server.md));
JWTs are checked against a provider's keys for Entra and Cognito
([decision 0031](decisions/0031-jwks-sign-in.md)). Each customer hosts its own
installation; there is no multi-tenant service
([decision 0023](decisions/0023-no-hosted-service.md)).

## Platform server (`src/quant_platform`)

The composition root. `compose()` assembles the chosen toolsets' tools,
resources, and prompts, plus the deterministic `research_report` and a firm's
own tools ([decision 0020](decisions/0020-a-firms-own-server.md)), registered as
plain functions with `FirmApp.expose`
([decision 0024](decisions/0024-registering-a-firms-functions.md)). `qaos serve`
serves them as one MCP server; a firm's own server does so with `serve_apps`
(and tests that app in process with `build_server_app`); `open_platform()` opens
them from a notebook; `SqlDatasetStore` serves a firm's SQL databases as
datasets ([decision 0032](decisions/0032-sql-dataset-store.md)); `qaos eval`
runs agreed test cases against the platform's own tools (a firm's own tools go
through `run_acceptance` with its catalog).

## Skills and client packaging

`skills/` holds the five instruction-only skills, `.claude-plugin/` makes the
repository a Claude Code plugin (server plus skills), and `clients/` holds the
generated Cursor and VS Code bundles ([plan](plans/archive/agent-surface.md),
P3).
