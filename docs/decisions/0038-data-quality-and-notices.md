# 0038: Data-quality checks and notices in Quant Toolbox

- Status: proposed on 2026-12-01, from the owner's direction; builds on [0026](0026-quant-toolbox.md),
  [0033](0033-trading-calendars.md), and [0037](0037-a-standard-data-model-by-mapping.md); the 1.0.4 plan's
  criterion C4 (proposed for 1.1 until 2026-12-05)
- Date: 2026-12-01

## Context

The mock funds' rounds kept meeting the same data problems one at a time: carried-forward prices, returns in
percent, restated figures with no vintage, a last observation older than the as-of date, a cross-section that
thins out (rows R1-G3, 8, and 9 of the [mock-fund findings](../../examples/mock-funds/README.md)). Quant Toolbox
had helpers for some of them (`data.return_notes`, `carried_forward`, `periods_behind`), each returning plain
sentences that no job could act on, and nothing to tell a person when a scheduled run found a problem.

## Decision

**`quant_toolbox.quality` checks a dataset before any metric reads it.** A `Subject` is a wide table as it
arrived, before it becomes a `Table`, so repeated or backward dates can still be named. Built-in checks cover
dates, sessions, lateness, units, gaps, stale values, outliers, coverage, prices, splits, leverage, two
sources that disagree, and returns that disagree with their prices; `check_model` and
`check_restatements` cover the long tables of 0037. A check returns structured `Finding`s (check,
severity, column, dates, sentence) and never changes the data. Thresholds are one `QualityConfig`, read from
TOML with `data.load_config`. A firm's own check is a `Check` passed by value, so nothing is discovered or
loaded dynamically. A firm's pandera schema (a `DataFrameSchema`, or a pydantic-style `DataFrameModel`) runs
as a check through the optional `pandera` extra.

**Scenarios are the known answers.** `quality.scenarios` holds seeded datasets, each with a planted problem
and the exact findings it must produce, and clean ones that must produce none.

**`quant_toolbox.notify` is a small common API, standard library only.** A `Notice` (subject, summary,
`Severity`, facts, link, key), a `Channel` protocol (`name`, `send`), and a `Notifier` that sends to each
channel at or above a minimum severity, mutes repeats of a key (optionally across runs, in a state file),
records each channel's outcome as a `Delivery`, removes secrets from errors, and never raises into the job.
Shipped channels: memory, log, a JSON-lines file outbox, and SMTP email. **Instant-messaging channels (Slack,
Teams, Discord, pagers) are not shipped**: each is a short class in the firm's code, checked by
`testing.assert_channel_contract`. This keeps every network client and credential a firm's choice.

## Boundaries

- **No agent tool sends a notice.** Sending is outward-facing; a tool that did so would need a consequential
  permission and per-call approval (decision 0005). Notices are sent by a firm's scheduled jobs and
  generated applications.
- A read-only quality tool for Quant Analytics may follow; it would return findings, not send them.

## Consequences

- Two subpackages join the layers: `notify` (layer 1, beside `data`) and `quality` (layer 2). Both are
  additive under 0035.
- `data.return_notes` and its sentence helpers stay as they are; quality checks are their structured
  successor.
