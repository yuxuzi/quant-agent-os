# 0047: Return units are declared, dates are dates, and rows run oldest first

- Status: accepted by the owner on 2026-12-28, after the census scenarios (findings SC-06, SC-09, SC-11 in
  [the census findings](../../examples/mock-funds/census/FINDINGS.md#scenarios-20-scenarios-at-125-funds-2026-12-28))
- Date: 2026-12-28

## Context

The census's scenarios put the same 125 funds through 20 market and delivery scenarios. Three findings came down to
what an input means, and each needed an owner's decision rather than a fix:

- **Units (SC-06).** A money-market fund whose administrator files returns in percent has returns the size of an
  ordinary fund's in decimals. The percent check (`percent_like`) is a threshold on the typical size, so it cannot
  tell them apart, and the figures came out 100 times too large with no warning. No check on the values can fix
  this; only the firm knows.
- **Time of day (SC-09).** The platform's datasets read `2026-01-30 16:00:00` as 2026-01-30 and dropped the time,
  while Quant Toolbox refused it. The same file meant one thing to a served tool and another to a tear sheet.
- **Newest first (SC-11).** A file whose rows run newest first is refused. Reversing it silently would hide an
  export that is wrong in other ways.

Decision 0046 set the rule for `closed` and `listed`: a fact the firm declares, never one inferred from the data.
This decision applies that rule to the inputs every tool reads.

## Decision

### 1. Return units are declared, never inferred

- Every dataset a tool reads **as returns** declares its units: `decimal` (0.012 for 1.2%) or `percent` (1.2).
  Where the data is configured, it is declared once:
  - a folder of CSV files: `units.toml` beside them, `default = "decimal"`, and a `[datasets]` table for any that
    differ (`qaos data units decimal`, or `qaos data add --units`);
  - a mapping file: `units = "percent"` on a dataset;
  - in code: `DirectoryDatasetStore(root, units=...)`, `MemoryDatasetStore(units=...)` or `put(..., units=)`, and
    `SqlDatasetStore(..., units=...)`, one unit for all datasets or a mapping by id with `"*"` for the rest.
- A tool reading a dataset as returns refuses one that declares no units, saying where to declare them. Percent is
  divided by 100 when it is read; every figure is then computed on decimals. `list_datasets` shows each dataset's
  units.
- "As returns" means: `analyze_performance`'s `returns` and `benchmark`, `analyze_risk`'s `asset_returns` and
  `factor_returns`, `analyze_signal`'s and `run_backtest`'s `returns` (and the backtest's `benchmark`), and any
  firm tool parameter marked `Returns` or `ReturnsSeries` (the strategy store's `strategy_weights` and
  `strategy_backtest` among them). Weights, signals, prices, and a firm's `Series` and `Frame` take no units.
- The percent check is kept as a warning on decimal data that looks like percent, saying to check the
  declaration. It never changes a value or a unit.
- Values passed inline are decimals.

### 2. A date is a date

A dataset's dates, in the platform and in Quant Toolbox alike, are calendar dates, one row per date. A label with a
time of day is read as its date only at midnight, with no offset or a UTC one (`2026-01-30 00:00:00`,
`2026-01-30T00:00:00Z`), as pandas and spreadsheets export a date column. Any other time, or another offset, is
refused, naming the line and the date to write; it is never dropped. `tests/contract/test_input_rules.py` runs the
same labels through both.

### 3. Rows run oldest first

Rows are in date order, oldest first. A file that is newest first is refused, saying so and to reverse it; other
disorder is refused as before. Nothing is reordered.

## Consequences

- **Result change, by refusal:** a call that read returns from a store with no declaration now fails until the
  firm declares one. The migration is one line per store (`qaos data units decimal`, or `default = "decimal"` in
  `units.toml`), and the refusal says so. A firm whose administrator files percent declares that dataset
  `percent` and gets exact figures where it had warned figures before.
- A file stamped at a close (16:00) is refused until its dates are written alone.
- The firm-hub template's `publish` writes `units.toml` with its snapshot, and the census declares each fund's
  units at adoption, as an adopter would.
- [The input contract](../input-contract.md) states all three rules, with the missing values and the -100% bound,
  for anyone preparing data.
