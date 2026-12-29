# Configuration

Everything the platform keeps is in one home: `QUANT_AGENT_OS_HOME`, by default
`~/.quant-agent-os`. Every command uses it with no flags.

| File | Holds |
| --- | --- |
| `config.toml` | Optional settings: `log_level`, `store`, `datasets_dir`, `runs_file`, `api_keys_file`, `access_file`, and `sign_in_file`. |
| `.env` | Optional environment variables, such as provider keys. Never commit it. |
| `knowledge.db` | The research knowledge store. |
| `datasets/` | Datasets that tools read by id. |
| `runs.db` | The audit: every recorded run, from the server and from `qaos app`. |
| `api-keys.toml` | Hashes of API keys for `qaos serve --http`. |
| `sign-in.toml` | Optional, wherever `QUANT_AGENT_OS_SIGN_IN_FILE` points: the identity providers whose tokens `qaos serve --http` accepts. |
| `factory.toml`, `packs/` | App Factory settings and fetched template packs. |

A setting comes from a `QUANT_AGENT_OS_*` environment variable, then the home's `.env`, then
`config.toml`. A `.env` in the working directory is never read, because a client that launches the
server chooses that directory. `config.toml` refuses anything else, including permissions, so
permissions come only from the environment or the home's `.env`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `QUANT_AGENT_OS_GRANTED_PERMISSIONS` | `["read_local_data"]` | JSON list of granted tool permissions. |
| `QUANT_AGENT_OS_PREAPPROVED_TOOLS` | `{}` | JSON object naming, for each consequential permission, the exact tools that run without a per-call approval (a standing approval for those tools only). See [standing approvals](#standing-approvals). |
| `QUANT_AGENT_OS_PREAPPROVED_PERMISSIONS` | `[]` | JSON list of consequential permissions approved for every call of every tool. Kept for compatibility; the server warns at start-up that it covers every tool. Prefer `QUANT_AGENT_OS_PREAPPROVED_TOOLS`. |
| `QUANT_AGENT_OS_LOG_LEVEL` | `INFO` | Logging level. |
| `QUANT_AGENT_OS_LOG_FORMAT` | `text` | Log lines on stderr. `text` keeps the plain lines. `json` writes one object per line, with `time` (ISO 8601, UTC), `level`, `logger`, `message`, and `exception` when the record has one, for a log service. Any other value stops start-up. It applies to `qaos` and to a server started with `serve_http` or `serve_apps`. Secrets are redacted from the message and the exception text in both formats. |
| `QUANT_AGENT_OS_STORE` | `knowledge.db` in the home | SQLite path or `postgresql://` URL. |
| `QUANT_AGENT_OS_DATASETS_DIR` | `datasets/` in the home | Datasets directory. |
| `QUANT_AGENT_OS_RUNS_FILE` | `runs.db` in the home | Run store. |
| `QUANT_AGENT_OS_API_KEYS_FILE` | `api-keys.toml` in the home | API keys file. |
| `QUANT_AGENT_OS_ACCESS_FILE` | none | Over HTTP: which groups reach which tools and datasets. See [deployment](deployment.md#9-decide-who-reaches-what). |
| `QUANT_AGENT_OS_SIGN_IN_FILE` | none | Over HTTP: turns on sign-in through the firm's identity provider. Without it, API keys only. See [deployment](deployment.md#10-sign-in-through-your-identity-provider). |
| `QUANT_AGENT_OS_SCHEMA` | `quant_research` | PostgreSQL schema that `qaos ingest` and `qaos search` use. |

The sign-in file is TOML; every field but those marked optional is required, and an unknown one is refused:

```toml
resource = "https://qaos.example.com/mcp"        # this server's URL: every token's audience

[[authorization_servers]]                         # one per identity provider
issuer = "https://login.example.com"
introspection_url = "https://login.example.com/oauth2/introspect"   # https, except on loopback
client_id = "qaos"
client_secret_env = "QAOS_INTROSPECTION_SECRET"  # a variable's name; set it in the environment or .env
tenant = "local"                 # optional: the tenant its users act in; a firm's server serves "local"
tenant_claim = "qaos_tenant"     # optional: the claim that must name that tenant; "" if the provider sends none
tenant_claim_value = "acme"      # optional: what that claim holds instead, if the provider names the firm otherwise
groups_claim = "groups"          # optional: the claim listing the user's groups; "" if it sends none
```

`qaos doctor` checks the setup and shows what is off, with no secret values.

### Standing approvals

A tool that declares a consequential permission (`network`, `write_local_data`, `execute_code`, or
`external_action`) needs that permission granted, and then an operator's approval for each call
([decision 0005](decisions/0005-approval-gates.md)). MCP clients cannot approve, so a tool that must run
unattended, such as a firm's risk service behind `call_service`, needs a standing approval. Name exactly the
tools it covers ([decision 0030](decisions/0030-caller-assertion-and-per-tool-approvals.md)):

```bash
# in the environment, or the home's .env
QUANT_AGENT_OS_GRANTED_PERMISSIONS='["read_local_data", "network"]'
QUANT_AGENT_OS_PREAPPROVED_TOOLS='{"network": ["risk_desk_var", "risk_stress"]}'
```

- **Only the named tools.** Another tool that needs `network`, such as search with a hosted embedder, still
  waits for an approval on every call. Each call that uses a standing approval records
  `standing:<permission>` on its run.
- **Exact names.** A pattern such as `risk_*` or an empty name is refused, because it would approve tools
  added later; so is a permission that is not one of the four, or one that needs no approval.
- **Checked at start-up.** `qaos serve` and `serve_apps` warn about a named tool the server does not serve,
  or one that does not declare the permission, because it approves nothing; check the name.
- **It grants nothing.** The permission must also be in `QUANT_AGENT_OS_GRANTED_PERMISSIONS`.
- **Only from the environment or the home's `.env`**, like every permission setting: `config.toml` refuses
  it, and no tool, client, or model can set it.
- **The server-wide form**, `QUANT_AGENT_OS_PREAPPROVED_PERMISSIONS='["network"]'`, still works, and
  approves the permission for every tool the server serves, including ones added later. The server warns
  about it at start-up, and `qaos doctor` shows both.

## Secrets from files

A secret the platform reads can come from a variable or from a file, as container platforms mount them
(Docker and Kubernetes secrets, Key Vault and Secrets Manager mounts, Azure Container Apps secret volumes):

| Set | Meaning |
| --- | --- |
| `NAME` | The secret's value. |
| `NAME_FILE` | The path of a file whose content is the secret. |

- **The file's content is the secret.** It is read as UTF-8, and one trailing line break (LF or CRLF) is
  dropped, as an editor or `echo` adds one. Other characters stay.
- **Both is refused.** With `NAME` and `NAME_FILE` both set, the command or the server that reads the secret
  stops with a message naming both variables, because the platform cannot tell which one holds it. Nothing is
  guessed.
- **Empty counts as unset.** A variable set to nothing does not count, so `NAME_FILE` can be used beside an
  empty `NAME`.
- **Errors name the variable and the path,** never the content. An unreadable file, an empty one, and one that
  is not UTF-8 text are each refused.
- **Never shown or logged.** Logs and `qaos doctor` say whether a secret is set, never its value.

The secrets that take this form are `VOYAGE_API_KEY`, `OPENAI_API_KEY` (the hosted embedders), `RAGFLOW_API_KEY`
(the RAGFlow PDF parser), `PGPASSWORD` (the PostgreSQL knowledge store), the variable a sign-in file names in
`client_secret_env`, the variables that `call_service` names in `token_env` and `caller_secret_env`, and the
connection variables that an App Factory check reads, `password_env` and `url_env`. The provider keys and the
sign-in secret are also read from the home's `.env`; the others are read from the environment only.

```bash
export QAOS_INTROSPECTION_SECRET_FILE=/run/secrets/qaos-introspection   # in place of QAOS_INTROSPECTION_SECRET
```

## Study contracts

A study ([decision 0041](decisions/0041-a-harness-without-a-server-loop.md)) is a contract the user writes
before a strategy search. `qaos study new studies/mom-12-1.toml` hashes it into the run store (`--runs`,
default `runs.db`); every backtest or signal call in that store tagged with the study, and every untagged one
on its signals and returns, counts as a trial. A changed contract is a new study, with a new id.

```toml
study = "mom-12-1"                       # lower case letters, digits, '.', '_', '-'
hypothesis = "12-1 momentum earns a premium on the fund's universe"
signals = ["mom_12_1"]                   # the signal datasets candidates may use
returns = "px_ret_usd"                   # the returns they trade
in_sample = { start = "2005-01-03", end = "2018-12-31" }
holdout = { start = "2019-01-02", end = "2024-12-31" }   # after the in-sample window
cost_bps = 10.0                          # per unit of one-way turnover
benchmark_sharpe = 0.0                   # annual; what one pre-registered trial must beat
min_lag = 1                              # bars from signal to trade, at least 1
space = { weighting = ["long_short"], quantiles = [5, 10] }   # recorded, shown in the report
operator_statement = "Holdout rows are not readable from research machines."   # optional

[gate]
sharpe_confidence = 0.95                 # PSR at one trial, DSR at two or more
max_pbo = 0.2                            # probability of backtest overfitting must be below it
blocks = 16                              # CSCV blocks: even, from 2 to 20
cost_multiple = 2.0                      # mean net return stays positive at this multiple too
```

A tagged call states `start` and `end` inside `in_sample` and a `lag` of at least `min_lag`, or it is
refused. `selection_report` gives the gate, and `qaos study show ID` prints the contract with it. `qaos study
holdout ID --candidate HASH` writes a receipt, then runs the candidate once on the holdout; the holdout never
opens again, even after a failure. On a team server, `qaos study new --principal NAME --tenant T` counts
untagged calls from that principal only. What the report checks is scoped to calls through this server, in
this run store.

## Datasets and their return units

A tool reads datasets from the server's datasets folder (`QUANT_AGENT_OS_DATASETS_DIR`) by id. Every
dataset a tool reads as returns must declare its units, decimal or percent: run `qaos data units decimal`
in the folder once (it writes `units.toml`), and `qaos data units percent --id ID` for any dataset filed in
percent. Without a declaration such a call is refused, saying so. [The input contract](input-contract.md)
gives every rule a dataset must meet: units, one row per date with no time of day, oldest first, missing
values, and returns above -100%.

## Mapping files

A mapping file ([decision 0037](decisions/0037-a-standard-data-model-by-mapping.md)) fills Quant Toolbox's
standard tables from your SQL sources or CSV files, and serves each dataset under the id your tools and access
file already use. `quant_platform.load_mapping` reads it, and `quant_platform.MappedDatasetStore` serves it
wherever a `DatasetStore` goes; both need the `sql` extra for SQL sources.

```toml
units = "decimal"                        # every dataset's return units (decision 0047); one may name its own

[[tables.prices]]                        # one part of the standard table "prices"
adapter = "sql"                          # or "csv", with path = "close.csv" (relative to this file)
source = "warehouse"                     # a SQL source your code, or --source, provides
query = "SELECT DT, SECURITY_ID, RET_USD FROM SERVING.V_RET_USD"
columns = { date = "DT", instrument = "SECURITY_ID", value = "RET_USD" }   # standard = source column
constants = { field = "total_return_usd", source = "vendor" }             # one value for a column
# date_format = "%d/%m/%Y"               # how the source writes dates, when not YYYY-MM-DD (strptime)

[datasets.px_ret_usd]                    # the id tools use
table = "prices"
where = { field = "total_return_usd" }   # rows to keep
wide_by = "instrument"                   # one column per instrument
# units = "percent"                      # this dataset's return units, over the default above
# known_on = "2024-02-10"                # with an as_of column: the vintage known on that date
# quality = "quality/px_ret_usd.toml"    # saved quality rules, applied on every read

[datasets."weights_{book}"]              # one dataset per value: weights_gq, weights_lcc
each = { book = ["GQ", "LCC"] }          # {book} is the value: lower case in the id, as written elsewhere
table = "holdings"
where = { book = "{book}" }
wide_by = "instrument"
value = "weight"
```

A dataset's `quality` key names rules saved as Quant Toolbox `qf.Rules` TOML, such as a draft from the
`check_dataset` tool that you have read and edited. The mapped store applies them to the dataset it builds, on
every read; the source never changes, and the served dataset's context says how many cells they changed. A rules
file that cannot be read refuses the mapping, and a rule that fails on a read refuses that dataset, never serves it
unchecked. Semantic and lossy fixes run only when the file's `allow` names their class.

The standard tables are long: one row per key, such as one row per date and instrument. A wide file, one
column per instrument, is turned long first, for example with pandas:

```python
wide = pd.read_csv("nav.csv", index_col="date")
wide.reset_index().melt(id_vars="date", var_name="instrument", value_name="value").to_csv(
    "nav_long.csv", index=False
)
```

Each table's required columns must be mapped or given as constants: `securities` needs `instrument` and
`valid_from`; `prices` needs `instrument`, `date`,
`field`, `source`, and `value`; `returns` needs `entity`, `date`, `as_of`, and `value`; `holdings` needs
`book`, `instrument`, and `date`; `measures` needs `entity`, `date`, `measure`, `model`, `as_of`, and `value`;
`reference` needs `kind`, `name`, and `date`; `weights` needs `instrument` and `weight`. `as_of` is the date a
figure was known, so a restated figure can be told from the original; for a file that is never revised, give
one date for every row as a constant, such as the file's date. `quant_toolbox.data.model.TABLES` lists every
column.

A mistake is refused before anything is served, and the message names the table, the column, and the row or
key: an unknown table or setting, a required column left unmapped, a column the source lacks, or a row that fails
the table's checks. Extra source columns are ignored. A part whose dates are not YYYY-MM-DD names their form with
`date_format`, a `strptime` format such as `"%d/%m/%Y"`; a date that does not match it is refused with its row,
never guessed. Weights go in the `weights` table (`instrument` and `weight`, with `portfolio` and `date` when
there are several): serve them with `index = "instrument"` and `values = ["weight"]`, and pass the dataset to a
tool as `weights_ref` with `column = "weight"`. Before serving, check a mapping and look at what it serves:

```bash
export WAREHOUSE_URL="postgresql+psycopg://reader@db/warehouse"   # read from the environment, never printed
qaos mapping check mapping.toml --source warehouse=WAREHOUSE_URL
qaos mapping preview mapping.toml px_ret_usd --rows 5 --source warehouse=WAREHOUSE_URL
```

Both are read-only: engines open read-only where the driver allows it, `check` connects to each source and reads
every dataset, and `preview` prints at most 20 rows and 10 columns.

## Bring your own

- **Models:** the platform calls no model. Your client plans, or your own code does, with its
  vendor's tool loop over `tool_definitions` and `Platform.call`
  ([example](../examples/your-own-model/drive_tools.py)).
- **Data and documents:** pass them to tools as inputs or through your own data-access packages.
  Quant-Agent-OS never requires ownership of your databases, vector stores, or repositories.
- **Tools and MCP servers:** register your tools explicitly; expose them over MCP through
  `quant_agent_os.mcp`.

### MCP server

`qaos serve` serves the default toolsets over stdio, and `--toolsets` chooses others. It applies
`QUANT_AGENT_OS_GRANTED_PERMISSIONS` (read-only by default) and
`QUANT_AGENT_OS_PREAPPROVED_TOOLS` (and the server-wide `QUANT_AGENT_OS_PREAPPROVED_PERMISSIONS`). It
warns on stderr when a tool needs a permission that is not granted, or one that needs approval for every
call. For example, search with a hosted embedder needs `network` both granted and pre-approved for
`find_related_signals`, because MCP clients cannot approve calls.
It needs the `server` extra (`quant-agent-os[server]`); the development environment includes it.

Every call is recorded as a run in the home's `runs.db`. Change the file with `--runs PATH`, or
turn recording off with `--no-record`. List recent runs with `qaos runs`, and show one run's calls
and audit trail with `qaos runs RUN_ID`.

### Quant Research embeddings

| Variable | Default | Meaning |
| --- | --- | --- |
| `VOYAGE_API_KEY` | unset | Voyage AI key for `--embedder voyage`; a secret. Or `VOYAGE_API_KEY_FILE`, [see secrets from files](#secrets-from-files). |
| `OPENAI_API_KEY` | unset | OpenAI key for `--embedder openai`; a secret. Or `OPENAI_API_KEY_FILE`, [see secrets from files](#secrets-from-files). |
| `QUANT_AGENT_OS_EMBEDDING_TIMEOUT` | `30` | Seconds per embedding request (at most 300). |

Pick the model with `--embedding-model`, for example `voyage-4`, `voyage-4-large`, or
`text-embedding-3-large`. Ingest, search, and `qaos serve` must use the same embedder and model.

## Supported integrations

| Integration | Status |
| --- | --- |
| MCP over stdio (Claude Code, Claude Desktop, other MCP clients) | Supported; tested with the SDK's client over a real subprocess |
| Voyage AI embeddings (HTTPS) | Supported; tested against a simulated API; live check is opt-in |
| OpenAI embeddings (HTTPS) | Supported; tested against a simulated API; live check is opt-in |

Supported integrations are listed here as they are added. Anything not listed is not claimed to
work.

### Quant App Factory

`qaos app plan SPEC.toml` previews a project: the profile, the reasons, the dependencies,
and the exact files. pytemplate-uv renders the preview into a temporary directory, never the
target.

`qaos app create SPEC.toml` shows the same preview and asks you to confirm. Your
confirmation is the approval for that exact spec. It then creates the project and runs the
project's checks (`uv sync`, ruff, mypy, pytest).

Runs and approvals are recorded in the home's `runs.db` (`--runs PATH`). It
needs `uv`, and network access only for the generated project's `uv sync`.

An app spec is TOML:

```toml
name = "signal-tools"            # project slug
template = "agent-tool"          # agent-tool, quant-baseline, bundled, a registered name, or a path
profile = "agent-tool"           # bundled offers python and fastapi; quant-baseline quant-lab
description = "Signal tools for Quant-Agent-OS"
output_dir = "projects"          # existing parent directory, relative to this file
tool_name = "count_signals"      # agent-tool only
# quant_agent_os_source = "../quant-agent-os"   # agent-tool only; default: the git repository
# components = ["database"]      # python-cli: container; fastapi-service: database, worker,
#                                #   auth with auth-api-key or auth-oidc, container
```

A quant spec, or one for your own pack:

```toml
name = "momo-lab"
template = "quant-baseline"
profile = "quant-lab"
description = "Momentum research"
output_dir = "."
components = ["data-parquet"]    # optional: data-parquet, agent-tools

[answers]                        # the template's other questions
frequency = "daily"              # daily, weekly, or monthly
cost_bps = "3"                   # also max_horizon (IC decay)

# template = "../packs/my-pack"  # your own pytemplate-uv pack, relative to this file
# profile = "my-profile"
```

A spec always names `template` and `profile`. On the command line, `qaos app new` also takes the
shortcuts `agent-tool`, `quant-lab`, `python`, `library`, and `fastapi`, and writes both fields for you.

The research parameters themselves (signal, lookback, trade lag, quantiles, costs, rebalance
schedule, and delisting return) live in the generated project's `config.toml`, not in the spec:
they change from one run to the next, and every results file records the values it used.

## Factory settings

[Decision 0008](decisions/0008-factory-settings.md), backlog B-24. App Factory reuses these
settings in specs and in `qaos app new`. Secrets are stored only as environment-variable
names:

```toml
# factory.toml in the home
[identity]                 # falls back to git config
author = "Your Name"
email = "you@example.com"

[connections.research-pg]
kind = "postgres"
host = "db.internal"
port = 5432
database = "research"
user = "analyst"
schema = "prices"
read_only = true
password_env = "RESEARCH_PG_PASSWORD"   # the variable's name, never the password

[templates.firm-backtest]  # added by `qaos app template add`
source = "gh:firm/quant-packs"
ref = "v1.2.0"
commit = "<the commit v1.2.0 named when it was fetched>"
digest = "<SHA-256 of the fetched files>"
path = "<home>/packs/firm-backtest/v1.2.0"
```

Edit the file directly, or use `qaos app settings show|set|remove`, for example
`qaos app settings set connections.research-pg.password_env RESEARCH_PG_PASSWORD`.
Values that look like secrets are refused,
and so are unknown fields.

`[identity]` fills a spec's missing author, email, and license; missing ones fall back to
`git config`, then the template's own defaults.

### Templates

- **`qaos app template list`** shows every template as `pack/profile`, the name `qaos app new` takes, with
  each pack's version and where it came from.
- **`qaos app template fork quant-baseline/quant-lab DIR [--profile-id ID]`** copies a
  built-in profile into your own pack, checks it, and registers it under the directory's name
  (`--name` to choose).
- **`qaos app template check NAME_OR_DIR`** loads a pack and plans every profile with
  default answers. For a git pack, it first fails if the cached files no longer match the recorded digest.
- **`qaos app template add DIR --name NAME`** registers a local pack.
- **`qaos app template add gh:org/repo --name NAME --ref TAG`** fetches a git pack once,
  at that tag, into `packs/` beside `factory.toml`, so plans stay offline. It records the commit and a digest
  of the files. Add `--commit SHA --digest HASH`, as the pack's author or an index publishes them, to refuse a
  pack that differs: a tag can be moved, and these cannot. They are the values pytemplate-uv's
  `--template-commit` and `--template-digest` take.

A spec then says `template = "NAME"` with `profile = "..."`.

### Databases

The `data-database` component of `quant-research` loads prices with one
read-only query from PostgreSQL, SQLite, or DuckDB.
- **Naming a connection.** `connection = "research-pg"` in a spec adds the component and fills
  its answers from `factory.toml`, and the spec's own answers win.
  `qaos app new` offers saved connections, and offers to save a new one.
- **What the generated app reads.** It reads its credentials only from `DATABASE_URL` (a full
  URL, which wins) or `DATABASE_PASSWORD`, listed in its `.env.example`. Its
  `check-connection` command connects, then exits.
- **The factory's check.** `qaos app create --check-connection` runs that check after the
  project's own checks.
  - It passes only the variables the spec's settings reference, such as
    `DATABASE_PASSWORD = "env:RESEARCH_PG_PASSWORD"`.
  - It redacts their values from the output, including URL-encoded forms.
  - It runs only for projects from built-in templates, so your secret never reaches pack code
    you have not reviewed.
- **Retrying.** `qaos app check SPEC [--check-connection]` re-runs the checks of a
  project that already exists, with its own approval.
- **TLS.** PostgreSQL connections verify the server certificate (`db_sslmode`, default
  `verify-full`). Point `PGSSLROOTCERT` at your CA certificate, or add `sslrootcert=system` to
  `DATABASE_URL` for a publicly signed server. `disable` is for local development only.

### Guided specs

- **In the terminal:** `qaos app new [--template T] [--profile P] [-o spec.toml]` asks
  the template's own questions. It skips those that do not apply, and asks for secret
  settings as environment-variable names. It writes the spec, checks it, and offers to create
  the project.
- **From Claude:** `qaos serve --toolsets factory` serves `describe_template` and `check_spec` over
  stdio. Claude can then guide you to a ready spec and give you its TOML.
  You still create from the terminal, because MCP clients cannot approve `create_app` yet.

A server started by Claude Desktop does not see your shell's environment, so run
`qaos app create` from a terminal when a connection check needs those variables.

For Claude Desktop, `qaos connect claude-desktop --write` merges the server into Desktop's own config
file (macOS and Windows). It always writes `QUANT_AGENT_OS_HOME` as an absolute path, so the server
finds the same home without your shell, and it keeps a `.bak` copy of the previous file.
