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
- Tests: `tests/mock_funds/test_brackwater.py` (23 tests, under 1 s, offline).

```bash
uv run python examples/mock-funds/brackwater/facility/warehouse/build_brackwater.py /tmp/brackwater
uv run pytest tests/mock_funds/test_brackwater.py
```
