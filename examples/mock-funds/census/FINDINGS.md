# Census findings

Measured on 2026-12-05 against `release/1.0.3`, which carries Quant Toolbox reports R1. Run the
census with `census_run.py`. "Measured" means a test or the census table shows the finding.

## What held

- **Figures.** At every fund whose NAV file is readable and in fractions, `analyze_performance`
  matched the numpy-only known answers to within 1e-14 relative: annualized return, volatility, and
  maximum drawdown. `analyze_risk` matched portfolio volatility and gross exposure wherever the returns
  were complete. That covers daily, calendar-day, weekly, monthly, and quarterly data, leverage, and
  long/short books.
- **Frequency.** `list_datasets` inferred every fund's periods per year: 252, 365 (Kittering's crypto),
  52, 12, and 4. It also read Pellingham's Tokyo calendar as daily.
- **Missing data.** Assets with short history (Brackenridge, Oakhanger, Rosscarbery) were left out of
  risk, and the warning named them with their weight. Gaps and a late private sleeve (Northam) were
  stated row by row.
- **Speed.** The census makes 89 tool calls at 25 funds in 2.3 seconds of tool time, and writes 25 tear
  sheets in under a second more.
- **Generator bug found by the platform.** The census's own first drawdown answer left out the starting
  capital. The platform's figure was right.

## What changed because of it (in 1.0.3)

| # | Finding | Funds | Evidence | Change |
| --- | --- | --- | --- | --- |
| C1 | One unreadable file failed the whole `list_datasets`, so a client saw no dataset at all | yarrowby (repeated date), zennor (text column) | Listing returned `error` at both funds; the other datasets served fine | The listing leaves the file out and names it with its error; a tool reading it still refuses |
| C2 | Daily returns filed in percent passed silently: 543% annualized return, -99% drawdown, no warning, in the tool or the tear sheet | ulverston | Relative error 99; zero warnings | The percent check flags a typical return above what 200% annualized volatility shows (about 0.085 daily; 0.2 monthly, as before) in Quant Toolbox's `data.percent_like`, `quality`, and `tear_sheet`; every analytics tool passes the frequency, and `analyze_performance` checks the benchmark too |
| C3 | `analyze_risk` on 400 names returned 167 KB, of which 70 KB was 405 evidence statements that repeated the contributions table | lowther | Output size by key | Evidence states the ten largest contributors and the rest in one line: 95 KB |
| C4 | A cash sleeve, zero on every date, was reported only as a carried-forward price | dunmore, varley | The risk warning | Named as "a cash sleeve, or a price that never updates" |
| C5 | Quant Toolbox `risk.volatility_contributions` raised a numpy or `KeyError` message on empty, one-row, mismatched, or missing inputs, and gave a constant book a volatility of 1e-17 with percent contributions | boundary audit started by the census | Audit script, before and after | Each case refuses with what to pass; a constant book has zero volatility and undefined contributions |

## Left for later, with evidence

| # | Finding | Funds | Evidence | Next step |
| --- | --- | --- | --- | --- |
| L1 | Datasets are numeric only. A holdings file with a sector column cannot be served | zennor | C1's listing warning | String columns in table-shaped datasets (the 1.1 plan's mapped tables) |
| L2 | Once an asset is left out, `gross_exposure` is the gross of the assets kept (0.92 at Brackenridge, not 1.00). The warning states the weight left out, but the field's meaning shifts | brackenridge, oakhanger, rosscarbery | Census figures | An explicit `excluded_weight` field, an additive output, in 1.1 |
| L3 | Nothing compares the last observation with an as-of date. Northam's private sleeve, a quarter late, is dropped from the last row of risk with a row warning, but not called stale | northam | Risk warning | The 1.1 plan's C4 (stale data) |
| L4 | Daily tear sheets are 110 to 225 KB of HTML, mostly SVG points for 1,000 to 2,000 days | whitlock, jessamine, tidewater | Census sizes | Measure first; downsample only if a fund finds the page slow |
| L5 | `ReportOptions(toc=False)` cannot turn off the contents list of an HTML page with more than six blocks (documented behaviour) | every daily fund | The tear sheets | A design note for reports R2: leave it as is unless a fund asks |
| L6 | The Quant Toolbox audit's open questions: `present_value` reads NaN cash flows as 0 (documented, though the toolbox otherwise never imputes); a constant return series reports a volatility of 6e-17; one return is annualized with only a note | audit | Audit script | Owner decisions; each would change documented behaviour |
