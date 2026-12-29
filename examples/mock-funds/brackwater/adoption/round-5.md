# The fifth Brackwater round: migrating the hub to 1.4's published snapshot

Round 5 upgraded the hub that [round 4](round-4.md) left on 1.3.2, on Brackwater's warehouse (`BW_MKT`, mocked with
SQLite), by following the changelog's "Upgrading a hub made before 1.4" as written. 1.4 makes a served answer the
hub's own run: `publish` writes one snapshot of everything a run reads, and the server builds its store from it,
never from the warehouse. Findings BA-145 to BA-147 continue the numbering; the round itself found two more gaps in
the platform and two in the steps, all fixed before 1.4.

## Why: what the hub served on 1.3.2

On Brackwater's warehouse, monthly rebalance, 5 bp, a served `strategy_backtest` against the hub's own run:

| Strategy | Served on 1.3.2 | `bw backtest` = served on 1.4 | Market |
| --- | --- | --- | --- |
| `trend.example` | +0.73% | +8.51% | default |
| `carry.example` | +23.36% | +32.84% | default |
| `msp.eq_rp` | +1.17% | +9.08% | carried |

The 1.3.2 server left out the cash rate on an unfunded futures book and the delisting convention (BA-145), read the
carry series from the warehouse (BA-146), and ran `msp.eq_rp` on the default market's returns, holidays zeroed,
where its legacy model carries closes over a holiday (BA-147).

## The upgrade, as run

| Step | Command or change | Measured |
| --- | --- | --- |
| 1. Pin | `qaos hub qualify`, then `qaos hub upgrade <main commit>` | qualify: every check of the generated hub and joined project passed; upgrade: 36 passed, 2 skipped on the demo, 35 passed, 3 skipped on Brackwater's warehouse, unchanged |
| 2. Reference | `qaos app new agent-tool/firm-hub reference` asks the prefix only at a terminal | written as a spec with `[answers] hub_prefix = "bw"` and `qaos app create SPEC --yes --no-checks`; the step now says so |
| 3-9. Files | `core/snapshot.py`, `Market.walk_inputs`, `build_store`, `walk`, `publish`, the server, `tests/test_served.py` | copied; two markets as firm code (below) |
| 10. Windows | `server/data/.gitattributes` | added; the step was missing until main's Windows jobs failed on the template's own snapshot |
| 11. Publish | `bw publish` | 10 datasets (default and carried markets), 512 bars |
| 12. Check | `qaos hub check`, then the tests on Brackwater's warehouse | demo: 42 passed, 5 skipped; Brackwater's warehouse: 44 passed, 3 skipped, `eq_rp`'s legacy parity included |

## What 1.4 took from the round

| Finding | What the round hit | In 1.4 |
| --- | --- | --- |
| BA-145 | A served backtest left out the cash rate and the delisting convention | `Store(run_inputs=)`; the store gives every served run the hub's inputs |
| BA-146 | The carry series was read from the warehouse on the server; the documented image has no URL or driver | the server reads the published snapshot only |
| BA-147 | `msp.eq_rp` runs on carried closes, but the store had one market, and a served call on another market's returns answered | `run_inputs(name, returns)` chooses inputs per strategy, and `Store.weights` calls it; `Market.walk_inputs` refuses returns whose values are not the market's own. Brackwater names its markets (`MARKETS`, `MARKET_OF`) as firm code |
| (round) | `Store.walk` merged a caller's run keywords with the store's, so the hub's walk on a deliberately broken market got the configured market's inputs as well | a walk given any run keyword uses only those given |
| (round) | The steps had no way to set the prefix without a terminal, and no `.gitattributes` | both added to the changelog's steps |

On Brackwater's warehouse both markets hold the same 17 instruments and dates; only the values differ. A check of
shapes would have let `eq_rp` run on the default market's returns with the carried market's masks; the value check
refuses it, naming the dataset to use (`carried-returns`).

## Still open

- **A holiday's FX move** (decision 0046's zero rule), carried since 1.3.2.
- **BA-143's `[connection] session_sql`** was never migrated into this hub (round 4 took other files). It reads
  SQLite, so nothing fails; an Oracle connection would need it.
