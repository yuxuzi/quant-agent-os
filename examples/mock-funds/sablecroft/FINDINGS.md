# Sablecroft Alternatives: what did not fit the platform

Evidence tags: **measured** means a test in `tests/mock_funds/test_sablecroft.py` or a command run for this
drill shows it; **inferred** means read from code or docs, or from how the real service behaves, and not run.
"Generic" means it belongs in the platform or Quant Toolbox; "fund" means it is rightly the fund's own.

## Fund of funds and private markets

| # | Area | What happened (evidence) | Severity | Generic platform fix suggested | Fund-specific or generic |
| --- | --- | --- | --- | --- | --- |
| 1 | Analytics: smoothed returns | `analyze_performance` on IC01 (planted 1.6x smoothing) gives Sharpe 2.71 and probabilistic Sharpe 0.99999, with no autocorrelation warning (measured). The Lo-adjusted Sharpe is 1.21. | major | Add lag-1..k autocorrelation, Lo-adjusted Sharpe, and a smoothing flag to the performance output; put unsmoothing and Lo in Quant Toolbox. | Generic (the GLM fit is a fund choice) |
| 2 | Analytics: unsmoothing quality | My method-of-moments MA(2) fit lands within 20% of the planted ratio on the two smoothed managers (1.71 vs 1.54 sample) but reads liquid EQ01 as 1.26x smoothed (measured). | minor | If Toolbox ships it, include the maximum-likelihood fit and a significance test, not only point weights. | Generic |
| 3 | Analytics: private markets | Platform has no XIRR, TVPI/DPI/RVPI, or PME. I wrote 385 lines (`sablecroft_tools.py`) and tested them against an independent bisection in the generator and the textbook Excel XIRR value (measured). | blocker for this fund | Quant Toolbox `private_markets`: XIRR on dated flows, multiples, KS-PME, Long-Nickels, direct alpha. These are daily work for every allocator. | Generic |
| 4 | Analytics: Long-Nickels | When distributions exceed what the calls would have bought in the index, the replicating terminal value is negative and the LN IRR is undefined. 3 of 12 funds hit it (measured). | minor | Toolbox should return "undefined" with a reason, not a number. | Generic |
| 5 | Frequency: lagged and revised returns | The platform has no vintage concept. Estimates and finals are two datasets I invented (`ret_est`, `ret_final`) plus a blended `ret_best` chosen in a view (measured). Nothing lines up the vintages or says which month is the last final. | major | A "vintage/as-of" convention for datasets (or a documented pair pattern), and `analyze_*` warnings that name the last non-missing date per series. | Generic |
| 6 | Frequency: point-in-time | The store serves the latest cut only. Reproducing what was known on a past date (a past IC pack) needs Delta time travel (`VERSION AS OF`), which the store has no parameter for (inferred). | major | Optional `as_of` argument on dataset references, passed to the store. | Generic |
| 7 | Frequency: mixed monthly and quarterly | Three managers report quarterly. They cannot sit in the monthly returns frame, so there is `ret_final_q` (4 periods, inferred correctly) and a second weights dataset `fof_weights_m` that drops them and renormalises (measured). A real fund-level risk number therefore omits 3 managers. | major | Frequency-aware frames (quarterly series carried or interpolated on request, stated) or a documented alignment tool. | Generic |
| 8 | Data shape: missing values | `analyze_risk` on `ret_usd` with the liquidated EV04 drops 18 rows and computes risk on 42 of 60 months, the oldest 42 (measured: "Left out 18 rows"). The warning exists, but the window silently loses the latest 18 months. | major | Allow per-asset start/end handling (drop the asset, or zero-weight it), not row-wise deletion; say which dates were kept. | Generic |
| 9 | Data shape: weights vs returns | `analyze_risk` with weights covering 25 managers and a returns frame of 22 refuses with status `error` ("has no column 'IC02'"), not `invalid_input` (measured). | minor | Say which assets are missing in an `invalid_input`; offer `ignore_missing_assets`. | Generic |
| 10 | Data shape: numeric-only datasets | Terms tables must be numeric. Strategy became `strategy_code` 1 to 8 (duplicated in SQL `CASE` and in `STRATEGIES`), investment date became `investment_yyyymmdd`, currency became `ccy_code` (measured, `v_mgr_terms`, `v_pm_terms`). | major | Allow string and date columns in non-index positions (or a typed "reference table" dataset kind) and pass them to `Frame` parameters. | Generic |
| 11 | Data shape: sparse dated series | A private fund's cash flows are 3 to 30 dated amounts in an index of 369 dates; the other cells are NaN. Every call warns "366 missing values, passed as NaN" (measured). | minor | A `Sparse`/event-series marker that passes `(date, amount)` pairs and does not warn. | Generic |
| 12 | Data shape: netting | My first design served signed net flows by day. A call and a distribution on one day netted to one number: PM12 paid-in was 78.25m instead of 80.33m (measured, before the fix). Long-to-wide pivots lose same-key rows by design. | major | A SQL-backed store must reject or aggregate duplicate (date, key) rows explicitly and say which. | Generic (the fix, two gross datasets, is the fund's) |
| 13 | Currency | No currency concept anywhere. EUR managers' USD conversion is in a view; `analyze_performance` on `ret_final` reports a EUR manager's return as if USD, with no label (measured by construction). Three EUR private funds need the EUR index chosen by hand. | major | Dataset-level currency metadata, carried to results, with a stated conversion convention. | Generic |
| 14 | Calendar | `liquidity_ladder` needs month/quarter/year-end dealing dates, notice periods, lock-up ends: calendar logic written by hand (measured). | minor | Business-day and dealing-calendar helpers in Toolbox. | Generic (the ladder itself is the fund's) |
| 15 | Signal tools | `analyze_signal` and `run_backtest` run on 22 managers, 58 months (measured: ok), but horizons default to 1, 5, 21 periods, i.e. 21 months, and rank IC across funds mostly reflects market beta. The tools give no warning that the cross-section is tiny or the data monthly. They are not meaningful for this fund. | minor | Warn when instruments < ~30 or the frequency is monthly and the horizon exceeds 12. | Generic |
| 16 | Access model | An entitlement is per dataset id, never per column or row. "Strategy team sees only its managers" forced 16 split datasets (`ret_final_<strategy>`, `ret_est_<strategy>`) (measured). A refusal is indistinguishable from a missing dataset, as designed (measured: identical message with the id swapped), but the caller can still list its own allowed ids. | major | Column-level and parameterised entitlements in `access.toml` (for example `datasets = ["ret_final[strategy=eq_ls]"]`), or per-column globs. | Generic |
| 17 | Access model: tool arguments | A tool that takes a dataset reference is guarded; a firm function that read the warehouse directly would not be. No way to state "operations may call `sab_revision_bias` only on `ret_est`/`ret_final`" except by dataset (inferred from `FirmApp` design). | minor | Document the pattern, and provide a lint in `check_app` that a tool reads only through references. | Generic |
| 18 | Acceptance | `run_acceptance` paths cannot index a list: `rows.0.t_stat` fails with "no number at" (measured); the top revision-bias row cannot be asserted. Only absolute tolerance. | minor | Allow `rows[0].t_stat` or `rows.0.t_stat`; allow string/boolean expectations. | Generic |
| 19 | Acceptance: retrieval | Intuitive questions fail: "smoothed returns and unsmoothed volatility of illiquid managers" returns only the IC minutes, not the dedicated note; "administrator statement format change" (the note's own title) abstains; "Getmansky Lo Makarov weights true volatility" works (measured). The vocabulary is quant-signal oriented. | major | Supply a vocabulary per firm (`vocabulary_path` exists; document it for fund terms such as NAV, ODD, DDQ, gate, lock-up) and measure retrieval on allocator memos. | Generic |
| 20 | `check_app` | `check_app` takes one example call per tool, no caller, no access policy (measured from the signature); it cannot check entitlements, so I wrote those tests by hand. | minor | `check_app(..., access=, caller=)`. | Generic |
| 21 | Injection | The planted notice in `note-administrator-update.md` is retrieved as `retrieved` evidence and changes no tool (measured: tool digest equal before and after). | none (works) | None. | n/a |
| 22 | Legacy scan | `qaos legacy scan` on `sablecroft_alts` (measured): 11 callables, 8 facade, 3 service, 0 expose. Correct: `refresh`, `latest_status`, `stale` are services (module global cache, `time.sleep`). Wrong or weak: `log` is a facade for a helper that should be skipped; `refresh` is a write-like refresh classed as a tool-able service; it flags `reads environment variables: CONFIG` for any read of a module-global dict; `liquidity_ladder` is flagged "not deterministic: datetime.date.today" (correct and useful); functions taking DataFrames with date columns (`xirr(flows)`) are facades but cannot be exposed (need a Series reference). | minor | Skip underscore-free helpers named like loggers; classify refreshers as operator commands; explain how to map a DataFrame argument to `Series`/`Frame`. | Generic |
| 23 | Legacy vs new | Legacy `xirr` (Newton from a fixed 0.1) agrees on PM01 but nothing checks it against the new tool on all funds (measured only PM01). | minor | `qaos legacy` could emit a comparison test stub against the new tool. | Generic |

## Cloud (Azure, Databricks, Entra)

| # | Area | What happened (evidence) | Severity | Generic platform fix suggested | Fund-specific or generic |
| --- | --- | --- | --- | --- | --- |
| C1 | Identity: introspection | Entra ID has no RFC 7662 endpoint: the mock returns 404 for `/oauth2/v2.0/introspect` as Entra does, and `IntrospectionVerifier` refuses every token (measured). `docs/deployment.md` section 10 names Entra ID as a supported provider (measured by reading); with introspection-only it is not. | blocker | Verify JWTs locally: issuer metadata, JWKS (cached, rollover-aware), `iss`, `aud`, `exp`, `nbf`, `tid`. Keep introspection as the other mode. Fix the docs. | Generic |
| C2 | Identity: sidecar workaround | I wrote a 93-line shim (`sablecroft_entra.py`) that validates RS256 via JWKS with PyJWT and answers RFC 7662; with it the platform accepts tokens and reads groups (measured). It adds a container and a secret. | major | Same as C1; the shim is the fund's stopgap. | Fund (stopgap) |
| C3 | Identity: audience | A sign-in file's `resource` must be https and equal to every token's `aud`. Entra v2 access tokens carry the app's client id or `api://...` unless the API's identifier URI is set to the https URL (a verified-domain requirement). With `aud = api://sablecroft-qaos` the shim path refuses (measured: "for another audience"). | major | Accept a list of audiences per server (`audiences = [...]`). | Generic |
| C4 | Identity: groups | Entra `groups` are GUIDs. `access.toml` accepts GUID keys (measured), but they are unreadable; the names live only in comments. More than 200 groups produces a `_claim_names` overage instead of a list (inferred); app roles arrive in `roles`, a second claim (inferred). | major | `group_aliases` in the sign-in file (GUID to name), overage handling via Graph, and several group claims. | Generic |
| C5 | Identity: principal | The principal is `sub`; I return `oid`, so run records show a GUID, not the user (measured: `access.subject`). Entra v2 `sub` is pairwise per app (inferred). | minor | A configurable `principal_claim` such as `preferred_username`. | Generic |
| C6 | Identity: scopes and app tokens | Entra scopes use dots in the mock (`tools.list`); the platform wants `tools:list`, so the shim maps them (measured). A client-credentials token has `roles`, no `scp`, no groups: it is accepted with no scopes and no groups, so every access-guarded call is refused (measured, fail closed). Machine callers cannot be entitled. | major | Map roles to scopes and groups, with config. | Generic |
| C7 | Secrets | Sign-in secrets come from the environment or the home `.env` only (measured by reading `secret_sources`); no `_FILE` form for Key Vault CSI volume mounts, and `PGPASSWORD` is a static env var. Container Apps `secretRef` to env works (descriptor only, not run). | minor | `*_FILE` secret variants. | Generic |
| C8 | Managed Postgres: knowledge store | `QUANT_AGENT_OS_STORE` takes a `postgresql://` URL with `sslmode=require` (measured: kept in settings). Azure Postgres with Entra authentication wants a token as the password, valid for about an hour: a static `PGPASSWORD` cannot refresh (inferred). | major | A password callback or token provider for psycopg. | Generic |
| C9 | Managed Postgres: run store | `QUANT_AGENT_OS_RUNS_FILE` is a `Path`: a Postgres URL is mangled to `postgresql:/...` (measured). The run store therefore stays a SQLite file on Azure Files (SMB locking is unreliable for SQLite, inferred), which forces `maxReplicas: 1` in the bicep. | blocker for HA | Run store on PostgreSQL, like the knowledge store. | Generic |
| C10 | Health and logs | `/healthz` is open and returns `{"status":"ok"}` (measured by reading), usable for Container Apps probes, but it checks nothing (no store, no warehouse), so liveness and readiness are the same. Log format is plain `%(asctime)s ...` text (measured by reading), not JSON; Log Analytics gets unstructured lines. OpenTelemetry API only; no exporter for Application Insights (inferred). | minor | A `/readyz`, a JSON log option, and a documented OTel exporter setup. | Generic |
| C11 | Deployment image | `deploy/Dockerfile` builds a venv with uv and no firm code. My `Dockerfile.firm` has to add the Databricks driver and copy `site/` itself; whether pip exists in that image is unchecked (inferred). docs/deployment.md covers compose, not Container Apps or AKS. | major | A documented "extend the image" recipe with `uv pip install` and a Container Apps/AKS example. | Generic |
| C12 | Ingestion from Blob/SharePoint | `qaos ingest` takes a local folder or file (measured from `--help`). Documents exported from SharePoint to Blob need `azcopy sync` first (`ingest-from-sharepoint.md`). | minor | Accept `abfss://`/`https://` blob URLs, or document the job. | Generic |
| C13 | Data lake: object store | The platform reads datasets from CSV in a directory, or one Parquet file converted at `qaos data add` (measured by reading `datasets.py`). It cannot read an ADLS prefix, a Hive-partitioned folder, or Delta. The fund's adapter reads `_delta_log` itself (add and remove only; no checkpoints, deletion vectors, or real partition values); my stand-in log writes `partitionColumns: []`, which a real Delta reader would reject (measured limitation). Without `deltalake` or `adlfs` in the repo, a real adapter needs a new dependency. | major | An object-store dataset source (fsspec/adlfs, Delta) as an optional extra, with the account/container mapping config. | Generic |
| C14 | Databricks driver | `databricks-sql-connector` is not a dependency and I did not add it; `DatabricksWarehouse` is a documented sketch. Needs: a `databricks` extra; OAuth M2M with an Entra service principal (client id/secret from Key Vault) or Entra token; the SQL warehouse endpoint's HTTP path; read-only SQL. Unity Catalog `GRANT SELECT ON SCHEMA sablecroft.serving` is a second entitlement system beside `access.toml`; the two must match by hand (inferred). | major | A SQL source in the platform (see Data connection) plus a doc on mapping UC grants to access groups. | Generic |
| C15 | Deployment descriptor | The bicep keeps one replica, uses `secretRef` to Key Vault, mounts Azure Files, and probes `/healthz`; none of it is exercised in tests (not run). | info | Provide a reference bicep in `deploy/azure/`. | Generic |

## Data connection

Lines of code in my store (`sablecroft_store.py`, `sablecroft_warehouse.py`, `sablecroft_views.sql`; non-blank, non-comment; measured by a line count):

| Part | Lines | Would be generic? |
| --- | --- | --- |
| Connection setup (`connect()`, URL/credentials by env) | 10 | Yes: one SQLAlchemy URL plus a secret reference |
| Query and mapping (declarative `ENTRIES`: id, SQL, shape, params; strategy splits generated in a loop) | 39 | The mechanism is generic; the SQL text is the fund's |
| Serving views in Databricks SQL | 74 | Fund-specific (conventions: best-of-vintage, FX, signs) |
| Pivot and shape (`_wide`, `_csv`, null to NaN) | 16 | Yes |
| Caching and version (`data_version`, cache keyed by it, a lock) | 18 | Yes |
| Fingerprint | 1 (`parse_dataset` of the CSV) | Already the platform's |
| `SqlWarehouse` protocol and the DuckDB/Delta stand-in | 88 | The protocol yes; the stand-in is test code |

Would a generic SQL-backed `DatasetStore` (one query per dataset id, long rows pivoted to wide) have replaced my adapter? Yes for about 80 lines: connection, mapping, pivot, caching, and version would all be the platform's, leaving only the SQL and its conventions. It needs: bound parameters per entry (the strategy filter), a "table" shape beside "long", NaN for NULL, a data-version hook (Delta version or ETag), refusing duplicate (date, key) rows (finding 12), and typed non-numeric columns (finding 10). Kestrel's pilot adapter has the same structure (inferred from reading `warehouse_store.py`).

Dialect differences met:
- **Three-part names**: Unity Catalog's `sablecroft.curated.x` works in DuckDB after `ATTACH ':memory:' AS sablecroft` (measured). My first stand-in, SQLite, has no three-part names; I had to rewrite names with a regex, then dropped it.
- **Parameters**: DuckDB uses `?`; `databricks-sql-connector` uses native `:name` markers (or `%(name)s` in older versions), SQLAlchemy dialects use their own style (inferred). The store must not hard-code one.
- **Identifier case**: both are case-insensitive for unquoted names; columns named `date`, `return`, `level`, `value` needed no quoting in DuckDB (measured); reserved-word rules differ in Databricks (inferred).
- **Date types**: the curated Parquet holds ISO strings (as the raw landing files do); a real Delta table holds `DATE`, which the connector returns as `datetime.date`, and `TIMESTAMP` would print with a time part (inferred). The store `str()`s the first column.
- **Hive partitions**: DuckDB adds `dt`, `year`, `fund_id` from the folder name with `hive_partitioning`; `pm_cashflows.fund_id` exists only because of that (measured). Delta stores partition values in the log instead.
- **Window functions** (`SUM() OVER`) and `CREATE OR REPLACE VIEW` ran unchanged in DuckDB (measured); `QUALIFY` and time travel I did not use.

## Not a platform gap (rightly the fund's)

IRR/PME conventions, the unsmoothing profile, the ladder's gate and payout assumptions, the choice of `ret_best`, FX conversion, and the strategy codes are the fund's own tools and views; only the missing building blocks in 3, 5, 7, 10, 13, and the identity and run-store items are generic.

## Round 1 (1.0 candidate, 2026-11-24)

Candidate: `integration/1.0-r1` at 5a01506 (the `round1/azure` worktree). Baseline before the round:
`tests/mock_funds -k sablecroft`, 31 passed. After: 51 passed (the 31, plus 20 in
`tests/mock_funds/test_sablecroft_round1.py`). Measured means a test or a command run here shows it. Inferred
means read from code, docs, or the changelog, and not run.

Adopted: a 2026-07-28 client over the Entra sidecar (`test_a_2026_07_28_client...`), the AI-use report for a
test day, `/readyz` (200, and 503 when the run store breaks), JSON logs, `_FILE` secrets, the descriptors
checked against section 11, quarterly performance on four periods, the performance view, and a performance
report over the administrator's revised statement. The fund's descriptors were not changed.

Round friction: quarterly NAVs arrive 60 to 75 days after the quarter end (`published_date` in the curated
table; the round's 45 to 90 days), and the last published quarter is a first print that the administrator
revises. The feed the fund holds at the cut (2026-01-10) is written by
`facility/warehouse/build_sablecroft_round1.py`: the last quarter of IC02, RA02, and RA03 is a first print with
a fixed error (+1.00, -0.60, +0.80 points). The administrator's revised statement carries the finals. The
source has no earlier print, so the first print is constructed; the answers are in `round1-answers.json`.

| # | Where | What happened | Measured or inferred | Generic or the fund's own | Severity (blocks adoption / friction / cosmetic) | Next step |
| --- | --- | --- | --- | --- | --- | --- |
| R1-S1 | Quarterly analytics | `analyze_performance` on `ret_final_q` IC02 (19 quarters) gives the annualised return and volatility of the hand calculation to 1e-9: geometric over 19/4 years, and the standard deviation times 2. The periods are inferred as 4 from the dates | Measured (`test_the_platform_annualises_the_quarterly_managers...`) | Generic | none (works) | None |
| R1-S2 | Frequency choice | The frequency question offers daily, weekly, and monthly only (`questions.yml`), so a quarterly fund answers monthly and edits `periods_per_year` to 4. With `--defaults` it gets 252, as Larchmere did (R1-L6) | Measured (the choices, read; the generated config) | Generic | friction | Add quarterly to the choices and the annualisation map |
| R1-S3 | Horizon table on quarterly data | MTD and QTD show the same figure, the quarter's return (IC02 5.26% in both), under the label MTD. A month-to-date figure does not exist for quarterly data | Measured (`reports/.../report.md`, lines 7 to 9) | Generic | friction | Horizons by frequency: MTD only for daily or weekly data |
| R1-S4 | Stale data | The report says "As of 2025-09-30" and says nothing of the cut at 2026-01-10, where the last quarter is 102 days old. `analyze_performance` returns no warning, and no tool compares the last observation with an as-of date | Measured (`test_the_platform_annualises...`, `warnings == []`; the report text) | Generic (cross-fund row 9 family) | friction | An as-of argument, and an age warning on the last observation |
| R1-S5 | Revision and first prints | At the cut, Q3 2025 is a first print. The report shows IC02 5.26% where the revised statement says 4.26%, and RA02 -0.26% where it says 0.34%, RA03 -2.37% where it says -3.17%. `reconcile` flags exactly those three rows, at +100, -60, and +80 bps. Nothing in the report marks the figure as preliminary | Measured (`performance-report reconcile`; `report.md`) | Generic (no vintage: finding 5, finding 6) | blocks adoption | A vintage or as-of convention for datasets, and a "preliminary" mark on a last observation that is not yet final |
| R1-S6 | Revision bias | The revision-bias convention flags only at n of 12 or more. The store holds no quarterly estimates, so a revision history of one quarter cannot flag | Inferred (the convention text; the store's ids: no quarterly estimate dataset) | Generic | friction | A quarterly estimates dataset, and a count rule that counts quarters |
| R1-S7 | Reconciliation wording | "57 months compared" for 19 quarter-ends across three managers | Measured (the output) | Generic | cosmetic | Say periods, not months |
| R1-S8 | Reconciliation | Three breaks, exit status 1, no reference item unmatched, on the administrator's workbook with title rows and the header on row 4 (`header_row = 4`, sheet `Quarterly returns`) | Measured (the command) | Generic | none (works) | None |
| R1-S9 | Readiness | `/readyz` answers ready with the warehouse folder deleted, and answers 503 naming `runs` when the run store breaks (the error text is not sent). The datasets check reads `ids()`, a static list in `sablecroft_store.py` | Measured (`test_readyz_still_says_ready_when_the_warehouse_folder_is_gone`) | Generic (the same cause as R1-L12) | blocks adoption | As R1-L12 |
| R1-S10 | AI-use report | The principal is the oid (a0000000-...-0002 for dev.shah), not the person. The column (PM01) is not in the report, but the dataset is (`ret_final_eq_ls`, `pm_calls`), so the vintage can be read from the name, final or estimate | Measured (`test_the_ai_use_report_...`) | Generic (principal), and the fund's naming (vintage) | friction | As R1-L9 |
| R1-S11 | Acceptance runs | The seven agreed cases pass (measured), but `run_acceptance` takes no run store, so they leave no record for the AI-use report | Measured (the signature; the run) | Generic | friction | As R1-L17 |
| R1-S12 | Sign-in mode | With `verify = "jwks"` the mock Entra tokens are accepted with no sidecar. `aud` is the https resource, so no `api://` workaround is needed, and the groups come through as GUIDs. The deployed descriptor still runs the 93-line sidecar | Measured (`test_the_jwks_sign_in_takes_the_same_tokens_with_no_sidecar`); the descriptor not changed | Generic (C1, C3), and the fund's stopgap | friction | The owner decides, as R1-L15; then the sidecar and its container retire |
| R1-S13 | Performance view | The page draws 18 metrics for EQ01. For the EUR manager EV03 the result carries no currency: no key in the conventions names EUR or USD, and the page cannot show one | Measured (`test_the_view_draws_the_metrics_but_not_the_currency...`) | Generic (cross-fund finding 13) | friction | Currency metadata on datasets, carried to results |
| R1-S14 | Text glued (fixed) | The `instructions` and four `convention` strings had no spaces at their joins ("takeone fund's", "TVPI =(distributions", "Long-Nickelsindex", "Lo" + "Sharpe"). Clients read them. Fixed in `site/sablecroft_server.py`, checked by reading the joined strings | Measured (before and after, by reading the strings) | The fund's own | cosmetic (fixed) | None |
| R1-S15 | Descriptor: run store key | The Bicep's Azure Files `accountKey` is the literal `REPLACE-with-a-secret-reference`, not a Key Vault reference. The file cannot deploy as written | Measured (`test_the_run_store_placeholder...`, by reading) | The fund's own | friction | Use a Key Vault reference before any deployment |
| R1-S16 | Descriptor: shim | `introspection_url` is `http://127.0.0.1:8081/introspect`, but neither the Bicep nor the repository gives the shim image a port or a command (`sablecroft_entra.py` has no entry point) | Inferred (reading) | The fund's own | friction | Give the shim container a command and a port in the Bicep |
| R1-S17 | Firm image | `Dockerfile.firm` starts `FROM quant-agent-os:local` (no version), and runs `pip install ... \|\| true`, which hides a failed driver install. AGENTS.md says never use pip | Inferred (reading) | The fund's own | friction | Pin the release; install with uv and fail the build on error |

What compliance would still miss, reading the AI-use report for the test day: which column of which private fund
was read (PM01 is not in the report, only the dataset), what the performance result was (the output is not
recorded), and whether an analyst's refused call was a probe for a deal the analyst may not see (a refusal
reads as a missing dataset, by design). The acceptance cases leave no record at all (R1-S11).

The performance view against the investment committee's need: the page gives the return statistics of one
series, in the order the tool returns them. The committee needs the horizon table (in `performance-report`, not
the page), the vintage of each figure (R1-S5), the currency (R1-S13), and a flag for a last quarter that is not
yet final (R1-S4, R1-S5). None of these is in the page.

## Round 2 (2026-11-24)

Baseline before the round: `tests/mock_funds -k sablecroft` passed in this run (see the cross-fund section of the README).

**Round-1 fixes, status:**
- Fixed in #98 (reconcile), verified round 2: `reconcile` on the administrator's workbook (R1-S8) by
  `test_sablecroft_round1.py` and the reconcile run in the round-1 test file.
- Did not hold: R1-S9 (readiness). Measured by the round-1 test `test_readyz_still_says_ready_when_the_warehouse_folder_is_gone`
  (passes, so the gap is still there): `SablecroftStore.ids()` returns the static `ENTRIES`, and the store defines no `check()`.
- Not verified: R1-S2 and R1-S4 (periods auto, stale-date note). Both are in the platform's Unreleased entries, and the
  fund's tests here do not run the auto default or a stale-date note; not run this round.

| # | Where | What happened | Measured or inferred | Generic or the fund's own | Severity | Next step |
| --- | --- | --- | --- | --- | --- | --- |
| R2-S1 | EUR share class (EV03), `analyze_performance` and the view | Round 1's R1-S13 holds: the view draws the metrics with no currency (`test_the_view_draws_the_metrics_but_not_the_currency_of_an_eur_manager`). The store converts EUR returns to USD (`test_cash_flows_are_gross_and_eur_returns_are_converted`), so the figures are USD and the tool says nothing about it. | Measured (both tests pass) | Generic (a currency in the result's conventions) | friction | State the reporting currency and the conversion in the result's conventions. |
| R2-S2 | `performance-report` for the EUR class | Not run this round. Inferred: the report has no currency line for a series, so a reader sees USD figures labelled as the manager's. | Inferred | Generic | friction | As R2-S1. |
| R2-S3 | `/readyz` (R1-S9) | Fixed in round 2: `SablecroftStore.check()` calls the warehouse's `check()`, which re-reads each table folder's `_delta_log` from disk and runs a query (not the views loaded at start). With the warehouse folder gone, `/readyz` answers 503 naming `datasets` (`test_readyz_is_503_naming_datasets_when_the_warehouse_folder_is_gone`). | Measured (test passes) | Fund's own store | friction | Closed. |

### Round 2 data model notes

| Standard table | Where it lives today | Keys and identifiers | History or vintages | Reshaping in `sablecroft_store.py` |
| --- | --- | --- | --- | --- |
| Security master (funds, managers) | The warehouse's fund table (`sablecroft_views.sql`) | manager code (IC02, RA02, RA03, EV03, ...) | static | `Entry` table in `ENTRIES` |
| Prices | Public index series `idx_public` | date | daily | `Entry` entry |
| Returns (by fund, strategy) | `ret_final` (monthly), `ret_final_q` (quarterly), `ret_final_eq_ls` | date by manager | vintages: estimate and final; a first print at the cut | `_entries`, periods per entry |
| Holdings or positions | Not in the store; the PM calls are a dataset (`pm_calls`) | PM01, date | none | none |
| Measures (performance, risk) | Computed by the tools, not stored | none | none | none |
| Reference (calendars, FX, published dates) | `published_date` on the curated quarterly table; the EUR conversion is in the store | quarter end, manager | the publication lag is the history | the FX step in `_build` |

What a standard set would save: a "returns with vintage and published date" table would replace the estimate/final
split. What does not fit: the first print, which the source does not keep, and the PM calls, which are not a return.

## Round 4: data quality and notices

Candidate: `quant_toolbox.quality` and `quant_toolbox.notify` (unreleased), with `testing.assert_channel_contract`
and `data.load_config`. The fund's job is `site/sablecroft_quality.py` (448 non-blank, non-comment lines, of which
29 are the fund's Teams channel and its transport) with thresholds in `site/sablecroft_quality.toml` (17 lines).
Tests: `tests/mock_funds/test_sablecroft_round4.py` (17 passed, offline). Measured at the data cut, 2026-01-10
(`SAB_AS_OF`), on the generated lake.

Result at the fund's thresholds: 8 findings. Three are the planted NAV breaks (true). Two say the lake's index
ends 2025-12-31, seven weekdays before the cut (true staleness of the lake). Three are estimate-to-final
revisions above 50 bp that were not planted and that the data cannot classify as errors. Monthly finals,
monthly estimates, quarterly finals, weights, EURUSD, and the returns table produced no finding. Without the
fund's thresholds (toolbox defaults, EV04 still excluded): 12 late, 1,229 restatements, and the same 3 NAV breaks.

Thresholds changed, and why: `late_periods` 2 to 2.5 (R4-S5, with the cost in R4-S6); `restatement_tolerance`
1e-9 to 0.005 (R4-S8); `mismatch_tolerance` 1e-6 to 1000 USD, the operations convention (R4-S12). Every other
key keeps its default.

| # | Finding | Evidence | Measured or inferred | Generic or own | Severity |
| --- | --- | --- | --- | --- | --- |
| R4-S1 | The toolbox carried the checking; the fund wrote 29 lines of channel code and the readers | 448 non-blank, non-comment lines in the job; the Teams class and transport are 29 of them | Measured (line count) | Generic (the toolbox) | none (works) |
| R4-S2 | Monthly and quarterly calendars need a hand-built holiday list: `as_calendar` refuses a list of dates | `period_calendar` closes 1,240 weekdays (2021 to 2025) as holidays and opens the period ends; error "cannot read a calendar from list" | Measured | Generic | friction |
| R4-S3 | A calendar check that could not run is still listed as checked | Dropped 2025-06-30 from the estimates: no calendar gives 0 findings, a calendar ending 2025-11-30 gives 0, and a calendar covering the data gives `missing_sessions` on 2025-06-30. `checked` names `missing_sessions` in the first two | Measured (scratch runs) | Generic | major |
| R4-S4 | Liquidated EV04 (liquidated 2024-06-30) makes five false alarms if it is checked: two `late`, an outlier of 18 zero weights, a constant column, and non-positive NAVs | With EV04 treated as active: late 4 (two of them EV04), outliers 1, constant_column 1, nonpositive_prices 1. The job drops liquidated managers by status | Measured | Generic (no series end dates in the toolbox) | major |
| R4-S5 | One `late` threshold for every lag: at the default 2, the ten 45-day monthly managers alarm every night, with the two index series | Default: late on EV01, EV02, EV03, IC01, MS01, MS02, RA01, RV01, RV02, RV03, SCI_EU, SCI_US. At 2.5 the managers clear and the index stays | Measured | Generic | friction (false alarms each night) |
| R4-S6 | At 2.5 the same threshold is blind to a month that never arrives. Missing all monthly finals for 2025-11-30 gives 0 findings (21 at 2.0). A 15-day manager whose 2025-11-30 final is missing is 2.33 periods behind and gives 0 at 2.5 (measured on eight of the eleven; the whole-month case covers all of them). The calendar check never sees a missing last period, because `missing_sessions` runs only between the first and last row | Scratch runs with the fund config; calendar to the cut gives `[]` | Measured | Generic | major (blind spot) |
| R4-S7 | `source_mismatch` counts a one-sided blank as a difference. Estimates against finals: 21 columns and 1,238 dates at 1e-6; 10 columns and 13 dates at 50 bp | 31 one-sided cells: 10 on 2025-11-30 (flagged: the final is not yet published) and 21 on 2025-12-31 (not in the final dates, so skipped). The 1e-6 count is 1,228 real differences plus those 10 | Measured | Generic | major (false alarms) |
| R4-S8 | Revisions are not restatements. At the default, all 1,229 live estimate-to-final pairs are restatements (median 8.7 bp, p99 41.7 bp). At 50 bp, three remain: IC01 2022-12-31 (66 bp), MS01 2023-01-31 (64 bp), RA01 2022-04-30 (61 bp) | Counts measured. The data plants no such errors, so whether these three are errors is inferred to be unknown, not checked | Measured (counts); classification inferred | Generic (needs an expected revision per manager) | friction |
| R4-S9 | Quarterly first prints are invisible in the lake. Each manager-quarter has one vintage (57 rows, 57 keys), and `check_restatements` compares two. The round-1 pattern (+100, -60, +80 bp on 2025-09-30) is caught only when both vintages are given | `test_a_quarterly_first_print_restated_by_the_administrator_is_caught` passes; the lake holds no earlier print | Measured | Own (no snapshot kept) and generic (a history of what was read) | blocks detection of R1-S5 |
| R4-S10 | Vintage checks need names and columns the store does not serve. The key must name a column `date` (else `QualityError`), rows need an `as_of`, and the serving views drop `published_date`, so the job reads `curated` and filters by published date | `check_restatements` error on the key; `sablecroft_views.sql` has no published date | Measured | Generic (key naming) and own (views) | friction |
| R4-S11 | The NAV reconciliation works. `source_mismatch` against the administrator finds exactly the three planted breaks: EQ02 +2,500, EV01 -4,100, MS02 +18,000 USD. The store serves only the difference (`ops_recon_diff_usd`), so the job reads `ref.nav_recon` for both sides | `test_the_nav_breaks_are_the_planted_ones_and_their_amounts` passes | Measured | Generic (works); own (view) | none (works) |
| R4-S12 | Absolute tolerance on USD levels. Administrator figures rounded to whole dollars make the default 1e-6 flag 24 managers, all of them rounding; USD 1,000 flags the three breaks | Scratch run: 72 cells differ only by rounding, in 24 columns | Measured | Generic | friction |
| R4-S13 | `late` counts each series' own periods. At 2.5 the daily index is flagged at seven weekdays. That is a true staleness of the lake, but 2.5 means 2.5 days for the index and 2.5 months for the funds | `late` on `idx_public` (SCI_EU, SCI_US); the build ends the index at 2025-12-31 | Measured | Generic (units per series) | friction |
| R4-S14 | A TOML list cannot hold fractional split ratios: `split_ratios = [2, 0.5]` is refused, "must be tuple[float, ...]" | `load_config` on the scratch file; the rule is `_type_ok`, which tests each item as an int | Measured | Generic (config bug) | minor |
| R4-S15 | The notice keeps ten facts and says "more are in the report", but the toolbox writes no report. A 12-finding report gives ten facts and "2 more are in the report" | Measured on a 12-finding report; the job now writes `outbox/report.json` on every run | Measured | Generic | friction (fixed in the job) |
| R4-S16 | The run date is not the data cut. The first CLI version used today's date. On 2026-12-01 the lake's cut was 2026-01-10 and the job reported 78 findings, 72 of them `late` | CLI run, measured. Fixed: `SAB_AS_OF` is required, and the job refuses to run without it (test) | Measured | Own (fixed) | major (fixed) |
| R4-S17 | A job that fails sends nothing. A missing lake or webhook exits before any notifier exists, so no notice goes out and nothing says the nightly run did not happen | `main` raises `SystemExit`; `test_the_job_refuses_to_run_without_its_lake_or_its_webhook` | Measured (by test) | Generic (no dead-man notice in notify) | major |
| R4-S18 | The channel contract and the failure path work. `assert_channel_contract` passes for the Teams class. A loopback run with nothing listening sends the file, records Teams as failed with the token removed, and exits 1. A second run mutes the file and retries Teams, because a failed send is not a send | CLI runs against 127.0.0.1:9; the token appears in no output file (grep: 0); `test_a_failing_teams_channel_...` and `test_the_teams_channel_meets_the_notify_contract...` pass | Measured | Generic (works) | none (works) |
| R4-S19 | A firm's own check runs through `run_checks`. `return_floor` (a return at or below -100%) catches a planted -1.2 | `test_a_return_below_minus_one_...` passes | Measured | Generic (works) | none (works) |
| R4-S20 | `quality.pandera.schema_check` was not adopted. pandera 0.36.0 is installed here as the toolbox's dev extra, but the fund's image would need it at run time, a dependency decision the project asks to be raised first | `uv run python -c "import pandera"` prints 0.36.0; AGENTS.md "Ask before you add dependencies" | Measured (installed); decision inferred | Generic | friction (decision) |
| R4-S21 | Holdings without quantity do not map. `check_model("holdings")` refuses the fund's USD positions as missing `quantity`. NAVs go in kind "prices" because no kind is a level | `check_model` output: "Missing required column 'quantity' of holdings." | Measured | Generic | friction |
| R4-S22 | No false alarms on the quarterly managers at the default thresholds. The last quarter is 1.12 periods old at the cut | `late` on `ret_final_q` with `late_periods` 2 gives no findings | Measured | Generic (works) | none (works) |

Commonly needed, not in the toolbox. Each need has a place in this fund's code or data, and the evidence is measured.

| # | Need | Where in this fund's code or data | Evidence |
| --- | --- | --- | --- |
| N1 | A publication allowance per series, from its own reporting lag | `ref.managers.nav_lag_days`: 11 monthly managers at 15 days, 10 at 45, 3 quarterly at 60 or 75. `late_periods` is one number per run in `sablecroft_quality.toml` | R4-S5, R4-S6 |
| N2 | A period-end calendar (month-end or quarter-end) without a holiday list | `period_calendar` in `sablecroft_quality.py` closes 1,240 weekdays by hand | R4-S2 |
| N3 | Completeness at the end of a series: a period that should exist by now and does not | `read_inputs` sets each calendar's last day from the publication lag; `missing_sessions` sees only rows between the first and last | R4-S6: 0 findings for a month missing from all 21 monthly managers at 2.5 |
| N4 | Series start and end dates per column | `ref.managers.liquidated_date` = 2024-06-30 for EV04; the job drops the manager by status | R4-S4: five false alarms when it is checked |
| N5 | A history of what earlier runs read, so a restatement across nights shows | The quarterly curated table holds one vintage per manager-quarter (57 rows) | R4-S9: the round-1 first print is caught only with both vintages |
| N6 | An expected revision per manager, not one tolerance | `restatement_tolerance` 0.005 for all managers. Estimate-to-final median 8.7 bp; EV02's mean revision 13.7 bp, the planted bias | R4-S8 |
| N7 | Valued holdings without quantity, and levels (NAVs) as a value kind | `curated.fof_positions.value_usd`; the NAV reconciliation uses kind "prices" | R4-S21 |
| N8 | A notice when the job itself fails or does not run | `main()` exits before any notifier exists | R4-S17 |

Not used: `quality.scenarios` (the fund's own data replaces its seeded datasets) and `quality.pandera` (R4-S20).

### Round 4 follow-up in Quant Toolbox

The toolbox answered the generic rows on the same branch: `Subject.lifetimes` (a liquidated manager such as
EV04 is not checked past its end, R4-S4), `Subject.late_periods` per series (the 45-day managers, R4-S5 and
R4-S6), and calendar checks listed as skipped without a calendar (R4-S3). The fund's job does not use them
yet; its tests pass unchanged.

## Round 6: Sablecroft through MappedDatasetStore

Run 2026-12-08, about 7 minutes. Tests: `tests/mock_funds/test_sablecroft_round6.py`.

| Dataset ids | SQL | CSV |
|---|---|---|
| ret_final, ret_est, ret_best, ret_final_q, fx_eurusd, idx_public, pm_nav | yes | yes |
| ret_usd, fof_weights(_m), ops_recon_diff_usd | yes | xfail R6-D1 |
| pm_calls, pm_distributions | yes | xfail R6-F1 |
| ret_final_<s>, ret_est_<s> (16) | xfail R6-S1 | xfail R6-S1 |
| fof_fund | xfail R6-V1 | xfail R6-V1 |
| mgr_terms, pm_terms | xfail R6-A1 | xfail R6-A1 |

Served values match the custom store to 1e-12 relative (R6-N1). Tools return the custom output, `data_versions` included since R6-F2's fix.

Lines, effective (raw): SQL mapping 118 (144), CSV mapping 53 (68), glue 85 (103). Custom store: 145 (184), for 32 datasets against the mapping's 13 (SQL).

| ID | Finding | Evidence | Scope | Fix |
|---|---|---|---|---|
| R6-S1 | No column names a strategy | `returns has no column 'strategy'` | shared | dimension column |
| R6-V1 | One value column per dataset | fof_fund xfail | shared | several values |
| R6-A1 | Attribute tables have no date | `required column 'date' is not mapped` | shared | optional date |
| R6-D1 | Derived series absent from raw CSV | CSV xfails | fund-only | keep in query |
| R6-H1 | holdings needs quantity | `required column 'quantity'` | shared | optional with weights |
| R6-F1 | One row per flow repeats the key | `Row 393 repeats the key` | shared | row filter |
| R6-W1 | `where` cannot exclude a derived series | ret_best served USD values | shared | negated where |
| R6-K1 | check() passes a wrong column | refused only on get() | shared | check columns |
| R6-E1 | Messages: SQL error names no column; unmapped id reads "No dataset"; unset wide_by reads "not None" | probes, tests | shared | name column; say "not mapped" |
| R6-T1 | as_of needs a publication date the views drop | ret_usd uses data cut | fund-only | keep published_date |
| R6-B1 | ret_best rule holds only because estimates precede finals | untested; EST_DAYS 5 vs lag 15/45 | shared | state the rule |
| R6-C1 | CSV paths resolve beside the mapping file | glue passes export folder | shared | load_mapping(base=) |
| R6-F2 | Same numbers, two data versions (NaN vs empty cell) | fixed for 1.1: the mapping writes NaN | shared | one convention |
| R6-N1 | DuckDB window SUM rounds differently across instances | 409 cells, max 5.6e-17 | shared | tolerance |

Results: pytest 33 passed, 45 xfailed; ruff check and format clean; mypy clean.

## Round 6b: the preview's fixes adopted (1.0.4 plan step 3, after aec950a)

Run 2026-12-08. Tests: `tests/mock_funds/test_sablecroft_round6.py`. Files changed:
`site/sablecroft_mapping.toml`, `site/sablecroft_mapping_files.toml`, the test. The glue and the custom
store are unchanged. Evidence is **measured**.

Adopted: a fund's column is kept and usable in `where` (R6-S1: `strategy` joins from `ref.managers` in
the SQL returns parts); `values` serves two columns of one dataset (R6-V1: `fof_fund`, a `reference`
part with the fund as its name); `holdings` takes a weight alone (R6-H1, a preview fix only: the CSV
positions file has no weight, see below); `validate()` returns `[]` on both mappings and names the
planted mistakes (a source column `return_loc`, and a `where` value `EQ_LS` that matches nothing).

Datasets served: **SQL 13 -> 30 of 32; CSV 7 -> 8 of 32**.

| Dataset ids | SQL, round 6 -> 6b | CSV, round 6 -> 6b |
| --- | --- | --- |
| `ret_final_<8>`, `ret_est_<8>` (R6-S1) | xfail -> yes | xfail -> xfail: the CSV source `mgr_returns.csv` has no strategy; the join is in `ref.managers` and the export does not make it |
| `fof_fund` (R6-V1) | xfail -> yes | xfail -> yes |
| `fof_weights`, `fof_weights_m` (R6-H1) | yes (reference) | xfail: the weight is each manager's share of the period's total, and the positions file has only `value_usd` (R6-D1) |
| `mgr_terms`, `pm_terms` (R6-A1) | xfail -> xfail | xfail -> xfail: see below |
| `ret_usd`, `ops_recon_diff_usd`, `pm_calls`, `pm_distributions` | unchanged | unchanged (R6-D1, R6-F1) |

Lines, non-blank and non-comment (raw in brackets):

| File | Round 6 | Round 6b |
| --- | --- | --- |
| `sablecroft_mapping.toml` (SQL) | 118 (144) | 198 (249) |
| `sablecroft_mapping_files.toml` (CSV) | 53 (68) | 62 (79) |
| `sablecroft_mapped.py` (glue) | 85 (103) | 85 (103), unchanged |
| Mapping, CSV, and glue together | 256 | 345 |
| `sablecroft_store.py` (custom store, for comparison) | 145 (184) | 145 (184) |

The mapping is now longer than the custom store (198 against 145 effective). The growth is the 16 strategy
datasets, one hand-written block each (R6-C13 in Corvane's findings, the same pattern).

Still not expressible (shared unless marked):

- **R6-A1, an attribute table has no date (shared).** `mgr_terms` and `pm_terms` are one row per manager
  or fund. A standard table requires a `date`, and `ref.pm_funds` has none. `ref.terms` has an
  `investment_date`, but using it would say each term was valid from the day invested, which the source does
  not say; `nav_usd` in `mgr_terms` is the latest figure, not that day's. A 1.1 question: an optional date
  for attribute tables. Fund-only: the warehouse could give the terms an effective date.
- **Strategy in the CSV (fund-only).** The export writes `mgr_returns` as it is. A joined export would
  serve the 16 strategy datasets from CSV; that is the fund's glue to write, not the preview's.
- **R6-D1, derived series in CSV (fund-only).** `fof_weights` and `ret_usd` are SQL views over raw
  tables; `ops_recon_diff_usd` subtracts two columns. The export writes raw tables only.
- **R6-F1 (shared).** `pm_calls` and `pm_distributions` are daily sums of flows; the CSV rows repeat the key.
- **R6-F2 (shared).** The data version of the same numbers differs (NaN against an empty cell); still a
  strict xfail.

Results: the same run as Corvane's (both round-6 files: 110 passed, 40 xfailed); `ruff check` and `ruff format` clean; `mypy` clean.
