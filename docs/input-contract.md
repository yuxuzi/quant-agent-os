# The input contract

What a dataset must be for the platform's tools to read it, and what each rule refuses. Write a firm's
exports to it, and check a new feed against it before serving it. The same rules hold in Quant Toolbox's
`load_csv` and `Table`, and the platform never repairs an input on a guess: it refuses, naming the line
and the fix. [Decision 0047](decisions/0047-declared-inputs.md) set the first three rules.

## 1. Return units are declared

Every dataset a tool reads as returns must declare its units: `decimal` (0.012 for 1.2%) or `percent`
(1.2). Nothing infers units from the values: a money-market fund in percent looks like any fund in
decimals.

| Where the data is | How to declare |
| --- | --- |
| A folder of CSV files (the server's datasets folder) | `qaos data units decimal` writes `units.toml` beside them; `qaos data units percent --id admin_nav` declares one that differs; `qaos data add FILE --units percent` declares one as it is added |
| A mapping file | `units = "percent"` on the dataset |
| Code | `DirectoryDatasetStore(root, units="decimal")`, `MemoryDatasetStore(units=...)` or `put(id, frame, units="percent")`, `SqlDatasetStore(..., units={"*": "decimal", "admin_nav": "percent"})` |

```toml
# units.toml, beside the CSV files
default = "decimal"

[datasets]
admin_nav = "percent"
```

- **Read as returns:** `analyze_performance` (`returns`, `benchmark`), `analyze_risk` (`asset_returns`,
  `factor_returns`), `analyze_signal` and `run_backtest` (`returns`, and the backtest's `benchmark`), and any
  firm tool parameter marked `Returns` or `ReturnsSeries`, such as the strategy store's `strategy_backtest`.
  Weights, signals, and prices take no units.
- **Undeclared:** the call is refused, saying where to declare. **Percent:** every value is divided by 100
  when read. **A broken `units.toml`** (an unknown unit or key) refuses every read of the folder.
- **A check, never a conversion:** decimal data that looks like percent is warned about, saying to check the
  declaration. `list_datasets` and `qaos data list` show each dataset's units.
- Values passed inline are decimals.

## 2. One row per date

- The first column is the index: ISO dates (`2026-01-30`), compact ones (`20260130`, `202601`), or
  `2026/01/30`. Day-first or month-first text is read only where a whole column reads one way.
- **A time of day is refused, never dropped.** A stamp is read as its date only at midnight, with no offset or
  a UTC one (`2026-01-30 00:00:00`, `2026-01-30T00:00:00Z`), as pandas and spreadsheets export a date column.
  `2026-01-30 16:00:00`, or midnight at another offset, is refused, naming the line and the date to write.
- A date appears once. A repeated date (a restatement) is refused, naming the lines.

## 3. Oldest first

Rows run in date order, oldest first. A file that is newest first is refused, saying to reverse it; other
disorder is refused as out of order. Nothing is reordered for you.

## 4. Numbers and missing values

- Every column but the index is numeric. A missing value is blank, or one of `NA`, `N/A`, `NaN`, `null`,
  `none`, `#N/A`, `#NA`, `#N/A N/A` (any case). The platform's datasets and Quant Toolbox read the same list
  (`tests/contract/test_missing_cells.py`). `-` is refused: it may mean zero.
- Percent text (`1.5%`), accounting parentheses (`(0.53)`), a title above the header, a summary row, and a
  source line below the data are refused, each naming what to change.
- Comma-separated, with decimal points. A semicolon-separated export (decimal commas) is refused, saying so.

## 5. Returns are above -100%

A simple return below -1 means a price crossed zero (crude oil in April 2020) or a mistyped value. The
analytics tools and `walk_forward` refuse it, naming the asset and the date. Model an instrument whose price
can be negative by its P&L in money. A return of exactly -1 is a total loss.

## Checking a feed

`qaos data add FILE --units decimal` validates the file against rules 2 to 4 as it adds it, and
`check_dataset` reports gaps, stale runs, outliers, and splits. The census's
[delivery scenarios](../examples/mock-funds/census/README.md) show each rule's refusal at 125 funds.
