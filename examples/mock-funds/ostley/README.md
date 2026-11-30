# Ostley Pension Investments (fictional)

The in-house investment arm of a defined-benefit pension scheme running liability-driven investing:
a gilt and swap hedge book, a growth portfolio, and cash collateral under a credit support annex. Every
name, number, and document here is fictional and generated. The point is to adopt the platform at a fund
of this shape and record where it falls short: see [FINDINGS.md](FINDINGS.md).

## The scheme

| Part | What it holds |
| --- | --- |
| Liabilities | 60 annual payments, fixed and inflation-linked (real), from 2027 |
| Hedge book | 20 nominal gilts, 10 index-linked gilts, six receiver swaps |
| Growth portfolio | 36 monthly returns |
| Collateral | Cash under CSA-1 (one account, GBP 420m; the CSA-2 gilt account holds no cash and is not in the dataset) |
| Valuations | Twelve quarterly valuations of assets and liabilities; 2025 Q3 liabilities restated |

Curves are nominal and real zero rates by tenor (1 to 50 years), 36 month-ends to 2026-11-30.

## Where the data lives (Azure, modelled locally)

| Real | Stand-in here |
| --- | --- |
| Azure SQL database, the fund's own tables | `facility/warehouse/build_ostley.py` writes `ostley.db` (SQLite) with the same table names |
| Entra ID groups in the token | `facility/access.toml`, five roles |
| Research documents in a blob container | `facility/research/`, four notes, one with an injected instruction |
| The risk team's 2019 pack | `facility/legacy/ostley_quant/`, untyped, five functions |

## What is served

`site/ostley_server.py` serves the platform's analytics (`analyze_performance`, `analyze_risk`,
`analyze_signal`, `run_backtest`), research search, and five LDI tools in `site/ostley_tools.py`:
liability PV and PV01 and IE01, interest-rate and inflation hedge ratios, funded status over the valuation
vintages, collateral headroom under a +100bp parallel rise, and a cash-flow matching table by year.
Datasets come from `site/ostley_store.py`: one declarative `SqlDataset` per dataset id, read by the
platform's `SqlDatasetStore`. `site/ostley_acceptance.toml` holds the agreed cases.

```
uv run python examples/mock-funds/ostley/facility/warehouse/build_ostley.py ./ostley-estate
OSTLEY_SQL_URL=sqlite:///$PWD/ostley-estate/ostley.db uv run python examples/mock-funds/ostley/site/ostley_server.py
uv run pytest tests/mock_funds/test_ostley.py -q --no-cov
```

## Planted truths (`known_answers.json`, each with its convention)

Liability PV and PV01 at 2026-11-30; an interest-rate hedge ratio of about 0.99 and an inflation hedge
ratio of about 0.50 (the inflation hedge is half of the liability); a collateral headroom of about 204 of
420 under +100bp after a swap book loss of about 216; a 2035 cash-flow shortfall. Each is computed by plain
loops in the generator that share nothing with the tools, and the tools reproduce them to 1e-6.
