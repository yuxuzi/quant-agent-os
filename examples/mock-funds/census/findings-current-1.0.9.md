# Current-version census review: 1.0.9 at 125 funds

Run on 2026-12-18 at repository HEAD `eefb4c3` (Quant-Agent-OS and Quant Toolbox
1.0.9). Command: `uv run python examples/mock-funds/census/census_run.py
/tmp/qaos-census-125`.

The run generated all 125 funds and recorded 570 observations: 125 each for
`list_datasets`, `analyze_performance`, `analyze_risk`, and `tear_sheet`, plus 35
each for `analyze_signal` and `run_backtest`. There were 511 `ok` and 59 `error`
observations. A failed call is not automatically a product bug: the census
intentionally contains malformed, ambiguous, or economically impossible inputs.
The main useful result is where the same planted issue receives inconsistent
handling across the tools and packages.

## What held

- On readable, ordinary NAV inputs, the generated known-answer checks were
  generally within about `1e-14` relative error. The census covers daily through
  quarterly data, non-USD books, long/short books, sparse histories, and up to
  400 assets.
- `list_datasets` returned `ok` for all 125 funds. The two intentional repeated
  return columns are rejected when consumed by `analyze_risk`, rather than
  silently treated as independent assets.
- The intended extreme-return refusals name the asset/date/value in the signal
  and backtest paths. Deliberately bad restatements, percent text, title rows,
  and summary rows also fail with actionable diagnostics in `analyze_performance`.

## Findings to improve

| Priority | Finding | Evidence | Recommended improvement |
| --- | --- | --- | --- |
| High | **A “current-version” data-quality path is split across tools.** The census's direct `DirectoryDatasetStore` adoption refuses several known repairable layouts (restatements, percent text, Excel serial dates, title lines, summary rows). `qf.check` / `qf.fix` can diagnose or repair many of these, but the platform's direct analytics path does not consume saved `qf.Rules` or a mapping-quality configuration. | 59 of 570 observations error. Repeated-date NAVs fail in `analyze_performance` and `tear_sheet`; percent-text and title/summary rows similarly fail both. The round-specific `findings-11d/toolbox.md` documents the same classes and their `qf` repairs. | Finish the planned mapped onboarding / serving loop so an operator can save reviewed rules once and analytics, reports, and generated apps read the same normalized view. Keep semantic and lossy fixes opt-in. Measure setup time and corrections, as the 1.0.4/1.1 plan requires. |
| Medium | **Date diagnostics disagree between analytics and tear sheets.** Excel serial NAV dates are recognized by `analyze_performance` as Excel serials, while `tear_sheet` gives a generic ISO-date `TableError` for the same data. | eyam and uffington: `analyze_performance` says the serial and its ISO equivalent; `tear_sheet` only says the value is not an ISO date. | Put date coercion/validation in a shared Quant Toolbox table/date reader and have analytics and report generation use it, preserving one consistent actionable message. |
| Medium | **NAV validation differs between analytics and tear sheets, and successful analysis can leave a damaged companion dataset undisclosed.** `analyze_performance` and tear sheets consume NAV; risk, signal, and backtest consume the separate returns file. Thus dovercourt's `analyze_performance` succeeds on valid NAV while the other three refuse its planted -157% return file. Separately, penhallow's `analyze_performance` refuses a NAV-derived -134.6% period return while its tear sheet succeeds on the same NAV. | dovercourt: performance `ok`, risk/signal/backtest `error`. penhallow: performance `error`, tear sheet `ok`. | Label each result with its source dataset and version. Apply the same impossible-period-return rule when computing from NAV in analytics and tear sheets. If a report intentionally reads only NAV, say so; do not let a successful result imply that the companion returns file was checked. |
| Medium | **User-facing raw-file guidance stops at “fix the file,” while the product already has reusable fixes.** The diagnostics point users to manually remove restatements / rewrite percent strings / normalize dates. The 1.1d Quant Toolbox round found reusable corrections for these exact patterns. | yarrowby, vellacott, hartington, buckden repeated NAV dates; nine percent-text NAVs; eyam/uffington Excel serial dates; edgecote, merriott, wolvercote, zeals summary rows. | Prefer shared, explicit `Rules` fixes where semantics are known and draft-only checks otherwise. Ensure each diagnostic's suggested operation is an available operation, and route users to the applicable `qf.check` / `qf.fix` / saved-rules workflow. |
| Low | **Large daily tear sheets remain heavy.** | Largest HTML outputs: whitlock 224.9 KB, cotterstock 223.8 KB, westleigh 223.2 KB; several others exceed 200 KB. This is already noted as L4 in `FINDINGS.md`. | Keep as a measured UX follow-up: test render/open time with a browser on the largest examples, then downsample charts if the page feels slow while keeping headline metrics exact. |

## Quant Toolbox candidates

The strongest reusable boundary is a table-ingestion and normalization layer:

1. One typed reader for date parsing, duplicate/restated keys, units, missing
   values, summary rows, and source provenance, shared by analytics, tear sheets,
   mappings, and generated apps.
2. One reusable return-series validator for finite values, simple-return lower
   bounds, fraction/percent plausibility, and consistent asset/date diagnostics.
3. Reusable rules and report notices that say which transformation was applied,
   which cells changed, and whether it was structural, semantic, or lossy.

The census already confirms `quant_toolbox.quality.frame` as the home for common
pandas quality operations and `quant_toolbox.data` for typed tables. The current
gap is unifying the product paths around those primitives, not adding another
fund-specific helper.

## Scope and interpretation

This is a product-path census, not a claim that all 59 errors are bugs. Most are
the expected refusal of planted bad inputs before an operator applies a quality
rule. The report highlights cross-tool inconsistency and the missing end-to-end
quality workflow. Round-specific tests remain the evidence for individual fixes.

## Follow-up in this PR

- `data.parse_dates` now identifies Excel serials and gives the same conversion advice as
  `data.load_csv`; the census's tear-sheet path therefore explains eyam and uffington consistently
  with analytics.
- `report.tear_sheet` now rejects simple returns below -100% with the date and value, preserving a
  likely percent-units diagnosis. This aligns the generated report with the platform analytics
  refusal. The lower-level `performance.analyze` retains its quality-warning behavior for
  percent-like inputs. The separate returns file at dovercourt remains outside NAV-based analytics
  and tear-sheet calls.
- The end-to-end saved-rules path remains open under step 3 of the [1.1 plan](../../../docs/plans/release-1.1.md#where-11-stands-2026-12-18). It is the route to normalize reviewed structural fixes once and use them across mapped analytics and reports; semantic and lossy transforms remain opt-in.
- Tear-sheet size remains a measured UX follow-up; no chart downsampling change is included here.
