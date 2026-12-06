# 1.0.3: a census of 25 more funds, Quant Toolbox reports, and the data mapping proved

Status: part A was prepared on branch `release/1.0.3` on 2026-12-05 (#139) and is on main. On 2026-12-06 the
owner folded the retargeted 1.1 plan into 1.0.3 as part B ("we are not ready for 1.1 yet"). Not tagged: the
tag waits for part B and is the owner's decision.

## What a patch release may carry

As for [1.0.2](archive/release-1.0.2.md), [decision 0035](../decisions/0035-what-1.0-promises.md) lets a
patch only fix the promised surfaces, and [decision 0039](../decisions/0039-tool-versions-follow-the-release.md)
relaxes that for served tools and Quant Toolbox: an optional input, a new output field, a new enum value, a new
tool, or a new toolbox name may ship in any release. Everything outside the promise (the template packs, the
examples and mock funds, the website, the wording of docs and messages) may change in any release.

One exception is approved by the owner (2026-12-06, recorded in decision 0039): optional currency, frequency,
source date, and vintage/as-of fields on `quant_agent_os.data.DatasetInfo`, with `None` defaults. **No other
surface changes in 1.0.3 without the owner's approval.**

So part A (done) adds no served tool, setting, command, or file format, and changes no tool schema or
permission; Quant Toolbox gains names in lockstep at 1.0.3. Part B carries the mapping as a preview that
promises nothing, the result-context fields, and the onboarding work. What else would change a promised
surface waits for 1.1: the mapping file as a file a firm writes, the `MappedDatasetStore` name in
`quant_agent_os.data`, new `qaos` commands to validate and preview a mapping, and per-caller dataset enums in
tool input schemas. 1.1 ships when part B's measurements show the mapping holds, which is step 3 of
[decision 0037](../decisions/0037-a-standard-data-model-by-mapping.md)'s order.

## Part A: what is done

| # | Step | Evidence |
| --- | --- | --- |
| E1 | **pytemplate-uv 3.8.1.** The App Factory needs `pytemplate-uv>=3.8.1`. Its `pack check`, which the hub also runs, found generated projects with no `AGENTS.md` or `CLAUDE.md` and packs with no license. All seven profiles now write both files, and each pack carries its MIT `LICENSE` | `tests/factory/test_template_packs.py`: zero problems, with no errors or warnings, for all three packs. The factory suite passes |
| E2 | **The census: 25 more mock funds**, one per business shape, from specs (`examples/mock-funds/census/`) | 89 tool calls and 25 tear sheets in about 3 seconds. Figures match numpy-only known answers to 1e-14 ([findings](../../examples/mock-funds/census/FINDINGS.md)) |
| E3 | **Platform fixes the census measured** (C1, C3, C4): `list_datasets` survives an unreadable file; risk evidence is bounded; cash sleeves are named | `tests/mock_funds/test_census.py`, unit tests |
| E4a | **Quant Toolbox reports R1–R3**: options, tiles, groups, and section choice (#137); slides (#138); Markdown charts and the Quarto flavour (#141) | [The reports plan](quant-toolbox-reports.md); the toolbox suite; API lock |
| E4 | **Quant Toolbox feedback** (C2, C5), through a worker agent and then review: the percent check follows the frequency, and `volatility_contributions` refuses bad inputs by name | Toolbox suite with numpy only; API lock |
| E5 | **A strict review** of the whole range found seven issues. The first percent scaling flagged real series above about 103% volatility; the signal and backtest paths kept the old threshold; an `OSError` still failed the listing; a cash sleeve with a blank read as stale; the toolbox pins lagged its API; the threshold code was duplicated; and a test was missing. All seven are fixed, with tests | Commit "Review fixes" |
| E6 | **Versions.** Platform, Quant Toolbox, every served tool, and the plugin are at 1.0.3. The packs are `quant-apps` 2.5.1, `quant-baseline` 4.2.2, and `agent-tool` 1.1.2, with default source `@v1.0.3` | `tests/contract/test_release.py`, the tool lock |

The agent-efficiency evaluation changed by 26 result bytes (49,179 to 49,205), within its tolerance. Tools,
definitions, and calls are unchanged.

## Part B: prove the data mapping

This part was proposed on 2026-11-26 as the 1.1 plan.

### Business fit and architecture review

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
fund's warehouse and business-specific calculations in place. 1.0.3 proves this path at
two mock funds, as decision 0037's order asks, and 1.1 ships it as a promise.

There is also strategy drift in historical material: the archived plan calls the project
"open-source" and describes it as "Graph RAG", while the current license is Business Source License
1.1 and current product docs correctly describe keyword search with entity linking and a small fact
graph. This plan follows the current license and measured product description; it does not rewrite
the archived plan's historical record.

### 1. Release outcome

A fund engineer can try a file or SQL mapping into the standard tables at a mock fund, see each
mistake named before anything is served, and run the existing tools against the mapped datasets.
When the source data is old, restated, or denominated in another currency, the tool results say so.
Corvane and Sablecroft measure what the mapping saves, and the record says what remains
fund-specific, so the owner can decide whether 1.1 ships it.

| # | Criterion | In | Acceptance evidence |
| --- | --- | --- | --- |
| C1 | **Map data once.** A file or SQL mapping serves the six standard tables through a mapped store; existing custom `DatasetStore` implementations continue to work | 1.0.3 as a preview; 1.1 as a promise | Both mock funds pass with their own tools on the mapped store; no name added to any `__all__` before 1.1 |
| C2 | **Catch mapping mistakes early.** A mapping is checked before it serves, and the error names the table, column, and offending row or key | 1.0.3 as functions the funds' tests call; 1.1 as `qaos` commands | A mapping that names a column its source lacks, an unknown setting, or columns of unequal length is refused, never served partly. Extra columns in a standard table stay accepted, so a fund can carry its own terms (R3-G7) |
| C3 | **Preserve source meaning.** Currency, frequency, date, and vintage/as-of choices survive into tool results and reports where applicable | 1.0.3 | New optional fields in the analytical tools' outputs (0039) and on `DatasetInfo` (the owner-approved exception of 2026-12-06, recorded in decision 0039); known-answer tests with quarterly and monthly data, a second currency, and a restated observation |
| C4 | **Make stale data visible.** Outputs identify the last observation and warn when it is older than the requested as-of date ([decision 0038](../decisions/0038-data-quality-and-notices.md)) | 1.0.3 | Boundary tests for fresh, stale, missing, and carried-forward data; no silent stale result |
| C5 | **Keep calculations trustworthy.** 1.0 known answers and both Quant Toolbox metrics backends stay equal; new conventions have independent references | 1.0.3 | Quant Toolbox API lock (names added only), known-answer tests, and backend parity |
| C6 | **Improve the first-use experience.** From a clean install, the documented path reaches a dataset, a tool result, and a generated report within one hour | 1.0.3 for today's path; 1.1 rehearses it again with a mapping | A rehearsal in a clean environment with elapsed time, commands, and operator corrections recorded |
| C7 | **Keep the public promise.** No promised surface changes except as 0039 allows; tools stay the same over MCP, REST, and SDK | 1.0.3 | Surface locks and contract tests unchanged except for additive tool fields; changelog |
| C8 | **Measure adoption benefit.** The two mapping pilots compare custom adapter code and setup steps with their stores before the mapping | 1.0.3 | Round notes record measured lines removed, elapsed time, remaining custom code, and blockers |
| C9 | **Keep product claims accurate.** Website, demo, and docs distinguish the local demonstration from a customer-hosted installation and cite measured research claims | 1.0.3 | Clean demo rehearsal and docs checks; research claims match the committed evaluation baseline |
| C10 | **Valid data references by construction.** Tool input schemas list the caller's served dataset ids and columns, so any client, including one routed to a smaller model, chooses from valid references instead of guessing them | 1.1 | Per-caller tests: a refused dataset is absent from every schema, the same as a missing one; the enum falls back to `list_datasets` above a documented size cap; agent-efficiency delta reported (calls, argument errors, definition bytes) |

### 2. Workstreams

| # | Workstream | In 1.0.3 | Waits for 1.1 | Guardrails |
| --- | --- | --- | --- | --- |
| W1 | **Mapped dataset store** | Decision 0037's mapping reader and a mapped store under an underscore name, used by Corvane and Sablecroft; Quant Toolbox table definitions and the SQL and file adapters as they are | The mapping file in the [configuration](../configuration.md) reference and `MappedDatasetStore` in `quant_agent_os.data`'s `__all__` | No database code in Quant Toolbox; parameters are bound; no dynamic code loading; refused data access still looks missing |
| W2 | **Validate and preview** | The checks of C2 as functions, with tests from both funds' real mistakes | `qaos` commands to validate a mapping, test a source's connection, and preview bounded rows | Read-only; previews are bounded and do not print secrets or full source data; malformed configuration is refused |
| W3 | **Trustworthy result context** | Currency, frequency, source date, and vintage/as-of as new optional fields in the analytical tools' outputs and the performance view (additive under 0039), and the same fields on `DatasetInfo`, and so in `list_datasets`'s output (an owner-approved exception to decisions 0035 and 0039, 2026-12-06: new optional fields that default to `None`; existing calls and outputs are unchanged) | Per-caller dataset enums in tool input schemas (C10) | Keep `computed`, `retrieved`, and `interpretation` evidence distinct; schemas are built per caller and fail closed, never naming a refused dataset; above the size cap the schema omits the enum rather than truncating it |
| W4 | **Onboarding and demo UX** | A data-to-first-result guide; the local website demo's status, retry, and error states, so live and recorded results are unmistakable and stale requests cannot replace a newer selection | The guide again, with a mapping | The website remains a demonstration surface, not a hosted product or a second serving architecture |
| W5 | **Cross-fund proof and evaluation** | The end-to-end mapping at Corvane and Sablecroft, measured against the stores of R3-G2; known-answer, real-paper retrieval, contract, and security checks kept | | No default-network test or model dependency; opt-in network evaluations remain opt-in |
| W6 | **Docs and release readiness** | Changelog, the preview's own page, and an entry in the [open backlog](../ENGINEERING_REVIEW_PLAN.md) for what 1.1 waits for | Configuration, deployment, getting started, generated-app guidance, and 1.1 compatibility notes | No breaking 1.x changes, permission widening, or release actions without owner approval |

Quant Toolbox additions from the reports plan ([R2 and R3](quant-toolbox-reports.md)) and the
[evolution plan](quant-toolbox-evolution.md) ship in 1.0.3 as they merge, since a patch may add names.

### 3. Delivery order

1. Confirm the standard table shapes and as-of semantics against decision 0037 and the existing
   Quant Toolbox API. Record any additive toolbox names needed before writing the mapped store.
2. Build W1's preview and prove that a custom `DatasetStore` still passes unchanged. The checks of
   W2 refuse a mapping that names a missing column, an unknown setting, or unequal column lengths,
   without crashing and without serving a partial mapping.
3. Map the file source first, then SQL against the two mock funds' sources. Keep diagnostics
   actionable without exposing credentials or source rows.
4. Build W3's fields with known-answer tests, including invalid frequency inputs; then show them in
   the generated report and the MCP performance view.
5. Complete W4 from observed demo and onboarding failures, not by adding a general dashboard.
6. Run W5 with the mock funds and record the measurements. Fix blockers shared by both funds; keep
   one-fund needs as follow-up items unless the owner chooses them.
7. Complete W6, run the repository's test, lint, format, and type-check gates, and prepare a release
   candidate. Publish only on the owner's explicit release decision.

### 4. Release exit criteria

Tag 1.0.3 when part A stands and the criteria marked 1.0.3 have evidence, the two mock-fund mapping rehearsals pass from
clean environments, no new security finding blocks adoption, and the promised surfaces are unchanged
except as decision 0039 allows and its recorded exception for `DatasetInfo`. Document any criterion not met as a deferred item with its evidence and
next step; do not describe unmeasured improvements as customer outcomes.

### 5. What 1.1 then needs

A written owner decision, from 1.0.3's measurements, that the mapping holds; then W1, W2, and W3's 1.1
columns, C10, C6 again with a mapping, the move of the maturity classifier (section 6), and the
promotion of the preview's names, with their entries in the public API lock and the configuration
reference.

### 6. Versioning (a standing rule from 1.0.2)

Every release from 1.0.2 on follows these rules; versions published before 1.0.2 are left as they
are.

| What | Version | Rule |
| --- | --- | --- |
| Quant-Agent-OS, Quant Toolbox, every served tool | The release's, in lockstep | Set together ([decision 0039](../decisions/0039-tool-versions-follow-the-release.md), [releasing](../releasing.md)) |
| Each template pack (`quant-apps`, `quant-baseline`, `agent-tool`) | Its own semver in `pytemplate-pack.toml` | A new version whenever any file differs from its last published version, the default `@vX.Y.Z` source included: patch for fixes and a new default, minor for a new profile, option, or component, major for a change that breaks a generated project |
| Pack mirrors and the pytemplate-hub entry | The pack's version | After the tag, publish each changed pack's mirror at its version and list all of them in one hub pull request; never move or reuse a published tag |

A release is complete only when every changed pack has a new version, its mirror is published, and
the hub pull request is open. The release pull request lists each pack's version, changed or not.

**Maturity classifier (owner's decision, 2026-12-03).** The 1.1 release pull request, not 1.0.3's, moves the
`Development Status` classifier from `3 - Alpha` to `4 - Beta` in both `pyproject.toml` and
`packages/quant-toolbox/pyproject.toml`: since 1.0 the public surfaces are held to semver
([decision 0035](../decisions/0035-what-1.0-promises.md)), but no firm runs the platform in
production yet. `5 - Production/Stable` waits for a firm in production and an independent security
review.

### 7. Out of scope

- Hosted service, multi-tenant hosting, vendor access to customer data, or a new browser dashboard.
- Server-side model calls, agent planning, or retrieved-text-driven tool selection; clients continue
  to orchestrate under [decision 0016](../decisions/0016-clients-orchestrate.md).
- New market-data, administrator, or identity-provider integrations without a named design partner.
- Broader write permissions, automatic approvals, or changes to security defaults.
- Replacing a firm's warehouse, custom analytics, or business-specific tools.

### 8. Risks and open decisions

- **Mapping cannot express every fund's source.** Keep the custom store and typed adapter escape
  hatch; record which transforms remain fund-owned.
- **As-of semantics can change financial meaning.** Define the rule per table, show the selected
  vintage in results, and test with independently computed expected values before making it public.
- **Preview can expose sensitive rows.** Bound row count and columns, redact connection details,
  and make the operator run it locally.
- **Feature scope can outrun evidence.** The two mock funds prove portability, not broad market fit;
  record findings as measured or inferred and seek real pilot feedback before adding source-specific
  integrations.
- **A prototype is mistaken for a promise.** Until 1.1, the mapping code lives under an underscore
  name, outside every `__all__`, and the docs call it a preview. A fund that adopts it in 1.0.3 is told
  the file format may still change.
- **Schema enums go stale or grow (1.1).** Clients cache `tools/list`, and tool definitions are sent
  to the model every turn. Send `tools/list_changed` when served datasets change, cap the enum size,
  and confirm with the surface locks that a narrower schema describes only what 0035 already
  refuses. Routing hints, a LangChain example, and a live model-tier evaluation are deferred until
  a fund asks for them or there is a measurement to cite.
- **Historical strategy docs are stale.** Keep archived plans immutable; make current positioning
  and any future public claims agree with the license and current research measurements.

## Owner decisions (part A)

1. **Tag `v1.0.3`** once part B meets its exit criteria (part B, section 4), not before. Then follow [releasing](../releasing.md): publish
   the three pack mirrors at their new versions, open one pytemplate-hub pull request, and run the
   clean-home install check.
2. **Census items left for 1.1** (L1 to L6 in the findings), except stale-data warnings, which part B's C4
   now takes into 1.0.3. Each would change documented behaviour or add a
   field: string columns, an `excluded_weight` field in risk output, stale-data warnings, `present_value`
   reading NaN as 0, and a constant series' volatility of 6e-17.
