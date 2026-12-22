# 1.1: what a multi-asset model needs to be rebuilt on qaos

Status: accepted by the owner on 2026-12-21 for 1.1.0, before the tag: A1–A3 and B1–B6, with the
recommendations of decisions 2 (the cost basis is wording only) and 3 (drift with cash). Part C waits for 1.2.
It is step 9b of [1.1's plan](release-1.1.md). It does not authorize a release; the 1.1.0 tag waits for the
owner's word.

Done on 2026-12-22 for 1.1.0 (see [1.1's plan](release-1.1.md#where-11-stands-2026-12-19)).

## Why

A firm's multi-asset research and simulation model (market and FX data, covariance estimates,
strategy sleeves, a backtest with cash, fees and lag, a nested total, attribution, and trading
worksheets) is the kind of system a firm rebuilds on qaos one step at a time, comparing each step
with its approved runs. A mock of such a model, [Brackwater](../../examples/mock-funds/brackwater/README.md),
was rebuilt on main at `ea29d37` ([findings](../../examples/mock-funds/brackwater/FINDINGS.md)).

Data, returns, weekly sampling, the blended covariance, Euler risk, and the nested total all match
the legacy model exactly. The backtest is where it falls short. It has no cash or financing (10%
of NAV over two years on an unfunded sleeve), and a rule cannot hold its drifted book, so a
tracking-error band cannot be written. Its turnover fee is half the legacy fee at the same rate,
and `walk_forward` crashes on per-asset rates.

## When

Part A is bugs and wording, and fits the release candidate. Part B adds public names, so it needs
the API lock and a changelog entry. The strategy protocol moves to `quant_strategies` in 1.1 (step
9a of [the firm-owns plan](release-1.1-firm-owns.md)), so B1 lands there before its first release
and never needs a later minor. Part C waits for 1.2 unless the owner pulls an item forward.

## A. Fixes for the release candidate

| # | Change | Findings | Where | Done when |
| --- | --- | --- | --- | --- |
| A1 | `walk_forward` and `Strategy` take per-asset `cost_bps`, as `run_backtest` does; the conventions text names a per-asset rate instead of formatting an array | BW-11 | the strategy protocol (`quant_strategies`, and the toolbox's frozen copy) | The Brackwater test flips: an array of four rates runs, and its costs equal `run_backtest`'s |
| A2 | State the cost basis everywhere a cost is reported: "per unit of one-way turnover (half the sum of absolute trades); a fee per traded notional is twice this rate" | BW-12 | `StrategyResult.conventions`, the `run_backtest` and `Strategy` docstrings, the `strategy-backtest` application's output | Wording tests in the protocol's suite; `tests/contract/test_docs.py` passes |
| A3 | An exception raised inside a rule is re-raised as `StrategyError`, naming the strategy, the bar, and the date when given | BW-18 | `_decide` in the protocol | A rule that indexes one bar too early gets a message with its name and bar |

## B. Additions for 1.1.0 (public names: API lock and changelog)

| # | Change | Findings | Shape | Known-answer test |
| --- | --- | --- | --- | --- |
| B1 | **Hold the drifted book.** A rule may return `None` to mean no trade (the drifted book is kept), and `History.drifted` gives the book at this close after drift, before any trade | BW-10 | `quant_strategies` protocol: `History.drifted`, `None` accepted from a rule; limits checked only on weights returned; `decisions` records only trades | Brackwater's trend sleeve with a 1% tracking-error band trades 285 times and meets the legacy NAV within 1e-4 |
| B2 | **Cash and financing.** `run_backtest(..., cash_return=, funded=, financing_spread=)`: the unfunded balance (one minus the funded weight) earns `cash_return` per bar, a negative balance pays the spread too, and drift divides by the total return | BW-8, BW-9 | Keywords off by default, so every existing result is unchanged; `walk_forward` passes them through; `BacktestResult.cash` per bar | Brackwater's FX carry and equity sleeves meet the legacy NAV within 1e-4 without the firm's overlay |
| B3 | **Holding cost.** `run_backtest(..., holding_bps=)`: one rate or one per asset, per year, on gross notional, accrued per bar | BW-13 | Keyword off by default; `BacktestResult.holding_costs` | The trend sleeve's positioning fee, 0.0028 of NAV, to 1e-9 |
| B4 | **Covariance estimators.** `risk.sample_covariance(returns, periods_per_year)`, `risk.shrink_covariance(covariance, target="constant_correlation" or "diagonal", intensity=)`, `risk.blend_covariance(matrices, weights)` | BW-15 | numpy only | Brackwater's blended, shrunk matrix to 0.0 |
| B5 | **Per-column fill.** `align_to_calendar(..., fill="each")` also fills a NaN cell from that column's previous session, for one market's holiday on another market's session | BW-14 | A new value of the existing literal; `"previous"` keeps its meaning | Brackwater's 40 missing closes filled, prices equal to the legacy fill |
| B6 | **Linking.** `performance.link_carino(period_effects, period_returns)` returns effects that sum to the compounded total | BW-16 | numpy only; the attribution module's "not done" line updated | Brackwater's five sources to 1e-9 |

## C. After 1.1 unless pulled forward

| # | Change | Findings | Why it waits |
| --- | --- | --- | --- |
| C1 | An `fx` standard table (date, currency, quote, value, source) | BW-19 | Decision 0037 fixes seven tables; an eighth is a contract decision |
| C2 | `validate` warns about a column the table does not define | BW-19 (Halyard F3) | It changes what a passing mapping reports |
| C3 | Fractional `periods_per_year` in the annotations, and `check_frequency` accepting an overlapping-window convention by name | BW-17 | The metrics already accept 50.4; this changes signatures and the lock |
| C4 | `risk.look_through(parent_weights, child_books)` and per-asset contributions on `BacktestResult` | BW-21 | Small, but each is a new name with little demand so far |
| C5 | A `qf.compare` cause for a gap that grows steadily (a missing accrual) | BW-20 | A new cause kind needs its own false-positive measurement |
| C6 | A guide to rebuilding a firm's model: the pipeline stays the firm's (decision 0016), each step is compared with approved runs by `qf.compare`, and only read-only calculations are served. Worksheets stay commands and authorize no trade | BW-22 | Docs; it can ship in any patch |

## Not proposed

- A pipeline or task runner in qaos: clients orchestrate, and the firm's pipeline is its own code
  (decisions 0016 and 0044).
- Strategies from configuration expressions: a firm registers reviewed strategies explicitly.
- Any tool that writes a trading worksheet or places an order: writes to the user's machine stay
  commands.

## Decisions for the owner

1. **Scope.** Recommend A1–A3 and B1–B4 for 1.1.0. B1 lands before `quant_strategies` first ships,
   and B2–B4 are additive keywords and functions, off by default. B5 and B6 are small and can join
   them or wait. Everything in C waits.
2. **The cost basis (A2).** Recommend wording only: changing what `cost_bps` means would change every
   recorded result. A `cost_per="traded"` keyword can come later if firms ask.
3. **Drift with cash (B2).** With `cash_return` set, the book drifts by the total return, cash
   included, as the legacy engine and most production engines do. Without it, behaviour is unchanged.

## Exit criteria

- `tests/mock_funds/test_brackwater.py` flips each accepted finding from "cannot" to "matches", with
  the tolerance above; the firm's overlay in `site/brackwater_rebuild.py` is deleted for each
  accepted item, and the lines removed are reported.
- Quant Toolbox's API lock and `packages/quant-toolbox/CHANGELOG.md` list every new name; the public
  API lock lists `quant_strategies`' additions.
- The tool lock is unchanged: no served tool changes in this plan.
- The full suite, ruff, format, and strict mypy pass; the release candidate is redone as step 8 of
  the firm-owns plan says.
