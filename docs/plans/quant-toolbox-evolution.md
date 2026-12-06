# Quant Toolbox evolution plan

**Purpose:** make the shared investment-analytics library more robust, approachable, efficient,
and high quality without turning it into a large framework. This is a proposal and sequencing plan,
not a commitment to add every capability. Preserve the NumPy-only required dependency, stable API,
explicit financial conventions, and optional integrations.

## Starting point

Quant Toolbox already provides typed table and panel data, performance analytics, risk, signal
research and backtests, reports, audit/run metadata, and testing helpers. Eight deterministic mocked
portfolio contexts are in [`packages/quant-toolbox/examples/use_cases.py`](../../packages/quant-toolbox/examples/use_cases.py):
equity long/short, global macro, stat arb, credit opportunities, private equity NAV marks, venture
capital vintages, private real estate, and endowment/multi-asset. They reuse current APIs; they do not
imply dedicated PE/VC cash-flow analytics. The private-market samples use smoothed return proxies,
not IRR, and should be read with the stated limitations.

## Guardrails

- Keep one small public API per concept; prefer clear functions and typed results over registries,
  plugin systems, or an all-purpose portfolio framework.
- Preserve import layering and only NumPy as a mandatory runtime dependency.
- No synthetic example should be presented as evidence of a live strategy's performance.
- Any financial convention is explicit, documented, and covered by known-answer tests; undefined
  results remain undefined rather than being silently imputed.
- An API change requires an API-lock update and an Unreleased changelog entry. Dependencies,
  permissions/security defaults, CI/release workflow changes, and version bumps require owner review.

## Phased work

### 1. Make the common path easier

- Improve the quick-start with end-to-end examples for loading a table, checking it, analyzing
  returns, computing book risk, and writing a report.
- Add small typed result summaries or examples only where they remove repeated boilerplate; avoid a
  new umbrella facade that duplicates the subpackage APIs.
- Add clear input-shape, date-order, finite-value, units, and frequency guidance to the relevant
  functions and error messages.
- Keep examples runnable with NumPy alone and deterministic seeds.

**Exit:** a new user can adapt one example without needing platform knowledge; examples make no
unverified performance claims.

### 2. Strengthen correctness and failure behavior

- Audit boundary cases across public APIs: empty/single-row inputs, duplicate or unsorted dates,
  NaN/inf, zero variance, shape mismatches, extreme values, and integer/float coercion.
- Expand known-answer tests for financial identities and add deterministic randomized invariant
  checks where they meaningfully cover broader input space (e.g. Euler shares, weights, round trips).
- Ensure optional integrations fail locally with actionable `MissingExtraError` messages and that
  NumPy-only imports remain clean.
- Review JSON/report serialization for non-finite values, dates, escaping, and large outputs.

**Exit:** edge conditions are consistent and intentional, with regression cases for every fixed bug.

### 3. Improve measured efficiency

- [Opt-in NumPy-only benchmark harness](../../packages/quant-toolbox/benchmarks/benchmark.py) covers
  large return series, rolling metrics, risk decompositions, backtests, and Markdown report
  serialization. It records workload dimensions and runtime versions, warms each operation once,
  and reports repeated timings without pass/fail thresholds; it does not measure peak memory.
- Profile before optimizing; target avoidable temporary arrays and repeated covariance/rolling work.
- Keep vectorized NumPy implementations readable and compare optimized paths against the known-answer
  suite. Do not add a cache or compiled dependency without measured benefit.

**Exit:** each optimization names workload, baseline, measured change, and memory implications.

## Status (2026-12-05)

- **Phase 1 — partly delivered:** eight deterministic, synthetic contexts run from
  `examples/use_cases.py`, each stating its simulated status and its interpretation limits. A README
  quick-start that walks the same path is still open.
- **Phase 2 — started, not a complete audit:** 1.0.2 made `performance.analyze` refuse duplicate or
  descending dates, `data.period_noun` refuse a nonpositive count, and `data.model.validate` report
  unequal column lengths instead of raising. Unknown columns in a table stay accepted, so a fund can
  carry its own terms (R3-G7); a mapping that names a column its source lacks is refused instead
  ([1.0.4 plan](release-1.0.4.md), C2). The remaining boundary audit and the optional-integration and
  serialization review are open.
- **Phase 3 — baseline harness delivered; no optimization attempted:** on Python 3.13.15 / NumPy
  2.5.4, with seed 2026, 2,500 bars, 40 assets, one warm-up and five timed repetitions, median
  seconds were: `analyze` 0.002798, rolling volatility 0.000428, Euler contributions 0.000043,
  backtest 0.011414, and Markdown rendering 0.000044. This local timing baseline is not a target or
  cross-machine comparison; peak memory was not measured.
- **Phase 4 — intentionally gated:** no user evidence currently justifies choosing a private-market
  cash-flow convention or implementing XIRR. The PE/VC examples explicitly do not estimate IRR.

### 4. Add investment-domain breadth only when validated

Candidate work, ordered by evidence and demand:

1. **Portfolio diagnostics:** cleaner examples around group exposures, liquidity, stress, and risk
   contributions (mostly composition of existing functions).
2. **Private-market cash flows:** if requested by users, define dated contributions/distributions,
   valuation/NAV treatment, XIRR root selection, and convention notes first; then add small typed
   functions and known-answer cases. Do not infer IRR from smoothed NAV returns.
3. **Attribution and fixed income:** add only narrowly defined attribution/risk calculations with
   clear data requirements, conventions, and independent known-answer references.

**Exit:** each domain feature has a user, explicit inputs and assumptions, known-answer references,
and a small API surface before implementation begins.

### 5. Release discipline

- For each user-visible change, document behavior and limitations in the package changelog and
  product docs; update the API lock only for intentional public API changes.
- Follow repository instructions to run tests, lint, format, and type checking before release work.
- Use the isolated NumPy-only package test command to preserve the standalone-package promise.

## Not planned

No execution/trading integration, pricing vendor, portfolio optimizer, automatic strategy selection,
LLM integration, dynamic plugin discovery, or required pandas/database dependency. These would add
operational and conceptual complexity beyond the toolbox's role as a small calculation library.
