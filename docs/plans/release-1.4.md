# Release 1.4 (proposed)

Status: proposed on 2026-12-28; the owner asked for the published snapshot to be built the same day (items 1 to 4
below, BA-145 and BA-146). The rest of 1.4's scope is open. Each item adds public names, so it needs a minor release
([decision 0035](../decisions/0035-what-1.0-promises.md)).

## Carried from 1.3.2

- **A holiday's FX move.** Deferred in [1.3.2](release-1.3.2.md#not-in-132): it changes decision 0046's zero rule,
  so it needs its own decision record first.

## A hub serves what its runs read: one published snapshot

### What was measured

Brackwater's hub at v1.3.2 (`f2ec816`) on the demo warehouse (`bw demo`, seed 20261226: 2,188 bars, 13 futures).
The served tools were called over HTTP in process (`build_server_app`, as the hub's server test does) on the
returns that `bw publish` wrote. Each answer was compared with `bw backtest`'s walk, monthly rebalance, 5 bp.

| Strategy | `bw backtest` total | Served `strategy_backtest` total | Served `strategy_weights` with no warehouse URL |
| --- | --- | --- | --- |
| `trend.example` | +96.16% | +44.32% | answers |
| `carry.example` | +172.18% | +103.89% | `WarehouseError` |
| `msp.eq_rp` | +32.60% (cash only) | 0.00% | answers, all weights 0 |

Splitting the gap by input, with `Store.walk` given one input at a time:

| Input added to the served call | `trend.example` | `carry.example` |
| --- | --- | --- |
| none (what the server runs) | +44.32% | +103.89% |
| `closed` and `listed` masks | +44.32% | +103.89% |
| `delisting_return=0` (the hub's convention for futures) | +48.06% | +105.46% |
| the cash rate on an unfunded book (= `bw backtest`) | +96.16% | +172.18% |

Masks change nothing here, because the published returns already hold 0 where a market is shut and NaN where an
instrument is not listed. The gap is the cash rate (about 3.2% a year on the whole NAV over 8.7 years) and the
delisting convention.

Three findings, numbered after BA-144, the last in [the Brackwater round's findings](../../examples/mock-funds/brackwater/adoption/FINDINGS.md);
they join that file when 1.4 opens:

- **BA-145.** A served backtest is not the hub's run. `strategy_backtest` takes only returns, cost, and rebalance
  (`Store.run`), while `bw backtest` walks with the masks, the cash rate, `funded`, and `delisting_return=0`
  (`Store.walk`). The hub's [deploy guide](../../src/quant_app_factory/packs/agent-tool/firm-hub/template/docs/deploy.md.jinja)
  tells the operator to check that the two are equal; on a futures book they are not.
- **BA-146.** A served strategy reads the warehouse. The store's `carry` series is read from the warehouse when
  first needed (`series={"carry": lambda: market().series["carry"]}`), on the server too. The documented image sets
  no warehouse URL and has no driver, so `carry.example` fails there. Where the URL is set, the carry series comes
  from a later point in time than the published returns, which breaks the guide's "publish from the same snapshot".
  The hub's server test calls only `trend.example`, so nothing catches it.
- **BA-147.** One published dataset serves every strategy. `bw publish` writes `returns` only, but `msp.eq_rp`
  reads USD returns with closes carried over holidays (`closes_carried`) for six indices that `returns` does not
  hold. Served, it returns zero weights with a warning instead of a refusal. `bw backtest msp.eq_rp` has the same
  gap (its +32.6% is the cash rate alone), and only Brackwater's parity test reads `closes_carried`, so this one is
  Brackwater's: its store holds a strategy on a market the hub's default market is not. It stays open for the next
  Brackwater round.
- **BA-148.** The 1.3.2 per-asset `delisted` declaration fixes a final-bar write-off for a known asset, but it cannot
  express the complete row-by-row listing lifecycle from a warehouse master. `walk_forward` now carries that mask
  into its drift and backtest paths, ignores stale returns after the first unlisted bar, and writes the configured
  delisting return exactly once, including on the final bar. Quant Toolbox's `bar_returns` and `run_backtest` expose
  the same mask; per-asset `delisted` remains available for direct callers.

BA-145 and BA-146 are in the firm-hub template (`src/quant_app_factory/packs/agent-tool/firm-hub`), so every
generated hub has them.

### Proposal

1. **The store declares how its strategies are run (built).** `Store(run_inputs=)` is a function of the returns
   that gives `walk_forward`'s run keywords; `Store.walk` and `Store.run` (the served `strategy_backtest`) take
   them as defaults. The firm sets them in its store's code; a caller cannot override them (decision 0020: an
   operator chooses the inputs, and a different convention would be a different strategy).
2. **The server's store reads the snapshot (built).** The template's server builds its store with
   `build_store(market=lambda: load_snapshot(DATA))`, so its series and run inputs come from the published folder.
   The server needs no warehouse URL or driver. This needed no platform change: the store's series were already
   functions of a market.
3. **`publish` writes everything a run reads, as one snapshot (built).** Each dataset file is replaced atomically,
   then `snapshot.json` (the publish time, the bars, and each file's SHA-256). A folder whose files disagree with
   its manifest is refused. A folder is not replaced in one rename, because the documented image mounts it as a
   volume.
4. **Parity is a check, not an instruction (built).** The template's `tests/test_served.py` calls both tools for
   every strategy in the store and requires each served answer to equal the hub's own to 1e-12, with no warehouse
   reachable. `qaos hub qualify` runs the hub's tests, so it runs this one too.

**Measure.** On a hub rendered from the template, both strategies' served totals and targets equal the hub's own
(`tests/test_served.py`, 6 passed). Brackwater's hub takes the change at its next upgrade, for its next round.

### Not proposed: a DuckDB snapshot

The owner asked whether publishing to a local DuckDB file would be more efficient than CSV. Measured on this machine
(`parse_dataset` against DuckDB reading a table into numpy, best of three):

| Bars x instruments | CSV | Parse (first read only) | DuckDB, whole table |
| --- | --- | --- | --- |
| 2,188 x 13 (Brackwater's demo) | 0.6 MB | 12 ms | 0.2 ms |
| 5,040 x 50 | 5.5 MB | 84 ms | 0.7 ms |
| 5,040 x 200 | 21.9 MB | refused: over the 20 MB limit | 3.5 ms |

The parse runs once. After it, `DirectoryDatasetStore` keeps the parsed dataset and only hashes the file on each
call (1.6 ms at 5.5 MB). Every served tool takes a whole dataset, so DuckDB has no smaller query to answer. And
`SqlDatasetStore` turns a DuckDB query's rows back into CSV text for the same parser, so a DuckDB file would not lift
the 20 MB, 200,000-row, and 500-column limits. The snapshot in item 3 matters; its file format does not, yet.

**When to look again:** a firm's dataset reaches a limit (at full float precision, about 200 instruments of 20 years
of daily returns), or a tool needs a slice of a dataset. Either way the change is a dataset path in core that is not
CSV, which needs its own decision; [the open item on dataset limits](../ENGINEERING_REVIEW_PLAN.md) already says
"decide with a real use".
