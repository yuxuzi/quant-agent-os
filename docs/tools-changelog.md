# Tools changelog

Every change to a served tool's version, with deprecations and removals
([decision 0015](decisions/0015-metering-quotas-and-entitlements.md), section 3). The platform
changelog is [CHANGELOG.md](../CHANGELOG.md).

## Versioning rules

A served tool's version is the platform's release version, from 1.0.2 ([decision 0039](decisions/0039-tool-versions-follow-the-release.md)).
A firm's own tools keep their own semver ([decision 0015](decisions/0015-metering-quotas-and-entitlements.md), section 3).

- **Major:** a breaking change to the input schema (a new required field, a removed or renamed
  field, a narrowed type), to the output schema, to the permissions, or to the meaning of a
  result. It ships as a new tool beside the old one, or in a major release.
- **Minor:** additions only, such as an optional input, a new output field, or a new enum value.
- **Patch:** fixes that change neither schema, such as a clearer description.

`scripts/tool-versions.lock` records each tool's version, permissions, and schemas. The platform tests
fail when a schema changes without the lock being updated, when a major change ships in a release of the
same major, or when a tool is not at the release version. After a change, run
`uv run python scripts/tool_lock.py --update` and add an entry here.

Clients read the served versions from `qaos://server/info`.

**Deprecation, from 1.0.** The rule from
[decision 0015](decisions/0015-metering-quotas-and-entitlements.md) applies again
([decision 0035](decisions/0035-what-1.0-promises.md)): a breaking change ships as a new tool name beside the old one,
which is marked deprecated, naming its replacement and a removal at least 90 days and one minor release later.
Removal is a major release.

## Unreleased

- **`list_datasets` (minor):** each dataset's `units`, the declared return units (`decimal`, `percent`, or null
  when undeclared). Additive.
- **Meaning, by refusal ([decision 0047](decisions/0047-declared-inputs.md)):** `analyze_performance`,
  `analyze_risk`, `analyze_signal`, `run_backtest`, `strategy_weights`, and `strategy_backtest` refuse a dataset
  they read as returns when it declares no units, and read a percent one as decimals. No schema changes.
  `strategy_weights` and `strategy_backtest` also refuse a return below -100%.

## 1.3.2

Every served tool takes 1.3.2 in lockstep with the release
([decision 0039](decisions/0039-tool-versions-follow-the-release.md)). No schema changes: no tool is new, removed, or
renamed, and no input or output changes.

## 1.3.1

Every served tool takes 1.3.1 in lockstep with the release
([decision 0039](decisions/0039-tool-versions-follow-the-release.md)). No schema changes: no tool is new, removed, or
renamed, and no input or output changes.

## 1.3.0

Every served tool takes 1.3.0 in lockstep with the release
([decision 0039](decisions/0039-tool-versions-follow-the-release.md)). No schema changes: no tool is new, removed, or
renamed, and no input or output changes.

## 1.2.1

Every served tool takes 1.2.1 in lockstep with the release
([decision 0039](decisions/0039-tool-versions-follow-the-release.md)). No schema changes: no tool is new, removed, or
renamed, and no input or output changes.

## 1.2.0

Every served tool takes 1.2.0 in lockstep with the release
([decision 0039](decisions/0039-tool-versions-follow-the-release.md)). No schema changes: no tool is new, removed, or
renamed, and no input or output changes. The strategy store's tools serve the store as before; a store whose builders
read series gives them only to the strategies that read them.

## 1.1.2

Every served tool takes 1.1.2 in lockstep with the release
([decision 0039](decisions/0039-tool-versions-follow-the-release.md)). No schema changes: no tool is new, removed, or
renamed, and no input or output changes.

- **Results with costs change slightly** in `run_backtest`, `strategy_backtest`, and `selection_report`: the book drifts
  by its net return, so costs are paid from it (BA-40 of the first customer round). Differences are about 1e-4 of
  cost-bearing sums; results with no costs are unchanged. `selection_report`'s net at a multiple of the contract's
  costs is rebuilt from the run's gross and turnover, exact at the run's own rate and first order at the multiple.

## 1.1.0

Every served tool takes 1.1.0 in lockstep with the release
([decision 0039](decisions/0039-tool-versions-follow-the-release.md)). Two tools are new and the changes below
are additions; nothing was removed or renamed.

- **`selection_report`** (new, 1.1 plan, H3 and H5): counts a study's trials from the run records (tagged calls, and
  untagged ones on the study's data) and applies the gate: PSR at one trial or DSR at more, PBO by CSCV, and
  positive net returns at the contract's costs and at a multiple of them. Read-only.
- `run_backtest` and `analyze_signal` (minor): optional `study`, `start`, and `end`. A call tagged with a study
  must stay inside its in-sample window with a lag of at least the contract's, and any call with `start` or `end`
  reads only those rows (1.1 plan, H3 and H5).
- **The client's trace id** (1.1 plan, H1): a call may carry one as `_meta["qaos/trace"]` over MCP or
  `trace_id` in a REST call's body; it is kept on the call's record with its study and the datasets it read. An
  id that is not 1 to 128 letters, digits, or `._:-` is refused as invalid input. No schema changed.
- **Valid data references** (1.1 plan, C10): the analytics tools' served input schemas list the caller's dataset
  ids as an `enum` on every `dataset` property, and their columns on `column` and `columns`, left out above 100
  datasets or 300 columns. The enums are added when the definitions are served, so the tool lock does not
  record them; the executor still checks every call.
- `list_datasets` (minor): adds `unread`, the ids a listing did not read within its time (5 s, half the tool
  limit); they are listed by id with a warning, so a cold mapped store with many tables still answers.
- **`check_dataset`** (new, 1.1 plan, H2): checks a served dataset of dates by series, drafts quality rules
  (structural fixes on, semantic and lossy fixes proposed with their evidence and left off), and with `rules`
  dry-runs them on a copy behind a gate: the targeted findings gone, no new finding, every changed cell
  listed, and the rows reconciled. Read-only, at most 20 findings and changed cells shown.
- `analyze_risk` (minor): optional `missing`, `"drop_rows"` (the default, as before) or `"zero"`, which counts a
  missing asset return as a flat day so the date is kept, with a warning that risk is understated where those
  days were not flat (finding R-21).
- **Every tool refuses an argument it does not take** (findings R5-C1, R5-M3). A call that named one,
  such as `universe` on `run_backtest`, ran without it and said nothing; it is now `invalid_input`,
  naming the argument and the ones the tool takes. A firm's own tool is refused the same way unless its
  input model allows extra fields. No schema changed.
- `analyze_risk` adds `excluded_weight` to its output (minor): the absolute weight of held assets left
  out for short history, so `gross_exposure` plus it is the book's gross (finding L2).
- `run_backtest` and `analyze_signal`: a blank last date alone is a late report, held flat with a
  warning, not a -30% delisting (finding C-8); an instrument with returns on fewer than half of the
  dates is named with its share (finding E-17). No schema changed.
- `selection_report` (minor): each candidate adds `autocorrelation` and `warnings`, and the check
  `returns_are_fractions`; the report adds `related_studies` (findings D-12, A-5, B-21, C-1, E-2, E-3).
- `run_backtest` and `analyze_signal` warn when the returns are autocorrelated (finding C-1). No schema
  changed.
- `selection_report` counts a firm's strategy backtest beside the served ones, under one candidate
  identity (1.1 plan, step 5c; [decision 0043](decisions/0043-a-strategy-protocol.md)): a candidate's
  hash is now that of `{"name", "version", "params"}`, so `run_backtest` is the strategy named by the tool
  at its major version, and a firm's strategy keeps its own `spec_hash`. A candidate's `signal` is a
  firm's strategy name and version for a firm's candidate (patch: its description only). Studies have not
  been released, so no stored study changes meaning.

## 1.0.9

Every served tool takes 1.0.9 in lockstep with the release
([decision 0039](decisions/0039-tool-versions-follow-the-release.md)). No schema, permission, or message
changed, and nothing was removed or renamed: 1.0.9's changes are Quant Toolbox's strategy protocol and the
`quant-strategies` template, which no served tool calls.

## 1.0.8

Every served tool takes 1.0.8 in lockstep with the release
([decision 0039](decisions/0039-tool-versions-follow-the-release.md)). No schema, permission, or message
changed, and nothing was removed or renamed: 1.0.8's changes are in Quant Toolbox and the `quant-data`
template, which no served tool calls.

## 1.0.7

Every served tool takes 1.0.7. No schema or permission changed, and nothing was removed or renamed; the
changes are messages and warnings for data habits census round 1.1d found at 100 funds:

- A cell in accounting parentheses, a title or footnote line, a repeated date (with both its lines), a text
  column in a holdings file, and Excel serial dates are each named, with the fix, instead of a generic
  refusal.
- A NAV file of levels is named as levels, not percentages; an outlying return the size of a forward or a
  reverse split names its ratio; exact zeros on a market closure are not called carried-forward prices.
- `analyze_risk`, `analyze_signal`, and `run_backtest` say "an identifier change?" when one id ends where
  another starts (the delisting convention itself waits for 1.1's mapping key), and one far-off cell is named
  as an outlier rather than the whole series as percentages.

## 1.0.6

Every served tool takes 1.0.6. No schema or permission changed, and nothing was removed or renamed; the
changes are refusals of misread data, messages, and warnings, from census round 1.1c at 75 funds:

- A dataset whose index is dates and a summary label such as `Total` is refused, naming the line, instead of
  read as one more period by `analyze_performance`, `analyze_risk`, `analyze_signal`, and `run_backtest`.
- `analyze_performance` and `analyze_risk` read the frequency from every shared date, not only the rows left
  after blanks are dropped, and say when fewer than half the dates are used.
- `analyze_risk` names scattered exact zero returns beyond what the data's rounding gives (missing values
  written as 0).
- A cell such as `1.5%` is refused as percent text; an outlying return the size of a split says so.

## 1.0.5

Every served tool takes 1.0.5. No schema or permission changed, and nothing was removed or renamed; the
changes are messages and warnings, from census round 1.1b at 50 funds:

- `analyze_performance`, `analyze_risk`, `analyze_signal`, and `run_backtest` warn about unusual returns: a
  total loss, a value far outside its series' history (a fat finger, or a percent among fractions), and
  smoothing, the first three series spelled out.
- A return at or below -1 is refused naming its series, date or period, value, and likely cause.
- `analyze_risk`'s "Left out" warning names an asset whose last return is a total loss; a refusal for no
  frequency says how many dates were left after rows with a blank were dropped.
- Datasets with day-first or month-first dates infer their frequency, when only one reading fits every date.

## 1.0.4

Every served tool takes 1.0.4. No permission changed, and nothing was removed or renamed; the additions are
optional, as decision 0039 allows:

- `list_datasets` gives each dataset's `frequency`, `source_date`, and, where the store knows them,
  `currency` and `vintage` (optional fields that default to null).
- `analyze_performance`, `analyze_risk`, `analyze_signal`, and `run_backtest` take an optional `as_of` date
  and return `data_context`, one entry per dataset read. With `as_of`, a dataset whose last value is more than
  two of its periods earlier is `stale`, with a warning (decision 0038).
- `analyze_performance`: with a `risk_free` rate, `sharpe_standard_error`, `probabilistic_sharpe_ratio`,
  and `minimum_track_record` are now of the returns in excess of that rate, as `sharpe_ratio` is. They were
  of the raw returns, so they described a different Sharpe ratio from the one reported. At the default rate
  of 0 nothing changes. No schema changed.

## 1.0.3

Every served tool takes 1.0.3. No schema or permission changed; these are patch fixes from the mock-fund
census:

- `list_datasets` leaves out a dataset it cannot read, or cannot open, and names it with its error in
  `warnings`, instead of failing the whole listing.
- `analyze_performance`, `analyze_risk`, `analyze_signal`, and `run_backtest` check for returns filed in
  percent at the data's frequency (about 0.085 typical daily; monthly and quarterly unchanged), and
  `analyze_performance` checks the benchmark too.
- `analyze_risk` evidence states the ten largest volatility contributors and the rest in one statement; the
  `contributions` table is unchanged. An asset that is zero on every observed date is named as a cash sleeve
  or a stale price.

## 1.0.2

**The tool versions follow the release** ([decision 0039](decisions/0039-tool-versions-follow-the-release.md)).
Every served tool takes the platform's version, 1.0.2, once. This is a one-time reset of the numbers, and no
schema or permission changed. Eight tools go down, and three go up:

| Tool | Was | Now |
| --- | --- | --- |
| `analyze_performance` | 2.1.0 | 1.0.2 |
| `analyze_risk` | 3.0.0 | 1.0.2 |
| `analyze_signal` | 2.0.0 | 1.0.2 |
| `check_spec` | 2.0.0 | 1.0.2 |
| `find_related_signals` | 1.2.0 | 1.0.2 |
| `get_source_passage` | 1.1.0 | 1.0.2 |
| `list_datasets` | 2.0.0 | 1.0.2 |
| `research_report` | 3.0.1 | 1.0.2 |
| `describe_template` | 1.0.1 | 1.0.2 |
| `run_backtest` | 1.0.0 | 1.0.2 |
| `server_info` | 1.0.0 | 1.0.2 |

Run records keep the version they were written with. Firms' own tools keep their own versions.

`run_backtest` also adds `weighting` "long_short" (the top and bottom `quantiles`, which must be at
least 2), an optional `max_weight` that clips each absolute target weight without redistributing it
(held weights can drift past it between rebalances), and an optional `rebalance` ("W", "M", or "Q")
that, after the first position, trades only on the last date of each period the data has; it cannot
be combined with `rebalance_every` other than 1. The output's `book` reports `max_weight` and
`rebalance`. These are additions, so they ship in 1.0.2.

## 1.0.0

No served tool's schema changed. `analyze_performance` links its performance view for MCP Apps clients in its
`_meta` (decision 0036), which is not part of its schema, and the risk and performance tools add warnings about
carried-forward prices; neither needs a version bump.

## 0.9.0

No served tool changed.

## 0.8.0

| Tool | Version | Change |
| --- | --- | --- |
| `list_datasets` | 2.0.0 | A listing names the first 20 columns of each dataset, with the new `column_count` and a warning when any are cut; `dataset_id` still gives one dataset's every column. Adds an optional `prefix`, to list only the ids that start with it. |
| `analyze_signal` | 2.0.0 | Changes the default `horizons`: without them, they follow the dates' frequency (daily 1, 5, 21; weekly 1, 4, 13; monthly 1, 3, 12; quarterly 1, 2, 4), stated in `conventions.horizons`, where before they were always 1, 5, 21 bars. Warns when the signal changes much less often than a horizon (carried forward from a slower frequency) and when there are fewer than 30 instruments. |
| `analyze_risk` | 3.0.0 | Changes the meaning of a result over returns by reference: a held asset with returns on fewer than 90% of the dates is left out, with its weight reported in a warning and not given to the others, instead of every date where it is missing being cut for all. A weight with no returns column is refused naming every such asset. Under a factor model, an asset with no loadings has specific risk only (a warning); one with no specific variance is still refused. Missing rows in more than three series are one warning. |
| `analyze_signal` | 1.0.0 | New: a signal's IC, rank IC, IR, HAC t-statistic per horizon, quantile returns and spread, and autocorrelation, from a signal frame and a returns frame by reference. |
| `run_backtest` | 1.0.0 | New: simulated net returns of a signal as dollar-neutral or long-only weights, with a trade lag and costs, and their metrics. |
| `analyze_risk` | 2.3.0 | Adds an optional `weights_ref`, the weights by reference instead of inline: a column of a dataset with one row per asset, or one date's row of a frame of dates by assets, the latest by default (`as_of` names another). Exactly one of `weights` and `weights_ref`; the source is in `conventions.weights`. |
| `find_related_signals` | 1.2.0 | Adds optional `source_prefix`, `published_from`, and `published_to`: search only the sources whose location starts with the prefix, or whose published date overlaps the range. Every channel and the graph walk apply it before the limit. |
| `get_source_passage` | 1.1.0 | Adds an optional `context` input (0 to 2) and `before` and `after` outputs: the passages around the requested one in its document, each with its own citation and evidence. |
| `analyze_risk` | 2.2.0 | Adds `historical_stress` and `historical_stress_note` for daily, dated returns, and an optional `factor_model` input (loadings, factor covariance, and specific variances by dataset id) with its `factor_model` output. |

## 0.7.0

| Tool | Version | Change |
| --- | --- | --- |
| `analyze_performance` | 2.1.0 | Adds skewness, excess kurtosis, the best and worst period, the Sharpe ratio's standard error, the probabilistic Sharpe ratio, and the minimum track record; with a benchmark, up and down capture and correlation. |
| `analyze_risk` | 2.1.0 | Adds the 95% Cornish-Fisher value at risk and Gaussian expected shortfall per period, the Herfindahl index, and effective positions. |

## 0.5.0

No tool changed version. `analyze_performance` and `analyze_risk` compute through Quant Toolbox, with the
same names, schemas, and numbers; `conventions["source"]` names the backend, empyrical-reloaded or the
toolbox's numpy formulas held equal to it ([decision 0026](decisions/0026-quant-toolbox.md)).

## 0.4.0

| Tool | Version | Change |
| --- | --- | --- |
| `analyze_risk` | 2.0.1 | An exactly hedged portfolio has zero volatility, and undefined contributions and shares, rather than figures computed from floating-point noise. |

A firm's service tool (`FirmApp.call_service`) refuses a path argument that is empty, `.`, `..`, or holds `/` or
`\`.

## 0.3.0

| Tool | Version | Change |
| --- | --- | --- |
| `find_related_signals` | 1.1.0 | Adds `abstained`, true when no passage qualified, so a client need not infer it from empty `passages`. |
| `analyze_performance` | 2.0.1 | A Sharpe or information ratio that divided by floating-point noise is now undefined, as documented. |
| `research_report` | 3.0.1 | The same, for the metrics it reports. |
| `describe_template` | 1.0.1 | Its description also names the new `quant-apps` template. |
| `check_spec` | 2.0.0 | A draft must name `template` and `profile`. `kind` is reported as a problem, and the profile `quant-research` is now `quant-lab`. |

The resource `qaos://template/quant-baseline/quant-research` is now `.../quant-lab`.

## 0.2.0

| Tool | Version | Change |
| --- | --- | --- |
| `generate_strategy` | removed | `research_report` returns the same `spec`, and the resource `qaos://strategy/{focus}` is gone too. `qaos strategy` stays. |
| `plan_app` | removed | `check_spec` returns the problems or the exact files. `qaos app plan` stays. |
| `research_report` | 3.0.0 | Adds `spec`, the cited strategy specification. `open_questions` moves into it. |

App Factory's tools are served only with `--toolsets ...,factory`.

## 0.1.2

| Tool | Version | Change |
| --- | --- | --- |
| `analyze_performance` | 2.0.0 | `periods_per_year` no longer defaults to 12: it is inferred from the dataset's dates, and refused when neither is available. Series from different datasets are joined on their dates, rows with missing values are left out and counted, and returns and benchmark must be passed the same way. |
| `analyze_risk` | 2.0.0 | The same, for assets and factors. |
| `research_report` | 2.0.0 | `periods_per_year` is inferred the same way. |
| `list_datasets` | 1.1.0 | Adds `periods_per_year` and `missing_cells` to each dataset. |

## 0.1.1

No tool version changes.

## 0.1.0

First versioned release. Every tool is at `1.0.0`:

| Tool | Toolset | Version |
| --- | --- | --- |
| `find_related_signals` | research | 1.0.0 |
| `get_source_passage` | research | 1.0.0 |
| `generate_strategy` | research | 1.0.0 |
| `research_report` | research | 1.0.0 |
| `analyze_performance` | analytics | 1.0.0 |
| `analyze_risk` | analytics | 1.0.0 |
| `list_datasets` | analytics | 1.0.0 |
| `describe_template` | factory | 1.0.1 |
| `check_spec` | factory | 1.0.0 |
| `plan_app` | factory | 1.0.0 |
| `server_info` | platform | 1.0.0 |

No tool is deprecated.
