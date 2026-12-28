# Brackwater Multi-Asset (fictional)

A multi-asset research and simulation model of the kind a firm builds over years: market and FX
data, portfolio rules, covariance estimates, sleeve backtests, a nested total, attribution, and a
trading worksheet. Every name, number, and file here is fictional and generated. The point is to
rebuild such a model on qaos 1.1 in the order a rebuild plan would take, compare each step with the
legacy model's approved run, and record where the platform falls short: see
[FINDINGS.md](FINDINGS.md).

## The model

| Part | What it does |
| --- | --- |
| Data | 14 instruments in five currencies (four FX forwards, six commodity futures, four equity indices), 520 weekdays from 2025-01-06, daily FX and cash rates. 40 closes are missing on one market's holiday; the model carries the last close forward |
| Returns and risk | Weekly non-overlapping returns (x 52), five-day overlapping returns (x 252 / 5), a weekly sample covariance blended with a daily EWMA (63-day half-life), shrunk 30% toward constant correlation |
| Sleeves | FX carry (weekly, 6% risk target), commodity trend (an `eval`'d configuration expression; trades only when the ex-ante tracking error of its drifted book passes 1%), equity inverse-volatility (monthly) |
| Engine | Per bar: price and FX P&L, cash on the unfunded balance and financing when it is negative, a positioning fee on gross notional, a turnover fee per unit of traded notional by asset class, a one-day trading lag |
| Total | 40 / 40 / 20 in the three sleeves' NAVs, rebalanced at month ends; the look-through book |
| Attribution | P&L by source linked over the period (Carino), Euler risk contributions under the blended covariance, the FX sleeve's expected carry |
| Outputs | Reference CSVs (NAV, holdings, P&L by source, covariance) and a trading worksheet |

The model is a pipeline of named tasks (`model.data`, then a nested `risk` pipeline, then sleeves,
total, attribution, worksheet), each passing its result to later tasks by name.

## Layout

- `facility/warehouse/build_brackwater.py` writes the vendor files and runs the legacy model for
  its reference outputs and `known_answers.json`.
- `facility/legacy/brackwater_msp/` is the legacy model, untyped, with no platform import.
- `site/brackwater_rebuild.py` is the rebuild on Quant Toolbox 1.1. What the toolbox lacks is
  marked `firm code:`.
- `site/brackwater_app.py` serves one read-only calculation (blended-covariance risk
  contributions) through `FirmApp`. The backtest, the pipeline, and the worksheet stay the firm's
  own commands.
- `facility/warehouse/brackwater_scenarios.py` is ten market scenarios (a 2008 drawdown to crude
  below zero) that `build(out, seed, scenario)` applies before writing the files.
- Tests: `tests/mock_funds/test_brackwater.py` (223 tests, about 5 s, offline): every parity check
  without a scenario and under each of nine scenarios; under the tenth, crude at -37.63, the rebuild
  must refuse.

## What holds on any seed

The tests build the fund from `DEFAULT_SEED`. `QAOS_BRACKWATER_SEEDS=20261225-20261324` (a range, a
list, or both) runs every parity check on each seed; all 100 seeds pass.

**Exact on every seed** (as tested): the closes, the USD returns, the blended covariance, the Euler
volatility, the legacy `tasks_run`, the cash and positioning-fee sums, the number of rebalance
decisions, the nested total (1e-12), and the final NAV of each sleeve (1e-4 relative; measured to
about 1e-15).

**Bounded, not equal.** Since 1.1.2 (BA-40) the toolbox's book drifts by its net return, as the
legacy one does, but a bare run (no cash, no fees) drifts by less, so its book differs from the
legacy one by a small gap `dh[t] = held_ours[t] - held_legacy[t]`. Two comparisons depend on it:

- Gross return. The legacy `price + fx` is exactly `held_legacy . usd`, so per bar
  `gross - price - fx = dh[t] . usd[t]` (checked to 1e-12; the largest on 100 seeds is 1.6e-5) and
  `|gross - price - fx| <= sum_j |dh[t, j]| |usd[t, j]|`.
- Turnover fee at twice the one-way rate. Both models charge `rate . |target - book before the
  trade|` on the same target, where the book before the trade is `held[t-1] (1 + usd[t-1]) /
  (1 + net[t-1])` (the legacy net is the sum of its five P&L sources). By `||a| - |b|| <= |a - b|`
  a bar's cost differs from the legacy fee by at most `sum_j rate_j |before_ours - before_legacy|_j`
  (one-way rate, per bar), and the ratio of the sums differs from 1 by at most the sum of those
  bounds over the legacy fee. Over 100 seeds the largest per-bar measured / bound is 1.0 (the bound
  is reached when the gaps' signs agree), and the ratio's largest deviation is 0.0040 for `fx_carry`
  (0.056 of its bound) and 0.00016 for `eq_rp` (0.013 of its bound).

**Fixtures of the default seed** (asserted only there): `fx_carry` cash sum 0.0984, `cmdty_trend`
positioning fee 0.0028, 285 `cmdty_trend` decisions, and a legacy NAV more than 0.10 above the bare
`fx_carry` one. On any seed the tests assert what they stand for: the decisions equal the legacy
count, and the legacy NAV exceeds the bare one by the sleeve's net financing (cash less fees)
times the bare NAV, to within 0 to 12% (measured, not derived: 1.04 to 1.07 on 100 seeds).

```bash
uv run python examples/mock-funds/brackwater/facility/warehouse/build_brackwater.py /tmp/brackwater
uv run pytest tests/mock_funds/test_brackwater.py
```
