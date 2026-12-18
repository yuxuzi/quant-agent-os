# Corvane Equity Partners: findings

Fund: a benchmark-aware, long-only equity manager (two strategies, five accounts, 401 securities, 110
business days) on S3 + Snowflake + Cognito + ECS Fargate. Evidence is marked **measured** (I ran it and
saw the output; the test that shows it is in `tests/mock_funds/test_corvane.py`) or **inferred** (read from
code or docs, or reasoned, not run). All sizes are for this estate (generation 0.6 s, 1.9 MB, 21 tests in
about 12 s).

## 1. Platform and analytics

| # | Area | What happened (evidence) | Severity | Generic platform fix suggested | Fund-specific or generic |
| --- | --- | --- | --- | --- | --- |
| 1 | Missing analytics | A benchmark-aware manager needs, every day: active share, ex-post and ex-ante tracking error, Brinson-Fachler attribution (single and Carino-linked), a currency effect, days-to-liquidate, and a mandate check. The platform has none; I wrote eight tools (`corvane_tools.py`, 664 lines) and tested them against independent planted answers to 1e-12. (measured) | blocker | Quant Toolbox `attribution` (Brinson-Fachler by any grouping, arithmetic and geometric linking incl. Carino, a currency split), `active_share`, `tracking_error` (ex-post, and ex-ante from a covariance or factor model), `days_to_liquidate`; served as tools | Generic (Brinson, active share, TE, DTL, currency, linking). Rightly fund-specific: which rules a mandate has |
| 2 | analyze_performance | With `benchmark=bench_ret.BM_US300` it returns information ratio 4.587, tracking error 0.02407, beta 1.000, alpha, up capture 1.081, down capture 0.948. The benchmark-relative set is good. But it is whole-sample only: no `start`/`end`, rolling, or calendar-month statistics, and its tracking error (109 days) differs from my windowed tool's (95 days, 0.02371) with nothing to say why. (measured) | minor | Add `start`/`end` and a `window` (rolling) option; echo the window used | Generic |
| 3 | Portfolio returns | No tool builds a portfolio's return series from holdings weights and security returns; `analyze_performance` needs the series. I read the books' own daily return from `perf_<account>`. A fund with no such table cannot get performance from holdings. (inferred from the tool surface; reconciliation measured: books Jan to Jun compound to 0.020167, the holdings-based linked figure is 0.020221) | major | `portfolio_returns(weights, returns)` tool, with buy-and-hold or daily rebalanced stated | Generic |
| 4 | analyze_signal and delistings | Quality's rank IC at lag 0 is 0.03873 by default, 0.03881 with `delisting_return=0`; my independent value is 0.03881. The default treats a security whose returns stop as a failure that "earns -30% once". The planted stop is a cash acquisition at a premium. One global number, no per-security reason, applies to run_backtest too (warning seen there as well). (measured) | major | Take the delisting return per security from a dataset (a corporate-actions column), or default to no extra return and warn | Generic |
| 5 | analyze_risk | `asset_returns=px_ret_usd` with `weights_ref=weights_lcc` ran on 29 periods, not 109: it "Left out 31 rows where US0026 is missing" and 49 rows for the spin-off `US0301`, so one acquired name and one spun-off name cut the window to 27%. Output is 41,767 bytes for 103 holdings. (measured) | major | Pairwise-complete or shrunk covariance, or drop an asset with too little history (and say so) rather than all its dates; cap the contributions list | Generic |
| 6 | run_backtest | `weighting` is `dollar_neutral` or `long_only` only; long_only is the top quantile equal-weighted (79.7 positions). A factor tilt on a benchmark (benchmark weight times a score multiplier, a 5% cap, sector-neutral, a turnover limit) cannot be expressed; `benchmark` only feeds the statistics. Costs work (10 bps gave 0.52% drag, 5.2x turnover). The result carries up/down capture, drawdowns, and break-even bps, which is good. (measured) | major | Weights from a signal around benchmark weights (`tilt` mode), position caps, group neutrality (needs categorical data, see 8), turnover cap | Generic |
| 7 | Frequency | Vendor scores are monthly and benchmark weights monthly. Neither fits a dated dataset the tools read, so the store carries scores forward from their delivery date and drifts benchmark weights daily, in 113 lines of SQL views. The platform has no as-of join or point-in-time rule. `analyze_signal` on a 21-day horizon gives rank IC 0.146 (t 8.1) against 0.039 at one day because the same carried score meets overlapping returns. Nothing warns. (measured) | major | A dataset kind with an effective-date column and a documented as-of carry-forward; a warning when a signal's change frequency is much lower than the horizon | Generic |
| 8 | Data shape: strings | A dataset's columns must be numeric, so sector, industry, currency, and country are integer codes (`ref_security.sector_code`), and the legend (11 sectors plus Cash, 4 currencies) is duplicated as a tuple in the tools and the store. A client sees "sector 7" unless the tool decodes it. (measured) | major | Categorical or string columns in datasets (index plus label columns), and group-by in the analytics | Generic |
| 9 | Data shape: width | The universe is 402 columns; the loader allows 500 (`MAX_COLUMNS`). A real Russell 1000 or 1,500-name global benchmark would be refused outright. (limit read from `datasets.py`; 402 measured to work) | major | Raise or make configurable, or serve long (date, key, value) frames to tools that take them | Generic |
| 10 | Output size | `corvane_currency_effect` reads three wide frames; its evidence lists every column as a source, so the output was 128,036 bytes against the 100,000 limit and the call failed with "Output of 128036 bytes exceeds the 100000-byte limit". I raised `max_output_bytes` to 400,000 on that tool. (measured) | major | Evidence should name each dataset once with a column count, not one source per column | Generic |
| 11 | Warnings noise | Every expected NaN is a warning: "px_ret_usd.US0026 has 31 missing values, passed as NaN" for an acquired name, and likewise for a spin-off before it listed and a market holiday. Real warnings drown. (measured) | minor | Missing-value summary with a threshold; let a dataset declare structural gaps | Generic |
| 12 | Calendars and holidays | JP names have no price row on six holidays. The store defines a convention (local return missing, dollar return is the currency move alone, next day's return compounds the closed days) in SQL; the platform has no calendar concept, so every fund will invent its own. (measured that the convention reconciles to the vendor benchmark to 1e-12) | minor | Document a convention, and accept a per-column trading calendar | Generic |
| 13 | Corporate actions | Splits (raw close halves), a spin-off, and a cash merger need a defined treatment. Brinson from start-of-period weights misses a name received during the period, so the modelled return and the books' differ (5.4e-5 over five months here, more with a bigger spin-off). The platform has no corporate-actions input and the tools take returns only. (measured) | minor | A corporate-actions dataset kind; attribution that handles intra-period flows | Generic (attribution), fund-specific (the vendor's conventions) |
| 14 | Cash | `CASH_USD` had to be a pseudo-security with zero returns in every returns dataset and a sector, or attribution and risk drop the cash line (1.5% of the portfolio, and it makes the weights sum to 1). `analyze_signal` and `run_backtest` warn "Left out 2 columns ... CASH_USD, US0301" each call. (measured) | minor | Treat a named cash column as zero return in tools; document cash in weights | Generic |
| 15 | Access: granularity | Access is by dataset id, so every account needs its own ids (`weights_sma_pen_a`, `perf_sma_pen_a`, `mandate_flags_sma_pen_a`), and the file uses suffix globs (`*_sma_pen_a`) that collide by accident if a name is reused. With 200 separate accounts that is 600 ids and a long file. Analysts "by sector" cannot be limited to a sector's securities: one group of market data. Client service sees exactly its client's `perf_` and `bench_ret` (measured through `list_datasets`: only those two ids). (measured) | major | Parameterised datasets (`weights/{account}`) with the policy deciding on the parameter, or a row filter from the caller | Generic |
| 16 | Access: research | The access format has tools and datasets, not documents. Every caller with `find_related_signals` sees every document, including the compliance memo that names two clients' accounts and the energy note with the injection. (inferred from `access.toml`'s format and the retrieval tools) | major | Per-source or per-prefix access for the corpus | Generic |
| 17 | check_app | It needs an example call for every tool, runs each tool up to three times (cost for wide frames), takes no caller, and checks the contract, not values. Known-answer checks live in my own test. It did catch the 100 KB output limit. (measured) | minor | Optional `expect` values with tolerance, and a `caller` | Generic |
| 18 | run_acceptance | `value` is a dot path into dicts (`_at` returns None at a list), so a per-sector attribution effect in a `sectors` list cannot be agreed; I agreed totals only. No way to assert a list of breach dates. Callers per case work and report each caller; a client-service case reads only its client's data (measured). Absolute tolerance only. (measured) | minor | List indexing or a match (`sectors[sector=Industrials].selection`); relative tolerance; list-equals | Generic |
| 19 | Research | Company names retrieve the right pitch (`Coromere Holdings`), but the security id (`US0018`) returns nothing, and `related` entities are empty: no link from documents to the security master. The injection chunk is retrieved only by a query that matches it, as data, and `evidence` stays `retrieved`. (measured) | minor | Let a firm's vocabulary load the security master (names, ids, tickers) as entities | Generic |
| 20 | pandas | The fund tools take frames, so pandas must be in the image; the platform's own wheel does not ship it (the `parquet` or `analytics` extra does). (inferred from `pyproject.toml`; the tools run here with it) | minor | Say so where `FirmApp` frames are documented | Generic (docs) |
| 21 | Benchmark drift | The benchmark's daily weights are not a vendor file: they are derived (monthly weights times returns, renormalised when a name leaves). That derivation is the same for every benchmark-aware fund. It reconciles to the vendor's benchmark return to 1e-17 here. (measured) | minor | Quant Toolbox `drift_weights(rebalance_weights, returns)` | Generic |

## 2. Cloud

| # | Area | What happened (evidence) | Severity | Generic platform fix suggested | Fund-specific or generic |
| --- | --- | --- | --- | --- | --- |
| C1 | Sign-in vs Cognito | A Cognito user pool has no RFC 7662 endpoint. `IntrospectionVerifier` pointed at the pool's `/oauth2/introspect` gets 404 and returns None for every token (only a logged warning). Nothing in the platform validates a JWT against a JWKS. (measured) | blocker | A JWKS/OIDC verifier beside introspection: signature (RS256), `iss`, `exp`, `aud` or client id, key rotation by `kid` | Generic |
| C2 | Workaround | I wrote `corvane_introspect.py` (80 lines, a Lambda behind API Gateway or a sidecar): it checks the RS256 signature against the pool's JWKS and answers in introspection shape, adding `aud`, mapping scopes, and rejecting ID tokens, forged signatures, and expired tokens. The platform's verifier then works end to end. It adds a network hop per uncached token (cache 60 s) and a service to run. (measured) | major | As C1 | Generic |
| C3 | Claims | Cognito access tokens have no `aud`, and the verifier requires the resource URL in it; `scope` is `qaos/tools.call`, not `tools:call` (scopes would be empty without mapping); `cognito:groups` works as `groups_claim` (colon accepted); `tenant_claim = ""` works for one pinned tenant. The `username` claim is not used. (measured) | major | Allow a configurable audience source (`client_id`), a scope map, and a username claim | Generic |
| C4 | Principals | The principal is `subject or client_id`, so audit rows and run records carry a user's `sub` UUID, not `priya`. A machine client's token (client credentials) has no groups at all, so with an access file it is refused everything; there is no way to give a service a group. (measured for groups; principal from reading `mcp/http.py`) | major | Principal from a named claim; map a client id to groups in the sign-in file | Generic |
| C5 | Identity Center | IAM Identity Center is not modelled; it issues OIDC tokens through an application, with group membership not in the token by default (needs a SCIM-synced directory call). (inferred) | minor | Document it | Generic |
| C6 | Secrets | ECS injects Secrets Manager values as environment variables; the platform reads the sign-in secret (`client_secret_env`), `PGPASSWORD`, and the fund's own variables from the environment, so nothing needed code. `SecretStr` held it (resolve test passes). RDS IAM authentication and Secrets Manager rotation (a new password mid-run) are not supported: secrets are read at start. (measured for env, inferred for rotation) | minor | Document the ECS `secrets` pattern; re-read secrets on a signal | Generic (docs) |
| C7 | Image | The platform's image is `ENTRYPOINT qaos` and its final stage has no `uv` or `pip` (only `/opt/venv`), so a fund adding `snowflake-connector-python` or pandas must copy the Dockerfile's two-stage build. `deploy/firm-image-test.sh` and `examples/firm-tools` show a firm image but not one with extra drivers. (read from `deploy/Dockerfile`; my `Dockerfile.corvane` is not built) | major | A documented firm-image base with an `EXTRA_PIP` build arg or a builder stage | Generic |
| C8 | Run store | The run store is a SQLite file (docs: "stays a SQLite file"). On Fargate it needs EFS (SQLite file locking on NFS is a known problem) and exactly one task; two tasks write two run histories. The knowledge store can be RDS PostgreSQL (`QUANT_AGENT_OS_STORE` plus `PGPASSWORD`), but the read-only role script `deploy/postgres/init-roles.sh` is for compose, so RDS needs its own roles and the pgvector extension by hand. (docs and files read; not run) | major | A PostgreSQL run store; an RDS how-to | Generic |
| C9 | Health and ALB | `/healthz` returns 200 for any Host header (measured with Host `10.0.1.5:8000`, the sign-in host, and loopback), so the ALB target-group check passes. It is liveness only: it does not say whether Snowflake is reachable. MCP over streamable HTTP holds responses open and the ALB idle timeout (60 s default) needs raising (set to 3600 in `ecs-service.json`); I did not test streaming through an ALB. (healthz measured; the rest inferred) | minor | A `/readyz` that opens the dataset store; a note on idle timeouts | Generic (docs) |
| C10 | Logging | The server logs to stdout, which `awslogs` collects; CloudWatch has no structured fields for run ids or principals, and the audit trail lives in the run store, not CloudWatch. (inferred) | minor | JSON log format option with run id and principal | Generic |
| C11 | Deployment docs | `docs/deployment.md` is compose-first. For ECS it gives no task definition, no ALB or EFS guidance, no secrets pattern, and no sign-in setup for a pool without introspection. `site/deploy/` holds the descriptors I wrote (JSON checked for consistency with the code, never run). (measured: files read) | major | A cloud section in the docs with the pitfalls above | Generic (docs) |
| C12 | Object store | Reading S3 Parquet needs no boto3: `pyarrow.fs.S3FileSystem` and `pyarrow.dataset` read a hive-partitioned prefix with the task role (not run here). Locally the store only reads DuckDB views. The platform needs no SDK for S3, only the `parquet` extra. Snowflake needs `snowflake-connector-python` (I did not add it; my store imports it inside a function). (inferred) | minor | Document pyarrow's S3 route | Generic (docs) |
| C13 | Parquet drift | The first partition's `total_return_local` was all null, so the writer typed it `null`; DuckDB then refused the whole glob: "failed to cast column total_return_local from type DOUBLE to NULL". I fixed it with an explicit schema. A Glue crawler or Athena would likely hit the same. (measured) | minor | A dataset-store helper that applies a declared schema | Fund-specific (the lake's contract), generic idea |
| C14 | Research in S3 | `qaos ingest` takes a local path only. An operator runs `aws s3 sync s3://corvane-research/research ./research` then `qaos ingest ./research --store postgresql://...` (the offline test copies the prefix and ingests it). Deleted documents are not removed from the store by a sync. (help text measured; deletion inferred) | minor | `qaos ingest s3://...` (via pyarrow), and `--prune` | Generic |

## 3. Database: Snowflake

| # | Area | What happened (evidence) | Severity | Generic platform fix suggested | Fund-specific or generic |
| --- | --- | --- | --- | --- | --- |
| S1 | Driver | The store needs `snowflake-connector-python` (not added; the branch in `connect()` raises a clear error, and is untested). It needs key-pair auth (the PEM in a Secrets Manager value must be converted to DER by the connector's helper), `paramstyle="qmark"` for `?` parameters (default is `%s`), and a role and warehouse in the URL. OAuth to Snowflake with the same Cognito token is not available. (inferred) | major | A `quant-agent-os[snowflake]` extra, or the shared SQL connector (see section 4) | Generic |
| S2 | Roles and row access | Snowflake roles and row access policies (`corvane_snowflake_setup.sql`) see the session role, which is always `CORVANE_PLATFORM_READER` for the platform, so they cannot see the calling person; `access.toml` stays the only per-caller gate and the two entitlement systems must be kept in step by hand. Impersonation per caller (a session per user) is not possible with a shared connection. (inferred) | major | Optionally pass a caller to the SQL connector (a session tag or `EXECUTE AS`), or generate `access.toml` from the roles | Generic |
| S3 | Dialect | Hit: identifiers (Snowflake upper case; DuckDB keeps lower case from Parquet; I bound `UPPER(FACTOR_ID) = ?` after `scores_quality` returned no rows because the lake stores `quality`); `DATE` is a column name and needs quoting as `"DATE"`; three-part names (`CORVANE.SERVING.V_...`, works in DuckDB with `ATTACH ':memory:' AS CORVANE`); `LAST_VALUE(... ) IGNORE NULLS` is written differently in the two (avoided with `MAX(dt) OVER`); external-table partition column from `METADATA$FILENAME` against a hive partition. DuckDB returns Python `date` and Snowflake `date` alike. The views run on DuckDB only: untested on Snowflake. (measured on DuckDB; Snowflake side inferred) | minor | The shared connector should expose a dialect object | Generic |
| S4 | Cost and latency | One query per dataset get, each scanning a `_EXT` view (external tables are slower than native); a warehouse resumes cold. I cache a built dataset for 300 s, so a number can lag a late file by that long; fingerprints change when data does. (inferred) | minor | A freshness check (`MAX(loaded_at)`) instead of a TTL | Generic |

## 4. Data connection (the store, for the shared connector)

`site/corvane_store.py`, 348 lines, counting non-blank non-comment lines:

| Part | Lines | What it is | Generic? |
| --- | --- | --- | --- |
| Header (docstring, imports, constants) | 48 | | partly |
| Connection | 85 | `SqlConnection` protocol (6), `connect()` from one URL and env secrets (22), the Snowflake branch (30), the offline DuckDB stand-in (about 40, only for tests) | Generic: protocol, URL and secret references, the connect branch. The offline stand-in is test scaffolding |
| Query and mapping | 96 | `Entry` (id prefix, SQL, index name, bind, fill) and 13 entries; bound parameter lists | Generic: `Entry` and the id-to-SQL registry. The SQL text is the fund's |
| Pivot and shape | 21 | long rows (index, column, value) to a wide CSV with a fill value | Generic |
| Caching | about 12 | TTL cache and a lock | Generic |
| Fingerprint and version | 0 | none: `parse_dataset` hashes the CSV | Already platform |
| The SQL | 113 (views) + 80 (Snowflake setup) | calendar, life of a security, USD returns, carried closes, daily holdings weights, drifted benchmark weights, ADV, point-in-time scores | Fund's own. The patterns (calendar join, as-of carry, drift) are generic |

No per-dataset Python logic: every dataset is an `Entry`. The one thing that is not declarative is deriving
account and benchmark ids from the database (`BINDINGS`, three queries).

**Would a generic SQL-backed `DatasetStore` have replaced my adapter?** For about 160 of 348 lines (the
protocol, `connect`, `Entry`, the registry, the pivot, and the cache), yes: "one query per dataset id, long
rows pivoted to wide" is exactly this store. It would not replace the 113 lines of views, which is where the
fund's conventions live (USD returns on closed days, drifted benchmark weights, point-in-time scores). It
needs, beyond the brief's shape: bound parameters per id template (`weights_{account}`); a fill value per
dataset (weights are 0 where absent, returns are NaN); an id list that can come from a query; a string index;
and a `?`/`%s` placeholder setting. It also would not make datasets with string columns work (finding 8).

## 5. `qaos legacy scan` on `facility/legacy/corvane_quant`

Output: `7 callables: 0 expose, 5 facade, 2 service`.

| Function | Scan said | Right? |
| --- | --- | --- |
| `attribution.run` | service: no hints, pandas data, prints, `global LAST_RESULT`; "named like an entry point; left out" | Service is right (global state), but "left out" drops the one function the fund runs every month, because it is called `run` |
| `risk_cache.covariance` | service: pandas data, prints, `global _COV`, `_COV_DATE`, `_HITS`, not deterministic (`time.time`) | Right: the slow, cached 400x400 covariance is what belongs in a service |
| `holdings.load_prices` | facade: no hints, reads files, prints | Wrong: it keeps a process-wide cache by assigning `config.PRICES` (an attribute of another module), which the scan does not see as state |
| `holdings.weights_on`, `load_master`, `compliance.check` | facade | Fine, but `check` also reads the module-level `config` limits, which the scan does not report as hidden configuration |
| `risk_cache.pd_frame` | facade | Wrong: a private helper, listed as a public callable |

Nothing classified as `expose`: every function lacked type hints or used pandas. Generic fix: treat
attribute assignment on an imported module as state; do not drop an entry point by its name alone.

## 6. What the platform lacks for benchmark-relative work (summary)

Benchmark-relative statistics exist only at whole-sample level; nothing about holdings, benchmark
constituents, groups, attribution, active share, ex-ante risk, corporate actions, calendars, point-in-time
data, or categorical reference data. The analytics tools take series and frames of numbers. For a manager
whose job is relative to an index, the fund's own tools (section 1, row 1) are most of what it uses daily.

## Round 1 (1.0 candidate, 2026-11-24)

Candidate: `integration/1.0-r1` (MCP 2026-07-28 on SDK 2, `qaos runs report`, `/readyz`, JSON logs, `NAME_FILE`
secrets, the performance view, `[reference]` reconciliation). Baseline before the round: `tests/mock_funds -k corvane`,
21 passed in 19.7 s. After: 34 passed in about 29 s (21 round-0, 13 in `test_corvane_round1.py`). Adopted: sign-in by
JWKS (`verify = "jwks"`, decision 0031), with the introspection shim and its secret removed; the store's dataset list
re-reads on a TTL so `/readyz` sees the warehouse; the init container and descriptors checked against section 11; the
Dockerfile's driver install fixed; a deterministic administrator workbook (`facility/administrator/halvorsen_workbook.py`)
and returns export (`site/corvane_returns_export.py`); a performance-report app generated in scratch and reconciled.
Closed by the adoption, with tests: round-0 C1 to C5 (sign-in), C9 (health), C10 (logs), C11 (descriptors).

| # | Where | What happened (evidence) | Measured or inferred | Generic or the fund's own | Severity (blocks adoption / friction / cosmetic) | Next step |
| --- | --- | --- | --- | --- | --- | --- |
| R1-C1 | `site/deploy/sign-in.toml` (round-0 file) | `tenant = "corvane"` names a tenant the server does not serve, so `qaos serve` refuses to start: "this server serves tenant 'local' only, but ... would act in corvane". The round-0 test loaded the file with the loader, which does not check tenants, so it passed. Fixed: the JWKS file names no tenant; the test opens the file the serve way. | Measured (`open_sign_in` on the round-0 file, with a dummy secret) | The fund's own config; the test gap is generic | Blocks adoption (fixed) | Keep the serve-path check in every fund's tests (done here). |
| R1-C2 | Sign-in, round-0 shim | Moved to `verify = "jwks"` with `client_ids`, `token_use = "access"`, `groups_claims`, `scope_map` (`qaos/tools.*`), `principal_claim = "username"`. `corvane_introspect.py` and its secret removed. priya's token is verified with no secret, the principal is `priya`, and the ID token, a forged payload, another pool's token, and an expired token are refused. | Measured (`test_the_platforms_sign_in_checks_cognito_tokens_by_their_signatures`) | Generic (closes round-0 C1 to C5 here) | Closed | None. |
| R1-C3 | `site/deploy/Dockerfile.corvane` | Its `RUN uv pip install` cannot run on the platform's image: the final stage copies only `/opt/venv`, with no uv or pip (`deploy/Dockerfile`). Fixed: the pinned uv is copied for that one RUN and removed after it. | Inferred from reading `deploy/Dockerfile`; not built (no Docker run here) | Generic (round-0 C7, now seen again) | Blocks adoption (the image cannot be built as written) | A firm-image base with a builder stage or an `EXTRA_PIP` argument (round-0 C7). |
| R1-C4 | `/readyz` and `CorvaneDatasetStore.ids()` | Before the fix, `/readyz` returned 200 with every warehouse query refused, because `ids()` cached the list for the process's life and readiness probes `datasets.ids`. Fixed: `ids()` re-reads once per TTL. After: 503 `{"status":"not ready","failed":["datasets"]}`, with no error text. | Measured (prototype: 200, then 200 with `fetch` failing; `test_readyz_answers_ready_and_names_the_store_that_fails`) | The store is the fund's; a probe that a cache answers proves nothing is generic | Blocks adoption (fixed) | Platform docs: a readiness probe must read its store on each check. |
| R1-C5 | Descriptors against section 11 | Already in place: target group `/readyz`, container `/healthz`, `QUANT_AGENT_OS_LOG_FORMAT=json`, `PGPASSWORD` as a file from the init container, one replica, idle timeout 3600. Removed: the shim secret from the task and init container. Not in the files: an AWS WAF rate limit, which section 11 asks for at the load balancer. | Measured (`test_the_descriptors_follow_section_11`); the missing WAF is inferred from the files | Generic (section 11) | Cosmetic | Attach the WAF in the operator runbook. |
| R1-C6 | JSON logs and `print` | One JSON object per line, the password passed to a log call redacted, the exception text too. The fund's own warning in `corvane_server._research` is a `print`, so it is plain text in a JSON stream. | Measured (`test_json_logs_hold_one_object_per_line_and_never_a_secret`); the `print` is read in code | The fund's code, generic in effect | Cosmetic | Log the fund's warnings through `logging` under the platform's configured logger. |
| R1-C7 | AI-use report, `qaos runs report` over a test day | Three callers, one run store: priya, claire, and ines are named; refused reads are named (`perf_lcc` for claire, `weights_lcc` for ines); no figures appear. It misses what the questions read: `find_related_signals` for "spin-off tobacco mandates" retrieved the investment committee minutes, which the run record holds and the report does not (a count only). | Measured (`test_the_ai_use_report_over_a_test_day_names_callers_and_refusals_and_no_content`) | Generic | Friction | List retrieved source ids per principal, with no text, so the compliance file names the documents read. |
| R1-C8 | Performance view for `analyze_performance` with a benchmark | For `perf_lcc.net` against `BM_US300`, the page draws active return 10.64%, tracking error 2.41%, information ratio 4.42 (equal to active return over tracking error, checked), beta 1.00, capture ratios, alpha, and correlation. It does not draw: attribution (the fund's Brinson tools have it, the page cannot); the window (only "109 periods, 252 a year", no start or end date); the benchmark's name (only `dataset:bench_ret` under Data versions); the first date (the series starts 5 January, with no 31 December base). | Measured (the output keys, the values, and `performance.html`'s fields) | Generic | Friction | Show the window and the benchmark's name in the header; attribution once Quant Toolbox has it (round-0 row 1). |
| R1-C9 | `performance-report` tear sheet, one benchmark per file | `benchmark = "BM_US300"` applies to the whole file, so GQ's row reads "Against BM_US300": GQ's active return 17.41%, tracking error 3.73%, information ratio 4.67, measured against the US index, whereas GQ's benchmark is `BM_GLOBAL200`. No warning. | Measured (the generated `report.md`, which says "Against BM_US300" for both rows) | Generic (a benchmark per book) | Blocks adoption for a manager with two benchmarks (client figures would be wrong) | A benchmark per book in the reporting config; until then, one file per benchmark. |
| R1-C10 | `performance-report reconcile` against the administrator's workbook | The administrator's shape (title rows, header on row 5, percent) reads. 12 months compared (LCC and GQ, January to June 2026), one break: LCC 2026-03, 4.10 bp, exit 1. The planted cause is a −4.2 bp adjustment on the growth factor, so its return difference is 4.2 × (1 + r). The January figure is computed from 5 January only, because the series has no 31 December base; YTD shows n/a. | Measured (the generated app's `reconcile` output and `report.md`) | The fund's data start; the base date is generic | Friction | Export the 31 December price, or state the base date in the returns file. |
| R1-C11 | Ticker re-key of the spin-off (US0301 to US0302 on 16 March) | With history staying on the old identifier and the restricted list keyed on it, SMA_FND_B's mandate check finds 2 breach days (12 and 13 March) instead of 4; 16 and 17 March disappear. The only warning is the generic missing-values line naming both identifiers. LCC's risk figures barely move (LCC never held the spin-off). | Measured (a dataset wrapper that re-keys the holding, `test_a_rekeyed_restricted_holding_drops_out_of_the_mandate_check_without_a_warning`) | The data team's change is simulated; the list's keying is the fund's; the identifier problem is generic | Blocks adoption (a restricted name passes unflagged, silently) | A restricted list keyed by a stable security identifier with an id history; a warning when a flagged identifier leaves the holdings. |
| R1-C12 | Column renamed in the lake (`TOTAL_RETURN_LOCAL` to `TR_LOCAL`) | Every call reading `px_ret_usd` fails. The caller sees "Tool 'analyze_risk' failed with an internal error (call ...). The operator can find the details in the run record." with the hint "The same arguments will fail the same way". The run record holds "BinderException: Binder Error: ... does not have a column named 'TOTAL_RETURN_LOCAL'". A PM cannot tell a schema change from a bug, and no dataset is named. | Measured (`test_a_renamed_column_in_the_lake_fails_each_call_as_an_internal_error`, and the probe's `error_detail`) | Generic (internal-error wrapping) and the fund's rename | Friction | Report a dataset read failure as a dataset error that names the dataset id and no SQL. |
| R1-C13 | The same rename, behind the cache | With the deployed 300 s cache, `analyze_risk` still succeeds after the rename until the entry expires, then fails (`test_a_warm_cache_hides_a_renamed_column_for_the_ttl_then_the_call_fails`). | Measured | The fund's cache design | Friction | Key the cache on the warehouse's last-altered time, not on time alone. |
| R1-C14 | `performance-report` app creation | Found while creating Wrenfield's app (R1-W13), not this one: a 101-character description was copied unwrapped into the package docstring, so the generated project's `ruff check` failed (E501) and `app create` stopped after writing files. Corvane's description is shorter and passed. | Measured (the first Wrenfield `qaos app create`) | Generic (the template) | Cosmetic | Wrap the description in the template. |
| R1-C15 | Run records for the scratch apps | `qaos app create` without `QUANT_AGENT_OS_HOME` recorded its run in the default home store (`~/.quant-agent-os/runs.db`); later commands used a scratch home. | Measured (the command's output line) | Generic (default location) | Cosmetic | The round's commands set `QUANT_AGENT_OS_HOME` (noted, not changed). |


## Round 2 (2026-11-24)

Baseline before the round: the full fund suite passed in this run (`tests/mock_funds`, 245 passed, 1 skipped).

**Round-1 fixes, status:**
- Fixed in #98 (reconcile), verified round 2 by `test_corvane_round1.py` (the administrator's workbook and the
  `reconcile` break, R1-C10).
- Per-book benchmarks (R1-C9, #98 or #106): not verified by name. `test_a_2026_client_gets_the_figures_and_the_view_link_for_a_benchmark_comparison`
  passes but does not assert a per-book benchmark. Not run as a per-book check this round.
- `/readyz` and `CorvaneDatasetStore.ids()` (R1-C4) held: the TTL'd `ids()` reads the warehouse, and with the
  connection unreachable the probe is NOT READY (measured, `test_r2_corvane_readiness_fails_when_its_warehouse_is_unreachable`).
  No `check()` is defined, so the fix is the TTL path, not the protocol.

| # | Where | What happened | Measured or inferred | Generic or the fund's own | Severity | Next step |
| --- | --- | --- | --- | --- | --- | --- |
| R2-C1 | Analyst joins (a new Cognito group) | Corrected (earlier round 2 text said a restart was needed; that was wrong). `FileAccessPolicy` re-reads `access.toml` when its stamp (inode, size, mtime) changes, so a new group added on disk applies at once. Proven by `tests/mock_funds/test_corvane_round2.py`: the new group is refused, the file is edited mid-test, and the group is then allowed `analyze_risk` and `px_ret_usd` while `weights_lcc` stays refused. Tested at the policy, not through a live server. | Measured (policy-level test) | Generic | none (works) | Keep the test; a group sync from Cognito is not needed for this. |
| R2-C2 | AI-use report, a new analyst | Not run. R1-C7 says the report names each caller and refusal, so a new analyst's first session would appear once their calls exist. | Inferred (R1-C7 measured on three callers) | Generic | cosmetic | Check after the first session. |
| R2-C3 | Per-book benchmark (R1-C9) | Not verified; see above. | Not run | Generic (the platform's per-book option) | friction | Add a per-book benchmark test to the fund's suite. |

### Round 2 data model notes

| Standard table | Where it lives today | Keys and identifiers | History or vintages | Reshaping in `corvane_store.py` |
| --- | --- | --- | --- | --- |
| Security master | The estate's instrument table (Snowflake live, or the estate files in `EstateConnection`) | instrument ticker; a spin-off re-keys it (US0301 to US0302, R1-C11) | the re-key is not kept as history | `Entry` list, `pivot` |
| Prices | Price and total-return tables per instrument | ticker, date | daily | `pivot` by index name |
| Returns (by fund, book, strategy, benchmark) | Books' net returns; benchmark `BM_US300` | book, date | daily | `pivot`, one column per book |
| Holdings or positions | Holdings by book and date; restricted list keyed on ticker | book, ticker, date | by date | `Entry` entries |
| Measures (analytics) | Computed by the tools, not stored | none | none | none |
| Reference (calendars, FX) | The calendar is the trading days in the estate; FX is in the warehouse | date, currency | none | `EstateConnection.fetch` |

What a standard set would save: a security master with a ticker history would have kept the spin-off's re-key
(R1-C11). What does not fit: the restricted list, which is a fund rule keyed on the old ticker, and the administrator's
workbook, which has its own shape.

## Round 4: data quality and notices

Tests: `tests/mock_funds/test_corvane*.py`, 53 passed (36 from earlier rounds, 17 in
`test_corvane_round4.py`). Every number below was measured by running `quant_toolbox.quality` and
`quant_toolbox.notify` on this estate, as of 2026-06-04 (the last date the feed reaches). "Inferred"
marks what I read, not ran.

**What was built.** `site/corvane_quality.py` (619 lines) and `site/corvane_quality.toml` (9 lines).
The job checks prices, returns (with `prices=` so `price_return_mismatch` runs), benchmark and FX
returns, five holdings sets and two benchmarks (their vendor constituent files are the `reference`).
Its own checks cover market closures, excluded holdings, and the benchmark sum; pandera covers the
position caps and no-short rule. Corporate actions explain the findings they account for. One
notice goes to a `FileChannel` outbox and to the fund's `DiscordWebhook` (an injected transport;
tests use a fake and the network is refused). Repeats are muted for 20 hours through a state file.

**Measured on the real data.** The job prints `5 finding(s); 5 explained`, then `file: sent` and
`discord: sent`. A second run prints `muted` for both. Before explanation it has 10 findings.

The toolbox defaults on the same subjects give 126 alarms:

- 120 false: 80 `missing_values` (40 JP names on the six JP closure days, prices and returns), and
  40 `outliers` on weights (631 flagged cells in the five holdings; none is an isolated one-day spike).
- 6 true, of which 5 are corporate actions (a split, a spin-off, and a delisting, each once on prices
  and/or returns) and 1 is a real event (US0026's 15% move on its acquisition announcement, flagged
  as "a mistyped value").
- 0 of 18 planted mandate breaches found: the toolbox has no cap or exclusion check.

The job's 5 remaining findings are all real: 10 cap cells in SMA_SWF_C (US0001 on 8 days, JP0001 on 2)
and 8 excluded-holding days (US0301 for SMA_FND_B and SMA_SWF_C, 4 days each). These match
`known_answers.json` exactly, so recall is 18 of 18. The fifth is the US0026 event. False alarms: 0.

**Thresholds changed:** `max_gross` 2.0 to 1.0 (R4-C8). Checks changed: `missing_values` replaced
by a closure-aware check; `outliers` not run on weights; `source_mismatch` added to benchmarks. All
other thresholds are the toolbox defaults.

| # | Finding | Evidence | Measured or inferred | Generic or own | Severity |
| --- | --- | --- | --- | --- | --- |
| R4-C1 | `missing_values` has no market calendar, so every JP name is missing on its six closure days | Naive run: 40 prices and 40 returns findings, each "6 missing values" (2026-02-11, 03-20, 04-29, 05-04 to 05-06). Own `missing_outside_closures` gives 0 | Measured | Generic; worked around in own code | high |
| R4-C2 | `outliers` on weights flags drift, not errors | 40 findings on 7 subjects; their 631 cells in the holdings have 0 isolated one-day spikes, the signature of a mistyped weight. The job does not run it on weights | Measured | Generic | medium |
| R4-C3 | A row-level pandera check is reported once per security column | A `DataFrameModel` `dataframe_check` on SMA_SWF_C gives 78 findings for 10 breach dates (77 columns). A regex-alias field, `pa.Field(alias=r"^(?!date$).+", regex=True, le=0.05)`, gives one finding per cell: 10 cells with security and date | Measured | Generic (`quality.pandera.schema_check`) | medium |
| R4-C4 | `split_like` misses planted 2-for-1 splits when the same day also moves | 107 planted splits, one per day on single names: 72 caught. Of 35 missed, 29 had a same-day move beyond 2% (the ratio is 0.5 times 1 plus the move), and 6 had a missing prior price. The real split (x0.492) is caught | Measured | Generic | medium |
| R4-C5 | Raw prices show corporate actions as splits and return mismatches, and the checks cannot know they are recorded | US0009 split on 2026-02-18 (`split_like`, and a mismatch on returns); US0013 spin-off on 2026-03-12 (mismatch). The job explains them from `CORVANE.CURATED.CORP_ACTIONS` by security and date. An unrecorded split would still show | Measured | Own (`explain`); the gap is generic (no corporate-action input) | high |
| R4-C6 | `late` flags a delisted security on every run | US0026's last price is 2026-04-22, 31 periods before the as-of date: one finding each on prices and returns. Explained by the job's CASH_MERGER record | Measured | Generic | medium |
| R4-C7 | `source_mismatch` runs only when named, and its report omits what it compared | A first draft left it out of the benchmark list: the vendor reference went unused with no warning (a planted mismatch was not reported; the test caught it). It compares 6 of 110 dates (the rebalance dates); the largest difference is 5.0e-11 (vendor percent to 8 decimals). The report states neither number | Measured | Generic | medium |
| R4-C8 | Leverage limits fit a long/short book: the default gross limit of 2 passes a short that nets out | A 1% short with 1% more in another name: net 1.00, gross 1.02. The default config gives no leverage finding; `max_gross = 1.0` catches it. A 1.5x book is refused by the default net limit anyway | Measured | Generic (defaults) | medium |
| R4-C9 | No built-in check says weights must sum to one | A benchmark day scaled by 0.98: all 16 built-in checks report no sum finding. Own `weights_sum_to_one` catches it | Measured | Generic gap | high |
| R4-C10 | No mandate check: position caps by account, and exclusion lists | Naive run: 0 of 18 planted breaches (10 SMA_SWF_C cap cells; 4 SMA_FND_B and 4 SMA_SWF_C excluded days, `known_answers.json`). Own `position_limits` and `excluded_holdings` find all 18. The fund's own `mandate_check` in `corvane_tools.py` is not in the toolbox | Measured | Generic gap | high |
| R4-C11 | `outliers` calls a real event "a mistyped value" | US0026 +15.0% on 2026-04-06, its acquisition announcement (the generator's `announce` return), far above the 10-MAD threshold. The job keeps it as a warning, and the wording is wrong for it | Measured | Generic (wording) | low |
| R4-C12 | A finding carries no dataset name, so a merged report loses which dataset it came from | `Finding` has a message, column, and dates only. The job prefixes each message with the subject, and the test reads it back | Measured | Generic | low |
| R4-C13 | `render_markdown` has no length limit; Discord rejects a message over 2000 characters | A 5,000-character summary renders in full. The fund's channel cuts it to 2000 (test) | Measured | Generic | low |
| R4-C14 | A stale feed is a true alarm, but the job depends on the caller's as-of date | The estate ends 2026-06-04: `late` gives 1 finding on that as-of date and 401 on 2026-12-02 (every price column). The job requires `--as-of` rather than defaulting to today | Measured | Generic (`as_of` on Subject) | low |

**Code notes.** Two problems were mine, found by the tests and fixed: the vendor reader first added a
CASH column the internal benchmark does not have (2 false `source_mismatch` alarms, fixed), and the
first pandera draft used a row-level check (R4-C3). The job reads the vendor files from a mounted
directory, so no new dependency was added; the S3 read is the fund's, not the toolbox's.

**Commonly needed, not in the toolbox.** Each line is a feature this fund's code or data needed.

| # | Need | Where this fund needed it | Evidence |
| --- | --- | --- | --- |
| N1 | Market-specific closures in one check (a calendar per market, not per subject) | JP's six closures (`CLOSURES` in `corvane_quality.py`). US and European books traded on those days, so JP cells are NaN on open rows | 80 false alarms in the naive run (R4-C1) |
| N2 | Corporate actions as an input to price checks | `CORVANE.CURATED.CORP_ACTIONS`: split US0009, spin-off US0013, cash merger US0026. Raw closes are checked against total returns | 5 explained findings (R4-C5, R4-C6) |
| N3 | Mandate restriction checks: caps by account, exclusion lists | `RESTRICTIONS` in `facility/warehouse/build_corvane.py` (SMA_SWF_C 5%, SMA_PEN_A 7%, tobacco for SMA_FND_B and SMA_SWF_C); `mandate_flags_*` in the store | 18 planted breaches, 0 found by the toolbox (R4-C10) |
| N4 | A fully-invested check: weights sum to one, cash included | `bench_w_bm_us300` and `bench_w_bm_global200`; the holdings `weights_*` | a 0.98 day passes all 16 checks (R4-C9) |
| N5 | A reader for a vendor's constituent file (percent, long format, rebalance dates) | `s3/corvane-raw/raw/vendor-benchmark/constituents_*.csv`, read by `read_vendor` | 6 rebalance dates reconciled, largest difference 5.0e-11 (inferred that the toolbox has no reader; `quant_toolbox.data` has none for this layout) |
| N6 | A per-security end date for staleness | US0026 delisted on 2026-04-22; `late` flags it on every run | 2 explained alarms (R4-C6) |

### Round 4 follow-up in Quant Toolbox

The toolbox answered the generic rows on the same branch: `weights_sum` with `Subject.target_sum` (R4-C9),
`position_limit` with `QualityConfig.max_position` (the caps of R4-C10; exclusion lists stay the fund's),
`Subject.calendars` per column (R4-C1), outliers on returns only (R4-C2), and a 5% split tolerance (R4-C4).
The toolbox defaults on the same subjects now raise 87 alarms, not 126
(`test_the_toolbox_defaults_on_the_same_data_raise_many_more_alarms`). The job does not use the new fields
yet. Corporate actions as an input to the price checks (R4-C5, N2) remain open.

## Round 5

Round 5 adopts the 1.0.2 backtest basics (`site/corvane_backtest.py`; tests in
`tests/mock_funds/test_corvane_round5.py`). Ordered by severity. Shared with Merrow: R5-C1 is the same
defect as R5-M3.

| id | finding | measured or inferred | evidence | suggested fix |
| --- | --- | --- | --- | --- |
| R5-C1 | **Fixed for 1.1:** the executor refuses an argument a tool does not take (`invalid_input`). **High.** `run_backtest` drops an argument it does not take. With `universe` added, the run is `ok`, the bars and summary are identical to the run without it, so a book meant to be top-N runs unrestricted. The cause: no analytics request model (`BacktestRequest`, `SignalRequest`, `PerformanceRequest`, `RiskRequest`) sets `extra="forbid"`, so unknown fields are ignored. This breaks "a configuration an interface would ignore is refused or warned about". | Measured | `test_an_argument_the_tool_does_not_take_is_refused_not_dropped` (xfail); probe: `universe` gives status ok, 107 bars, summary equal to the run without it; `grep -n 'extra="forbid"'` finds none of the four request models | Platform: `extra="forbid"` on the analytics requests; a `universe` input to `run_backtest` (a dataset mask, or the top-N rule) **Triage:** owner decision. Refusing unknown arguments narrows every served tool's input schema, a breaking change under the tool rules (firm tools already refuse them). |
| R5-C5 | **High.** `wealth()` gives a late listing a price of 1.0 on every bar before its first return, so `has_history` counts bars that did not trade. US0301 (first return 2026-03-13) passes a 21-bar history test at row 20, 30 bars early. | Measured | `test_wealth_does_not_price_a_name_before_its_listing` (xfail); `test_a_late_listing_is_out_until_21_priced_bars_on_the_masked_prices` passes on the fund's masked prices (first pass at row 69) | Platform: a returns-to-prices helper that leaves listings NaN (Quant Toolbox), and a note in `has_history` that its input must have NaN before a listing **1.0.2:** not a defect of `wealth`, which is documented to carry wealth through gaps; `research.prices_from_returns` is now public and the fund uses it. |
| R5-C6 | **High, latent.** A held name whose prices stop for good earns `delisting_return` (-30%) once. US0026 (cash acquisition) has its last price on 2026-04-22; a book holding it through that bar would lose 30% of the weight. This book holds no US0026 at its exit (0 forced exits), so there is no loss today. The delisting return is one scalar, so a cash deal cannot pay its price. | Measured (convention); latent for this book | `test_a_cash_merger_held_through_its_last_price_earns_minus_thirty_percent` passes (gross -0.30 on the exit bar); `test_a_delisting_return_can_be_given_per_name` (xfail) | Platform: a per-name exit return or a corporate-action input (links R4-C5 and N2). Fund: give pending cash deals their price before the exit **1.0.2:** `delisting_return` takes one return per asset. |
| R5-C2 | The tool refuses `rebalance="Y"` ("Input should be 'W', 'M' or 'Q'"), but `rebalance_dates` takes "Y", so an annual schedule cannot be run through the tool. | Measured | `test_the_tool_offers_an_annual_rebalance` (xfail) | Platform: add "Y" to the tool's `Rebalance` literal and the book's field **Triage:** deferred. `rebalance` is also in the output, so a new value widens an output enum, which the tool lock refuses as breaking; `rebalance_dates(..., "Y")` serves an annual book in the toolbox. |
| R5-C3 | With `quantiles` at most 20 (the tool's limit) on 400 names, equal weights are 5% or less, so the fund's 7% cap never binds: the summary is identical with and without `max_weight=0.07`, and no cap warning appears. The tool cannot express a position cap on an equal-weight book. | Measured | `test_the_seven_percent_cap_never_binds_on_the_equal_weight_tool_book`; `quantiles=29` is refused ("less than or equal to 20") | Platform: report how many bars the cap bound, and warn when it bound none; the fund states its cap as a rule it can test **Triage:** no defect: no weight reached the cap, and the warning is for a cap that lowers gross. |
| R5-C4 | A cap without redistribution can leave a long-only book unable to be fully invested. Twenty names at a 4% cap hold 0.80 gross; the tool warns. The fund's `fully_invested_cap` can only reach 0.80 (infeasible), so the cash line is a policy choice, not a computation. | Measured | `test_a_cap_below_one_over_n_drops_gross_and_the_tool_says_so`; `test_the_fully_invested_cap_reports_infeasible_books_as_the_cap_total` | Fund: decide the cash line for capped books. Platform: optional, a redistribution option; Quant Toolbox has none |
| R5-C9 | Hand-written by the fund: the returns-to-prices step with listing masks (R5-C5), the fully-invested cap (R5-C4), and the alignment of ADV and signal to price rows. | Measured (lines in `site/corvane_backtest.py`) | `prices_from_returns`, `fully_invested_cap`, `monthly_capped_book` | Platform: the helpers of R5-C5 and, if wanted, a capped-weights helper **1.0.2:** the returns-to-prices step is `research.prices_from_returns`. |
| R5-C7 | The "Left out" warning names `CASH_USD` as an instrument left out of the join. Cash is not an instrument. | Measured | `test_the_tool_warns_about_the_cash_column_it_leaves_out` | Platform: exclude cash from the join check. Fund: send returns without `CASH_USD` |
| R5-C8 | `rebalance_on` marks a close, and its trade lands on the next bar (`held[t]` is the book over bar t); the flagged rows carry zero turnover. The docstring says "one flag per bar". | Measured | `test_trades_land_on_the_bar_after_the_flagged_close` | Platform: say "close" in `run_backtest`'s docstring. Fund: none |
| R5-C10 | Checked, no defect: the tool's monthly capped book matches a hand replica (cost drag to 1e-12, mean positions to 1e-12). Its output is 5,953 bytes. | Measured | `test_the_tool_and_a_hand_replica_agree_to_1e_12`; `test_the_tool_payload_is_small_for_a_full_book` | None |

## Round 6 (mapping preview, 1.0.4 plan step 3)

Corvane's datasets served by `MappedDatasetStore` instead of `corvane_store.py`. The fund's tools,
ids, and access files are unchanged. Files: `site/corvane_mapping.toml` (SQL), `site/corvane_mapping_files.toml`
(CSV, derived from the SQL file by replacing each query with its CSV path), `site/corvane_mapped.py` (glue),
`tests/mock_funds/test_corvane_round6.py`. Evidence is **measured** unless marked **inferred**.

Dataset ids: 20 of 28 are served, by both the SQL and the CSV mapping, with the same index, columns, and
values (NaN where NaN). Weights agree to 4.2e-17 (float summation order; see R6-C11), so the test compares at
rel 1e-12. The 8 gaps are strict xfails:

| Dataset id | SQL and CSV mapping |
| --- | --- |
| `adv_usd`, `fx_ret`, `px_close_local`, `px_ret_local`, `px_ret_usd`, `bench_ret` | yes (`adv_usd` and `fx_ret` are on `prices`, see R6-C10) |
| `perf_<5 accounts>` (gross, net) | yes, from `measures` (R6-C8) |
| `scores_<4 factors>` | yes, from `measures` |
| `weights_<5 accounts>` | yes, from `holdings`, zero-filled in SQL (R6-C1) |
| `bench_w_bm_us300`, `bench_w_bm_global200` | xfail: `holdings` requires `quantity` (R6-C2) |
| `mandate_flags_<5 accounts>` | xfail: indexed by security, not date (R6-C3) |
| `ref_security` | xfail: indexed by security, with codes (R6-C3, R6-C4) |

The fund's tools: `list_datasets` with one id, `analyze_performance` (perf_lcc, bench_ret), and
`analyze_risk` (weights_lcc, px_ret_usd) succeed on the mapped store with the same metrics as the custom
store (rel 1e-9). A full `list_datasets` does not (R6-C5, xfail).

Lines (C8): `corvane_mapping.toml` 206 (175 non-blank, non-comment); `corvane_mapping_files.toml` 157 (127);
`corvane_mapped.py` 97 (78). Against the custom store's 355 (302). The mapping plus glue is 303 lines
(253 effective), with the CSV file on top. Minutes: about 30 (estimate, no timestamp at the start).

Test runs: 48 passed, 18 xfailed in about 50 s (the mapped store re-reads its sources on every call, R6-C5).

| # | finding | evidence | shared or fund-only | fix suggested |
| --- | --- | --- | --- | --- |
| R6-C1 | The preview has no fill value. A security not held must be 0 for weights, and NaN otherwise. The fund's SQL does the zero fill (a cross join of dates and securities, with `COALESCE`). (inferred: `parse_mapping` has no fill key; `_value` keeps missing as NaN) | `corvane_mapping.toml` `weights` query (the cross join and `COALESCE`); `_DATASET_KEYS` in `_mapping.py` has no fill key | Shared | Add `fill` to the dataset entry (1.1 question) |
| R6-C2 | `holdings` requires `quantity`, but a benchmark has weights and no shares. The mapping cannot leave it empty, and a constant 0 would be invented. | `test_a_benchmark_has_no_quantity_so_holdings_refuses_it`: "required column 'quantity' is not mapped" | Shared | Make quantity optional when the weight is given, or add a weights table |
| R6-C3 | A dataset is always indexed by date (`to_wide`). Mandate flags (security by flag) and `ref_security` (security by attribute) cannot be served. | 7 strict xfails; `get` raises `UnknownDatasetError` | Shared | A security index option, or the fund keeps these in its own store |
| R6-C4 | Standard tables hold securities' attributes as text (`securities.sector`), and `ref_security` uses integer codes (the legend is the fund's). `mcap_usd` has no security-indexed table. | `securities` columns in `model.TABLES` | Shared (Sablecroft's coded strategies too) | The fund keeps codes (fund-only), or the text becomes codes in a table |
| R6-C5 | `list_datasets` (no id) reads every dataset, and each mapped read re-runs its queries: 0.77 s `px_ret_usd`, 0.81 s `perf_lcc`, 0.99 s `scores_quality`, 0.32 s `weights_lcc`. The 20 reads pass the 10 s tool timeout (`tools/contracts.py:74`). The custom store caches for 300 s. | xfail `test_list_datasets_lists_every_mapped_dataset_within_the_tool_timeout`; timings from a script | Shared | Cache reads with a TTL, as `CorvaneDatasetStore` does, or list from metadata |
| R6-C6 | `check()` only pings SQL sources and finds CSV files, so a missing source column is found by the first read, not before serving. | xfail `test_check_refuses_a_missing_source_column...` | Shared | `check()` reads each part's columns (with `LIMIT 0`) |
| R6-C7 | A `where` value that matches no row says "Dataset 'scores_quality' has no rows in table measures." I wrote `measure = "QUALITY"` and the factor is `quality`. The message does not name the value or the values present. | Observed while building the mapping (the first run) | Shared | Name the `where` value and list the distinct values of that column |
| R6-C8 | `returns` is keyed by (entity, date, as_of), with no basis or field. A fund's gross and net on one account collide, so perf went to `measures`, which has `measure` in its key. The table choice is not in the docs. | `model.TABLES['returns'].key`; the perf mapping | Shared (doc) | A line in the mapping docs on which table holds which series |
| R6-C9 | `as_of` is required in `returns` and `measures`. The stand-in's benchmark returns have no vintages, so `as_of` is set to the date (a claim that each return was known on its day). | `bench_ret` and `perf_*` parts | Fund-only (the fund's data) | The fund's data should carry a known-on date, or the mapping allows none |
| R6-C10 | FX returns and ADV are served on `prices`, with `field` as free text (`fx_return`, `adv_usd`). The standard tables have no FX or volume table; the values match, but the shape is a stretch. | `prices` parts 4 and 5; `fx_ret`, `adv_usd` match | Shared | A `volume` or `fx` table is 1.1's question |
| R6-C11 | Weights from the mapping differ from the custom store by up to 4.2e-17. The window sum in `V_WEIGHTS_DAILY` is read through a join, so its float summation order differs (inferred from the join). | Script: max diff 4.16e-17 (lcc), 2.8e-17 (gq), 5.6e-17 (fnd_b); NaN agree | Fund-only (the SQL) | None; compare at 1e-12 |
| R6-C12 | The stand-in's `EstateConnection` keeps an in-memory DuckDB, which no SQLAlchemy engine can open. Its setup is repeated in `build_database` (15 lines), with a file named `corvane.duckdb` for the catalog name. | `corvane_mapped.build_database` | Fund-only (the stand-in) | The stand-in writes a DuckDB file, so the setup is run once |
| R6-C13 | A dataset per account is written by hand: 5 weights, 5 perf, 4 scores, 5 mandate flags (xfail), 2 benchmark weights (xfail). The mapping has no "one per value" entry, so a new account is a new block. | 20 `[datasets.*]` blocks, 103 of the 206 lines, with blanks | Shared | A `for_each` option (1.1 question), or the fund generates the file |

The preview's messages were mostly clear: "Table prices, part 1: the source has no column 'usd'; its columns are ..."
and "required column 'quantity' is not mapped" name the table and column. R6-C7 is the confusing one.

## Round 6b: the preview's fixes adopted (1.0.4 plan step 3, after aec950a)

Run 2026-12-08. Tests: `tests/mock_funds/test_corvane_round6.py`, 56 passed and 13 xfailed. Files
changed: `site/corvane_mapping.toml`, `site/corvane_mapping_files.toml`, the test. The glue and the
custom store are unchanged. Evidence is **measured**.

Adopted: `holdings` takes a weight alone (R6-C2 closed; the benchmark part maps `weight`, zero-filled
in SQL as the custom store fills it). `list_datasets` is within the tool timeout with the table cache
(R6-C5 closed). `validate()` returns `[]` on the SQL and CSV mappings, and names the planted mistakes
(a source column `usd`, and a `where` value `QUALITY` that matches nothing) in tests.

Datasets served (SQL and CSV alike, same index, columns, and values as the custom store): **20 -> 22 of
28**.

| Dataset ids | Round 6 | Round 6b |
| --- | --- | --- |
| `bench_w_bm_us300`, `bench_w_bm_global200` | xfail R6-C2 | yes (`holdings` part 2, `weight` only) |
| `mandate_flags_<5 accounts>` | xfail R6-C3 | xfail: no date (below) |
| `ref_security` | xfail R6-C3, R6-C4 | xfail: no date (below); its codes are the fund's |
| all other 20 | yes | yes |

Lines, non-blank and non-comment (raw in brackets):

| File | Round 6 | Round 6b |
| --- | --- | --- |
| `corvane_mapping.toml` (SQL) | 175 (206) | 199 (235) |
| `corvane_mapping_files.toml` (CSV) | 127 (157) | 141 (174) |
| `corvane_mapped.py` (glue) | 78 (97) | 78 (97), unchanged |
| Mapping, CSV, and glue together | 380 | 418 |
| `corvane_store.py` (custom store, for comparison) | 302 (355) | 302 (355) |

`list_datasets` with no id, all 22 datasets, on a fresh store with the default `ttl_seconds` (300),
measured by script on this machine: **cold 4.66 s**, warm 2.61 s (the warm call skips the SQL reads, so
the difference is those reads). The tool timeout is 10 s (`tools/contracts.py`). Round 6 measured 20
reads at 0.3 to 1.0 s each, which passed it.

Still not expressible (shared unless marked):

- **R6-C3, a date for a security-keyed dataset (shared).** `index` now names the security, but every
  standard table requires a `date` (`securities` requires `valid_from`), and `SECURITY_MASTER` and
  `MANDATE_RESTRICTIONS` hold no date. A constant would invent one. The same gap as Sablecroft's R6-A1: a
  1.1 question, an optional date for tables whose rows have none. Fund-only: the security master could
  carry an effective date.
- **R6-C4 (fund-only).** `ref_security` values are the fund's own `DENSE_RANK` codes and `mcap_usd`; the
  legend for the codes stays in the fund's code.
- **R6-C1 (shared), still open.** The zero fill of weights is SQL (`COALESCE` in a cross join); the
  mapping has no fill key. Round 6b repeats it for the benchmark part.
- **R6-C6 (shared), fixed for 1.1 for CSV sources:** `check()` reads each CSV header. Was: `check()` finds a missing source column only on the first read.
- **R6-C13 (shared), worse.** Each dataset is still one hand-written block (22 served, 2 more added).
  The mapping and the CSV file grew by 29 and 14 effective lines.

Results: `pytest` on both round-6 test files, 110 passed and 40 xfailed (about 48 s, both files); `ruff
check` and `ruff format` clean; `mypy` clean on both glue files.
