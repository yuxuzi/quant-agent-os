# 1.1: make customer data usable with less glue

Status: proposed on 2026-11-26; the next minor release after `v1.0.2` (2026-12-03). This is an
additive 1.x release under [decision 0035](../decisions/0035-what-1.0-promises.md). It does not
authorize a release; release and publication remain the owner's decision.

## Business fit and architecture review

The product direction is a firm-hosted quantitative platform that gives AI clients access to a
firm's own Python tools, data, and research, with evidence, deterministic calculations, and
operator-controlled access. There is no separate, current business-plan document: the original
direction is in the [archived engineering plan](archive/engineering-plan.md), and the current
customer promise is expressed by the [architecture](../architecture.md), the accepted decisions,
and the 1.0 release contract.

The architecture aligns with that direction. The platform composes registered tools; Core does not
import products; clients own orchestration; data stays with the firm; and the tool contract,
approvals, run records, and evidence model support the product's trust claims. Quant Toolbox keeps
financial conventions and calculations reusable across Quant Analytics and generated applications.
The existing design should be preserved.

The main gap is adoption friction at the data boundary. Mock funds report 240–500 lines of
fund-specific `DatasetStore` plumbing, repeated reshaping, and incomplete handling of currency,
frequency, staleness, and restatements. Decision 0037 and the six table definitions already in
Quant Toolbox point at the right remedy: a typed standard model and mapping layer that leaves each
fund's warehouse and business-specific calculations in place. The 1.1 release should prove this
path and make its errors understandable to the operator.

There is also strategy drift in historical material: the archived plan calls the project
"open-source" and describes it as "Graph RAG", while the current license is Business Source License
1.1 and current product docs correctly describe keyword search with entity linking and a small fact
graph. This plan follows the current license and measured product description; it does not rewrite
the archived plan's historical record.

## 1. Release outcome

A fund engineer can map a supported file or SQL source into standard tables, validate the mapping
before serving it, and run the existing tools and generated applications against those datasets.
When the source data is old, restated, or denominated in another currency, the result and the
operator-facing diagnostics make that context visible. Prove the workflow at Corvane and Sablecroft,
and record what remains fund-specific.

| # | Criterion | Acceptance evidence |
| --- | --- | --- |
| C1 | **Map data once.** A file or SQL mapping serves the six standard tables through `MappedDatasetStore`; existing custom `DatasetStore` implementations continue to work | Shared mapping/store contracts; both mock funds pass with their own tools |
| C2 | **Catch mapping mistakes early.** Operators can validate a mapping and inspect a small, bounded preview before enabling it | Actionable errors identify table, column, and offending row/key; unknown columns, inconsistent column lengths, and invalid or ignored configuration are refused rather than silently dropped |
| C3 | **Preserve source meaning.** Currency, frequency, date, and vintage/as-of choices survive mapping into tool results and reports where applicable | Known-answer tests, including quarterly/monthly data, a second currency, and a restated observation |
| C4 | **Make stale data visible.** Outputs identify the last observation and warn when it is older than the requested as-of date under the documented policy | Boundary tests for fresh, stale, missing, and carried-forward data; no silent stale result |
| C5 | **Keep calculations trustworthy.** 1.0 known answers and both Quant Toolbox metrics backends remain equal; invalid frequency inputs fail with an actionable domain error; new conventions have independent references | Quant Toolbox API lock, known-answer tests (including nonpositive frequency counts), and backend parity |
| C6 | **Improve the first-use experience.** From a clean install, the documented path reaches a mapped dataset, a tool result, and a generated report within one hour | Rehearsal with a clean environment and captured elapsed time, commands, and operator corrections |
| C7 | **Keep the public promise.** Every public change is additive under 1.0 semver; tools remain consistent over MCP, REST, and SDK | Surface locks and contract tests; changelog and migration notes |
| C8 | **Measure adoption benefit.** The two mapping pilots compare custom adapter code and setup steps with their pre-1.1 baselines | Round notes record measured lines removed, elapsed time, remaining custom code, and blockers |
| C9 | **Keep product claims accurate.** Website, demo, and docs distinguish the local demonstration from a customer-hosted installation and cite measured research claims | Clean demo rehearsal and docs checks; research claims match the committed evaluation baseline |
| C10 | **Valid data references by construction.** Tool input schemas list the caller's served dataset ids and columns, so any client, including one routed to a smaller model, chooses from valid references instead of guessing them | Per-caller tests: a refused dataset is absent from every schema, the same as a missing one; the enum falls back to `list_datasets` above a documented size cap; agent-efficiency delta reported (calls, argument errors, definition bytes) |

## 2. Workstreams

| # | Workstream | Delivers | Guardrails |
| --- | --- | --- | --- |
| W1 | **Mapped dataset store** | Complete decision 0037's mapping file and `MappedDatasetStore`; use the existing Quant Toolbox table definitions and SQL/file adapters; keep custom stores usable | No database code in Quant Toolbox; parameters are bound; no dynamic code loading; refused data access still looks missing |
| W2 | **Validate and preview** | Operator commands to validate mappings, test source connectivity, and preview bounded rows with a clear explanation of types, missing values, keys, and as-of selection | Read-only; previews are bounded and do not print secrets or full source data; malformed configuration is refused |
| W3 | **Trustworthy result context** | Carry currency, frequency, source date, and vintage/as-of information into dataset descriptors, analytical results, and the performance view where relevant; list the caller's served dataset ids and columns as enums in tool input schemas (C10) | Preserve tool meaning and keep `computed`, `retrieved`, and `interpretation` evidence distinct; additions are compatible with 0035; schemas are built per caller and fail closed, never naming a refused dataset; above the size cap the schema omits the enum rather than truncating it |
| W4 | **Onboarding and demo UX** | A data-to-first-result guide; update the local website demo's status, retry, and error states so live and recorded results are unmistakable and stale requests cannot replace a newer selection | The website remains a demonstration surface, not a hosted product or a second serving architecture |
| W5 | **Cross-fund proof and evaluation** | Run the end-to-end mapping workflow at Corvane and Sablecroft; measure code and time saved; retain known-answer, real-paper retrieval, contract, and security checks | Add no default-network test or model dependency; opt-in network evaluations remain opt-in |
| W6 | **Docs and release readiness** | Update configuration, deployment, getting started, generated-app guidance, changelog, and 1.1 compatibility notes | No breaking 1.x changes, permission widening, or release actions without owner approval |

## 3. Delivery order

1. Confirm the standard table shapes and as-of semantics against decision 0037 and the existing
   Quant Toolbox API. Record any required additive API changes before implementing adapters.
2. Implement W1 and its shared contracts. Prove that a custom `DatasetStore` still passes unchanged;
   validators must reject unknown fields and report inconsistent column lengths without crashing
   or accepting a partial mapping.
3. Implement W2 and rehearse the file-source path first; then exercise SQL against the two mock-fund
   sources. Keep diagnostics actionable without exposing credentials or source rows beyond the
   preview limit.
4. Implement W3 with known-answer tests, including invalid frequency-input boundaries; then update
   the generated report and MCP performance view to display applicable context. Add the per-caller
   dataset enums (C10) once mapped datasets serve, and report the agent-efficiency delta.
5. Complete W4 from observed demo and onboarding failures, not from adding a general dashboard.
6. Run W5 with the mock funds and record the measurements. Fix blockers shared by both funds; keep
   one-fund needs as follow-up items unless the owner chooses them.
7. Complete W6, run the repository's required test, lint, format, and type-check gates, and prepare
   a release candidate. Publish only on the owner's explicit release decision.

## 4. Release exit criteria

Ship 1.1 only when C1–C10 have evidence, the two mock-fund mapping rehearsals pass from clean
environments, no new security finding blocks adoption, and all promised 1.0 interfaces remain
compatible. Document any criterion that is not met as a deferred item with its evidence and next
step; do not describe unmeasured improvements as customer outcomes.

## 5. Versioning (a standing rule from 1.0.2)

Every release from 1.0.2 on follows these rules; versions published before 1.0.2 are left as they
are.

| What | Version | Rule |
| --- | --- | --- |
| Quant-Agent-OS, Quant Toolbox, every served tool | The release's, in lockstep | Set together ([decision 0039](../decisions/0039-tool-versions-follow-the-release.md), [releasing](../releasing.md)) |
| Each template pack (`quant-apps`, `quant-baseline`, `agent-tool`) | Its own semver in `pytemplate-pack.toml` | A new version whenever any file differs from its last published version, the default `@vX.Y.Z` source included: patch for fixes and a new default, minor for a new profile, option, or component, major for a change that breaks a generated project |
| Pack mirrors and the pytemplate-hub entry | The pack's version | After the tag, publish each changed pack's mirror at its version and list all of them in one hub pull request; never move or reuse a published tag |

A release is complete only when every changed pack has a new version, its mirror is published, and
the hub pull request is open. The release pull request lists each pack's version, changed or not.

**Maturity classifier (owner's decision, 2026-12-03).** The 1.1 release pull request moves the
`Development Status` classifier from `3 - Alpha` to `4 - Beta` in both `pyproject.toml` and
`packages/quant-toolbox/pyproject.toml`: since 1.0 the public surfaces are held to semver
([decision 0035](../decisions/0035-what-1.0-promises.md)), but no firm runs the platform in
production yet. `5 - Production/Stable` waits for a firm in production and an independent security
review.

## 6. Out of scope

- Hosted service, multi-tenant hosting, vendor access to customer data, or a new browser dashboard.
- Server-side model calls, agent planning, or retrieved-text-driven tool selection; clients continue
  to orchestrate under [decision 0016](../decisions/0016-clients-orchestrate.md).
- New market-data, administrator, or identity-provider integrations without a named design partner.
- Broader write permissions, automatic approvals, or changes to security defaults.
- Replacing a firm's warehouse, custom analytics, or business-specific tools.

## 7. Risks and open decisions

- **Mapping cannot express every fund's source.** Keep the custom store and typed adapter escape
  hatch; record which transforms remain fund-owned.
- **As-of semantics can change financial meaning.** Define the rule per table, show the selected
  vintage in results, and test with independently computed expected values before making it public.
- **Preview can expose sensitive rows.** Bound row count and columns, redact connection details,
  and make the operator run it locally.
- **Feature scope can outrun evidence.** The two mock funds prove portability, not broad market fit;
  record findings as measured or inferred and seek real pilot feedback before adding source-specific
  integrations.
- **Schema enums go stale or grow.** Clients cache `tools/list`, and tool definitions are sent to
  the model every turn. Send `tools/list_changed` when served datasets change, cap the enum size,
  and confirm with the surface locks that a narrower schema describes only what 0035 already
  refuses. Routing hints, a LangChain example, and a live model-tier evaluation are deferred until
  a fund asks for them or there is a measurement to cite.
- **Historical strategy docs are stale.** Keep archived plans immutable; make current positioning
  and any future public claims agree with the license and current research measurements.
