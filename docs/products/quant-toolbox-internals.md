# Quant Toolbox internals

How the code of `quant_toolbox` works: how it is organized, the rules it keeps, what each
subpackage does inside, how one request flows through it, and where a firm adds its own code. It
is for developers who run Quant-Agent-OS on their own machines and need to read, audit, debug, or
extend the toolbox.

The other toolbox documents answer other questions:

| Question | Document |
| --- | --- |
| What does it hold, and how do I install it? | [Quant Toolbox](quant-toolbox.md) |
| How do I use it, step by step? | [Quant Toolbox in ten chapters](../tutorials/toolbox/README.md), with scripts in `examples/toolbox-tutorial/` |
| What changed in each release? | [CHANGELOG.md](../../packages/quant-toolbox/CHANGELOG.md) |
| How does the code work? | This document |

Paths below are relative to `packages/quant-toolbox/src/quant_toolbox/` unless they start with
`packages/` or `tests/`. Every module starts with a docstring stating its purpose and conventions;
read it first when you open a file.

## Contents

1. [The rules the code keeps](#the-rules-the-code-keeps)
2. [The package map](#the-package-map)
3. [Loading: cheap imports and optional libraries](#loading-cheap-imports-and-optional-libraries)
4. [The subpackages, one by one](#the-subpackages-one-by-one)
5. [One request, end to end](#one-request-end-to-end)
6. [How the guarantees are held: the tests](#how-the-guarantees-are-held-the-tests)
7. [Adding a firm's own code](#adding-a-firms-own-code)
8. [Changing the toolbox itself](#changing-the-toolbox-itself)
9. [When something goes wrong](#when-something-goes-wrong)

## The rules the code keeps

These rules explain most design choices you will meet in the code. Tests enforce the first four,
so a change that breaks one of them fails CI.

1. **numpy is the only required library.** Every module imports with numpy and the standard
   library alone. pandas, pygal, plotly, openpyxl, fpdf2, SQLAlchemy, pandera, and empyrical are
   loaded inside the function that uses them ([decision 0026](../decisions/0026-quant-toolbox.md)).
   Held by `packages/quant-toolbox/tests/test_layers.py`.
2. **Layers.** A subpackage imports only subpackages in earlier layers, and only their public
   names, never a file whose name starts with an underscore. Held by `test_layers.py`.
3. **Nothing of the platform.** The toolbox imports no `quant_agent_os`, `quant_analytics`,
   `quant_platform`, or pydantic. It is MIT licensed and stands alone, so a generated
   application can depend on it without the platform. Held by `test_layers.py`.
4. **A locked public surface.** Every public name and signature is recorded in
   `packages/quant-toolbox/tests/api.lock.json`. A generated project pins a release, so the
   surface changes only on purpose, with a changelog entry. Held by `test_api_lock.py`.
5. **Conventions are stated, not implied.** Every metric module's docstring lists its
   conventions (simple returns as fractions, geometric annualisation, sample standard deviation,
   and so on), and functions return them as data (`performance.conventions`,
   `risk.MEASURE_CONVENTIONS`), so a report or a tool's output carries them.
6. **NaN with a note, not a number it cannot defend.** A Sharpe ratio of a constant series, a
   Sortino ratio with no downside, or annualised return when wealth goes below zero is NaN.
   Warnings about the data (a short sample, returns that look like percentages) are plain
   sentences in a `notes` list, not log lines.
7. **Refuse early, and say what to fix.** Bad input raises a specific error type (`TableError`,
   `QualityError`, `ConfigError`, `CalendarError`, `CleaningError`, `SqlError`, `NoticeError`)
   whose message names the problem and the fix. Errors are never swallowed, except in
   `notify`, which never raises into the job it reports on.
8. **Data is never changed in place.** Results are frozen dataclasses. A check never changes the
   data it reads. A fix works on a copy and returns every changed cell. `cleaning.Versions`
   keeps the original byte for byte.
9. **Results are JSON-safe.** Result types have `to_dict()` (NaN and infinities become `None`,
   dates become ISO text), so the platform's tools, run folders, and reports can store them
   without custom encoders.
10. **Explicit registration, no discovery.** Built-in checks live in a dict (`quality.CHECKS`),
    fixes in another (`quality.frame.FIXES`). A firm's own check, metric set, loader, channel,
    or report section is passed in as an argument. Nothing is discovered from entry points, and
    nothing is imported from a configuration file. A TOML rules file names a firm's function;
    the caller supplies it.

## The package map

```
quant_toolbox/
  __init__.py      lazy loading of the subpackages, features(), MissingExtraError
  _optional.py     require() and installed(): optional libraries, with the extra that brings them
  _types.py        FloatArray, BoolArray
  _numeric.py      finite(), varies(), argument checks every subpackage shares
  _hac.py          Newey-West t-statistics (research ICs, risk regressions)
  _ids.py          one asset under two ids (data and quality)
  _levels.py       whether a series is levels (a NAV) rather than returns
  _splits.py       split ratios a price change is tested against
  _zeros.py        exact zero returns that rounding or a market closure explains

  layer 1  data/         tables, panels, calendars, frequency, config, standard model, SQL
           notify/       notices, channels, the notifier, heartbeats
  layer 2  performance/  return metrics, two backends, horizons, drawdowns, inference
           quality/      checks on a table as it arrived; quality/frame/ is the pandas layer
  layer 3  risk/         exposures, Euler contributions, factors, liquidity, stress, rates
           research/     signal statistics, transforms, weights, the backtest engine
  layer 4  report/       documents as data, sections, renderers (HTML, Markdown, PDF, Excel)
           audit/        run folders, provenance, JSON-safe output
           strategies/   the strategy protocol, the walk-forward runner, three examples
  layer 5  testing/      bias checks a project's own tests call
           cleaning/     profile a raw table, plan fixes, keep versions; a command line
```

The root modules whose names start with an underscore are shared helpers. Any layer may import
them, because they hold no domain logic of their own. Inside a subpackage, a file whose name
starts with an underscore is private. The subpackage's `__init__.py` re-exports what is public,
and `__all__` lists it. A few modules without an underscore are public and load optional
libraries: `data.excel`, `data.frames`, `data.sql`, `quality.pandera`, `report.svg`,
`report.interactive`, `report.excel`, `report.pdf`.

Who imports the toolbox: Quant Analytics (`src/quant_analytics/computed.py` holds most calls),
the platform server (`src/quant_platform/mapping.py` validates mapped data with
`data.model.validate`), and every application the App Factory generates. The toolbox imports
none of them.

## Loading: cheap imports and optional libraries

`import quant_toolbox` imports no subpackage. The package's `__getattr__` imports one the first
time it is named, so `quant_toolbox.performance` works without an explicit import, and a
command-line tool pays only for what it uses.

An optional library goes through `_optional.require`:

```python
pd = require("pandas", purpose="a quality check on a DataFrame")
```

When pandas is missing, this raises `MissingExtraError` (an `ImportError`) whose message gives
the exact command, `uv add "quant-toolbox[pandas]"`. The `EXTRAS` table in `_optional.py` maps
each library to its extra. `quant_toolbox.features()` reports what is installed without
importing anything. `test_layers.py` blocks every optional library in a subprocess, imports
every module, and calls one function per extra to check the error names the right one.

## The subpackages, one by one

Each section gives the main types, how the code is organized, and the paths to read first.

### data (layer 1): the shapes everything else reads

**`Table`** (`data/_tables.py`) is the common currency: `dates` (a list of `datetime.date`,
unique and ascending), `columns` (unique names), and `values`, a float array of dates by columns
with NaN for missing. `__post_init__` refuses any other shape, so code that holds a `Table` can
trust it. `Table.fingerprint()` is a SHA-256 of its contents and goes into provenance.
**`Panel`** is a `Table` of prices that are also positive. A negative price gets a message saying
the file is probably returns.

Reading and writing:

- `load_table(path, loaders)` reads a `.csv`, or calls a firm's loader for another suffix
  (`{".parquet": my_loader}`). A generated application keeps its loaders in `firm/loaders.py`.
- `load_csv` reads the date column (ISO, day first, or month first; a column that reads both
  ways is refused as ambiguous), refuses title rows and footnotes, and reads percent text when
  asked.
- `save_table` writes the CSV and a `<file>.meta.json` beside it: what made it, when, its
  fingerprint, and its inputs. `read_meta` reads it back.
- `aligned(table, panel, what)` puts a signal or weight file on a price panel's dates and assets.
  It never moves a value to an earlier date.

The other modules:

| Module | What it does |
| --- | --- |
| `_calendar.py` | `Calendar`, a sorted array of sessions between a first and a last known day. Outside that range it raises `CalendarError` rather than guessing. `as_calendar` reads exchange_calendars, pandas_market_calendars, pandas holiday calendars, `numpy.busdaycalendar`, or a firm's object, by duck typing (no import). `set_default_calendar` and `using_calendar` set the one that horizons and checks use. |
| `_frequency.py` | `infer_frequency` reads periods a year from date spacing; `check_frequency` refuses a stated frequency the dates contradict. |
| `_checks.py` | Sentences about returns before a metric runs: `short_sample`, `percent_like`, `unusual_returns`. `analyze` puts them in its notes. |
| `_carried.py` | Signs of carried-forward prices: runs of exact zero returns, closed weekdays. |
| `_successors.py` | `Successor`, `join_successors`: an asset whose id changed becomes one column. |
| `_config.py` | `load_config(path, Dataclass)`: flat TOML into a frozen dataclass. An unknown key or wrong type is refused by name. `QualityConfig` and generated applications' settings use it. |
| `model.py` | The seven standard long tables of [decision 0037](../decisions/0037-a-standard-data-model-by-mapping.md) (`securities`, `prices`, `returns`, `holdings`, `measures`, `reference`, and `weights` from 1.1): `TABLES`, `validate`, `as_of` (pick a vintage), and `to_wide` (pivot to a `Table`). |
| `sql.py` | `connect`, `fetch_rows` with bind parameters, `pivot_long`, `SqlDataset`. SQLAlchemy is the `sql` extra; the database driver is the firm's own install. |
| `excel.py`, `frames.py` | Excel workbooks (openpyxl) and pandas conversion, for notebooks. |
| `_synthetic.py` | Seeded demo prices, returns, and books for examples and tests. They describe no real fund. |

### notify (layer 1): alerts that never break the job

A **`Notice`** (`notify/_notice.py`) holds a subject, a summary, a `Severity` (an ordered enum
whose values are the `logging` levels: INFO, WARNING, ERROR, CRITICAL), facts as `(name, value)` pairs, a link, and a **key**. A **`Channel`** is a
protocol: a `name` property and `send(notice)`. Built in: `MemoryChannel`, `LogChannel`,
`FileChannel` (a JSON-lines outbox), and `EmailChannel` (SMTP, standard library). A firm writes
its own channel for Slack, Teams, or a pager.

The **`Notifier`** (`notify/_notifier.py`) is the part to understand:

- `notify(notice)` sends to every channel and returns one `Delivery` per channel (`sent`,
  `failed`, `muted`, or `below_minimum`). It **never raises**. A channel's exception becomes a
  failed delivery whose error text is redacted, with secrets removed by `redact`.
- Repeats are muted: the same key to the same channel within `mute_repeats_for` is not sent
  again. With `state=` (a JSON file), send times survive between runs, so an hourly job alerts
  once per new problem. A failed send does not count as sent, so the next run tries again.
- `guard(source, heartbeat=...)` wraps a job. An exception sends a CRITICAL notice and is raised
  again, unchanged. A clean finish records a heartbeat. `overdue(path, every)` in
  `notify/_watch.py` is the separate check that alerts when no heartbeat is recent.

`quality.QualityReport.to_notice()` builds a key from the set of (check, column) problems, so
the same problems day after day do not alert again, and a new problem does.

### performance (layer 2): metrics with two interchangeable backends

**Two backends, one answer.** `performance/_numpy.py` writes every metric out in numpy.
`performance/_empyrical.py` calls empyrical-reloaded
([decision 0010](../decisions/0010-analytics-on-empyrical.md)). `performance/_backend.py` picks
one: the `backend=` argument, else `QUANT_TOOLBOX_BACKEND` (`auto`, `numpy`, `empyrical`), else
empyrical when it imports. `tests/test_backends.py` holds the two to within 1e-12.

**The wrapper pattern.** The public functions in `performance/_metrics.py` are thin wrappers,
and each does the same four things:

```python
def annualized_return(returns, periods_per_year, *, backend=None):
    check_periods(periods_per_year)  # 1. refuse a nonsense argument
    values = _numpy.finite(returns)  # 2. drop NaN and infinities
    if values.size and np.prod(1 + values) < 0:  # 3. an undefined case: NaN, not a large number
        return math.nan
    return float(implementation(backend).annualized_return(values, periods_per_year))  # 4.
```

Because the edge cases are handled before dispatch, the backends agree where empyrical alone
would not. For example, empyrical gives a Sharpe ratio of 4.5e16 for a constant series, and the
wrapper gives NaN.

**`analyze`** (`performance/_analysis.py`) is the one call most code uses. It checks dates and
lengths, then gathers the headline metrics (`all_metrics`, or a firm's own `MetricsFunction`),
benchmark metrics and capture ratios, the distribution, Sharpe inference (standard error,
probabilistic Sharpe), horizon returns (MTD to ITD, on the configured calendar), drawdown
episodes, data notes, and conventions into one frozen `Analysis`. `Analysis.to_dict()` is
JSON-safe.

The other modules: `_horizons.py` (horizon, monthly, and calendar-year returns, drawdown
episodes), `_rolling.py` (vectorised rolling windows), `_distribution.py` (moments and parametric
VaR), `_inference.py` (PSR, DSR, minimum track record, probability of backtest overfitting),
`_attribution.py` (single-period Brinson-Fachler), and `_conventions.py` (the conventions as
text).

### quality (layer 2): checks before any metric reads the data

The numpy engine has four types, all in `quality/_model.py`:

- **`Subject`**: a wide table as it arrived, before it becomes a `Table`, so repeated or
  backwards dates can still be reported rather than refused. It carries a `kind` (`returns`,
  `prices`, or `weights`) and optional context that turns checks on: a `calendar`, an `as_of`
  date, a `reference` (a second source), `prices` (for returns), column `lifetimes`, per-column
  `calendars`, a `target_sum` for weights, and `periods_per_year`.
- **`QualityConfig`**: every threshold, in flat fields so `load_config` reads them from TOML.
- **`Check`**: an id, a default `Severity`, a `run(subject, config) -> list[Finding]` function,
  the kinds it applies to, and what it `needs` from the subject.
- **`Finding`** and **`QualityReport`**: what was found (check, severity, column, dates, count,
  a sentence), and which checks ran or were skipped.

`run_checks` (end of `quality/_checks.py`) is short and worth reading whole. For each selected
check (all of `CHECKS` by default, or ids, or a firm's own `Check` objects), it skips the check
when the subject's kind is not one it reads, when something it needs is None, or when its
`applies` returns False. Otherwise it runs the check and stamps each finding with the check's id
and severity, or with the caller's override. A skipped check is listed, never failed.

The 25 built-in checks, with their default severity and the kinds they read:

| Check | Severity | Kinds | Needs |
| --- | --- | --- | --- |
| `duplicate_dates`, `unordered_dates` | error | all | |
| `off_calendar`, `missing_sessions` | warning | all | a calendar |
| `late` | error | all | `as_of` |
| `percent_units` | error | returns | |
| `missing_values`, `constant_column`, `coverage_drop`, `early_end`, `late_start`, `id_change` | warning | all | |
| `duplicate_column` | error | all | |
| `stale_values` | warning | returns, prices | |
| `zeros_for_missing`, `outliers` | warning | returns | |
| `nonpositive_prices` | error | prices | |
| `split_like` | warning | prices, returns | |
| `price_jumps` | warning | prices | |
| `position_limit`, `leverage` | error | weights | |
| `turnover` | warning | weights | |
| `weights_sum` | error | weights | `target_sum` |
| `source_mismatch` | error | all | `reference` |
| `price_return_mismatch` | error | returns | `prices` |

Each check is a private function in `quality/_checks.py` named after its id with a leading
underscore (`_outliers`, `_stale_values`), registered in the `CHECKS` dict near the end of the
file. Shared logic lives in the root helpers: `_zeros.py` (which zero returns rounding explains),
`_splits.py`, `_ids.py`, `_levels.py`.

Also in `quality`: `_long.py` checks a long table against `data.model` (`check_model`) and
reports restated figures (`check_restatements`). `pandera.py` wraps a firm's pandera schema as a
`Check`. `scenarios.py` holds 35 seeded datasets, each with one planted problem and the findings
the checks must report. The tests run them all.

**`quality/frame/`: the pandas layer** (import it as `from quant_toolbox.quality import frame as
qf`). It adds a notebook interface on top of the numpy engine, which it does not change:

| Function | File | What it does |
| --- | --- | --- |
| `explore` | `_explore.py` | Profiles a DataFrame without judging it: describe, info, missing cells by date, repeated dates, frequency. |
| `check` | `_check.py` | Converts the frame to a `Subject` and calls `run_checks`, so findings are identical to the numpy engine's. Also takes a firm's callables (frame in, boolean DataFrame out) and pandera schemas. Returns a `FrameReport`: findings as a DataFrame, a mask of flagged cells, a styled view. |
| `fix` | `_fix.py` | Applies named fixes to a copy and returns `Fixed`: the new frame and a table of every changed cell. |
| `Rules`, `run` | `_rules.py` | `Rules` is what a notebook decided (checks, options, severities, fixes, allowed classes), saved as TOML ([decision 0040](../decisions/0040-quality-rules-in-toml.md)). It is data, never code. `run(frame, rules, functions=...)` is `check` then `fix`, nothing more. |
| `shape`, `to_wide` | `_shape.py` | Reads whether a frame is wide, long, or a cross-section from dtypes and repetition, refusing when two readings fit. Pivots long to wide, refusing a repeated (date, id) unless told to keep the first or last; the postings it drops are recorded in `attrs["restated"]`. |
| `compare`, `ids` | `_compare.py` | Aligns two sources by date and id (a long side is pivoted, keeping the last posting of a date posted twice) and classifies each cell as equal, differ, missing left, or missing right, using `abs(right - left) <= atol + rtol * abs(left)`. |

The **fix classes** in `FIXES` (`quality/frame/_fix.py`) decide what may run without a person's
approval:

| Class | Fixes | Runs |
| --- | --- | --- |
| structural | `sort_dates`, `drop_repeated_rows`, `keep_last_repeat`, `drop_summary_rows`, `percent_text` | always |
| semantic | `percent_to_decimal`, `flip_sign`, `scale`, `join_ids`, `adjust_split` | only when `allow` includes `"semantic"` |
| lossy | `ffill`, `clip`, `drop_flagged_rows`, `zeros_to_missing`, `stale_to_missing` | only when `allow` includes `"lossy"` |

**How `compare` explains differences.** Before counting breaks, `quality/_causes.py` looks for
systematic causes, in this order:

1. **Per column, a move:** a scale (x100, x0.01, x10000, x0.0001), a sign flip, and a lag or lead
   of one period, tested together, so a vendor in percent and one day late is named as both. The
   move that makes the most cells equal wins, the simplest on a tie. It is named when it explains
   at least half of the column's cells. An offset is named only when it explains 95% and more
   than the best move; levels against returns, only when no move explains 95%.
2. **The file's move:** when at least half the columns take the same move, it is applied to each
   other column it makes no worse (a column of zeros cannot show a lag), with no cause named there.
3. **For the frame:** `zeros`, the right writing 0 where the left is blank (named when they are
   half the cells only the right fills); `dates`, under `dates="period"`, the same period dated on
   different days; and a restatement, either a date a long side posted twice (from `to_wide`'s
   `attrs`) or a few dates where every column both sides fill differs, judged after normalize.
4. **Renames:** a column only on one side whose values equal a column only on the other, as they
   are, scaled, or one period apart, on the dates other than the column's most common value; each
   column keeps its best match.

With `normalize=True`, the moves that explain 95% of a column are applied, and the zeros when
they are 95% of the cells only the right fills; the comparison then runs again. A date that a lag
moves the right's values past has no right value, so it is left out with a structure note.
Offsets, levels, restatements, and renames are named, never applied. The headline, `cause_lines`,
and `to_notice` count one cause per kind and text, however many columns show it. An empty
comparison's headline says what is missing (`ids=` renames, or `dates='period'`).
`quality/_compare.py` holds the numpy cell rule that both `compare` and the `source_mismatch`
check use, so the two agree.

### risk (layer 3): decompositions that add up

Each module's docstring states its conventions. Those in `risk/_decomposition.py` are worth
reading first, because they are exact identities checked by known-answer tests: covariance is
the sample covariance times `periods_per_year`; Euler component contributions sum to the
portfolio volatility; factor variance shares plus the specific share sum to one. A portfolio
volatility below a millionth of the sum of its positions' volatilities is treated as an exact
hedge (`FLAT`), and its contributions are None, so the identities hold whenever they exist.

| Module | What it does |
| --- | --- |
| `_book.py` | `exposures`, `group_exposures`, `simulated_returns` (today's book on past returns), `risk_shares`, `stress_return`, `net_books` |
| `_decomposition.py` | `volatility_contributions` from a sample, `euler_contributions` from any covariance (EWMA or a vendor's), `factor_exposures` by OLS |
| `_factor_model.py` | `factor_risk` from a vendor's exposures, factor covariance, and specific variance; the toolbox estimates no model |
| `_portfolio.py` | `correlation_summary`, `expected_shortfall_contributions`, `ewma_covariance` |
| `_liquidity.py` | days to liquidate at a share of ADV, and how much of the book is out in each bucket |
| `_scenarios.py` | `historical_stress` over twelve named windows (`SCENARIOS`), 2007 to 2024 |
| `_style.py` | returns-based style regression with HAC t-statistics |
| `_rates.py` | `discount_factors`, `present_value`, `pv01` on a zero curve |

### research (layer 3): one timing convention, everywhere

The most important line in `research` is the timing convention in the `research/_backtest.py`
docstring. A signal is known at the close of bar t. With `lag` bars of delay, the weights it
makes are first held over bar t + 1 + lag. `TRADE_LAG` is 1. Signal evaluation (`forward_returns`,
`ic_summary`) uses the same convention, so an information coefficient describes what the
backtest can earn.

`run_backtest(prices, weights, cost_bps=..., lag=1, rebalance_every=1, rebalance_on=None,
delisted=None, listed=None, delisting_return=-0.3)` works on bars-by-assets arrays:

1. `performance.bar_returns` turns prices into returns that never look through a gap. A
   position is carried over missing prices and earns the move when prices resume. An explicit
   `listed` mask identifies a first unlisted bar as a delisting (including on the final row); an
   asset earns `delisting_return` once and is written off. Stale post-delisting returns are ignored.
   The earlier `delisted` mask is one declaration per asset. Use one mask, not both; without either,
   a final blank remains an ambiguous late report.
2. Target weights are shifted by the lag.
3. On each rebalance (every `rebalance_every` bars, or where the `rebalance_on` mask is True),
   the book trades from its drifted holdings to the target. Between rebalances, holdings drift
   with prices.
4. Costs are `cost_bps` (one rate, or one per asset) on one-way turnover of actual trades.
   `net = gross - costs`.

5. With `closed=` (one flag per row of `prices`), nothing trades at a closed close, and a trade
   that falls due there waits for the next open close, where the target then in force applies. A
   closed row's asset returns are declared zero (NaN is read as zero; any other value is refused,
   naming the row and asset). Cash, financing, and holding costs accrue on a closed row.
   `prices_from_returns(returns, closed=)` (1.3.0) applies the same rule to the returns, one flag
   per bar or per bar and asset, and carries a closed bar's price forward, so a NaN price then
   means "not listed" only; a closed bar before an asset's first return stays NaN.

**A portfolio of books** (`research.account_leaf`, `account_parent`; 1.3.0). Given a leaf's
`BacktestResult` and its assets' returns, `account_leaf` returns a `NodeAccount`: its targets,
its books (the weights held over each session, and the look-through), its valuation (NAV, return,
and P&L by source: price, cash, financing, holding, trading, which add up to the return to 1e-12),
and its events (each trade with the drifted book before it, and the trade at the last close,
charged in no session). `account_parent` holds accounts at policy weights of its NAV, with cash
for the rest, and a rebalance that waits while a child it would change is closed. A node's NAV
is a unit price, so a parent's flows never change a child. The specification and its worked
example are [decision 0045](../decisions/0045-a-portfolio-of-strategies.md#5-the-worked-example-the-first-slices-known-answer);
`packages/quant-toolbox/tests/test_toolbox_portfolio.py` reproduces every figure in it. The second
slice adds `dates` to a leaf (`account_parent` then runs on the union of its children's, carrying
a child's NAV with only its cash on a session it lacks, and waiting to rebalance it),
`local_returns` and `fx_returns` (the price source splits into `price` and `fx`), and any
asset names. Its hand-computed second worked example, with two calendars, is reproduced in
`packages/quant-toolbox/tests/test_toolbox_portfolio_calendars.py`; the numbers are in
[the Quant Strategies page](quant-strategies.md#a-portfolio-of-strategies-130). There is still
no standard `fx` table, no optimiser, and no intraday execution.

The result is a `BacktestResult`. `cost_drag` summarizes what costs took, and
`walk_forward_splits` and `purged_kfold_splits` give train and test ranges with purge and
embargo.

The other modules: `_stats.py` (ranks, ICs), `_evaluation.py` (quantile returns and spreads, IC
decay, signal autocorrelation), `_signals.py` (momentum, reversal, and `look_ahead_bars`),
`_transforms.py` (z-score, winsorize, neutralize, one bar at a time), `_weights.py`
(dollar-neutral, beta-neutral, long-only, long-short, caps, gross scaling, volatility
targeting), and `_universe.py` (`top_n_universe`, `has_history`, `screen`).

### report (layer 4): a report is data until it is written

`report/_document.py` defines a **`Document`**: a title, an `as_of` date, sources, and a list of
**blocks**. The blocks are `TableBlock` (typed `Column`s and rows of cells), `ChartBlock` (dates
and named series; still numbers, not a picture), `TextBlock`, `CalloutBlock` (an info, warning,
or error box placed above the numbers), and `GroupBlock` (blocks side by side, or as tabs).

The design splits three jobs:

- **Sections compute; renderers draw.** A section function such as `monthly_table`,
  `risk_measures_table`, or `stress_table` takes numbers and returns a block. A renderer takes
  a `Document` and knows nothing about finance. So a firm's own section appears in every format
  with no extra work.
- **Built-in reports are lists of sections.** `tear_sheet` (`_tear_sheet.py`), `factsheet`
  (`_factsheet.py`), and `risk_report` (`_risk_report.py`) assemble sections chosen by name
  (`TEAR_SHEET_SECTIONS` and so on; `_sections.py` refuses an unknown name the same way in each).
- **Content and appearance are separate.** `ReportOptions` (`_options.py`) holds theme, logo,
  numbering, and page layout, read from code or a flat `report.toml`. Options never enter the
  document's data, so the JSON output does not change with them.

`write_report(document, path)` (`_output.py`) chooses the format by suffix: `.html`, `.md`,
`.qmd` (Quarto), `.json`, `.pdf` (`pdf.py`, fpdf2, charts drawn as vectors from the data), or
`.xlsx` (`excel.py`, each table on its own sheet). Charts are drawn by `svg.py` (pygal; static
SVG with no script and no external link, which a test checks) or `interactive.py` (plotly graph
objects, never plotly express, which would need pandas). `ReportOptions(layout="slides")`
makes a deck.
`report/_runs.py` builds run and comparison reports from run folders.

### audit (layer 4): what a run computed, from what

`audit/_runs.py` is short. `run_name` makes `<UTC time>-<label>`; `new_run_folder` creates it
and adds `-2`, `-3` instead of reusing a folder; `write_json` writes sorted JSON with NaN as
null; `provenance` records the code version (package version and `git describe` in a checkout),
input fingerprints, and the time; `latest_run` finds the newest. `git describe` runs with a
5-second timeout and returns None on any failure.

### strategies (layer 4): a firm's rule, run without look-ahead

`strategies/_protocol.py` holds the protocol of
[decision 0043](../decisions/0043-a-strategy-protocol.md). A `Strategy` is a frozen dataclass: a
`rule(history, **params)` returning one weight per asset, with `name`, `version`, `params` (JSON
values only, since `spec_hash` hashes them with the name and version), `Limits`, `warmup`,
`cost_bps`, and a `convention`. `walk_forward` builds a `History` cut at each rebalance bar (read-only
copies of the bars up to it, so a rule cannot see a later bar, even through `.base`), checks the weights' shape, finiteness, and
limits, holds them to the next rebalance, and runs `research.run_backtest` with the trade lag. A
breach raises `LimitError` naming the bar, asset, and limit; nothing is clipped. `target_weights`
is the same check on today's bar. A `Strategy` is also a returns function (`testing.Strategy`), so
every bias check takes it. `strategies/examples.py` holds equal weight, inverse volatility, and
momentum, each with known answers; an optimiser is a firm's own code, not the toolbox's.

### testing (layer 5): bias checks for a firm's own strategies

`testing/__init__.py` holds assertions a project's own tests call in one line:
`assert_no_look_ahead` (cutting later prices changes nothing), `assert_future_does_not_change_the_past`,
`assert_costs_only_cost`, `assert_no_edge_on_random_walks`, and `assert_channel_contract` for a
firm's own notification channel. `assert_strategy_contract` checks that the rule is deterministic (its weights, first), then runs
the bias checks on a `Strategy` (the edge check at zero cost), checks that the weights decided up to
a bar, and up to five bars where the rule re-decides, do not move when later prices do, gives a
finite weight per asset after its warmup, meets its limits on random walks, and leaves a delisted
asset at 0. A rule that reads prepared data through `history.extra` passes its builder as
`extra=`; the contract rebuilds that panel from every price panel it uses, so a builder that reads
the future is refused as a look-ahead. Generated applications call them in their tests.

### cleaning (layer 5): raw files, before they are tables

`cleaning` comes before everything else in a workflow but is in the last layer, because it uses
the report layer for its analysis report. It works on text, not numbers:

1. `load` (`cleaning/_table.py`) reads CSV, JSON, a DataFrame, or Python records into a
   `RawTable` that keeps **every cell as text**, with its source line. Nothing is parsed yet,
   so a date written three ways can still be seen.
2. `check` (`cleaning/_check.py`) uses `cleaning/_cells.py` to read each cell's kind (missing,
   number, date, datetime, time, boolean, text), profiles each column, and returns a `Check`:
   profiles, `Issue`s with source lines, and a **plan** of `Fix` steps. A lossless step is
   enabled; a lossy step starts disabled; an ambiguous one (01/02/2024, `1,5`) has a `decision`
   that waits for a person, and `fix` refuses it until the choice is made.
3. `fix` (`cleaning/_fix.py`) applies a plan and returns a new table and every `Change`.
4. `Versions` (`cleaning/_versions.py`) keeps version 0 as the original, read-only and byte for
   byte, and each fixed version beside it with its plan, changes, fingerprint, author, and
   note, indexed in `versions.json`. It never overwrites a file. `Versions.record` and
   `from_fixed` record a fix made elsewhere (for example by `qf.fix`), so the data-quality pack
   keeps one history.

`python -m quant_toolbox.cleaning check|fix|history` (`cleaning/__main__.py`) runs the same
steps from a shell.

## One request, end to end

This script reads data, checks it, measures it, writes a report, and records the run. It runs
as written with `quant-toolbox[charts]` installed:

```python
from pathlib import Path

import quant_toolbox
from quant_toolbox import audit, data, performance, quality, report

out = Path("out")
returns = data.demo_returns()  # a Table: dates, columns, values
subject = quality.Subject.from_table("returns", returns, kind="returns")
found = quality.run_checks(subject)  # findings; the data is unchanged
fund = returns.column(returns.columns[0])
result = performance.analyze(returns.dates, fund, 252)  # one typed result
document = report.tear_sheet(returns.dates, fund, 252, name=returns.columns[0])
if found.findings:
    document.blocks.insert(0, report.quality_block(found))  # warnings above the numbers
folder = audit.new_run_folder(out, audit.run_name("tear-sheet"))
report.write_report(document, folder / "tear_sheet.html")
audit.write_json(
    folder / "results.json",
    {
        "analysis": result.to_dict(),
        "quality": found.to_dict(),
        "provenance": audit.provenance(
            version=quant_toolbox.__version__,
            where=Path.cwd(),
            fingerprints={"returns": returns.fingerprint()},
        ),
    },
)
```

What happens inside, layer by layer:

| Step | Layer | Where | What happens |
| --- | --- | --- | --- |
| `demo_returns` (or `load_table`) | data | `data/_synthetic.py`, `data/_tables.py` | A `Table` is built; its constructor refuses a bad shape, repeated dates, or backwards dates. |
| `run_checks` | quality | `quality/_checks.py` | Each built-in check runs or is skipped; findings carry the check id and severity. |
| `analyze` | performance | `performance/_analysis.py` | Arguments are checked, the backend is chosen once per call, metrics dispatch through the wrappers, and notes and conventions are attached. |
| `tear_sheet` | report | `report/_tear_sheet.py` | Section functions call `performance` again and return blocks; nothing is rendered yet. |
| `write_report` | report | `report/_output.py`, `report/svg.py` | The suffix picks the renderer; each `ChartBlock` is drawn as SVG at this point. |
| run folder, JSON, provenance | audit | `audit/_runs.py` | A new folder, sorted JSON with NaN as null, and the code version and input fingerprints. |

Quant Analytics does the same through the platform: an MCP tool call reaches
`src/quant_analytics/tools.py`, which reads the dataset by its id and calls
`src/quant_analytics/computed.py`, which calls the toolbox. The numbers come only from the
toolbox, and the tool's output carries the conventions the toolbox states.

## How the guarantees are held: the tests

The tests are in `packages/quant-toolbox/tests/`. They run with the root suite
(`uv run pytest`), or on their own with numpy alone:

```bash
cd packages/quant-toolbox && uv run --isolated --no-project --with . --with pytest python -m pytest
```

A test that needs an optional library skips without it. `conftest.py` runs **every test under
both backends** when empyrical is installed.

| Test | Holds |
| --- | --- |
| `test_layers.py` | layers, public imports only, numpy as the only module-level library, nothing of the platform, and every extra named when missing |
| `test_api_lock.py` and `api.lock.json` | every public name and signature; a change fails until the lock is rewritten with a changelog entry |
| `test_backends.py` | numpy and empyrical agree to 1e-12, including the edge cases |
| `test_known_answers.py`, `test_toolbox_known_answers.py` | expected values worked out by hand in the test, never by the package |
| `test_toolbox_report_golden.py` and `golden/` | rendered reports compared with stored files |
| `test_toolbox_quality*.py`, `quality/scenarios.py` | each planted problem found, with nothing else |
| `test_toolbox_census_*.py` | the cases the mock-fund census rounds found, one small case per finding |
| `test_toolbox_timing.py` | the signal study and the backtest agree at each trade lag |

`packages/quant-toolbox/benchmarks/benchmark.py` measures representative workloads locally.
Its timings are observations, not pass or fail.

## Adding a firm's own code

Keep a firm's code in the firm's own project, such as a generated application's `firm/` folder,
not in the toolbox. Everything below is passed in as an argument, so no toolbox file changes,
and taking a newer toolbox release is a change to one `rev` in `pyproject.toml`. Each example
was run against this release.

**A loader for another file type.** Pass `load_table(path, loaders={".parquet": read_parquet})`,
where the loader takes a `Path` and returns a `Table`.

**A metric set.** Any function with the `MetricsFunction` signature replaces `all_metrics` in
`analyze` and `tear_sheet`, and the conventions name it:

```python
import numpy as np
from quant_toolbox.performance import all_metrics, analyze


def house_metrics(returns, periods_per_year, risk_free=0.0, *, backend=None):
    standard = all_metrics(returns, periods_per_year, risk_free, backend=backend)
    return {**standard, "worst_bar": float(np.nanmin(returns))}


result = analyze(dates, returns, 252, metrics=house_metrics)
```

**A quality check (numpy engine).** Write a function of `(Subject, QualityConfig)` that returns
findings, wrap it in a `Check`, and pass it next to built-in ids. The runner fills in the id and
severity:

```python
from quant_toolbox import quality
from quant_toolbox.notify import Severity


def _negative_nav(subject, config):
    findings = []
    for name in subject.columns:
        bad = [day for day, v in zip(subject.dates, subject.column(name)) if v < 0]
        if bad:
            findings.append(
                quality.Finding(f"{name} has a negative NAV.", name, tuple(bad), len(bad))
            )
    return findings


NEGATIVE_NAV = quality.Check(
    "negative_nav",
    Severity.ERROR,
    _negative_nav,
    kinds=("prices",),
    description="A NAV below zero.",
)
found = quality.run_checks(subject, checks=["nonpositive_prices", NEGATIVE_NAV])
```

**A quality check (pandas layer).** A callable that takes the frame and returns a boolean
DataFrame of the same shape (True where flagged) goes straight into `qf.check(frame,
"missing_values", my_check)`. In saved `Rules`, name the check and supply it at run time:
`qf.run(frame, rules, functions={"my_check": my_check})`. A pandera schema works in both places.

**A notification channel.** Any class with a `name` property and `send(notice)` that raises on
failure. Check it with the contract test, then give it to a `Notifier`:

```python
from quant_toolbox import notify
from quant_toolbox.testing import assert_channel_contract


class PagerChannel:
    def __init__(self, name="pager"):
        self._name = name

    @property
    def name(self):
        return self._name

    def send(self, notice): ...  # call the pager's API; raise on failure, with a timeout


assert_channel_contract(PagerChannel)
notifier = notify.Notifier([PagerChannel()], minimum=notify.Severity.WARNING)
deliveries = notifier.notify(found.to_notice(source="nightly"))
```

**A report section.** A function that returns a block appears in every format:

```python
import numpy as np
from quant_toolbox import report


def worst_days_table(dates, returns, top=3):
    order = np.argsort(returns)[:top]
    return report.TableBlock(
        "Worst days",
        [report.Column("Date", "text"), report.Column("Return", "percent")],
        [[dates[i].isoformat(), float(returns[i])] for i in order],
    )


document = report.Document("House report", blocks=[worst_days_table(dates, returns)])
report.write_report(document, "house.pdf")  # or .html, .md, .json, .xlsx
```

**A calendar.** Pass any object `as_calendar` reads, such as an `exchange_calendars` calendar or
a firm's holiday database with `name`, `first`, `last`, and `sessions(start, end)`. Set it once
with `data.set_default_calendar`, or for a block of code with `data.using_calendar`.

**A firm's bias checks.** Call the `quant_toolbox.testing` assertions on the firm's own signals
and strategies in its test suite; for a `Strategy`, `assert_strategy_contract` is the one line.

## Changing the toolbox itself

A firm that keeps its own fork, or a contributor here, follows these steps:

1. Put the code in the lowest layer that can hold it, in a private module, and export it from
   the subpackage's `__init__.py` and `__all__`. If two layers need it and it holds no domain
   logic, it can be a root helper.
2. Load any library other than numpy inside the function, through `_optional.require`. A new
   extra goes in `pyproject.toml` and in `_optional.EXTRAS`.
3. State the conventions in the module docstring. Add a known-answer test whose expected value
   is worked out by hand in the test, and an edge-case test for the NaN cases.
4. Refuse bad input with the subpackage's error type and a message that says what to fix.
5. If the public surface changed, rewrite the lock and add an entry to
   `packages/quant-toolbox/CHANGELOG.md`:

   ```bash
   QUANT_TOOLBOX_UPDATE_LOCK=1 uv run pytest packages/quant-toolbox/tests/test_api_lock.py
   ```

6. Run the root checks: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`,
   and `uv run mypy` (strict, including `packages/quant-toolbox/src`).

The toolbox's version is the platform's, and one tag releases both
([decision 0039](../decisions/0039-tool-versions-follow-the-release.md)). A generated
application moves to a new release by changing its pinned `rev`.

## When something goes wrong

| You see | It usually means | Look at |
| --- | --- | --- |
| `MissingExtraError` | an optional library is missing | the message's `uv add` command; `quant_toolbox.features()` |
| `TableError` | a file or array is not a valid `Table` (shape, repeated or backwards dates, ambiguous date order, a negative price) | `data/_tables.py`; the message names the row or date |
| `QualityError` | data cannot be checked at all, or an option or rule is invalid | `quality/_model.py`, `quality/frame/_rules.py` |
| `ConfigError` | an unknown key or wrong type in a TOML file | `data/_config.py`; the message names the key |
| `CalendarError` | a date outside the calendar's known range | `data/_calendar.py`; give a calendar that covers the dates |
| a metric is NaN | an undefined case: no variation, no downside, too few values, wealth below zero | the module docstring's conventions; `Analysis.notes` |
| empyrical and numpy disagree | a bug, since the tests hold them to 1e-12 | set `QUANT_TOOLBOX_BACKEND=numpy` to compare; `tests/test_backends.py` |
| a channel failed but the job went on | by design: the `Notifier` never raises | the returned `Delivery` list and its redacted `error` |
| a check did not run | it was skipped: wrong kind, a missing need, or `applies` returned False | `QualityReport.skipped` |
