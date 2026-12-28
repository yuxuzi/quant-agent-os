# Quant App Factory

**Quant App Factory** is the optional application-engineering product of Quant-Agent-OS, off by
default on the server. It turns a typed application spec into a scaffolded, checked, packaged Python project. It uses
[`pytemplate-uv`](https://pypi.org/project/pytemplate-uv/) 3.1 or later as a library (`pytemplate.api`),
behind the replaceable `ScaffoldProvider` port. Only one adapter module imports it.

```text
AppSpec (TOML) ─▶ ArchitecturePlanner ─▶ ScaffoldProvider.plan ─▶ operator approval
               ─▶ ScaffoldProvider.create ─▶ checks (uv sync, ruff, mypy, pytest) ─▶ FactoryReport
```

| `template` and `profile` | Built from | Depends on Quant-Agent-OS |
| --- | --- | --- |
| `agent-tool`, `agent-tool` | this package's template pack (`quant_app_factory/packs/agent-tool`): one typed tool, a registry, and `check_tool` contract tests | Yes, on purpose |
| `bundled`, `python` | pytemplate-uv's bundled `python` profile (`container`, `devcontainer`, `mcp`, `release`) | No |
| `bundled`, `library` | pytemplate-uv's bundled `library` profile: a typed package without a command line (`devcontainer`, `mcp`, `release`) | No |
| `bundled`, `fastapi` | pytemplate-uv's bundled `fastapi` profile (`database`, `worker`, `auth`, `devcontainer`, ...) | No |
| `quant-apps`, `alpha-research` | the `quant-apps` pack: signal evidence around the firm's signal (IC, quantile returns, optional winsorizing and z-scores), and a signal file | No |
| `quant-apps`, `strategy-backtest` | the `quant-apps` pack: signals or target weights to net returns, with purged walk-forward and the cost drag and break-even cost | No |
| `quant-apps`, `risk-monitor` | the `quant-apps` pack: positions to exposures, value at risk, stress (including twelve historical windows), and limit checks | No |
| `quant-apps`, `performance-report` | the `quant-apps` pack: returns to horizon tables, risk basics, tear sheets, Excel, and reconciliation; `books` in `config.toml` picks which columns are books | No |
| `quant-apps`, `fund-dashboard` | the `quant-apps` pack: one page for the books a team watches (status, stale books, drawdown stops, growth, drawdown, rolling Sharpe, exposures), rebuilt when its files change and served on 127.0.0.1 | No |
| `quant-baseline`, `quant-lab` | the `quant-baseline` pack: one project with `study` (IC, rank IC, spreads, decay), `backtest` (lagged trades, drift, rebalancing, costs, delistings), and `report` commands, sharing one `config.toml` | No (optional `agent-tools`) |
| `path/to/pack`, your profile | your own pack | Up to the pack |

On the command line, every template is `pack/profile`, such as `qaos app new quant-apps/risk-monitor my-risk`.
`qaos app template list` prints those names. A built-in profile's own name also works: `alpha-research`,
`strategy-backtest`, `risk-monitor`, `performance-report`, `fund-dashboard`, `agent-tool`, `quant-lab`, `python`, `library`, and `fastapi`.

The `release` component adds a PyPI trusted-publishing workflow for `v*` tags. To see which files of a
generated project changed since it was created, run `uvx pytemplate-uv status` in it; it never writes.

For tools an AI client calls, choose by where they run. `agent-tool` builds tools for a Quant-Agent-OS server,
behind its permissions, approvals, and audit. `python` with the `mcp` component builds a standalone MCP server
that does not depend on the platform.

## Where templates come from

| Source | Named | It changes when |
| --- | --- | --- |
| Built in: `quant-apps`, `quant-baseline`, `quant-data`, `quant-strategies`, `agent-tool`, and pytemplate-uv's `bundled` profiles | `quant-apps/risk-monitor` | You upgrade `quant-agent-os` |
| Your own pack: a fork of a built-in profile, or any pack directory | The name you registered | You edit it |
| A git pack, yours or someone else's | The name you registered | Never. It is fetched once at a tag and held to that commit and a digest of its files |

A generated project is a starting point, and it is yours from the first commit
([decision 0025](../decisions/0025-templates-are-starting-points.md)). No command upgrades it from a newer
template. Its `.pytemplate.toml` records the pack, the pack's version, and your answers. To take a later fix,
generate a fresh project from the newer template with those answers, and compare the two.

Read a pack you did not write before you use it. Rendering runs no pack code, but the generated project's
dependencies and tests run when you check it.

## Applications for each stage of a fund's work

The `quant-apps` pack has one application for each stage ([decision 0022](../decisions/0022-one-application-per-stage.md)).
Each works as generated and is meant to be changed:

```text
alpha-research ──▶ strategy-backtest ──▶ performance-report
 (scores.csv)       (returns.csv)         (tables, tear sheets, reconciliation)
                    (weights.csv) ──────▶ risk-monitor (exposures, stress, limits)
```

The stages exchange ordinary CSV files with a date column, so you can use one alone or replace any of them.
`fund-dashboard` sits beside them: it reads the same returns and weights files and shows them on one page that
`serve` rebuilds when a file changes. A firm adds a panel in `firm/panels.py`.

| Level | What you do | Where |
| --- | --- | --- |
| 1 | Set conventions and data | `config.toml` |
| 2 | Choose what appears, such as each audience's tear sheet | `config.toml` |
| 3 | Add your own signals, rules, sections, checks, and file formats | the project's `firm/` folder |
| 4 | Change anything else | Any file: you own the code, and its known-answer tests catch mistakes |

Each project's `AGENTS.md` gives a coding assistant the same rules. The `agent-tools` component writes `<package>/server.py`, an
`app` (a `FirmApp`) that serves the application's calculations to AI clients; `agent-tool/firm-server` generates
the firm's own server that lists such apps. The templates supply no alpha: momentum and reversal are textbook
examples, and a firm's named signal is tested for look-ahead before each run.

A quant-lab project has bias tests (no look-ahead, a real trade lag, costs that only cost) and a
`LIMITATIONS.md`. Optional components are `data-parquet`, `data-database` (PostgreSQL, SQLite, or DuckDB,
read-only, with a `check-connection` command), and `agent-tools`. A spec can name a connection saved in
`factory.toml` (`connection = "research-pg"`).

## Start a firm's hub

One command creates a firm's quant hub that runs on its first day: a SQL warehouse reader (with a demo warehouse),
example strategies, backtests, a portfolio, the server, tests, and tutorials for analysts, developers, and
deployment, in one repository with one lock file and one quant-agent-os pin.

```bash
uv run qaos hub new quant-hub --prefix qh     # asks once; --yes in scripts
cd quant-hub
uv run qh demo                                # a demo warehouse (SQLite), so everything runs before yours is connected
uv run qh backtest all                        # every strategy of the store, summarised
```

| Path | What it holds |
| --- | --- |
| `config/warehouse.toml` | the warehouse's datasets: the SQL of each and its shape (closes, instruments, holidays, a carry series, the cash rate); point it at the firm's tables |
| `config/portfolios/` | one TOML file per portfolio: store names and weights |
| `<prefix>/core/` | the warehouse reader: returns, plus `listed` and `closed` built from the instrument master and the holiday calendar, never from a missing price; the demo |
| `<prefix>/strategies/` | the store (`store.py`) and two example families, `trend/` (prices) and `carry/` (a warehouse series through a builder) |
| `<prefix>/sim/` | backtests, decisions explained, portfolios through `run_portfolio`, and the hub's command |
| `server/` | the one server, serving the store through `strategy_store`; its own project and Dockerfile |
| `reference/`, `tests/` | legacy outputs for parity; the contract, its worked bars, known answers, parity, the warehouse, the import rule |
| `docs/` | `analyst.md`, `developer.md`, `deploy.md`, the timing and accounting contract, and the findings |

The hub's command, `uv run <prefix> ...`: `demo`, `data` (what the warehouse holds and any gap a backtest would
refuse), `list`, `backtest NAME|all [--start --end --rebalance --cost-bps --save]`, `debug NAME DATE [--pdb]` (what
the rule saw and decided at a date; `--pdb` stops just before the rule runs), `contract`, `portfolio NAME`, and
`publish` (the datasets the server reads). The tests run on the demo, or on a test snapshot of the firm's warehouse
named by `<PREFIX>_TEST_WAREHOUSE_URL`.

Keeping the hub:

| Command | What it does |
| --- | --- |
| `qaos hub add data-quality` | inside the hub: generates `<prefix>-data` and joins it to the workspace (also `performance-report`, `risk-monitor`, or `TEMPLATE/PROFILE`) |
| `qaos hub check` | `uv sync`, ruff, the format check, mypy, and pytest in the hub and each member, with a summary |
| `qaos hub qualify v1.3.2` | installs the release in a clean home, generates a hub and a joined project, checks them untouched, and writes a manifest; it takes several minutes and prints a line per step |
| `qaos hub upgrade v1.3.2` | moves the hub's one pin, relocks, and runs every check; it never rewrites the hub's files, so a release that changes the template lists the files to migrate in its changelog's "For firms" section |

The import rule is in `AGENTS.md`: `<prefix>.core` imports only Quant Toolbox, Quant Strategies, numpy, pandas,
SQLAlchemy's types, and the standard library; a strategies family imports the core and no other family; nothing
imports the simulation (outside it) or the server. One test, `tests/test_import_rules.py`, checks all of it.
`qaos app new agent-tool/firm-hub NAME --defaults` still creates the same hub.

**Joining the hub.** Run `qaos app new` with the hub (or a folder inside it) as the parent directory, and the new
project can join: its path is added to the workspace `members`, and its own `quant-agent-os` and `quant-toolbox` sources are removed, so the
root's are the only pin (the hub's root carries both, from the same release). Joining is opt-in. At a terminal, `qaos app new` shows the exact change to both
`pyproject.toml` files and asks `Join the hub? [y/N]` (the default is No). In a script it never asks: pass
`--join-hub` to join, or `--no-join-hub` to stay standalone, which is also what happens without either flag (a note
says how to join). `--join-hub` outside a hub is an error. Every other setting, source, member, and comment is kept
(a hub made before 1.3.0 has no root `quant-toolbox` source; joining adds one, derived from its `quant-agent-os` source, and shows it in the diff, or refuses if that source is neither git nor path), and the files are
written by temp file and replace, the project first and the hub last. If the hub's write fails, the project's change is
put back, so both files stay as they were. Joining a project already in the hub changes nothing.

`.env.example` names the warehouse URL variable; a URL is never written to a file. The tests run offline on SQLite.

The hub's lifecycle is `uv sync` (it installs the hub, the server, and the dev tools), `uv run ruff check .`,
`uv run ruff format --check .`, `uv run mypy`, and `uv run pytest`, from the root. It is the firm's code from its
first commit, as every generated project is ([decision 0044](../decisions/0044-what-a-firm-owns.md)). The profile is
experimental.

## A data-quality project and a strategy store

Two packs make one project each, beside the stage applications. Both are experimental and pin the Quant Toolbox
release that generated them.

```bash
uv run qaos app new data-quality desk-data --defaults        # template quant-data, profile data-quality
uv run qaos app new strategy-store desk-strategies --defaults  # template quant-strategies, profile strategy-store
```

- **`quant-data/data-quality`** keeps each delivery a firm receives as a read-only original, fixes a copy into
  numbered versions with a recorded plan of every change, checks the current version against rules saved in
  TOML ([decision 0040](../decisions/0040-quality-rules-in-toml.md)), and writes an HTML report and a JSON summary
  a scheduler can act on (`run`, the nightly job). A version is current only after `promote`. The `compare`
  component, on by default, compares a firm's file with a vendor's and names the causes of each difference.
  Notebooks are in an optional dependency group.
- **`quant-strategies/strategy-store`** (2.0.0) holds a firm's strategies on Quant Strategies' protocol
  ([decisions 0043](../decisions/0043-a-strategy-protocol.md) and [0044](../decisions/0044-what-a-firm-owns.md)): each a module with a `STRATEGY` (a rule from the
  history up to a bar to target weights, with its name, version, parameters, limits, and convention), listed by
  hand in the `Store` in `store.py`, checked by `test_contract.py` through `assert_strategy_contract`, and written up in
  `STRATEGIES.md` by `strategies card`. It ships equal weight, inverse volatility, and momentum from Quant
  Strategies, and minimum variance and risk parity, whose scipy dependency stays in the project. A limit breach is
  refused by bar and asset, never clipped. The `serve` component's `server.py` is three lines, `app = strategy_store(STORE)`, serving
  `list_strategies`, `strategy_weights`, and `strategy_backtest`; results are research, not orders. The walk-forward
  run, the refusals, and the summaries are the platform's, so a fix arrives with an upgrade. A store depends on
  `quant-agent-os`.
  [Analytics tutorial 8](../tutorials/analytics/8-a-strategy-store.md) walks through one.

## Formulas come from Quant Toolbox

A generated project holds its business logic: its settings, its `firm/` code, its commands, the order in
which it runs things, and its report sections. Its formulas, tables, reports, charts, and run records come
from [Quant Toolbox](quant-toolbox.md), the library Quant Analytics uses too
([decision 0026](../decisions/0026-quant-toolbox.md)). Its `pyproject.toml` depends on
`quant-toolbox[charts]` (performance-report adds `excel`) from the release that generated it
([decision 0027](../decisions/0027-quant-toolbox-package.md)):

```toml
[tool.uv.sources]
quant-toolbox = { git = "https://github.com/yuxuzi/quant-agent-os", rev = "v1.3.2", subdirectory = "packages/quant-toolbox" }
```

So its numbers change only when you move that tag. To take a later fix to a formula or a report, edit `rev`,
then run `uv sync` and the project's tests. A fix to the application's own code still arrives the way
[above](#where-templates-come-from) says: compare with a fresh project. The project installs only the MIT
toolbox, and `quant-agent-os` only with `agent-tools`. Charts are static SVG; set
`charts = "interactive"` in `config.toml` and run `uv add "quant-toolbox[charts,interactive]"` for plotly charts.

To use another definition of a figure, add a separately named one in the project, so that both keep theirs.

What moved to the toolbox, measured in lines of each template's package and tests (Python and Jinja files,
0.4.0 against 0.5.0):

| Application | Package | Tests |
| --- | --- | --- |
| alpha-research | 1,609 to 643 | 551 to 372 |
| strategy-backtest | 2,067 to 969 | 958 to 509 |
| risk-monitor | 1,876 to 1,039 | 447 to 275 |
| performance-report | 2,075 to 954 | 785 to 343 |
| quant-lab | 2,092 to 1,154 | 1,334 to 710 |

The tests that left check the toolbox, in `packages/quant-toolbox/tests`; a project keeps the tests of its own code.

## Use

```bash
uv run qaos app new performance-report my-report --defaults   # one command: spec, project, checks
uv run qaos app new quant-lab my-lab --defaults   # or the all-in-one research sample
uv run qaos app new                # answer the template's questions; writes a ready spec
uv run qaos app plan app.toml      # writes nothing; --verbose lists every file
uv run qaos app create app.toml    # asks; your yes is the recorded, single-use approval
uv run qaos app check app.toml     # re-run an existing project's checks
uv run qaos app settings set identity.author "Jane Analyst"   # ~/.quant-agent-os/factory.toml
uv run qaos serve --toolsets factory          # describe_template, check_spec for Claude
uv run qaos app template fork quant-baseline/quant-lab packs/mine   # make it yours
uv run qaos app template list                     # every template, as pack/profile
uv run qaos app template add gh:org/packs --name firm --ref v1.0.0 --commit SHA --digest HASH
```

By default a project installs Quant Toolbox from the release that generated it, from GitHub. A firm
installing from its own mirror, or testing a candidate, passes `--source` (the same forms as
`quant_agent_os_source` in the spec: a git+https URL with an `@tag`, or a local path):

```bash
uv run qaos app new performance-report my-report --defaults --source ../quant-agent-os
uv run qaos app new performance-report my-report --defaults --source git+https://mirror.example.com/fund/quant-agent-os@v1.3.2
```

A template that installs no quant-agent-os refuses `--source`, rather than ignoring it.

A small spec, which `app plan` previews and `app create` builds:

```bash
cat > signal-tools.toml <<'TOML'
name = "signal-tools"
template = "agent-tool"      # or quant-baseline, bundled (python, fastapi), or a pack path
profile = "agent-tool"
description = "Signal tools for Quant-Agent-OS"
output_dir = "."
tool_name = "count_signals"
TOML
uv run qaos app plan signal-tools.toml
uv run qaos app create signal-tools.toml
```

Secrets never go in a spec or `factory.toml`. Use `env:NAME` in a spec's `[settings]`, and
`password_env` or `url_env` for a connection.

## A quant project from your own data

This section goes from saved settings to a study, a backtest, and a report on prices in a
database, all in one project, then makes the template your own. It was run end to end on
2026-11-01; the outputs shown are from that run. The prices were 500 weekdays of random walks
for 20 assets in a SQLite file (`date` as ISO text, then `asset` and `price`), so finding no
edge is the expected result.

**1. Save who you are and where your prices live** (in `~/.quant-agent-os/factory.toml`,
never secrets):

```bash
uv run qaos app settings set identity.author "Jane Analyst"
uv run qaos app settings set connections.local-prices.kind sqlite
uv run qaos app settings set connections.local-prices.database "$PWD/prices.db"
```

For PostgreSQL, also set `host`, `port`, `user`, and `schema`. Set `password_env` to the
*name* of the environment variable that holds the password, never the password itself.

For a first look, `uv run qaos app new quant-lab my-lab --defaults` takes every
default and creates the project after one confirmation (`--yes` skips it in scripts). Steps 2
and 3 do the same with your own answers.

**2. Answer the template's questions.** `new` offers saved connections and skips questions
that do not apply:

```bash
uv run qaos app new --template quant-baseline -o lab.toml
```

```text
Profile: quant-lab (One project for signal research: ...)
Ready: 34 files.
```

```toml
name = "rev-lab"
template = "quant-baseline"
profile = "quant-lab"
connection = "local-prices"
description = "Reversal research on local prices"
output_dir = "/Users/you/work"
components = ["data-database"]
```

**3. Create it, and check the connection.** Your yes is the recorded approval:

```bash
uv run qaos app create lab.toml --check-connection
```

```text
  ok  uv sync
  ok  uv run ruff check .
  ok  uv run ruff format --check .
  ok  uv run mypy rev_lab tests
  ok  uv run pytest
  ok  uv run rev-lab check-connection
```

**4. Set the research parameters** in the project's `config.toml`. Every run reads it, and
flags such as `--lag 0` override it for one run. With the database component, `data` already
names the database:

```toml
data = "database"
signal = "reversal"
lookback = 5
lag = 1          # bars from the signal's close to the trade, shared by study and backtest
cost_bps = 2
rebalance_every = 21
```

**5. Study, backtest, and report** the database prices:

```bash
cd rev-lab
uv run rev-lab study          # Mean rank IC -0.0161 (Newey-West t -1.58) over 500 bars.
uv run rev-lab backtest       # Net Sharpe 0.90, ...
uv run rev-lab walk-forward   # out-of-sample only
uv run rev-lab report         # renders the latest run
```

Each run writes its own folder, such as `results/20261101T134801Z-backtest-reversal/`. It
holds `results.json`, with the metrics, parameters, a SHA-256 fingerprint of the prices, and
the code version, and `config.toml`, the exact parameters. `--config` pointing at that file
repeats the run, and no run overwrites another.

The study finds no signal, as expected. It scores the return from the trade bar, one bar after
the signal, which is what the backtest can earn. The report:

```text
# reversal (lookback 5) long-short backtest
- Period: 2023-01-02 to 2024-11-29 (500 bars, 20 assets)
- Data fingerprint: sha256:...
- Code version: 0.1.0
- Parameters: cost_bps = 2, delisting_return = -0.3, lag = 1, lookback = 5, rebalance_every = 21, signal = reversal
| average turnover | 3.14% |
| forced exits | 0 |
| max drawdown | -2.79% |
| sharpe ratio | 0.8973 |
## Interpretation
_Not written yet. Nothing above this section is interpretation._
```

A Sharpe ratio of 0.9 over two years is within noise: its standard error is about 0.7. The
book rebalances monthly, so turnover is about a tenth of a daily book's.

**6. Make the template yours.** Fork it, edit it (by hand or with an AI assistant), and use
it by name:

```bash
uv run qaos app template fork quant-baseline/quant-lab packs/desk-research --profile-id desk
#   ok  desk (26 files)
#   Registered template 'desk-research': use template = "desk-research" in a spec.
uv run qaos app template check desk-research   # after each edit
```

Each part of the pack has one job:
- **`questions.yml`:** add a question there and list it in `desk/profile.toml`.
- **`template/`:** add or edit files there, and use answers as `{{ name }}`.
- **`components/`:** add a component there.
- **`pytemplate-pack.toml`:** the pack's name, version, and optional `categories`. A category must be one of
  pytemplate-uv's seven (`cli`, `library`, `web`, `worker`, `data`, `ai`, `quant`); any other is refused, with
  that list, when the pack is read. A fork has none until you add them.

`qaos app template add gh:your-org/quant-packs --name firm --ref v1.0.0` registers a pack
from git, fetched once and cached locally, so plans stay offline. It prints and records the commit and a digest
of the files. Give those to colleagues: with `--commit` and `--digest`, their `template add` refuses anything
else, even if the tag is moved.

## Legacy code as tools

`qaos legacy` turns a fund's existing Python into a draft of tools, on the developer's machine
([decision 0029](../decisions/0029-legacy-conversion-is-a-local-draft.md)). The draft is a first version for a
developer to run, debug, and finish, most likely with a coding agent and the `quant-legacy` skill. It will not
work first time on real code. It says what it could not decide, and its own test says when it works.

```bash
uv run qaos legacy scan src/firm_quant                        # a table: kind and reasons per callable
uv run qaos legacy scan src/firm_quant --json                 # the same, for machines
uv run qaos legacy scan src/firm_quant --write legacy.toml    # an inventory to edit
uv run qaos legacy wrap legacy.toml --out legacy_tools        # the draft; never overwrites without --force
uv run qaos legacy check legacy_tools                         # one round: what changed, and what is next
```

**Scan** reads the code with `ast` and never imports it, so code that needs the fund's database still scans.
For each public function and method it records the signature, which parameters and returns are typed, the
docstring, and what the body does: pandas or NumPy data, module settings, environment variables, a database,
files read or written, printing, network calls, programs run, state kept between calls, and a class's state,
slow set-up, and caches. A private helper's behaviour counts for its callers, and a function in a private
module counts when a public module imports it. Each callable gets a kind:

| Kind | When | The draft |
| --- | --- | --- |
| `expose` | Typed, documented, pure, with types `FirmApp.expose` accepts | `app.expose(function, ...)` in `server.py` |
| `facade` | Untyped or undocumented, reads settings, prints, touches files or a database, or is a method of a class without costly state | A thin typed function in `facades.py` that calls the legacy code unchanged |
| `service` | Keeps state between calls, starts slowly, or caches | `service/app.py`, a FastAPI app that builds the object once and answers read-only POST requests, and a typed stub per endpoint in `stubs.py`, registered with `FirmApp.call_service` |

**The inventory** (`legacy.toml`) has one `[[entry]]` per callable, with the scan's reasons as comments above
it. The developer sets `kind`, `include`, `name`, `data` (parameters that take a dataset reference, `"series"`
or `"frame"`), `permissions`, and `convention`. Entry points (`main`, or code that starts a server or waits
for input) start with `include = false`. `wrap` scans the code again, so the draft follows the code as
it is now.

**Wrap** writes a package: `facades.py`, `server.py` (a `build_app` that names every tool), `service/app.py` and
`stubs.py` when there are services, `conftest.py` (puts the legacy package on the path until it is installed),
and `test_tools.py`. Its modules import each other relatively, so a firm's server beside the folder imports
`legacy_tools.server` with no change to `sys.path`; the folder's name must be one Python can import. The test
runs `check_tool` on each tool with an example call over made-up sample data, one test per tool, and fails
while any `TODO(...)` is left in the draft. The generated code passes `ruff check` with ruff's default
settings; under another line length, `ruff check --fix` re-sorts the imports.
- **TODOs say what to decide**: `TODO(type)` for a guessed hint, `TODO(data)` for a guessed series or frame,
  `TODO(unit)` and `TODO(convention)` for what a number means, `TODO(config)` for module settings and
  constructor arguments, `TODO(doc)` for a missing description, and `TODO(review)` for permissions, files,
  databases, module caches, thread safety, and tables returned whole.
- **Outputs stay small.** Legacy code that returns a whole dates-by-names table gets a facade that takes
  `as_of` and returns that date's row, the last by default, since a long panel is over the 100 KB output
  limit. A module-level memo cache, or a connection opened once, makes a facade with a note on freshness,
  not a service.
- **Permissions follow the code.** A function that writes files is drafted with `write_local_data`, one that
  calls out with `network`, one that runs programs with `execute_code`, and a service that changes anything
  with `external_action`. Declared permissions are checked, not sandboxed: review them, and add any the scan
  missed.
- **Facades stay thin.** They add hints, a docstring, data by reference, prints sent to stderr (stdout carries
  the MCP protocol over stdio), and JSON-ready results, with missing values as null. Business logic stays in
  the legacy code.

**What to expect.** On the converter's test fixture, a typed function, an untyped pandas signal that reads a
module `CONFIG` and prints, a panel signal and a lookup that read through a module cache, a CSV writer, and a
risk model with a slow start and a cache, `wrap` drafts seven tools and every generated tool test passes
as written, the service called over loopback; 45 TODOs are left to decide. Real code will need more: the scan misses what only running would show, such as a method called
on an object passed in, or a library it does not know. A rescan rewrites the inventory, so write it to another
file to keep your edits.

**The loop** that finishes a draft ([decision 0042](../decisions/0042-a-loop-for-legacy-conversion.md)) keeps its
state in the draft's `.qaos-legacy/` folder. A coding agent runs it with the `quant-legacy` skill; the developer
makes the decisions.

```bash
uv run qaos legacy check legacy_tools            # run the test once; print what changed and Next:
uv run qaos legacy status legacy_tools --json    # the same from the saved state, without running
uv run qaos legacy questions legacy_tools        # the developer's open decisions, by id
uv run qaos legacy approve legacy_tools ID       # the developer's answer; only at a terminal
uv run qaos legacy restore legacy_tools 2        # bring back a checkpoint (the current draft is kept first)
```

- **One round, a few lines.** `check` names each failing tool with the one line that says why (an internal
  error's exception first), what was fixed or broke since the last round, and one next step; the whole output
  goes to `.qaos-legacy/rounds/N.log`. On the fixture, its output is under a fifth of pytest's.
- **Checkpoints and stalls.** A round better than all before it (fewer tools failing, then fewer TODOs) keeps a
  copy of the draft. Three rounds with the same failures is a stall: stop and ask, or restore.
- **Decisions are the developer's.** `TODO(convention)`, `TODO(unit)`, `TODO(config)`, and `TODO(review)` are
  questions. `approve` refuses any caller that is not a terminal, so an agent asks and the developer answers.
  An approved answer still in the code as a TODO is "to apply"; such a TODO deleted without an approval keeps
  the loop open.
- **Done** is `Next: Done`: every tool passes and every decision is made. `check` exits 2 while a tool fails.

## From Python

From Python, `plan_app` is read-only: pytemplate-uv renders its file preview into a
temporary directory. `create_app` declares `write_local_data`,
`execute_code`, and `network`, so each call waits for an operator approval:

```python
from quant_agent_os.sdk import Platform
from quant_agent_os.tools import READ_ONLY, PermissionPolicy
from quant_app_factory import AppFactory, PytemplateUvScaffolder, factory_tools
from quant_app_factory.tools import CREATE_PERMISSIONS

policy = PermissionPolicy(granted=READ_ONLY | CREATE_PERMISSIONS)
with Platform(factory_tools(AppFactory(PytemplateUvScaffolder())), policy=policy) as platform:
    waiting = platform.call("create_app", spec={...})  # status "approval_required"
    platform.approve(waiting.run_id)  # the operator says yes
    (created,) = platform.resume(waiting.run_id)  # runs once, in the same run
```

The design is in [architecture.md](../architecture.md#quant-app-factory).
