# Halyard Systematic Macro (fictional)

A systematic macro and managed-futures (CTA) fund on its own servers, with SQLite as its database.
Every name, number, and document here is fictional and generated. The point is to adopt the
platform at a fund of this shape and record where it falls short: see [FINDINGS.md](FINDINGS.md).

## The fund

24 futures across equity indices (6), rates (6), FX (4, quoted in USD) and commodities (8), each
with two or three contract months, so a continuous series needs a roll. Prices in five currencies
(AUD, EUR, GBP, JPY, USD) with daily USD FX. 300 weekdays from 2026-01-02. The calendar roll switches
a root to its next contract five weekdays before the expiry.

## What is served

`site/halyard_server.py` serves the platform's analytics, research search, and four fund tools in
`site/halyard_tools.py`: a time-series momentum signal (21, 63 and 126 rows), volatility-targeted
weights (10 percent annual, capped at 2.0), annualised carry between the two nearest contracts, and
the book's P&L in USD with peak initial margin. Datasets come from `site/halyard_store.py`: SQL
declarations on the platform's `SqlDatasetStore`, plus four derived datasets (the back-adjusted
continuous price, its log returns, its 63-row momentum, and each contract's FX).

## Run it

```
uv run python examples/mock-funds/halyard/facility/warehouse/build_halyard.py ./halyard-estate
HALYARD_SQL_URL=sqlite:///$PWD/halyard-estate/halyard.sqlite \
  uv run python examples/mock-funds/halyard/site/halyard_server.py
uv run pytest tests/mock_funds/test_halyard.py -q --no-cov
```

## Planted truths (`known_answers.json`)

Each is computed by plain loops in the generator and checked against the tools to 1e-9: the trend
signals and volatility-targeted weights of every root on 2026-10-30; the annual carry of every root on
2026-02-02 (exactly the planted basis); the continuous price at the end of the window; the book's USD
P&L and peak margin. The tests also cross-check the legacy `halyard_quant` package.
