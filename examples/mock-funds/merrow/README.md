# Merrow Partners (fictional)

A multi-manager equity long-short platform: eight pods (PM teams), each with its own book and risk
limits (gross 2.0, net 0.30, beta 0.5, a drawdown stop at -5%), and a central risk team that sees
every pod. Every name, number, and document here is fictional and generated. The point is to adopt
the platform at this kind of firm and record where it falls short: see [FINDINGS.md](FINDINGS.md).

## The fund

400 fictional equities in five sectors, 250 business days from 2026-01-02, a market factor and five
sector factors, and eight pods of about 60 names each (overlapping). Pod 7 is long the Energy names
and has a planted 26-day Energy slump, so its drawdown stop and net limit breach.

People and roles (`facility/access.toml`): `pm-pod-01` to `pm-pod-08` (each PM sees only that pod's
weights and returns, plus market data), `risk` (every pod, the firm, and every tool), and
`operators` (server status only).

## Where the data lives (AWS and PostgreSQL, modelled locally)

| Real | Stand-in here |
| --- | --- |
| PostgreSQL on RDS, the six standard tables (decision 0037) | `estate.sqlite`, written by `facility/warehouse/build_merrow.py` with the same table and column names |
| S3 research prefix | `facility/research/`, three short notes, one with an injected instruction |
| Cognito groups | the groups in `facility/access.toml` |

## What is served

`site/merrow_server.py` serves the platform's analytics, research, and four fund tools in
`site/merrow_tools.py`: `merrow_limit_check`, `merrow_firm_exposure`, `merrow_allocate`, and
`merrow_drawdown_stop`. Datasets come from `site/merrow_store.py`, which is the platform's
`SqlDatasetStore` with one declared SQL per dataset (21 in all). `site/merrow_acceptance.toml` holds
the agreed cases.

The legacy spreadsheet helpers in `facility/legacy/merrow_quant/` are kept for comparison.

```
uv run python examples/mock-funds/merrow/facility/warehouse/build_merrow.py ./merrow-estate
MERROW_ESTATE=./merrow-estate/estate.sqlite uv run python examples/mock-funds/merrow/site/merrow_server.py acceptance examples/mock-funds/merrow/site/merrow_acceptance.toml
uv run pytest tests/mock_funds/test_merrow.py -q --no-cov
MERROW_ESTATE=./merrow-estate/estate.sqlite uv run python examples/mock-funds/merrow/site/merrow_measure.py 20
```

## Planted truths (`known_answers.json`)

Pod 7's gross (1.6), net (0.35, a breach), ex-ante and 60-day realised beta, and its drawdown on
2026-10-08; its first stop breach (2026-03-18); the firm's netting offset on that day; and pod 4's
capital share by trailing Sharpe. Each is computed by plain numpy in the generator, not by the tools,
and the tools reproduce it to 1e-9.
