# The third Brackwater round: deploying on the fund's own server with less work (1.3.1)

The same fictional firm, Brackwater, deployed qaos again, this time as a deployer would on the fund's own server, with
the aim the owner set for 1.3.1: less work for the deployer, and backtests and debugging that the fund's developers and
analysts can run themselves. After [round 2](round-2.md), the 1.3.0 adoption tutorial written for a real firm had
twelve steps, scripts to copy in, and API traps it had to warn about. Each step of this round that took more than a command became a change to 1.3.1, and
the round was repeated on it. Findings BA-130 to BA-139 continue the numbering.

The hub (`brackwater-hub`, prefix `bw`; local and never pushed) was generated fresh, not upgraded: the earlier rounds'
hub is not carried over. The firm's side is as before: its Oracle-shaped warehouse (the `BW_MKT` schema, mocked with
SQLite) and its frozen legacy model with an approved run at seed 20261222.

## The deployer's path, as run

| Step | Command | Measured |
| --- | --- | --- |
| Create the hub | `qaos hub new brackwater-hub --prefix bw` | generated and checked untouched (sync, ruff, format, mypy, pytest) in about a minute; no answers file left behind |
| Add a data project | `qaos hub add data-quality` | `bw-data` generated and joined to the workspace |
| Check everything | `qaos hub check` | 9 of 9 checks passed (the hub's four and `bw-data`'s four, after `uv sync`) |
| Try it before connecting | `uv run bw demo`, `uv run bw backtest all`, `uv run bw portfolio example` | every command ran on the demo warehouse |
| Connect the warehouse | edit `config/warehouse.toml` only | 150 lines of SQL, no Python: closes in USD at a fixing, the desk's source precedence (correction, else vendor A, else vendor B), listing dates from the closes, holidays by market, carry from the futures curve and the rate differential |
| See the data | `uv run bw data` | with vendor A alone, 6 to 19 gaps per instrument on open sessions; with the precedence in SQL, none |
| Run on the fund's data | `bw backtest all`, `bw contract`, `bw portfolio example`, `bw debug carry.example 2026-12-01` | all ran on Brackwater's 17 instruments and 512 sessions with no code written |
| Port a legacy sleeve | `bw/strategies/msp/eq_rp.py` (64 lines) and one line in `store.py` | `bw contract msp.eq_rp` passed |
| Parity | `tests/test_parity_msp.py` (51 lines) against the legacy run's trades | the 20 month-end targets equal the legacy model's to 3.9e-16 |
| Serve | `bw publish`, `qaos keys new`, `uv run bw-server` | `strategy_weights` over HTTP equal the store's own on the published snapshot (0.0) for both strategies tried; a wrong key is refused (401) |

Firm code written in the round: 72 lines of Python for the sleeve, 51 lines for its parity test, and the SQL. The two
earlier rounds wrote about 10,000 lines in their hub, most of it reading the warehouse, building masks, and running
portfolios, which 1.3.1's template and `Store.walk` now hold. That is not a like-for-like comparison: round 3 ported
one sleeve, not the whole book.

## What 1.3.1 took from the round

| Finding | What the round hit | In 1.3.1 |
| --- | --- | --- |
| BA-130 | `walk_forward(store=)` checks a strategy's identity but does not supply the store's series or builder panels, so a rule reading a series failed with `KeyError` (the 1.3.0 tutorial had to warn about it) | `Store.walk(name, returns, ...)` supplies them, with every `walk_forward` option |
| BA-131 | A portfolio leaf whose strategy has a builder failed: `run_portfolio` did not apply the store's builders | a leaf that gives neither `extra` nor `series` gets the store's |
| BA-132 | `PortfolioLeaf` had no `listed`, and a per-asset `closed` failed with a numpy broadcasting error | `PortfolioLeaf.listed`; a per-asset `closed` is refused with a message |
| BA-133 | The contract's level 1 generated 12 instruments whatever the width of the store's per-instrument series, so the template's own carry example failed `bw contract` | the generated instruments follow the series' width |
| BA-134 | `History.drifted` kept a ghost weight of a delisted instrument for ever (`bw debug` showed 0.099 of an instrument delisted months before, held at 0) | with `listed=`, nothing of an unlisted instrument is in the drifted book |
| BA-135 | `walk_forward` booked every delisting at -30%; an expiring future loses nothing | `walk_forward(delisting_return=)` |
| BA-136 | Once `config/warehouse.toml` read the firm's tables, the hub's tests (built on the demo) failed: the demo and the firm's schema differ | the demo has its own `config/warehouse-demo.toml`; the tests run on `BW_TEST_WAREHOUSE_URL` (a test snapshot) or else the demo, and the demo's own facts are tested only on the demo |
| BA-137 | Holidays were keyed by asset class; Brackwater's calendar is by market | the master names each instrument's market; holidays are by market |
| BA-138 | The server image installed the hub without its `config/` | the Dockerfile copies `config/` and sets `BW_HOME` |
| BA-139 | The template's AGENTS.md named modules of an old layout, and `config/portfolios/README.md` showed a raw `{{ hub_prefix }}` | rewritten; the README is rendered |

## Breadth, on the release candidate

On the candidate commit `b44187d`, beside this round:

- the census of 125 mock funds over 20 seeds (20261225 to 20261244): 17,204 verdicts, 14,836 exact and 2,368
  classified by `expected.toml` as expected differences or known limitations, none unclassified;
- Brackwater's in-repo parity checks over the same 20 seeds: 442 passed;
- `qaos hub qualify` against the pushed commit in a clean home: the hub and its joined data project passed 9 of 9
  checks untouched in 178 seconds, with every pin naming the candidate.

## Still open

- **A holiday's FX move.** The legacy model carries a local close over its market's holiday and converts it at that
  day's fixing, so a non-USD index moves with FX on its own holiday. The protocol's closed bar has a zero return, so
  the round read a second dataset, `closes_carried`, with no holidays declared:
  `Warehouse().market("closes_carried", holidays=False, fixing="AM")`. That reproduced the legacy targets exactly; it
  also means those walks declare no closed bars.
- **A delisting on the last bar** is still read as a gap, not written off (a tripwire test in the template's
  `tests/test_contract_bars.py`). Closed in 1.3.2 ([round 4](round-4.md)).
- **Per-asset closed bars inside a portfolio**: a leaf's `closed` is one flag per bar. Closed in 1.3.2.

## How to run it

The firm's side: `warehouse/build_brackwater.py delivery --warehouse db/bw.db` builds the database (from the earlier
rounds' warehouse builder). In the hub:

```bash
export BW_WAREHOUSE_URL=sqlite:///.../db/bw.db
uv run bw data && uv run bw backtest all && uv run bw contract
BW_TEST_WAREHOUSE_URL=$BW_WAREHOUSE_URL uv run pytest      # 34 passed, 3 skipped (the demo's own facts)
uv run pytest                                              # on the demo: 35 passed, 2 skipped
```
