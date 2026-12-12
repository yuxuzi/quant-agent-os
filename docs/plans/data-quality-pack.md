# A pack for a firm's data-quality project: check, fix, compare, report

**Purpose:** give a firm a working data-quality project in one command, built on Quant Toolbox's
checks, fixes, saved rules, and comparison, and theirs to change. A data scientist starts in a
notebook, saves what they decided as rules, and the same project runs the rules every night from
the command line. It writes an HTML report a person can read and a JSON summary a scheduler can
act on. Every step has unit tests, which run on sample data shipped with the project. One `uv sync`
installs everything a data scientist needs to explore and profile data: Quant Toolbox with its
data extras, pandas, Parquet, Excel, interactive charts, pandera, and Jupyter.

This is a proposal for the owner to decide on. It follows the packs' rules: templates are starting
points the firm owns ([decision 0025](../decisions/0025-templates-are-starting-points.md)), a
generated project carries no copy of Quant Toolbox, and it passes its own lifecycle (sync, ruff,
format, strict mypy, pytest) on every supported Python. It depends on the [pandas quality
plan](quant-toolbox-quality-frame.md) (`qf.check`, `qf.fix`, `qf.Rules`, `qf.run`), on 1.1 step 2b's
features, and on [the comparison plan](quant-toolbox-compare.md) for its `compare` component.

Status (2026-12-12): proposed.

## Why a pack, and not a command inside Quant Toolbox

Quant Toolbox already has `python -m quant_toolbox.cleaning` (check a raw file, fix it into a
versions folder, list the versions). That is a general tool; it knows nothing of a firm's sources.
What a firm needs on top is a set of choices it will edit:

- which files or tables it receives, and in what shape;
- its own checks, such as "every bond has a rating", registered by name;
- its tolerances, per vendor, and the vendors it compares;
- where fixed data goes, and who reads the report.

Those choices are code and configuration the firm owns, so they belong in a generated project,
not in the toolbox. The toolbox keeps the computation. The project keeps the decisions, the tests
that pin them, and the commands that run them.

## The project a user gets

```
acme-data-quality/
  README.md  AGENTS.md  CLAUDE.md  LIMITATIONS.md
  config.toml                 # the sources, their shapes, and the comparison pairs
  rules/<source>.toml         # one saved qf.Rules per source (checks, options, severities, fixes)
  data/                       # every version of every source (git-ignored, but data/sample/)
    sample/                   # synthetic files with planted habits, committed; the tests use them
    <source>/
      current.json            # the version downstream code reads, and who set it when
      <delivery>/             # one file as it arrived (a date, or a name the user gives)
        versions.json         # the index: number, parent, fingerprint, note, author, rules
        original.csv          # version 0, read-only, byte for byte as received
        v1.csv  v1.changes.csv  v1.plan.json
        v2.csv  ...
  reports/                    # HTML and JSON outputs (git-ignored)
  notebooks/
    01_explore.py             # percent-format notebooks ("# %%"), which open as notebooks in
    02_fix_and_save_rules.py  # VS Code, PyCharm, and Jupyter with jupytext, and run as scripts
    03_compare_sources.py     # (with the compare component)
  acme_data_quality/
    config.py                 # the typed config; an unknown key is refused by name
    sources.py                # read one source: raw text fixes, shape to wide, dates
    checks.py                 # the firm's own checks, registered by name (explicit, no discovery)
    pipeline.py               # check, fix, compare, run: plain functions the CLI and tests call
    reports.py                # HTML and JSON reports through quant_toolbox.report
    notebook.py               # writes a .ipynb from a percent notebook, with the standard library
    cli.py                    # the commands below
  tests/
    test_config.py  test_sources.py  test_checks.py  test_rules.py  test_pipeline.py
    test_reports.py  test_cli.py  test_notebooks.py  test_compare.py
```

### Installed with the project

The project depends on Quant Toolbox; it never copies it. `uv sync` installs it, so it is in the
project's environment from the first command, along with everything around it:

| What | From | Why |
| --- | --- | --- |
| `quant-toolbox[pandas,charts,interactive,excel,pandera]`, pinned `==` to the qaos release that generated the project | the project's dependencies | `qf` (explore, check, fix, rules, compare), static and interactive charts, workbooks, and a firm's pandera schemas |
| `pyarrow` | the project's dependencies | Parquet files, the usual vendor format, and pandas' fast CSV reader |
| `jupyterlab`, `ipykernel`, `jupytext` | a `notebook` dependency group that `uv sync` installs by default (`[tool.uv] default-groups = ["dev", "notebook"]`) | `uv run jupyter lab` opens the notebooks, with the percent scripts read as notebooks through jupytext |
| `pytest`, `ruff`, `mypy` | the `dev` group | the project's own lifecycle |
| `sqlalchemy` | the `data-database` component only | one read-only query |

The pin follows decision 0039: Quant Toolbox's version is the qaos version that generated the
project, so the project's tests and its notebooks run against the toolbox they were written for.
Upgrading is a one-line change and a test run. `uv sync --no-group notebook` leaves Jupyter out,
for a scheduler's machine.

### config.toml

```toml
[project]
frequency = "daily"            # the default; a source may override it
reports = "reports"
data = "data"
keep = 10                      # versions kept per delivery by `prune`; the original always stays
promote = "never"              # or "clean": `run` makes a fixed version with no error current

[[source]]
name = "prices_bbg"
inbox = "/shared/vendors/bbg/close_*.csv"   # where deliveries land; read, never written
shape = "auto"                 # auto | wide | long; long names its columns below
kind = "prices"                # returns | prices | weights
rules = "rules/prices_bbg.toml"

[[source]]
name = "prices_ref"
inbox = "/shared/vendors/refinitiv/close_*.csv"
shape = "long"
date = "date"
id = "ric"
value = "close"
percent_text = false
rules = "rules/prices_ref.toml"

[[compare]]                    # with the compare component
left = "prices_bbg"
right = "prices_ref"
ids = { "AAPL US Equity" = "AAPL.O" }
dates = "exact"
atol = 1e-6
rtol = 1e-4
```

`config.py` reads it with `quant_toolbox.data.load_config` into frozen dataclasses. An unknown
key, an inbox that matches no file, or a comparison naming no source is refused with the line to change.

### The data folder: every version, nothing overwritten

`data/` holds every version of every source the project has seen. It is built on
`quant_toolbox.cleaning.Versions`, which already keeps an original read-only, writes each fixed
version beside it with its plan and its change list, fingerprints each one, and locks a commit so
two runs never write the same number. The project adds three things around it:

- **Deliveries.** `Versions` holds one original per folder. A source that arrives every day gets a
  folder per delivery, `data/<source>/<delivery>/`, named by the file's date or by
  `--as DELIVERY`. Ingesting the same bytes twice is a no-op (the fingerprint matches); a
  different file under a delivery that exists is refused.
- **What each version was made with.** Besides `Versions`' number, parent, fingerprint, note,
  and author, each version records the rules file's sha256, the Quant Toolbox version, and the
  command that made it. Any version can then be explained and remade.
- **A current pointer.** `data/<source>/current.json` names the delivery and version that
  downstream code and `run` read, and who set it when. Nothing reads "the latest file in a
  folder". `fix` makes a new version but does not make it current unless `--promote` says so,
  or `config.toml`'s `promote = "clean"` lets `run` promote a version with no error finding.
  It is a JSON file, not a symbolic link, so it works on Windows.

Versions are compared with the same tool as vendors: `diff SOURCE A B` runs `qf.compare` on two
versions and shows the cells a fix changed, alongside the change list that `Versions` recorded.
A rollback is `promote` to an earlier version. Nothing is deleted except by `prune`, which keeps
the original, the current version, and the last `keep` versions of each delivery, and lists what
it would remove before `--yes`.

Versions are CSV text today, as `Versions` writes them. Parquet versions for large sources are a
later step and a change in Quant Toolbox, not in the project. `data/` is git-ignored except
`data/sample/`: data stays out of the repository, and its history is the index files.

### Reading a source: two stages, both existing

1. **Raw text**, before parsing: title lines above the header, a `Total` row, percent text and
   accounting parentheses, Excel serial dates. These are what the census's administrators write.
   `sources.py` uses `quant_toolbox.cleaning` and `load_csv(..., percent_text=True)` where they
   cover a habit, and says so by name where they do not.
2. **The frame**: `qf.shape` and `qf.to_wide` give dates by ids, and the source's `rules` file runs
   on it.

Each stage records what it did, so the report can say "converted from long; 1 summary row
dropped; percent text read as fractions".

### Commands

The entry point is the project's own name (here `acme-dq`). Exit codes follow
`python -m quant_toolbox.cleaning`'s: 0 clean, 1 a finding at error severity, 2 refused (bad
config, unreadable file). A scheduler can then act on the code alone.

| Command | Does | Writes |
| --- | --- | --- |
| `sources` | Lists each source: shape found, rows, columns, first and last date, frequency | nothing |
| `explore SOURCE` | `qf.explore`: describe, missing by date, repeats, frequency | `--html` optional |
| `check SOURCE` | Runs the source's rules' checks; prints the report (overview, head and tail, findings) | `--html`, `--json` |
| `ingest SOURCE [FILE]` | Keeps a delivered file as version 0 of a new delivery (`--as DELIVERY`), read-only; with no file, every file in the source's `inbox` not yet ingested; the same bytes again is a no-op | `data/<source>/<delivery>/original.*` |
| `fix SOURCE` | Runs the rules' fixes on the current version (or `--version N`); `--dry-run` prints the change list only; a lossy fix needs `--allow lossy` as well as the rules' `allow`; `--promote` makes the result current | the next version, its change list, and its record |
| `promote SOURCE N` | Makes version N (of `--delivery`, default the latest) current; a rollback is a promote to an earlier one | `current.json` |
| `diff SOURCE A B` | `qf.compare` between two versions, with the recorded change list beside it | `--html` optional |
| `prune SOURCE` | Lists the versions beyond `keep`, then removes them with `--yes`; never the original or the current one | deletes files |
| `rules init SOURCE` | Writes a starter rules file: every check that fires on the data, with the fix that answers it commented out | `rules/<source>.toml` (refuses to overwrite without `--force`) |
| `rules show SOURCE` | Prints the rules as the run will read them | nothing |
| `compare LEFT RIGHT` | `qf.compare` with the pair's settings; `--normalize` applies the causes found | `--html`, `--json` |
| `history SOURCE` | Every delivery and version: number, parent, note, author, changes, rules, and which is current | nothing |
| `run` | Every source's check, then every pair's comparison; the nightly job | `reports/index.html` with one page per source and pair, and `reports/summary.json` |
| `notebook [NAME]` | Writes `notebooks/<name>.ipynb` from the percent notebook (all with no name) | `.ipynb` files |
| `sample` | Rebuilds `data/sample/` from its seed | sample files |

An original is never written to after `ingest`, and no version is overwritten. Commands that
only read never write anything.

### The HTML report

One self-contained page per source and per comparison, plus an index. It uses
`quant_toolbox.report`, so there is no CDN and no JavaScript library to fetch.

- **Index**: one row per source and pair: status (clean, warnings, errors), counts, the worst
  finding, and links. Above it, the run's time, the rules files, and the project version.
- **Source page**: the reading steps; the overview line; the first and last rows with flagged
  cells coloured (the same view as a `qf.check` report); the findings, worst first; and, after a
  fix, the change list and the new version's path.
- **Comparison page**: structure (only-left, only-right, overlap); the causes found and the share
  each explains; the columns ranked by breaks; the first breaks; the aligned head and tail with
  breaking cells coloured.

`summary.json` holds the same counts and statuses with no data values, so it is safe to send to a
chat channel or a ticket through `quant_toolbox.notify`.

### Notebooks

Notebooks are percent-format scripts (`# %%` cells), as the toolbox's tutorial chapters are.
Three reasons:

- they diff and review like code;
- `tests/test_notebooks.py` runs each one on the sample data, so a notebook never rots;
- VS Code and PyCharm open them as notebooks.

`uv run jupyter lab` opens them directly, through jupytext in the default `notebook` group.
`notebook.py` also writes a real `.ipynb` (nbformat 4, plain JSON, with the standard library) from
each, for anyone who wants Jupyter's own file, so the command works even without the `notebook`
group.

| Notebook | Cells |
| --- | --- |
| `01_explore` | Load a source through `sources.read`; `qf.explore`; `qf.check` with all checks; `report.style(frame)`; slice the flagged rows |
| `02_fix_and_save_rules` | Try a fix with `qf.fix(..., on=report)`; read `changes`; build `qf.Rules`; `to_toml`; prove `qf.run` gives the same frame; then `acme-dq check` from a cell |
| `03_compare_sources` | Two sources; `qf.shape`; `qf.compare`; `c.causes`; `c.breaks`; `normalize=True`; save the pair's settings in `config.toml` |

### The firm's own checks

`checks.py` holds a dictionary from a name to a function (`frame -> boolean frame`) or a pandera
schema, the `functions=` argument of `qf.run` ([decision
0040](../decisions/0040-quality-rules-in-toml.md)). It ships with one example ("no price at or
below zero") and its test. AGENTS.md tells a coding agent the four steps for a new check: the
function, its registry line, its line in a rules file, and a test with a planted case.
Registration is explicit: nothing is discovered or imported by path.

### Tests the project ships

All run offline, on `data/sample/`, in a few seconds:

| Test | Holds |
| --- | --- |
| `test_config` | The sample config loads; each refusal names its key |
| `test_sources` | Every planted habit in the sample (long form, percent text, a `Total` row, title lines, a repeated date) is read or refused as documented |
| `test_checks` | The firm's example check flags its planted cell and nothing else |
| `test_rules` | Each rules file round-trips, and `qf.run` with it equals the notebook's calls |
| `test_pipeline` | Known answers: the sample's planted problems are each found once, and the fixed frame equals the generator's truth |
| `test_reports` | Each page has its sections; `summary.json` holds no data values |
| `test_cli` | Each command's exit code on the clean sample, the planted sample, and a broken config |
| `test_versions` | `ingest` twice is one version; a fix makes the next version and leaves the original's bytes and mode; `current.json` moves only on `promote`; `diff` of a version against its parent equals its change list; `prune` keeps the original and the current version |
| `test_notebooks` | Each percent notebook runs to the end on the sample; each `.ipynb` written is valid JSON with the same cells |
| `test_compare` | The sample's two vendors: the planted scale, lag, and rename are named as causes, and the five planted breaks are found |

## The pack

| Field | Value |
| --- | --- |
| Pack | `quant-data` (a new pack, version 1.0.0), room for more data profiles later |
| Profile | `data-quality`, kind `cli`, status experimental |
| Components | `compare` (default on), `data-database` (one read-only query through `quant_toolbox.data.sql`), `agent-tools` (the project's commands as read-only MCP tools, as the other packs' component does) |
| Questions | description, author, email, Python version, license, default frequency, the first source's shape and kind |
| Dependencies | `quant-toolbox[pandas,charts,interactive,excel,pandera]` pinned to the release, `pyarrow`, and `typer` (as the other profiles); the `notebook` group (`jupyterlab`, `ipykernel`, `jupytext`), installed by default; `sqlalchemy` only with its component |
| Security posture | Reads local files (or one read-only query); reads deliveries from each source's `inbox` without changing them; writes only under `data/` and `reports/`; no network, no credentials in the project |

The alternative is a `data-quality` profile in the existing `quant-apps` pack, which needs no new
mirror repository or hub listing (see the decisions below).

## Steps (one pull request each)

| # | Step | Done when |
| --- | --- | --- |
| K1 | The pack and profile: config, sources (both stages), the data folder (`ingest`, `fix`, `promote`, `history`, `prune`), check, rules init and show, sources, the HTML and JSON reports, sample data with a seed, and the tests above but notebooks and compare | Rendered offline, the project passes its lifecycle on every supported Python; `tests/factory` renders it once and runs the lifecycle, as for the other packs; the generated project's strict mypy runs in the repo's tests, not only after a tag (the gap 1.0.6 found) |
| K2 | Notebooks: the three percent notebooks, `notebook.py`, `test_notebooks` | Each notebook runs on the sample; each `.ipynb` opens in Jupyter (checked once by hand, recorded) |
| K3 | The `compare` component | Needs the comparison plan's C1 to C3; `test_compare` passes |
| K4 | `run`, the index page, `summary.json`, and an example of a nightly schedule in the README (cron and a CI job, as text; the pack adds no workflow file) | Exit codes and the summary match on the clean, planted, and broken samples |
| K5 | A census round: generate the project and adopt 10 census funds (with vendor pairs from the comparison plan's C5) the way a firm would: write `config.toml`, run `rules init`, edit the rules, `fix`, `run` | A fund-round agent records the time and every correction a user makes; each correction is a finding |
| K6 | Publishing: the pack's mirror repository, its hub listing, and the release that bundles it | The owner's go-ahead; `pack check --lifecycle` after the tag |

K1 can start once 1.1 step 2b is merged; K3 waits for the comparison plan's C3.

## Decisions for the owner

1. **A new pack or a profile.** Recommended: a new pack, `quant-data`, as asked. It versions on its
   own and has its own hub listing, at the cost of one more public mirror repository. The
   alternative is a `data-quality` profile in `quant-apps`, which needs no new repository.
2. **Which release.** Recommended: 1.0.8 for the comparison plan and K1 to K4, after 1.0.7 ships
   1.1 step 2, step 2b, and round 1.1d's fixes. K5 runs before 1.0.8's release candidate.
3. **Jupyter in the project.** Asked for: installed by default, in a `notebook` dependency group
   that `uv sync` installs and a scheduler's machine can leave out. These are new dependencies of
   a generated project (`jupyterlab`, `ipykernel`, `jupytext`, `pyarrow`, and the toolbox's
   `pandera` and `interactive` extras). Before K1, each is tried on real input and its wheels are
   checked for every supported Python (3.11 to 3.15); a package without a 3.15 wheel moves to the
   optional group, and the owner is told.
4. **Which version is current.** Recommended: `fix` never moves `current.json` by itself; a user
   promotes, or `run` promotes a version with no error finding when `promote = "clean"`. The
   alternative is that every fix becomes current, which lets a bad rule reach downstream code
   unseen.
