# 1.0.4: prove the data mapping, and make customer data usable with less glue

Status: proposed on 2026-11-26 as 1.1. On 2026-12-05 the owner said "we are not ready for 1.1 yet" and
retargeted it to the next patch; [1.0.3](release-1.0.3.md) was tagged on 2026-12-06 with other work, so this
is 1.0.4. It does not authorize a release; release and publication remain the owner's decision.

**Release candidate 2026-12-09.** The owner approved the 1.0.4 version bump; the tag and publication wait
for the owner's word. Steps 1 to 6 are done (sections below); the mapping stays a
preview, and the measurements of steps 3 and 6 go to the owner's 1.1 decision. Deferred, with their evidence:
the items under "Left, with evidence, for the owner's 1.1 decision", and the two owner questions from the
Quant Toolbox scenarios (whether `Notifier` scrubs secrets from a plain `notify()`, and `write_workbook`'s
leading apostrophe against Excel's `quotePrefix`).

## What a patch release may carry

As for [1.0.3](release-1.0.3.md), [decision 0035](../decisions/0035-what-1.0-promises.md) lets a patch
only fix the promised surfaces, and [decision 0039](../decisions/0039-tool-versions-follow-the-release.md)
relaxes that for served tools and Quant Toolbox: an optional input, a new output field, a new enum value, a new
tool, or a new toolbox name may ship in any release. Everything outside the promise (the template packs, the
examples and mock funds, the website, the wording of docs and messages) may change in any release.

One exception is approved by the owner (2026-12-06, recorded in decision 0039): optional currency, frequency,
source date, and vintage/as-of fields on `quant_agent_os.data.DatasetInfo`, with `None` defaults. **No other
surface changes in 1.0.4 without the owner's approval.**

So 1.0.4 carries the mapping as a preview that promises nothing, the result-context fields, Quant Toolbox
additions, fixes, and the onboarding work. What else would change a promised surface waits for 1.1: the
mapping file as a file a firm writes, the `MappedDatasetStore` name in `quant_platform`, new `qaos`
commands to validate and preview a mapping, and per-caller dataset enums in tool input schemas. 1.1 ships when
1.0.4's measurements show the mapping holds, which is step 3 of
[decision 0037](../decisions/0037-a-standard-data-model-by-mapping.md)'s order. The 1.0.3 census items left
for 1.1 (L1 to L6) stay there, except stale-data warnings, which C4 takes into 1.0.4.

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
fund's warehouse and business-specific calculations in place. 1.0.4 proves this path at
two mock funds, as decision 0037's order asks, and 1.1 ships it as a promise.

There is also strategy drift in historical material: the archived plan calls the project
"open-source" and describes it as "Graph RAG", while the current license is Business Source License
1.1 and current product docs correctly describe keyword search with entity linking and a small fact
graph. This plan follows the current license and measured product description; it does not rewrite
the archived plan's historical record.

## 1. Release outcome

A fund engineer can try a file or SQL mapping into the standard tables at a mock fund, see each
mistake named before anything is served, and run the existing tools against the mapped datasets.
When the source data is old, restated, or denominated in another currency, the tool results say so.
Corvane and Sablecroft measure what the mapping saves, and the record says what remains
fund-specific, so the owner can decide whether 1.1 ships it.

| # | Criterion | In | Acceptance evidence |
| --- | --- | --- | --- |
| C1 | **Map data once.** A file or SQL mapping serves the six standard tables through a mapped store; existing custom `DatasetStore` implementations continue to work | 1.0.4 as a preview; 1.1 as a promise | Both mock funds pass with their own tools on the mapped store; no name added to any `__all__` before 1.1 |
| C2 | **Catch mapping mistakes early.** A mapping is checked before it serves, and the error names the table, column, and offending row or key | 1.0.4 as functions the funds' tests call; 1.1 as `qaos` commands | A mapping that names a column its source lacks, an unknown setting, or columns of unequal length is refused, never served partly. Extra columns in a standard table stay accepted, so a fund can carry its own terms (R3-G7) |
| C3 | **Preserve source meaning.** Currency, frequency, date, and vintage/as-of choices survive into tool results and reports where applicable | 1.0.4 | New optional fields in the analytical tools' outputs (0039) and on `DatasetInfo` (the owner-approved exception of 2026-12-06, recorded in decision 0039); known-answer tests with quarterly and monthly data, a second currency, and a restated observation |
| C4 | **Make stale data visible.** Outputs identify the last observation and warn when it is older than the requested as-of date ([decision 0038](../decisions/0038-data-quality-and-notices.md)) | 1.0.4 | Boundary tests for fresh, stale, missing, and carried-forward data; no silent stale result |
| C5 | **Keep calculations trustworthy.** 1.0 known answers and both Quant Toolbox metrics backends stay equal; new conventions have independent references | 1.0.4 | Quant Toolbox API lock (names added only), known-answer tests, and backend parity |
| C6 | **Improve the first-use experience.** From a clean install, the documented path reaches a dataset, a tool result, and a generated report within one hour | 1.0.4 for today's path; 1.1 rehearses it again with a mapping | A rehearsal in a clean environment with elapsed time, commands, and operator corrections recorded |
| C7 | **Keep the public promise.** No promised surface changes except as 0039 allows; tools stay the same over MCP, REST, and SDK | 1.0.4 | Surface locks and contract tests unchanged except for additive tool fields; changelog |
| C8 | **Measure adoption benefit.** The two mapping pilots compare custom adapter code and setup steps with their stores before the mapping | 1.0.4 | Round notes record measured lines removed, elapsed time, remaining custom code, and blockers |
| C9 | **Keep product claims accurate.** Website, demo, and docs distinguish the local demonstration from a customer-hosted installation and cite measured research claims | 1.0.4 | Clean demo rehearsal and docs checks; research claims match the committed evaluation baseline |
| C10 | **Valid data references by construction.** Tool input schemas list the caller's served dataset ids and columns, so any client, including one routed to a smaller model, chooses from valid references instead of guessing them | 1.1 | Per-caller tests: a refused dataset is absent from every schema, the same as a missing one; the enum falls back to `list_datasets` above a documented size cap; agent-efficiency delta reported (calls, argument errors, definition bytes) |

## 2. Workstreams

| # | Workstream | In 1.0.4 | Waits for 1.1 | Guardrails |
| --- | --- | --- | --- | --- |
| W1 | **Mapped dataset store** | Decision 0037's mapping reader and a mapped store under an underscore name, used by Corvane and Sablecroft; Quant Toolbox table definitions and the SQL and file adapters as they are | The mapping file in the [configuration](../configuration.md) reference and `MappedDatasetStore` in `quant_platform`'s `__all__`, beside `SqlDatasetStore` | No database code in Quant Toolbox; parameters are bound; no dynamic code loading; refused data access still looks missing |
| W2 | **Validate and preview** | The checks of C2 as functions, with tests from both funds' real mistakes | `qaos` commands to validate a mapping, test a source's connection, and preview bounded rows | Read-only; previews are bounded and do not print secrets or full source data; malformed configuration is refused |
| W3 | **Trustworthy result context** | Currency, frequency, source date, and vintage/as-of as new optional fields in the analytical tools' outputs and the performance view (additive under 0039), and the same fields on `DatasetInfo`, and so in `list_datasets`'s output (an owner-approved exception to decisions 0035 and 0039, 2026-12-06: new optional fields that default to `None`; existing calls and outputs are unchanged) | Per-caller dataset enums in tool input schemas (C10) | Keep `computed`, `retrieved`, and `interpretation` evidence distinct; schemas are built per caller and fail closed, never naming a refused dataset; above the size cap the schema omits the enum rather than truncating it |
| W4 | **Onboarding and demo UX** | A data-to-first-result guide; the local website demo's status, retry, and error states, so live and recorded results are unmistakable and stale requests cannot replace a newer selection | The guide again, with a mapping | The website remains a demonstration surface, not a hosted product or a second serving architecture |
| W5 | **Cross-fund proof and evaluation** | The end-to-end mapping at Corvane and Sablecroft, measured against the stores of R3-G2; known-answer, real-paper retrieval, contract, and security checks kept | | No default-network test or model dependency; opt-in network evaluations remain opt-in |
| W6 | **Docs and release readiness** | Changelog, the preview's own page, and an entry in the [open backlog](../ENGINEERING_REVIEW_PLAN.md) for what 1.1 waits for | Configuration, deployment, getting started, generated-app guidance, and 1.1 compatibility notes | No breaking 1.x changes, permission widening, or release actions without owner approval |

Quant Toolbox additions from the reports plan ([R2 and R3](quant-toolbox-reports.md)) and the
[evolution plan](quant-toolbox-evolution.md) ship in 1.0.4 as they merge, since a patch may add names.
So does the [pandas data-quality API](quant-toolbox-quality-frame.md) (`quality.frame`), for exploring,
checking, and fixing data in a notebook.

## 3. Delivery order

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

### Step 1 findings (2026-12-06)

- **The shapes hold.** `quant_toolbox.data.model` has decision 0037's six tables, `validate`, the as-of
  rule (`as_of`), and the long-to-wide step (`to_wide`). `quant_platform.adapters.write_stub` already
  writes a stub adapter for a source the mapping cannot reach; its `read` raises `NotImplementedError`
  until the fund fills it in, and only then returns the table's columns. Nothing in Core or the platform calls
  `as_of` or `to_wide` yet, so the mapped store is their first user.
- **Correction: the store lives in `quant_platform`, not `quant_agent_os.data`.** Core must not import
  Quant Toolbox (AGENTS.md import rules), and the store needs the table definitions and the SQL
  helpers, as `SqlDatasetStore` does. The preview is `quant_platform/_mapping.py`, outside
  `quant_platform`'s `__all__`; 1.1 would promote `MappedDatasetStore` there.
- **No toolbox name is needed to start.** The SQL path reuses `fetch_rows` and `connect`. The
  toolbox's file readers (`load_csv`, `read_workbook`) build a date-indexed numeric `Table`, which a
  long table with text columns such as `securities` is not, so the preview reads CSV rows itself, and
  Excel waits until a fund needs it and a plain sheet-rows reader exists. A name is added only if a fund's mapping
  shows a gap, with its API lock and changelog.
- **The funds' sources need no new dependency.** Both stand-ins are DuckDB: Corvane's `EstateConnection`
  (Snowflake's SQL, staged Parquet) and Sablecroft's `LocalDeltaWarehouse` (Delta tables). DuckDB and
  `duckdb-engine` are already development dependencies. Neither stand-in is a SQLAlchemy engine as it
  stands (each has its own `fetch`), so step 3 builds each as a `duckdb-engine` engine over one shared
  database, running the stand-in's setup once, as the mapped store's SQL adapter needs.
- **The baselines to measure against (C8):** `corvane_store.py` is 355 lines with 15 dataset entries on its
  own connection type, written before the shared SQL store (decision 0032); `sablecroft_store.py` is 184
  lines. Both pivot long rows wide by hand. `to_wide` replaces only the date-indexed numeric pivots; Corvane's
  `ref_security` (securities by attribute) and its zero-filled weights need their own handling, which
  step 3 measures as fund-owned or as a gap.
- **Open design questions for step 2, settled in its pull request:** how a fund's datasets name
  themselves (decision 0037's `returns:book=GQ` against the ids the funds' tools and access files already
  use, such as `px_ret_usd`); where a security's return goes, since `returns` is keyed by fund, book, or
  benchmark and `prices` has no return field; and whether a coded column (Corvane's `sector_code`,
  Sablecroft's coded strategies) stays the fund's or becomes text from `securities`.

### Step 2 status (2026-12-06)

The preview is `quant_platform/_mapping.py` (`load_mapping`, `MappedDatasetStore`), tested offline in
`tests/server/test_mapping_preview.py` on SQLite and CSV. Settled with the owner: a fund names its own
datasets in the mapping file (`[datasets.px_ret_usd]`), so its tools and access files do not change; a
security's return is a `prices` field (`field = "total_return_usd"`), with no change to the tables. Left
for step 3, where the funds show whether they need them: a fill value for missing cells (Corvane's
weights), Excel and Parquet files, and caching, since the preview reads its sources on every call.

### Steps 3 and 6: the mapping at two funds (2026-12-08)

Rounds 6 and 6b (Corvane and Sablecroft `FINDINGS.md`; `tests/mock_funds/test_*_round6.py`). Each fund maps its
DuckDB stand-in to the standard tables, first from CSV exports, then over SQL, and serves its datasets under its
own ids. Every dataset served equals the custom store's, to 1e-12 relative. The funds' own tools run on the
mapped store. `validate()` returns nothing for both real mappings, and names each planted mistake.

| | Corvane | Sablecroft |
| --- | --- | --- |
| Datasets served over SQL, of the custom store's | 22 of 28 | 30 of 32 |
| Mapping and glue, non-blank lines (SQL + CSV mapping + glue) | 199 + 141 + 78 | 198 + 62 + 85 |
| The custom store, non-blank lines | 302 | 145 |
| Full `list_datasets` | 4.7 s cold here, over 10 s cold on a CI runner; 2.6 s after `validate()` fills the cache (limit 10 s) | not timed |
| Not served | the security master and 5 mandate-flag sets: no date | manager and fund terms: no date |

**What it shows (C8).** The mapping does not save code at these two funds: the SQL mapping alone is 199 lines
against Corvane's 302 non-blank lines of store, and 198 against Sablecroft's 145, plus glue at each. What it
buys is the standard tables' checks on every read (types, keys, required columns), refusals that name the
table, column, and value before anything is served, and the as-of rule. Section 1's premise, 240 to 500 lines of store
plumbing per fund (R3-G2), did not turn into lines saved here: the funds' SQL views already do the reshaping
that the mapping would replace.

**Fixed in the preview because both funds hit it** (round 6): a fund's own columns in `where`, `wide_by`,
`index`, and `values`; datasets indexed by any column; `validate()`; messages that name the value a filter
missed; a read cache; and, in Quant Toolbox, holdings that need one of quantity, market value, or weight.

**Left, with evidence, for the owner's 1.1 decision:**
- Attribute tables with no date (both funds): `securities` requires `valid_from`, and neither fund has one to give.
- Per-account repetition: in round 6, 103 of Corvane's 206 mapping lines repeated one dataset per account; a
  template would remove them.
- One fund only: a fill value for missing weights (Corvane fills in SQL); a negated filter and one row per
  cash flow (Sablecroft); a dataset's data version differs from the custom store's for the same numbers
  (an empty cell against NaN).
- The cache lock is held during a source read, so one slow table delays reads of others.
- A cold `list_datasets` reads every table: on a CI runner Corvane's took over 10 s, the tool limit. Run
  `validate()` before serving, which fills the cache; a listing that does not read every dataset is for 1.1.

### C6 rehearsal (2026-12-08)

From an empty home (`HOME`, `uv` tool and data folders all new), on the release branch with the step-4
changes, following [From your data to a first result](../first-result.md):

| Step | Command | Elapsed |
| --- | --- | --- |
| Install | `uv tool install --python 3.13 "quant-agent-os[analytics,server,factory] @ <checkout>"` | 3 s (packages already in uv's cache; a first download adds about a minute) |
| A dataset | `qaos init`, `qaos data add returns.csv`, `qaos data list` | under 1 s; the frequency (12 a year) stated |
| A tool result and a report | `uv run --no-project --with "quant-agent-os[analytics] @ <checkout>" python first_result.py` | 19 s, most of it building the environment |

Corrections an operator needed: none. One message to expect, now in the guide: with no knowledge store,
`open_platform` warns that the research tools are not available. What the rehearsal found missing, and
fixed: no documented path went from the operator's own file to a result without an AI client (the guide),
and the report did not say how old the data was (C4, step 4).

### Pre-release review (2026-12-09)

A review of everything since v1.0.3 found 15 problems; 11 are fixed in the release, and one in part (the changelogs'
"Pre-release review" entries), each with a test. Left for 1.1, with the reason:

- `DirectoryDatasetStore.get` reads a dataset's file and its index marker without the lock `put` holds, so a
  read during an add can pair one add's data with the other's index. Present in 1.0.3 as well; a fix
  changes the marker's format.
- A lock file left by a killed `qaos data add` or cleaning commit stays until someone removes it; the
  message names the file. An owner or an expiry for the lock is for 1.1.
- The mapping preview's cache lock is held during a source read (already listed above).
- In the HTML slide deck a one-column group at the top of a slide is drawn at the two-column width, where
  the PDF deck uses the full width. Cosmetic.

## 4. Release exit criteria

Ship 1.0.4 when the criteria marked 1.0.4 have evidence, the two mock-fund mapping rehearsals pass from
clean environments, no new security finding blocks adoption, and the promised surfaces are unchanged
except as decision 0039 allows and its recorded exception for `DatasetInfo`. Document any criterion not met as a deferred item with its evidence and
next step; do not describe unmeasured improvements as customer outcomes.

## 5. What 1.1 then needs

The [1.1 plan](release-1.1.md) carries these items and adds the harness (decided 2026-12-07).

A written owner decision, from 1.0.4's measurements, that the mapping holds; then W1, W2, and W3's 1.1
columns, C10, C6 again with a mapping, the move of the maturity classifier (section 6), and the
promotion of the preview's names, with their entries in the public API lock and the configuration
reference.

## 6. Versioning (a standing rule from 1.0.2)

Every release from 1.0.2 on follows these rules; versions published before 1.0.2 are left as they
are.

| What | Version | Rule |
| --- | --- | --- |
| Quant-Agent-OS, Quant Toolbox, every served tool | The release's, in lockstep | Set together ([decision 0039](../decisions/0039-tool-versions-follow-the-release.md), [releasing](../releasing.md)) |
| Each template pack (`quant-apps`, `quant-baseline`, `agent-tool`) | Its own semver in `pytemplate-pack.toml` | A new version whenever any file differs from its last published version, the default `@vX.Y.Z` source included: patch for fixes and a new default, minor for a new profile, option, or component, major for a change that breaks a generated project |
| Pack mirrors and the pytemplate-hub entry | The pack's version | After the tag, publish each changed pack's mirror at its version and list all of them in one hub pull request; never move or reuse a published tag |

A release is complete only when every changed pack has a new version, its mirror is published, and
the hub pull request is open. The release pull request lists each pack's version, changed or not.

**Maturity classifier (owner's decision, 2026-12-03).** The 1.1 release pull request, not a 1.0.x one, moves the
`Development Status` classifier from `3 - Alpha` to `4 - Beta` in both `pyproject.toml` and
`packages/quant-toolbox/pyproject.toml`: since 1.0 the public surfaces are held to semver
([decision 0035](../decisions/0035-what-1.0-promises.md)), but no firm runs the platform in
production yet. `5 - Production/Stable` waits for a firm in production and an independent security
review.

## 7. Out of scope

- Hosted service, multi-tenant hosting, vendor access to customer data, or a new browser dashboard.
- Server-side model calls, agent planning, or retrieved-text-driven tool selection; clients continue
  to orchestrate under [decision 0016](../decisions/0016-clients-orchestrate.md).
- New market-data, administrator, or identity-provider integrations without a named design partner.
- Broader write permissions, automatic approvals, or changes to security defaults.
- Replacing a firm's warehouse, custom analytics, or business-specific tools.

## 8. Risks and open decisions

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
  name, outside every `__all__`, and the docs call it a preview. A fund that adopts it in 1.0.4 is told
  the file format may still change.
- **Schema enums go stale or grow (1.1).** Clients cache `tools/list`, and tool definitions are sent
  to the model every turn. Send `tools/list_changed` when served datasets change, cap the enum size,
  and confirm with the surface locks that a narrower schema describes only what 0035 already
  refuses. Routing hints, a LangChain example, and a live model-tier evaluation are deferred until
  a fund asks for them or there is a measurement to cite.
- **Historical strategy docs are stale.** Keep archived plans immutable; make current positioning
  and any future public claims agree with the license and current research measurements.
